"""Contrôle les neuf critères de la grille sur l'état réel, puis affiche les mesures face aux barres.

Il interroge Docker, Kafka, MySQL, MLflow, Airflow, Grafana et GitHub ; jamais ETAT.md.
Usage : make verifier
"""
import json
import re
import shutil
import subprocess
import sys
import urllib.request
from datetime import UTC, datetime

import bareme
from commun import RACINE, compose, dedans, lancer, port, sauver, sql, valeur
from mesures import offsets_kafka

BRANCHE_ROUGE = "demo-etiquettes-melangees"


def exiger(condition, message):
    if not condition:
        raise AssertionError(message)


def http(url, corps=None, entetes=None):
    donnees = json.dumps(corps).encode() if corps is not None else None
    requete = urllib.request.Request(url, donnees, {"Content-Type": "application/json", **(entetes or {})})
    with urllib.request.urlopen(requete, timeout=60) as reponse:
        return json.load(reponse)


# Chaque contrôle rend sa preuve, ou lève une erreur : pas de preuve, pas de points.

def architecture():
    schema = set(re.findall(r'data-service="([a-z]+)"', (RACINE / "docs/architecture.svg").read_text()))
    services = set(compose("config", "--services").split())
    exiger(schema == services, f"schéma {sorted(schema)}, Compose {sorted(services)}")
    marche = set(compose("ps", "--status", "running", "--services").split())
    exiger(services - {"generateur"} <= marche, f"services arrêtés : {sorted(services - marche)}")
    return f"{len(services)} services, mêmes noms dans le schéma et dans Compose : {', '.join(sorted(services))}"


def generateur_empreinte():
    def tirage(mode):
        return dedans("airflow", "python", "-m", "flux.generateur", "--mode", mode, "--n", "3000", "--a-blanc").strip()

    un, deux, derive = tirage("normal"), tirage("normal"), tirage("derive")
    exiger(un == deux and len(un) == 64, f"empreintes différentes : {un} et {deux}")
    exiger(derive != un, "le mode dérive ne change pas le flux")
    return f"même graine, même SHA-256 : {un[:16]}… deux fois ; mode dérive : {derive[:16]}…"


def lisible_par(compte, table):
    try:
        return bool(sql(f"SELECT COUNT(*) AS n FROM {table}", compte))
    except RuntimeError:  # MySQL refuse l'accès
        return False


def generateur_modes():
    parts = {ligne["mode"]: ligne for ligne in sql(
        """SELECT LEFT(review_id, 1) AS mode, ROUND(100 * AVG(faux), 1) AS part, COUNT(*) AS n,
                  GROUP_CONCAT(DISTINCT IF(faux = 1 AND auteur <> 'invalide', auteur, NULL)) AS auteurs
           FROM verite WHERE review_id REGEXP '^[nd]-42-' GROUP BY 1""", "moderateur")}
    exiger(parts.get("n", {}).get("auteurs") == "gpt2" and parts.get("d", {}).get("auteurs") == "deepseek", str(parts))
    exiger(not lisible_par("lecteur", "verite"), "le compte de Grafana peut lire la table verite")
    exiger(lisible_par("lecteur", "predictions"), "le compte de Grafana ne lit plus rien : contrôle sans valeur")
    return (f"normal : {parts['n']['part']} % de faux GPT-2 sur {parts['n']['n']} avis ; dérive : {parts['d']['part']} % "
            f"de faux DeepSeek sur {parts['d']['n']} ; vérité illisible pour les autres comptes")


def donnees_dvc():
    etat = dedans("airflow", "dvc", "status").strip()
    exiger("up to date" in etat, etat)
    return f"dvc status : {etat}"


def donnees_pandera():
    code = ("import pandas as pd; d = pd.read_parquet('tests/echantillon.parquet'); "
            "d.loc[d.index[:3], 'note'] = 9; d.to_parquet('/tmp/abime.parquet')")
    dedans("airflow", "python", "-c", code)
    essai = subprocess.run(["docker", "compose", "exec", "-T", "airflow", "python", "-m", "avis.schema", "/tmp/abime.parquet"],
                           capture_output=True, text=True)
    exiger(essai.returncode != 0 and "note" in essai.stderr, "le fichier abîmé a été accepté")
    return f"fichier abîmé refusé : « {essai.stderr.strip().splitlines()[-1]} »"


def modele_runs():
    code = """
import json, mlflow
from avis import registre
r = mlflow.search_runs(experiment_names=[registre.EXPERIENCE], max_results=1000)
v = registre.version_en_service()
print(json.dumps({"comparaison": int((r["tags.type"] == "comparaison").sum()), "optuna": int((r["tags.type"] == "optuna").sum()),
 "promu": r.loc[r["tags.verdict"] == "promu", "run_id"].tolist(), "refuse": r.loc[r["tags.verdict"] == "refuse", "run_id"].tolist(),
 "alias": v and v.version}))"""
    return json.loads(dedans("airflow", "python", "-W", "ignore", "-c", code).strip().splitlines()[-1])


