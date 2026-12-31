"""Toute la soutenance en une commande : prépare, joue la boucle, change d'écran et souffle quoi dire.

Usage : python3 scripts/soutenance.py           remet le projet au départ, attend Entrée, joue, contrôle les 20 points
        python3 scripts/soutenance.py preuves   remet l'état qui a donné les mesures publiées

Seul le départ est préparé d'avance : la version 1, entraînée et en service. Le trafic, l'alerte et les
réentraînements ont vraiment lieu pendant la démonstration.
"""
import json
import os
import subprocess
import sys
import time
import webbrowser
from urllib.parse import quote

from commun import RACINE, RESULTATS, attendre_generateur, compose, lancer, port, valeur
from demo import make

SERVICES = ["kafka", "mysql", "mlflow", "spark", "airflow", "grafana"]
VOLUMES = ["kafka", "mysql", "artefacts", "etat", "stockage", "airflow"]
DEPART = RACINE / "data/depart.tar"    # version 1 en service, boucle jamais jouée
PREUVES = RACINE / "data/preuves.tar"  # l'état mesuré : le rapport cite ses runs MLflow


def sur_les_volumes(commande):
    """Arrête les services, puis exécute une commande sur leurs données, montées dans /volumes."""
    compose("down")
    compose("create", *SERVICES)  # recrée les volumes qui manquent
    montages = [m for v in VOLUMES for m in ("-v", f"avis_{v}:/volumes/{v}")]
    lancer("docker", "run", "--rm", "--user", "0", "--network", "none", *montages, "-v", f"{RACINE}/data:/data",
           "avis-app:1.0", "sh", "-ec", commande)


def garder(archive):
    # Relue puis renommée : une archive incomplète ne passe jamais pour une bonne.
    sur_les_volumes(f"""tar -C /volumes --numeric-owner -cSf /data/partiel .
                        tar -C /volumes --numeric-owner -df /data/partiel
                        chown {os.getuid()}:{os.getgid()} /data/partiel
                        mv /data/partiel /data/{archive.name}""")


def remettre(archive):
    sur_les_volumes(f"""find /volumes -mindepth 2 -delete
                        tar -C /volumes --numeric-owner -xf /data/{archive.name}""")


def attendre(condition, delai_max=400):
    """Rend la première réponse de condition(), ou None une fois le délai passé."""
    fin = time.monotonic() + delai_max
    while time.monotonic() < fin:
        if reponse := condition():
            return reponse
        time.sleep(3)


def pret():
    """Flux ouvert, dérive mesurée il y a peu, version 1 en service et boucle jamais jouée."""
    try:
        demarre = lancer("docker", "inspect", "-f", "{{.State.StartedAt}}", compose("ps", "-q", "spark").strip()).strip()
        return "flux ouvert" in compose("logs", "--since", demarre, "spark") and valeur(
            """SELECT (SELECT COUNT(*) FROM promotions WHERE verdict = 'promu') = 1
                      AND NOT EXISTS (SELECT 1 FROM envois WHERE serie LIKE '%-42')
                      AND EXISTS (SELECT 1 FROM derive WHERE mesure_le > UTC_TIMESTAMP() - INTERVAL 150 SECOND) AS pret""") == "1"
    except RuntimeError:  # un service est arrêté, ou démarre encore
        return False


def preparer():
    """Remet le projet au départ. La toute première fois, il faut d'abord entraîner les modèles."""
    if pret():
        return
    if DEPART.exists():
        print("Remise au départ : environ 2 minutes.", flush=True)
        remettre(DEPART)
    else:
        print("Première préparation : environ 20 minutes, avec Internet.", flush=True)
        if not PREUVES.exists() and "avis_mysql" in lancer("docker", "volume", "ls", "-q").split():
            garder(PREUVES)
        publies = {fichier: fichier.read_bytes() for fichier in RESULTATS.glob("*.json")}
        try:
            make("neuf", "data", "train", "mesures")
        finally:  # la préparation refait ces mesures, mais le rapport cite celles qui sont publiées
            for fichier, contenu in publies.items():
                fichier.write_bytes(contenu)
        garder(DEPART)
    compose("up", "-d", "--wait", *SERVICES)
    if not attendre(pret):
        sys.exit("Un service ne répond pas : regarde docker compose ps, puis docker compose logs.")


def detectes(version):
    """Part des nouveaux bots signalés par une version, sur les avis relus : le même calcul que dans Grafana."""
    return valeur(f"""SELECT ROUND(100 * SUM(e.poids * (p.decision <> 'publier')) / SUM(e.poids)) AS part
                      FROM etiquettes e JOIN predictions p USING (review_id)
                      WHERE e.faux = 1 AND p.review_id LIKE 'd-42-%' AND p.version_modele = {version}
                      HAVING COUNT(*) >= 100""")


