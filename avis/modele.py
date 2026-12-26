"""M1, M4 et M6 : le modèle, ses seuils conformes et l'explication de ses scores."""
import re

import numpy as np
import pandas as pd
from scipy import sparse
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.pipeline import FeatureUnion, make_pipeline

from avis.config import ALPHA_BLOQUER, ALPHA_MODERER, GRAINE, PREPARE


def creer_modele(C=10, n_max=3, min_df=2, min_df_car=5, n_jobs=2):
    """TF-IDF et régression logistique. La casse et la ponctuation sont gardées : elles trahissent les bots."""
    return make_pipeline(
        FeatureUnion([
            ("mots", TfidfVectorizer(ngram_range=(1, n_max), min_df=min_df, sublinear_tf=True, lowercase=False,
                                     token_pattern=r"\w+|[^\w\s]", dtype=np.float32)),
            ("caracteres", TfidfVectorizer(analyzer="char", ngram_range=(2, 4), min_df=min_df_car,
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