def modele_comparaison():
    r = modele_runs()
    exiger(r["comparaison"] >= 5 and r["optuna"] >= 20, str(r))
    return f"{r['comparaison']} modèles comparés et {r['optuna']} essais Optuna dans MLflow"


def modele_gate():
    r = modele_runs()
    exiger(r["promu"] and r["refuse"] and r["alias"], str(r))
    raison = valeur("SELECT raison FROM promotions WHERE verdict = 'refuse' ORDER BY id DESC LIMIT 1")
    return (f"@production sur la version {r['alias']} ; run promu {r['promu'][-1][:8]}, "
            f"run refusé {r['refuse'][-1][:8]} ({raison})")


def modele_f1():
    f1 = float(valeur("SELECT f1_test FROM promotions WHERE origine = 'initial' ORDER BY id LIMIT 1"))
    exiger(f1 >= 0.92, f"F1 {f1:.3f} < 0,92")
    return f"F1 de test du modèle initial : {f1:.4f}, barre 0,92"


def flux_comptes():
    kafka = offsets_kafka()
    notes, rejets = (int(valeur(f"SELECT COUNT(*) AS n FROM {t}")) for t in ("predictions", "avis_rejetes"))
    exiger(kafka == notes + rejets > 0, f"Kafka {kafka}, notés {notes}, rejetés {rejets}")
    return f"{kafka} avis dans Kafka = {notes} notés + {rejets} rejetés"


def flux_versions():
    ligne = sql("""SELECT demarrage, GROUP_CONCAT(DISTINCT version_modele ORDER BY version_modele) AS v FROM lots
                   WHERE avis > 0 GROUP BY demarrage HAVING COUNT(DISTINCT version_modele) >= 2 LIMIT 1""")
    exiger(ligne, "une seule version du modèle par lancement du job")
    return f"versions {ligne[0]['v']} servies par le même job, lancé à {ligne[0]['demarrage'][:19]}, sans redémarrage"


def flux_panne():
    serie = valeur("SELECT MAX(serie) AS s FROM envois WHERE serie LIKE 'normal-3%'")
    exiger(serie, "aucun essai d'arrêt brutal en base (make mesures)")
    ligne = sql(f"""SELECT COUNT(*) AS n, SUM(v.auteur <> 'invalide' AND p.review_id IS NULL) AS perdus
                    FROM verite v LEFT JOIN predictions p USING (review_id)
                    WHERE v.review_id LIKE 'n-{serie.split('-')[1]}-%'""", "moderateur")[0]
    panne = bareme.charger()["panne"]
    exiger(ligne["n"] == "5000" and ligne["perdus"] == "0" and panne["doublons"] == panne["perdus"] == 0, f"{ligne} {panne}")
    return f"docker kill de Spark puis de Kafka : {panne['retrouves']} avis retrouvés sur {ligne['n']}, 0 doublon"


def airflow_boucles():
    base = f"http://localhost:{port('AIRFLOW')}"
    jeton = http(f"{base}/auth/token")["access_token"]
    entete = {"Authorization": f"Bearer {jeton}"}
    runs = http(f"{base}/api/v2/dags/reentrainement/dagRuns?limit=100", entetes=entete)["dag_runs"]
    boucles = []
    for run in runs:
        derive_id = (run.get("conf") or {}).get("derive_id")
        if derive_id and run["state"] == "success":
            verdict = sql(f"SELECT version_modele FROM promotions WHERE derive_id = {int(derive_id)} AND verdict = 'promu'")
            if verdict:
                boucles.append((run["dag_run_id"], run["run_type"], verdict[0]["version_modele"], run.get("triggering_user_name")))
    return sorted(boucles, key=lambda b: int(b[2]))


def orchestration_alerte():
    ligne = sql("SELECT mesure_le, distance_score FROM derive WHERE alerte = 1 ORDER BY id LIMIT 1")
    exiger(ligne, "aucune alerte en base")
    return f"alerte à {ligne[0]['mesure_le'][:19]}, distance {float(ligne[0]['distance_score']):.2f} pour un seuil de 0,2"


def orchestration_reentrainement():
    boucles = airflow_boucles()
    exiger(boucles, "aucun run de reentrainement déclenché par surveillance_derive et suivi d'une promotion")
    exiger(all(b[1] == "operator_triggered" for b in boucles), f"runs lancés à la main : {boucles}")
    return f"{len(boucles)} runs déclenchés par surveillance_derive, terminés et promus : versions {[int(b[2]) for b in boucles]}"


def orchestration_deux_boucles():
    versions = {int(b[2]) for b in airflow_boucles()}
    exiger({2, 3} <= versions, f"versions obtenues : {versions}")
    delais = [f"{v['demande_a_service_s']:.0f} s" for v in bareme.charger()["boucle"]["versions"] if "demande_a_service_s" in v]
    return f"v2 puis v3 sans un clic, en service {' et '.join(delais)} après la demande"


def grafana(chemin, corps=None):
    return http(f"http://localhost:{port('GRAFANA')}{chemin}", corps)