def jouer():
    """Chaque étape attend que son événement soit en base : l'écran ne devance jamais les faits."""
    debut = time.time()
    essais = quote(json.dumps([valeur(f"SELECT run_id FROM promotions WHERE origine = '{o}'") for o in ("initial", "sabote")]))
    github = json.loads((RESULTATS / "github.json").read_text())["rouge"].split("/actions/")[0]
    pages = {
        "schema": (RACINE / "docs/architecture.svg").as_uri(),
        "grafana": f"http://localhost:{port('GRAFANA')}/d/avis/avis-frauduleux"
                   f"?from={int(debut - 60) * 1000}&to=now&refresh=5s&kiosk&theme=light",
        "mlflow": f"http://localhost:{port('MLFLOW')}/#/compare-runs?runs={essais}&experiments={quote(json.dumps(['1']))}",
        "github": f"{github}/pull/2/commits",
        "airflow": f"http://localhost:{port('AIRFLOW')}/dags/reentrainement",
    }

    def etape(titre, phrase, page=None):
        ecoule = int(time.time() - debut)
        print(f"\n\033[1m{ecoule // 60}:{ecoule % 60:02d}  {titre}\033[0m\n      « {phrase} »", flush=True)
        if page:
            webbrowser.open(pages[page], new=2 if ecoule else 1)  # une fenêtre neuve, puis un onglet par étape

    def fait(requete):
        return attendre(lambda: valeur(requete)) or sys.exit("Rien ne vient : continue avec les images de docs/captures.")

    pretes = "SELECT etiquettes FROM derive WHERE reentrainer = 1"
    etape("Architecture", "Les avis arrivent dans Kafka, Spark les note, MySQL garde chaque décision et Grafana l'affiche. "
          "Airflow surveille et réentraîne, MLflow range les modèles.", "schema")
    lancer("make", "normal")
    time.sleep(25)
    etape("Trafic normal", "Le modèle signale les faux avis écrits par GPT-2, et explique chaque signalement.", "grafana")
    attendre_generateur()

    lancer("make", "derive")
    etape("Les bots changent", "Ils passent de GPT-2 à DeepSeek. Regardez les décisions : presque plus rien n'est signalé, "
          "et pourtant rien ne tombe en panne.")
    distance = fait("SELECT ROUND(distance_score, 2) FROM derive WHERE alerte = 1").replace(".", ",")
    etape("Alerte", f"Evidently compare les 1 000 derniers avis à une référence : distance {distance} pour un seuil de 0,2. "
          "L'alerte part sans connaître la vérité.")

    # Deux minutes de relecture : le temps de montrer les deux garde-fous.
    attendre(lambda: valeur(pretes), 20)
    raison = valeur("SELECT raison FROM promotions WHERE verdict = 'refuse'").replace(".", ",")
    etape("Garde-fou du modèle (descends jusqu'à Metrics)", "Un modérateur simulé relit les avis. Pendant ce temps : aucun modèle "
          f"ne sert sans contrôle. Celui de droite, saboté exprès, a été refusé : {raison}.", "mlflow")
    attendre(lambda: valeur(pretes), 45)
    etape("Garde-fou du code", "Même principe dans la CI : étiquettes mélangées, run rouge ; étiquettes rétablies, run vert.", "github")

    etape("Réentraînement", f"{fait(pretes)} avis relus : Airflow réentraîne, contrôle et promeut. Personne n'a cliqué.", "airflow")
    fait("SELECT MIN(scored_at) FROM predictions WHERE version_modele = 2")
    etape("Version 2 en service", "Le nouveau modèle note déjà les avis, et Spark n'a pas redémarré.", "grafana")
    apres = attendre(lambda: detectes(2))
    etape("Résultat", f"La version 1 ne voyait plus que {detectes(1)} % des nouveaux bots. La version 2 en voit {apres} %.")
    time.sleep(15)
    etape("Limites", "Les IP, les comptes et le modérateur sont simulés. Un générateur jamais vu passerait encore en partie : "
          "il faut toujours surveiller.")

    print("\n      Place aux questions. La version 3 arrive seule, puis les 20 points sont contrôlés. Ctrl+C pour arrêter.")
    apres = attendre(lambda: detectes(3), 600)
    etape("Version 3 en service", f"Avec plus d'étiquettes, elle voit {apres} % des nouveaux bots.")
    attendre_generateur()
    time.sleep(10)
    print("\nContrôle des 20 points sur l'état réel :\n", flush=True)
    subprocess.run(["make", "--no-print-directory", "verifier"])


if __name__ == "__main__":
    try:
        if "preuves" in sys.argv:
            remettre(PREUVES)
            compose("up", "-d", "--wait", *SERVICES)
            print("État des mesures publiées remis en place.")
        else:
            preparer()
            input("\nTout est prêt. Entrée pour commencer : une fenêtre s'ouvre, puis les pages changent seules. ")
            jouer()
    except KeyboardInterrupt:
        print("\nArrêté. Relance make soutenance pour repartir du début.")
