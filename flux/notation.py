"""Ce que font les workers Spark : noter un paquet d'avis et l'écrire dans MySQL."""
from functools import lru_cache

import numpy as np
import pandas as pd

from avis.base import ecrire, maintenant
from avis.modele import motifs, noter
from avis.nettoyage import nettoyer
from avis.registre import charger
from avis.vie_privee import masquer, pseudonyme


@lru_cache(maxsize=1)
def modele_en_memoire(chemin):
    """Chaque worker garde le modèle et ne le relit que si le chemin, donc la version, change."""
    return charger(chemin)


def noteur(chemin, seuil_moderer, seuil_bloquer):
    def noter_paquets(paquets):
        modele = modele_en_memoire(chemin)
        for df in paquets:
            df["texte"] = df["texte"].fillna("").map(nettoyer)
            df["raison"] = df["raison"].mask(df["raison"].isna() & (df["texte"] == ""), "texte vide")
            bon = df["raison"].isna().to_numpy()
            df["contenu"] = [None if ok else masquer(c)[:500] for ok, c in zip(bon, df["contenu"])]
            score, texte_motifs = np.full(len(df), np.nan), np.full(len(df), None, dtype=object)
            if bon.any():
                score[bon] = noter(modele, df.loc[bon, "texte"])
            signale = bon & (np.nan_to_num(score) > seuil_moderer)
            if signale.any():
                texte_motifs[signale] = motifs(modele, df.loc[signale, "texte"])
            df["score"], df["motifs"] = score, texte_motifs
            df["decision"] = np.select([score > seuil_bloquer, score > seuil_moderer], ["bloquer", "moderer"], "publier")
            df["compte_pseudo"] = df.pop("account_id").map(pseudonyme, na_action="ignore")
            df["ip_pseudo"] = df.pop("ip").map(pseudonyme, na_action="ignore")
            df["scored_at"] = pd.Timestamp(maintenant(), tz="UTC")
            yield df
    return noter_paquets


COLONNES = ["review_id", "event_time", "scored_at", "compte_pseudo", "ip_pseudo", "product_id", "category", "rating",
            "texte", "score", "decision", "motifs"]
COLONNES_REJET = ["partition_kafka", "offset_kafka", "review_id", "raison", "contenu"]


def service(reglage, lot, version):
    """Note puis écrit, dans la même tâche. Seul le nombre d'avis repart vers Spark.

    Renvoyer les lignes notées à Spark pour les écrire ensuite les ferait passer deux fois de plus
    entre Python et Java. L'écriture par clé permet à Spark de rejouer la tâche sans créer de doublon.
    """
    def noter_et_ecrire(paquets):
        for df in noteur(*reglage)(paquets):
            bon = df["raison"].isna()
            avis = df.loc[bon, COLONNES].assign(lot=lot, version_modele=version)
            avis["rating"] = avis["rating"].astype(int)
            for heure in ("event_time", "scored_at"):
                avis[heure] = avis[heure].dt.tz_localize(None).dt.to_pydatetime()
            rejets = df.loc[~bon, COLONNES_REJET].assign(rejete_le=maintenant())
            ecrire("predictions", lignes(avis))
            ecrire("avis_rejetes", lignes(rejets))
            yield pd.DataFrame({"avis": [len(df)]})
    return noter_et_ecrire


def lignes(df):
    """Dictionnaires en types Python simples, avec None pour les valeurs absentes."""
    df = df.astype(object)
    return df.where(df.notna(), None).to_dict("records")
