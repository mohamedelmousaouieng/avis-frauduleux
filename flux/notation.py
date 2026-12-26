"""Ce que font les workers Spark : noter un paquet d'avis et l'écrire dans MySQL."""
from functools import lru_cache

import numpy as np
import pandas as pd

from avis.base import ecrire, maintenant
from avis.modele import motifs, noter
from avis.nettoyage import nettoyer
from avis.registre import charger
from avis.vie_privee import masquer, pseudonyme

SCHEMA_SORTIE = """partition_kafka int, offset_kafka long, review_id string, raison string, contenu string,
    event_time timestamp, scored_at timestamp, compte_pseudo string, ip_pseudo string, product_id string,
    category string, rating int, texte string, score double, decision string, motifs string"""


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


COLONNES = ("review_id", "event_time", "scored_at", "compte_pseudo", "ip_pseudo", "product_id", "category", "rating",
            "texte", "score", "decision", "motifs")
COLONNES_REJET = ("partition_kafka", "offset_kafka", "review_id", "raison", "contenu")


def ecrivain(lot, version, compteur):
    def ecrire_partition(lignes):
        bons, rejets = [], []
        for ligne in lignes:
            if ligne["raison"] is None:
                bons.append({c: ligne[c] for c in COLONNES} | {"lot": lot, "version_modele": version})
            else:
                rejets.append({c: ligne[c] for c in COLONNES_REJET} | {"rejete_le": maintenant()})
        ecrire("predictions", bons)
        ecrire("avis_rejetes", rejets)
        compteur.add(len(bons) + len(rejets))
    return ecrire_partition
