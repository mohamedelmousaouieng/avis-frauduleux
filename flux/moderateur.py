"""O4 : modérateur simulé. Il relit des avis et pose leur étiquette, lue dans la table verite.

En temps normal : tous les avis signalés et 10 % des autres, au hasard. Après une alerte :
100 % des avis depuis la fenêtre de l'alerte, jusqu'au nombre d'étiquettes attendu.
Usage : python -m flux.moderateur
"""
import hashlib

from avis.base import connexion, ecrire, lire, maintenant
from avis.config import PART_ENTRAINEMENT, TAUX_RELECTURE
from avis.derive import campagne


def tirage(sel, review_id):
    """Nombre de 0 à 1 tiré de l'identifiant : le même avis reçoit toujours le même sort."""
    return int(hashlib.sha256(f"{sel}{review_id}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def role(review_id):
    """Rôle définitif : 70 % pour entraîner, 30 % pour contrôler."""
    return "entrainement" if tirage("role", review_id) < PART_ENTRAINEMENT else "controle"


def choisir(avis, etape):
    """Rend les (avis, origine, poids) à relire."""
    if etape:
        return [(a, "campagne", 1.0) for a in avis[: max(0, etape["objectif"] - etape["recues"])]]
    signales = [(a, "signale", 1.0) for a in avis if a["decision"] != "publier"]
    # Un avis tiré à 10 % en représente dix : ce poids évite de surestimer la détection.
    hasard = [(a, "hasard", 1 / TAUX_RELECTURE) for a in avis
              if a["decision"] == "publier" and tirage("relecture", a["review_id"]) < TAUX_RELECTURE]
    return signales + hasard


def relire():
    etape = campagne()
    debut = etape["debut"] if etape else "2000-01-01"
    # Les textes repris sont ignorés : les étiqueter deux fois n'apprend rien et fausse les mesures.
    avis = lire(
        """SELECT p.review_id, p.decision, p.event_time, v.faux
           FROM predictions p JOIN verite v USING (review_id) LEFT JOIN etiquettes e USING (review_id)
           WHERE e.review_id IS NULL AND v.reprise = 0 AND p.event_time >= %s ORDER BY p.event_time""",
        (debut,), compte="moderateur")
    choisis = choisir(avis, etape)
    ecrire("etiquettes", [
        {"review_id": a["review_id"], "faux": a["faux"], "origine": origine, "poids": poids,
         "role": role(a["review_id"]), "event_time": a["event_time"], "cree_le": maintenant()}
        for a, origine, poids in choisis], compte="moderateur", ignorer=True)
    if etape:  # toute la fenêtre est maintenant relue : chaque avis n'y représente plus que lui-même
        with connexion() as cnx, cnx.cursor() as curseur:
            curseur.execute("UPDATE etiquettes SET poids = 1 WHERE event_time >= %s", (debut,))
    print(f"{len(choisis)} avis relus, étape {etape}")


if __name__ == "__main__":
    relire()
