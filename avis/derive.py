"""O1, O3, O5 et O6 : mesure la dérive avec Evidently et décide s'il faut réentraîner.

Usage : python -m avis.derive
"""
from datetime import timedelta

import pandas as pd

from avis.base import ecrire, lire, maintenant
from avis.config import (
    ETIQUETTES_ALERTE,
    ETIQUETTES_SUIVANTES,
    FENETRE,
    FENETRE_MIN,
    PAUSE_ALERTES_MIN,
    SEUIL_DISTANCE,
    SEUIL_PART,
)


def comparer(actuel, reference):
    """Rend (distance du score, part des 9 colonnes en dérive)."""
    from evidently import DataDefinition, Dataset, Report
    from evidently.presets import DataDriftPreset

    definition = DataDefinition(numerical_columns=list(reference.columns))

    def jeu(df):
        return Dataset.from_pandas(df[list(reference.columns)], data_definition=definition)

    # La distance est imposée : à 1 000 lignes de référence ou moins, donc après chaque promotion,
    # Evidently passerait sinon à un test dont la p-valeur se lit à l'envers d'une distance.
    rapport = Report([DataDriftPreset(num_method="wasserstein", num_threshold=0.1)])
    mesures = rapport.run(jeu(actuel), jeu(reference)).dict()["metrics"]
    distance = next(float(m["value"]) for m in mesures if m["config"].get("column") == "score")
    return distance, float(mesures[0]["value"]["share"])


def depasse(distance, part):
    return distance >= SEUIL_DISTANCE or part >= SEUIL_PART


def campagne():
    """Où en est la relecture lancée par la dernière alerte ?

    Première étape : 1 500 étiquettes depuis la fenêtre de l'alerte. Seconde étape : 2 000 de plus
    après le premier verdict. Ensuite, retour à la relecture ordinaire.
    """
    alerte = lire("SELECT id, mesure_le, debut_fenetre FROM derive WHERE alerte = 1 ORDER BY id DESC LIMIT 1")
    if not alerte:
        return None
    alerte = alerte[0]
    verdicts = lire("SELECT decide_le FROM promotions WHERE decide_le > %s ORDER BY id", (alerte["mesure_le"],))
    if len(verdicts) >= 2:
        return None
    if verdicts:
        etape = {"origine": "etiquettes", "objectif": ETIQUETTES_SUIVANTES}
        condition, borne = "cree_le > %s", verdicts[-1]["decide_le"]
    else:
        etape = {"origine": "alerte", "objectif": ETIQUETTES_ALERTE}
        condition, borne = "event_time >= %s", alerte["debut_fenetre"]
    recues = lire(f"SELECT COUNT(*) AS n FROM etiquettes WHERE {condition}", (borne,))[0]["n"]
    return {**etape, "debut": alerte["debut_fenetre"], "recues": recues, "alerte_id": alerte["id"]}


def deja_demande():
    """Un réentraînement est-il déjà en route (demandé il y a moins de 10 minutes, sans verdict) ?"""
    return bool(lire(
        """SELECT id FROM derive WHERE reentrainer = 1 AND mesure_le > %s
           AND mesure_le > COALESCE((SELECT MAX(decide_le) FROM promotions), '2000-01-01')""",
        (maintenant() - timedelta(minutes=10),)))


def en_pause():
    """Pas d'alerte dans les 30 minutes qui suivent une alerte ou la promotion d'un réentraînement."""
    limite = maintenant() - timedelta(minutes=PAUSE_ALERTES_MIN)
    return bool(lire("SELECT id FROM derive WHERE alerte = 1 AND mesure_le > %s", (limite,))
                or lire("""SELECT id FROM promotions WHERE verdict = 'promu' AND decide_le > %s
                           AND origine NOT IN ('initial', 'sabote')""", (limite,)))


def surveiller():
    from avis import registre
    from avis.modele import descripteurs

    service = registre.version_en_service()
    if service is None:
        return print("aucun modèle en service")
    if deja_demande():  # la mesure serait dépassée dans la minute et ralentirait l'entraînement
        return print("réentraînement en cours : mesure suivante après le verdict")
    # Seuls les avis notés par la version en service sont comparables à sa référence.
    fenetre = pd.DataFrame(lire(
        """SELECT event_time, texte, rating, score FROM predictions WHERE version_modele = %s
           ORDER BY event_time DESC LIMIT %s""", (service.version, FENETRE)))
    if len(fenetre) < FENETRE_MIN:
        return print(f"{len(fenetre)} avis notés par la version {service.version} : trop peu pour mesurer")
    actuel = descripteurs(fenetre["texte"]).assign(note=fenetre["rating"].astype(float), score=fenetre["score"])
    distance, part = comparer(actuel, registre.lire_reference(service.version))
    alerte = depasse(distance, part) and not en_pause()
    etape = campagne()
    pret = bool(etape) and etape["recues"] >= etape["objectif"]
    ecrire("derive", [{
        "mesure_le": maintenant(), "version_modele": int(service.version),
        "debut_fenetre": fenetre["event_time"].min().to_pydatetime(),
        "fin_fenetre": fenetre["event_time"].max().to_pydatetime(),
        "nb_avis": len(fenetre), "distance_score": distance, "part_colonnes": part,
        "depasse": int(depasse(distance, part)), "alerte": int(alerte), "reentrainer": int(pret),
        "etiquettes": etape["recues"] if etape else 0,
    }])
    print(f"distance {distance:.3f}, part {part:.2f}, alerte {alerte}, réentraîner {pret}, étape {etape}")


def demande_en_attente(depuis):
    """La mesure la plus récente demande-t-elle un réentraînement ? Lu par le DAG de surveillance."""
    ligne = lire("SELECT id, mesure_le, reentrainer FROM derive ORDER BY id DESC LIMIT 1")
    if not ligne or not ligne[0]["reentrainer"] or ligne[0]["mesure_le"] < depuis.replace(tzinfo=None):
        return None
    return {"origine": campagne()["origine"], "derive_id": ligne[0]["id"]}


def etiquettes_nouvelles():
    """Étiquettes posées depuis le dernier verdict, pour le réentraînement de nuit."""
    return lire("""SELECT COUNT(*) AS n FROM etiquettes
                   WHERE cree_le > COALESCE((SELECT MAX(decide_le) FROM promotions), '2000-01-01')""")[0]["n"]


if __name__ == "__main__":
    surveiller()
