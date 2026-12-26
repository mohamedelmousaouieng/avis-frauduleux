"""Étiquettes récentes : export, contrôle Pandera et version DVC avant chaque réentraînement.

Usage : python -m avis.recents ORIGINE [ID_DERIVE]
Elles vivent dans un dépôt DVC « sans Git » du volume /etat : un réentraînement
ne modifie ainsi jamais le dépôt Git du projet.
"""
import json
import sys
from pathlib import Path

import pandas as pd

from avis.base import lire
from avis.schema import valider

DOSSIER = Path("/etat/recents")
ETIQUETTES = DOSSIER / "etiquettes.parquet"
DEMANDE = DOSSIER / "demande.json"
CANDIDAT = DOSSIER / "candidat.json"
MAXIMUM = 5000  # au-delà, les plus anciennes sortent


def etiquettes_recentes():
    """Étiquettes posées sur les avis reçus depuis la fenêtre de la toute première alerte."""
    lignes = lire(
        """SELECT e.review_id, p.texte, p.rating AS note, e.faux, e.role, e.event_time
           FROM etiquettes e JOIN predictions p USING (review_id)
           WHERE e.event_time >= COALESCE((SELECT MIN(debut_fenetre) FROM derive WHERE alerte = 1), '2000-01-01')
           ORDER BY e.event_time DESC LIMIT %s""", (MAXIMUM,))
    return pd.DataFrame(lignes, columns=["review_id", "texte", "note", "faux", "role", "event_time"])


def fenetre_non_apprise(nombre):
    lignes = lire(
        """SELECT p.texte, p.rating AS note FROM predictions p LEFT JOIN etiquettes e USING (review_id)
           WHERE COALESCE(e.role, 'controle') = 'controle' ORDER BY p.event_time DESC LIMIT %s""", (nombre,))
    return pd.DataFrame(lignes, columns=["texte", "note"])


def versionner():
    """Donne à ce jeu d'étiquettes une empreinte DVC, copiée dans le stockage hors dépôt."""
    from dvc.repo import Repo

    neuf = not (DOSSIER / ".dvc").exists()
    depot = Repo.init(str(DOSSIER), no_scm=True) if neuf else Repo(str(DOSSIER))
    if neuf:
        with depot.config.edit() as reglages:
            reglages["remote"]["local"] = {"url": "/stockage/dvc"}
            reglages["core"]["remote"] = "local"
        depot = Repo(str(DOSSIER))
    suivi = depot.add(str(ETIQUETTES))[0]
    depot.push()
    return suivi.outs[0].hash_info.value


def preparer(origine, derive_id=None):
    DOSSIER.mkdir(parents=True, exist_ok=True)
    etiquettes = valider(etiquettes_recentes())
    etiquettes.to_parquet(ETIQUETTES, index=False)
    demande = {"origine": origine, "derive_id": derive_id, "dvc_md5": versionner()}
    DEMANDE.write_text(json.dumps(demande))
    print(f"{len(etiquettes)} étiquettes récentes prêtes : {demande}")


def relire():
    return pd.read_parquet(ETIQUETTES), json.loads(DEMANDE.read_text())


def noter_candidat(run_id, commande):
    """Passe le relais au quality gate."""
    demande = json.loads(DEMANDE.read_text()) if commande == "recents" else {"origine": commande}
    DOSSIER.mkdir(parents=True, exist_ok=True)
    CANDIDAT.write_text(json.dumps({"run_id": run_id, **demande}))


if __name__ == "__main__":
    preparer(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else None)
