"""Accès à MySQL. Le compte utilisé limite ce que chaque programme peut lire."""
import os
from datetime import datetime, timezone

import pymysql


def connexion(compte="flux"):
    return pymysql.connect(
        host=os.getenv("MYSQL_HOTE", "mysql"), user=compte, password=os.environ[f"MDP_{compte.upper()}"],
        database="avis", charset="utf8mb4", autocommit=True, cursorclass=pymysql.cursors.DictCursor,
    )


def lire(requete, parametres=None, compte="flux"):
    with connexion(compte) as cnx, cnx.cursor() as curseur:
        curseur.execute(requete, parametres)
        return list(curseur.fetchall())


def ecrire(table, lignes, compte="flux", ignorer=False):
    """Écrit des dictionnaires par clé : rejouer la même écriture ne crée aucun doublon."""
    if not lignes:
        return
    colonnes = list(lignes[0])
    suite = "" if ignorer else " ON DUPLICATE KEY UPDATE " + ", ".join(f"{c} = VALUES({c})" for c in colonnes)
    requete = (
        f"INSERT {'IGNORE ' if ignorer else ''}INTO {table} ({', '.join(colonnes)}) "
        f"VALUES ({', '.join(['%s'] * len(colonnes))}){suite}"
    )
    with connexion(compte) as cnx, cnx.cursor() as curseur:
        cnx.begin()
        curseur.executemany(requete, [tuple(ligne.values()) for ligne in lignes])
        cnx.commit()


def maintenant():
    return datetime.now(timezone.utc).replace(tzinfo=None)
