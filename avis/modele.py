"""M1, M4 et M6 : le modèle, ses seuils conformes et l'explication de ses scores."""
import re
from itertools import chain, repeat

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
    Ici, chaque unité (lettre ou mot) reçoit un numéro, et un n-gramme devient un seul entier de 63 bits :
    numéro 1 + numéro 2 décalé + ... NumPy trie, compte et recherche ensuite ces entiers en bloc.
    """

    def _count_vocab(self, textes, fixed_vocab):
        lettres = self.analyzer == "char"
        n_min, n_max = self.ngram_range
        bits, liant = 63 // n_max, "" if lettres else " "
        preparer, decouper = self.build_preprocessor(), self.build_tokenizer()
        textes = [preparer(self.decode(texte)) for texte in textes]
        documents = [self._white_spaces.sub(" ", t) for t in textes] if lettres else [decouper(t) for t in textes]
        unites = "".join(documents) if lettres else list(chain.from_iterable(documents))

        if fixed_vocab:
            numeros, cles_connues, colonnes_connues = self._table(bits, lettres)
        else:
            self.table, vocabulaire = None, {}
            numeros = {unite: i for i, unite in enumerate(dict.fromkeys(unites), start=1)}
            if len(numeros) >= 2**bits - 1:
                raise ValueError(f"{len(numeros)} unités distinctes : trop pour {bits} bits")
        inconnue = 2**bits - 1
        codes = np.fromiter(map(numeros.get, unites, repeat(inconnue)), dtype=np.int64, count=len(unites))
        tailles = np.fromiter(map(len, documents), dtype=np.int64, count=len(documents))
        document = np.repeat(np.arange(len(documents), dtype=np.int32), tailles)
        reste = np.repeat(np.cumsum(tailles), tailles) - np.arange(len(codes))  # unités jusqu'à la fin du texte

        lignes, colonnes = [], []
        for n in range(n_min, n_max + 1):
            debuts = np.flatnonzero(reste >= n)
            cles, inverse, effectifs = np.unique(assembler(codes, debuts, n, bits), return_inverse=True, return_counts=True)
            colonne = np.full(len(cles), -1, dtype=np.int32)  # -1 : n-gramme ignoré
            if fixed_vocab:
                place = np.minimum(np.searchsorted(cles_connues, cles), len(cles_connues) - 1)
                trouves = cles_connues[place] == cles
                colonne[trouves] = colonnes_connues[place[trouves]]
            else:
                # Vu moins de min_df fois en tout : scikit-learn l'écarterait de toute façon.
                gardes, premier = np.flatnonzero(effectifs >= self.min_df), len(vocabulaire)
                colonne[gardes] = np.arange(premier, premier + len(gardes))
                exemple = np.empty(len(cles), dtype=np.int64)
                exemple[inverse] = debuts  # une position où relire chaque n-gramme en toutes lettres
                vocabulaire.update((liant.join(unites[i: i + n]), premier + rang)
                                   for rang, i in enumerate(exemple[gardes].tolist()))
            colonne = colonne[inverse]
            lignes.append(document[debuts][colonne >= 0])
            colonnes.append(colonne[colonne >= 0])
        if fixed_vocab:
            vocabulaire = self.vocabulary_
        lignes, colonnes = np.concatenate(lignes), np.concatenate(colonnes)
        # La conversion en CSR additionne les répétitions d'un n-gramme dans un même texte.
        X = sparse.coo_matrix((np.ones(len(lignes), self.dtype), (lignes, colonnes)),
                              shape=(len(documents), len(vocabulaire))).tocsr()
        X.sort_indices()
        return vocabulaire, X

    def _table(self, bits, lettres):
        """Le vocabulaire appris sous forme d'entiers triés, calculé une fois par modèle."""
        if getattr(self, "table", None) is None:
            grammes = [tuple(g) if lettres else tuple(g.split(" ")) for g in self.vocabulary_]
            numeros = {u: i for i, u in enumerate(dict.fromkeys(chain.from_iterable(grammes)), start=1)}
            cles = np.array([sum(numeros[u] << (bits * k) for k, u in enumerate(g)) for g in grammes], dtype=np.int64)
            ordre = np.argsort(cles)
            colonnes = np.fromiter(self.vocabulary_.values(), dtype=np.int32, count=len(cles))
            self.table = numeros, cles[ordre], colonnes[ordre]
        return self.table


def assembler(codes, debuts, n, bits):
    """Un entier par n-gramme. Les numéros commencent à 1 : deux longueurs différentes ne se confondent pas."""
    cles = codes[debuts]
    for k in range(1, n):
        cles = cles | (codes[debuts + k] << (bits * k))
    return cles


def creer_modele(C=10, n_max=3, min_df=2, min_df_car=5, n_jobs=None):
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
