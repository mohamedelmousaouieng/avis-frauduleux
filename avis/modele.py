"""M1, M4 et M6 : le modèle, ses seuils conformes et l'explication de ses scores."""
import re
from array import array
from collections import Counter, defaultdict
from itertools import repeat

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import FeatureUnion, make_pipeline

from avis.config import ALPHA_BLOQUER, ALPHA_MODERER, GRAINE, PREPARE


class Vectoriseur(TfidfVectorizer):
    """TfidfVectorizer plus rapide, au résultat identique (vérifié par tests/test_modele.py).

    scikit-learn compte les n-grammes un par un, en Python : c'était 75 % du temps de scoring.
    - Mots : le découpage et le comptage passent par `zip` et `Counter`, écrits en C.
    - Caractères : chaque n-gramme (4 lettres au plus, 16 bits par lettre) devient un entier de 64 bits,
      et NumPy trie et recherche ces entiers en bloc.
    """

    def _word_ngrams(self, mots, stop_words=None):
        n_min, n_max = self.ngram_range
        tous = []
        for n in range(n_min, n_max + 1):
            tous.extend(mots if n == 1 else map(" ".join, zip(*(mots[i:] for i in range(n)))))
        return tous

    def _count_vocab(self, textes, fixed_vocab):
        if not fixed_vocab:
            self.table = None
        compter = self._compter_caracteres if self.analyzer == "char" else self._compter_mots
        lignes, colonnes, valeurs, vocabulaire, nombre = compter(textes, fixed_vocab)
        X = sparse.coo_matrix((valeurs, (lignes, colonnes)), shape=(nombre, len(vocabulaire)), dtype=self.dtype).tocsr()
        X.sort_indices()
        return vocabulaire, X

    def _compter_mots(self, textes, fixed_vocab):
        analyser = self.build_analyzer()
        vocabulaire = self.vocabulary_ if fixed_vocab else defaultdict()
        if not fixed_vocab:
            vocabulaire.default_factory = vocabulaire.__len__  # chaque mot nouveau reçoit le numéro suivant
        colonnes, valeurs, tailles = array("i"), array("i"), []
        for texte in textes:
            comptes = Counter(analyser(texte))
            if fixed_vocab:
                colonnes.extend(map(vocabulaire.get, comptes, repeat(-1)))  # -1 : expression inconnue
            else:
                colonnes.extend(map(vocabulaire.__getitem__, comptes))
            valeurs.extend(comptes.values())
            tailles.append(len(comptes))
        lignes = np.repeat(np.arange(len(tailles), dtype=np.int32), tailles)
        colonnes, valeurs = np.array(colonnes, dtype=np.int32), np.array(valeurs, dtype=np.int32)
        connus = colonnes >= 0
        return lignes[connus], colonnes[connus], valeurs[connus], dict(vocabulaire), len(tailles)

    def _compter_caracteres(self, textes, fixed_vocab):
        preparer = self.build_preprocessor()
        textes = [self._white_spaces.sub(" ", preparer(self.decode(texte))) for texte in textes]
        tailles = np.fromiter(map(len, textes), dtype=np.int64, count=len(textes))
        lettres = np.frombuffer("".join(textes).encode("utf-32-le"), dtype="<u4")
        document = np.repeat(np.arange(len(textes), dtype=np.int32), tailles)
        reste = np.repeat(np.cumsum(tailles), tailles) - np.arange(len(lettres))  # lettres jusqu'à la fin du texte
        if fixed_vocab:
            alphabet, cles_connues, numeros = self._table_des_cles()
        else:
            alphabet, vocabulaire = np.unique(lettres), {}
        codes = coder(lettres, alphabet)

        lignes, colonnes = [], []
        for n in range(self.ngram_range[0], self.ngram_range[1] + 1):
            debuts = np.flatnonzero(reste >= n)
            cles = sum((codes[debuts + k] << np.uint64(16 * k) for k in range(1, n)), codes[debuts])
            uniques, inverse = np.unique(cles, return_inverse=True)
            if fixed_vocab:
                place = np.minimum(np.searchsorted(cles_connues, uniques), len(cles_connues) - 1)
                colonne = np.where(cles_connues[place] == uniques, numeros[place], -1)[inverse]
                connus = colonne >= 0
                lignes.append(document[debuts][connus])
                colonnes.append(colonne[connus])
            else:
                exemple = np.empty(len(uniques), dtype=np.int64)
                exemple[inverse] = debuts  # une position où lire chaque n-gramme en toutes lettres
                grammes = lettres[exemple[:, None] + np.arange(n)].astype("<u4").view(f"<U{n}").ravel().tolist()
                lignes.append(document[debuts])
                colonnes.append((inverse + len(vocabulaire)).astype(np.int32))
                vocabulaire.update(zip(grammes, range(len(vocabulaire), len(vocabulaire) + len(grammes))))
        lignes, colonnes = np.concatenate(lignes), np.concatenate(colonnes)
        # Les répétitions d'un n-gramme dans un texte sont additionnées par la conversion en CSR.
        return lignes, colonnes, np.ones(len(lignes), self.dtype), self.vocabulary_ if fixed_vocab else vocabulaire, len(textes)

    def _table_des_cles(self):
        """Le vocabulaire appris sous forme d'entiers triés, calculé une fois par modèle."""
        if getattr(self, "table", None) is None:
            alphabet = np.unique(np.frombuffer("".join(self.vocabulary_).encode("utf-32-le"), dtype="<u4"))
            cles, numeros = [], []
            for n in range(self.ngram_range[0], self.ngram_range[1] + 1):
                grammes = [g for g in self.vocabulary_ if len(g) == n]
                codes = coder(np.array(grammes, dtype=f"<U{n}").view("<u4"), alphabet).reshape(-1, n)
                cles.append(sum((codes[:, k] << np.uint64(16 * k) for k in range(1, n)), codes[:, 0]))
                numeros.append(np.array([self.vocabulary_[g] for g in grammes], dtype=np.int32))
            cles, numeros = np.concatenate(cles), np.concatenate(numeros)
            ordre = np.argsort(cles)
            self.table = alphabet, cles[ordre], numeros[ordre]
        return self.table


