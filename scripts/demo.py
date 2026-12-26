"""Enchaîne la démonstration depuis un dépôt neuf, ou suit la boucle en cours.

Usage : python3 scripts/demo.py tout | boucle | suivre
"""
import subprocess
import sys
import time

from commun import attendre_generateur, dedans, sql


def make(*cibles):
    print(f"\n=== make {' '.join(cibles)}", flush=True)
    subprocess.run(["make", "--no-print-directory", *cibles], check=True)


def suivre(versions=3, delai_max=1500):
    """Affiche chaque alerte et chaque verdict jusqu'à la version attendue. N'intervient jamais."""
    vus, fin = set(), time.monotonic() + delai_max
    while time.monotonic() < fin:
        for ligne in sql("""SELECT * FROM (
                SELECT mesure_le AS heure, CONCAT('ALERTE, distance ', ROUND(distance_score, 2)) AS fait FROM derive WHERE alerte = 1
                UNION ALL SELECT mesure_le, CONCAT(etiquettes, ' étiquettes prêtes : réentraînement demandé') FROM derive WHERE reentrainer = 1
                UNION ALL SELECT decide_le, CONCAT(origine, ' : ', verdict, COALESCE(CONCAT(', version ', version_modele), ''), ', F1 de test ',
                    ROUND(f1_test, 3), COALESCE(CONCAT(', F1 récent ', ROUND(f1_recent, 2), ' contre ', ROUND(f1_recent_service, 2)), '')) FROM promotions
                UNION ALL SELECT MIN(scored_at), CONCAT('premier avis noté par la version ', version_modele) FROM predictions GROUP BY version_modele
            ) t ORDER BY heure"""):
            if ligne["fait"] not in vus:
                vus.add(ligne["fait"])
                print(f"{ligne['heure'][11:19]}  {ligne['fait']}", flush=True)
        if f"premier avis noté par la version {versions}" in vus:
            return
        time.sleep(5)
    sys.exit(f"la version {versions} n'est pas arrivée en {delai_max} s")


def tout():
    debut = time.monotonic()
    make("up")
    make("data")
    make("train")
    boucle()
    print(f"make demo : réussi en {(time.monotonic() - debut) / 60:.0f} minutes")


def boucle():
    """Trafic normal, dérive, v2, v3, puis les mesures. Suppose que la version 1 est en service."""
    make("normal")
    attendre_generateur()
    make("derive")
    print("Aucune intervention à partir d'ici : Airflow décide seul.", flush=True)
    suivre()
    attendre_generateur()
    time.sleep(10)
    print(dedans("airflow", "python", "-m", "scripts.resultats"))


if __name__ == "__main__":
    {"tout": tout, "boucle": boucle, "suivre": suivre}[sys.argv[1]]()