def surveillance_tableau():
    tableau = grafana("/api/dashboards/uid/avis")
    exiger(tableau["meta"]["provisioned"] and len(tableau["dashboard"]["panels"]) == 8, "tableau incomplet")
    return "tableau « Avis frauduleux » chargé par provisionnement, 8 panneaux"


def surveillance_requetes():
    panneaux = grafana("/api/dashboards/uid/avis")["dashboard"]["panels"]
    debut = datetime.fromisoformat(valeur("SELECT MIN(event_time) AS t FROM predictions")).replace(tzinfo=UTC)
    bornes = {"from": str(int(debut.timestamp() * 1000)), "to": str(int(datetime.now(UTC).timestamp() * 1000))}
    comptes = {}
    for panneau in panneaux:
        for cible in panneau["targets"]:
            reponse = grafana("/api/ds/query", {**bornes, "queries": [cible]})["results"][cible["refId"]]
            comptes[f"{panneau['title']} {cible['refId']}"] = sum(
                len(cadre["data"]["values"][0]) if cadre["data"]["values"] else 0 for cadre in reponse.get("frames", []))
    exiger(all(comptes.values()), f"requêtes vides : {[k for k, n in comptes.items() if not n]}")
    return f"{len(comptes)} requêtes de panneaux, aucune vide ({sum(comptes.values())} lignes)"


def runs_github(branche):
    return json.loads(lancer("gh", "run", "list", "--branch", branche, "--workflow", "ci.yml", "--limit", "20",
                             "--json", "conclusion,url,createdAt,headSha,status"))


def runs_de_demonstration():
    runs = sorted(runs_github(BRANCHE_ROUGE), key=lambda r: r["createdAt"])
    rouge = next((r for r in reversed(runs) if r["conclusion"] == "failure"), None)  # la démonstration la plus récente
    vert = next((r for r in runs if rouge and r["conclusion"] == "success" and r["createdAt"] > rouge["createdAt"]), None)
    exiger(rouge and vert, f"runs trouvés : {[r['conclusion'] for r in runs]}")
    return rouge["url"], vert["url"]


def ci_rouge_puis_vert():
    return "run rouge {} ; run vert {}".format(*runs_de_demonstration())


def ci_principale():
    runs = runs_github("main")
    fini = next((r for r in runs if r["status"] == "completed"), None)
    exiger(fini and fini["conclusion"] == "success", f"dernier run de main : {fini}")
    return f"branche principale verte : {fini['url']}"


def rapport():
    pdf = RACINE / "docs/rapport.pdf"
    pages = len(re.findall(rb"/Type\s*/Page\b", pdf.read_bytes()))
    exiger(pages == 4, f"{pages} pages")
    exiger(shutil.which("pdftotext"), "pdftotext absent : impossible de relire les chiffres")
    texte = re.sub(r"\s+", " ", lancer("pdftotext", "-layout", str(pdf), "-"))
    attendus = [n for _, _, v, _, _ in bareme.lignes(bareme.charger()) for n in re.findall(r"\d+(?:,\d+)?", v)]
    absents = [n for n in attendus if n not in texte]
    exiger(not absents, f"chiffres de resultats/ absents du rapport : {absents}")
    return f"4 pages, {len(attendus)} chiffres de resultats/ retrouvés dans le texte"


CRITERES = [
    ("Architecture", [(2, architecture)]),
    ("Générateur", [(1, generateur_empreinte), (1, generateur_modes)]),
    ("Données", [(1, donnees_dvc), (1, donnees_pandera)]),
    ("Modèle", [(1, modele_comparaison), (1, modele_gate), (1, modele_f1)]),
    ("Streaming", [(1, flux_comptes), (1, flux_versions), (1, flux_panne)]),
    ("Orchestration", [(1, orchestration_alerte), (1, orchestration_reentrainement), (1, orchestration_deux_boucles)]),
    ("Surveillance", [(1, surveillance_tableau), (1, surveillance_requetes)]),
    ("CI", [(1, ci_rouge_puis_vert), (1, ci_principale)]),
    ("Rapport", [(1, rapport)]),
]


def main():
    total = 0
    for nom, controles in CRITERES:
        obtenus, preuves = 0, []
        for points, controle in controles:
            try:
                preuve, symbole = controle(), "✔"
                obtenus += points
            except Exception as erreur:  # un service arrêté est un point non prouvé, pas un plantage
                preuve, symbole = f"{controle.__name__} : {erreur}".strip()[:500], "✘"
            preuves.append(f"    {symbole} {preuve}")
        total += obtenus
        print(f"{nom} : {obtenus}/{sum(p for p, _ in controles)}", *preuves, sep="\n", flush=True)
    print(f"\nTOTAL : {total}/20\n\nMesures réelles face aux barres exigées :\n")
    print(bareme.markdown(bareme.charger()))
    sys.exit(total != 20)


if __name__ == "__main__":
    if "liens" in sys.argv:  # pour le README et le rapport
        sauver("github", dict(zip(("rouge", "vert"), runs_de_demonstration())))
    else:
        main()