def coder(lettres, alphabet):
    """Numéro de chaque lettre dans l'alphabet, à partir de 1 ; 65 535 pour une lettre inconnue."""
    place = np.minimum(np.searchsorted(alphabet, lettres), len(alphabet) - 1)
    return np.where(alphabet[place] == lettres, place + 1, 0xFFFF).astype(np.uint64)


def creer_modele(C=10, n_max=3, min_df=2, min_df_car=5, n_jobs=2):
    """TF-IDF et régression logistique. La casse et la ponctuation sont gardées : elles trahissent les bots."""
    return make_pipeline(
        FeatureUnion([
            ("mots", Vectoriseur(ngram_range=(1, n_max), min_df=min_df, sublinear_tf=True, lowercase=False,
                                 token_pattern=r"\w+|[^\w\s]", dtype=np.float32)),
            ("caracteres", Vectoriseur(analyzer="char", ngram_range=(2, 4), min_df=min_df_car,
                                       max_features=400_000, sublinear_tf=True, lowercase=False,
                                       dtype=np.float32)),
        ], n_jobs=n_jobs),
        LogisticRegression(C=C, solver="liblinear", dual=True, max_iter=200, random_state=GRAINE),
    )


def noter(modele, textes):
    """Probabilité d'être un faux avis."""
    return modele.predict_proba(textes)[:, 1]


def seuil_conforme(scores_vrais_avis, alpha):
    """Seuil dépassé par au plus alpha des vrais avis, en moyenne (prédiction conforme).

    Les scores doivent venir de vrais avis jamais vus à l'entraînement.
    """
    s = np.sort(scores_vrais_avis)
    return float(s[int(np.ceil((len(s) + 1) * (1 - alpha))) - 1])


def seuils(modele, vrais_avis):
    scores = noter(modele, vrais_avis)
    return seuil_conforme(scores, ALPHA_MODERER), seuil_conforme(scores, ALPHA_BLOQUER)


def mesurer(faux, scores, seuil):
    """F1, rappel et fausses alertes ; la classe positive est « faux avis »."""
    faux = np.asarray(faux).astype(bool)
    signale = np.asarray(scores) > seuil
    return {
        "f1": float(f1_score(faux, signale, zero_division=0)),
        "rappel": float(signale[faux].mean()) if faux.any() else 0.0,
        "fausses_alertes": float(signale[~faux].mean()) if (~faux).any() else 0.0,
    }


def lire_partie(partie, auteurs=("humain", "gpt2")):
    return pd.read_parquet(PREPARE, filters=[("partie", "==", partie), ("auteur", "in", list(auteurs))])


def motifs(modele, textes, nombre=3):
    """Les expressions qui pèsent le plus vers « faux » dans chaque texte.

    Seuls les n-grammes de mots sont montrés : un morceau de quatre lettres n'explique rien à un modérateur.
    """
    vectoriseur = modele[0].transformer_list[0][1]
    if not hasattr(modele, "expressions_"):  # calculé une seule fois par modèle chargé
        modele.expressions_ = vectoriseur.get_feature_names_out()
        modele.poids_mots_ = sparse.diags_array(modele[-1].coef_[0, : len(modele.expressions_)])
    poids = sparse.csr_array(vectoriseur.transform(textes) @ modele.poids_mots_)
    resultat = []
    for debut, fin in zip(poids.indptr[:-1], poids.indptr[1:]):
        ordre = np.argsort(poids.data[debut:fin])[::-1][: nombre]
        retenus = [modele.expressions_[poids.indices[debut + i]] for i in ordre if poids.data[debut + i] > 0]
        resultat.append(" | ".join(retenus)[:255])
    return resultat


def descripteurs(textes):
    """Sept mesures simples du texte, pour la surveillance et le modèle témoin."""
    lignes = []
    for texte in textes:
        mots = re.findall(r"\w+", texte)
        n = max(len(texte), 1)
        lignes.append({
            "longueur": len(texte),
            "phrases": len(re.findall(r"[.!?]+", texte)),
            "mots_uniques": len({m.lower() for m in mots}) / max(len(mots), 1),
            "majuscules": sum(c.isupper() for c in texte) / n,
            "ponctuation": len(re.findall(r"[^\w\s]", texte)) / n,
            "chiffres": sum(c.isdigit() for c in texte) / n,
            "longueur_mot": sum(map(len, mots)) / max(len(mots), 1),
        })
    return pd.DataFrame(lignes, dtype=float)
