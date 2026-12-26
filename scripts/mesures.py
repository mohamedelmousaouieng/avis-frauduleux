"""Mesure le délai, le débit et la résistance aux arrêts brutaux, sur la pile complète en marche.

Usage : python3 scripts/mesures.py [delai] [debit] [panne]
Ces avis portent des graines à part et ne servent jamais aux mesures de détection.
"""
import re
import sys
import time

from commun import attendre_generateur, compose, dedans, generer, lancer, sauver, sql, valeur


def offsets_kafka():
    """Nombre total de messages du topic."""
    sortie = dedans("kafka", "/opt/kafka/bin/kafka-get-offsets.sh", "--bootstrap-server", "localhost:9092",
                    "--topic", "avis.bruts")
    return sum(int(n) for n in re.findall(r"avis\.bruts:\d+:(\d+)", sortie))


def traites():
    return int(valeur("SELECT (SELECT COUNT(*) FROM predictions) + (SELECT COUNT(*) FROM avis_rejetes) AS n"))


def attendre_traitement(delai_max=600):
    """Attend que MySQL ait autant d'avis que Kafka."""
    attendu, fin = offsets_kafka(), time.monotonic() + delai_max
    while traites() < attendu:
        if time.monotonic() > fin:
            raise RuntimeError(f"{traites()} avis traités sur {attendu} après {delai_max} s")
        time.sleep(2)


def prochaine_graine(base):
    """Une graine jamais utilisée, pour que chaque mesure parte d'avis nouveaux."""
    prises = {ligne["serie"] for ligne in sql("SELECT serie FROM envois")}
    return next(g for g in range(base, base + 1000) if f"normal-{g}" not in prises)


def delai(n=2400, debit=20):
    """De l'envoi par le générateur au dernier COMMIT du lot : c'est la borne la plus sévère."""
    attendre_traitement()
    graine = prochaine_graine(1000)
    generer(mode="normal", graine=graine, n=n, debit=debit, essai=True)
    attendre_generateur()
    attendre_traitement()
    ligne = sql(f"""SELECT COUNT(*) AS n, AVG(d) AS moyenne, MIN(IF(r >= 0.5, d, NULL)) AS p50,
                    MIN(IF(r >= 0.95, d, NULL)) AS p95, MAX(d) AS maximum FROM (
                      SELECT d, CUME_DIST() OVER (ORDER BY d) AS r FROM (
                        SELECT TIMESTAMPDIFF(MICROSECOND, p.event_time, l.fin) / 1e6 AS d
                        FROM predictions p JOIN lots l USING (lot) WHERE review_id LIKE 'n-{graine}-%') a) b""")[0]
    sauver("delai", {"avis_par_seconde": debit, "avis": int(ligne["n"]),
                     **{f"{k}_s": round(float(ligne[k]), 3) for k in ("moyenne", "p50", "p95", "maximum")}})


def debit(n=20_000):
    """Avis déjà dans Kafka, du début du premier lot au dernier COMMIT."""
    attendre_traitement()
    compose("stop", "spark")
    dernier = int(valeur("SELECT COALESCE(MAX(lot), -1) AS n FROM lots"))
    generer(mode="normal", graine=prochaine_graine(2000), n=n, debit=0, essai=True)
    attendre_generateur()
    compose("start", "spark")
    attendre_traitement()
    time.sleep(3)  # la ligne du dernier lot s'écrit juste après ses avis
    ligne = sql(f"""SELECT SUM(avis) AS n, COUNT(*) AS lots, TIMESTAMPDIFF(MICROSECOND, MIN(debut), MAX(fin)) / 1e6 AS s
                    FROM lots WHERE lot > {dernier} AND avis > 0""")[0]
    sauver("debit", {"avis": int(ligne["n"]), "lots": int(ligne["lots"]), "duree_s": round(float(ligne["s"]), 2),
                     "avis_par_seconde": round(int(ligne["n"]) / float(ligne["s"])),
                     "coeurs_spark": int(dedans("spark", "sh", "-c", "echo ${COEURS_SPARK:-2}"))})


def tuer(service, repos=5):
    """docker kill : aucun arrêt propre, comme une coupure de courant."""
    print(f"docker kill {service}", flush=True)
    lancer("docker", "kill", compose("ps", "-q", service).strip())
    time.sleep(repos)
    compose("start", service)


def panne(n=5000, debit=100):
    attendre_traitement()
    graine, avant = prochaine_graine(3000), offsets_kafka()
    generer(mode="normal", graine=graine, n=n, debit=debit, essai=True)
    time.sleep(12)
    tuer("spark")
    time.sleep(10)
    tuer("kafka")
    envoi = attendre_generateur()
    attendre_traitement()
    motif = f"LIKE 'n-{graine}-%'"
    # Avis valides et invalides sont comptés à part : chacun a une seule place attendue.
    bilan = sql(f"""SELECT COUNT(*) AS envoyes, SUM(v.auteur <> 'invalide') AS valides,
                           SUM(v.auteur <> 'invalide' AND p.review_id IS NOT NULL) AS valides_ecrits,
                           SUM(v.auteur = 'invalide' AND p.review_id IS NOT NULL) AS invalides_acceptes
                    FROM verite v LEFT JOIN predictions p USING (review_id) WHERE v.review_id {motif}""", "moderateur")[0]
    bilan = {cle: int(v) for cle, v in bilan.items()}
    messages = offsets_kafka() - avant
    lignes = int(valeur(f"SELECT COUNT(*) AS n FROM predictions WHERE review_id {motif}"))
    rejetes = messages - lignes  # attendre_traitement garantit : Kafka = predictions + rejets
    sauver("panne", {
        **bilan, "confirmes_par_kafka": envoi["envoyes"], "messages_kafka": messages, "rejetes": rejetes,
        "retrouves": lignes + rejetes, "perdus": bilan["envoyes"] - bilan["valides_ecrits"] - rejetes,
        "doublons": messages - bilan["envoyes"], "arrets": ["docker kill spark", "docker kill kafka"]})


if __name__ == "__main__":
    for nom in sys.argv[1:] or ["delai", "debit", "panne"]:
        {"delai": delai, "debit": debit, "panne": panne}[nom]()
