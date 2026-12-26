"""D4 à D6 : simule la marketplace et envoie des avis JSON dans Kafka.

Même mode et même graine : mêmes avis, même ordre. Seule l'heure d'envoi change.
Usage : python -m flux.generateur --mode derive [--n 6500] [--debit 10] [--a-blanc]
"""
import argparse
import hashlib
import itertools
import json
import random
import time
from datetime import UTC, datetime

import pandas as pd

from avis.config import GRAINE, KAFKA, PREPARE, TOPIC

PART_INVALIDE = 0.01
VRAIS_MODE_NORMAL = 800  # le reste est gardé pour le mode dérive, qui en consomme davantage
MODES = {
    "normal": {"part_faux": 0.20, "auteur": "gpt2", "comptes": 40, "ips": 8, "rafale": 5},
    "derive": {"part_faux": 0.40, "auteur": "deepseek", "comptes": 400, "ips": 200, "rafale": 1},
}


def ip_simulee(numero):
    """Adresse de la plage 198.18.0.0/15, réservée aux essais : elle n'appartient à personne."""
    return f"198.{18 + numero // 65536}.{numero // 256 % 256}.{numero % 256}"


def abimer(evenement, hasard):
    """D6 : quatre façons d'envoyer un avis invalide."""
    defaut = hasard.choice(["note", "texte", "json", "date"])
    if defaut == "note":
        evenement["rating"] = 9
    elif defaut == "texte":
        evenement["text"] = "   "
    elif defaut == "date":
        evenement["event_time"] = "hier"
    return defaut


def tourner(fiches):
    """À court de textes, recommence avec de nouveaux identifiants : ce sont des « reprises »."""
    for tour in itertools.count():
        for fiche in fiches:
            yield fiche, tour > 0


def suite(mode, graine, stock):
    """Suite infinie et déterministe de (événement sans heure, vérité, défaut éventuel)."""
    reglage, hasard = MODES[mode], random.Random(f"{mode}-{graine}")
    vrais = stock[stock["auteur"] == "humain"].sample(frac=1, random_state=GRAINE)
    vrais = vrais[:VRAIS_MODE_NORMAL] if mode == "normal" else vrais[VRAIS_MODE_NORMAL:]
    piles = {}
    for faux, textes in ((0, vrais), (1, stock[stock["auteur"] == reglage["auteur"]])):
        fiches = textes[["texte_id", "texte", "note", "categorie", "auteur"]].to_dict("records")
        hasard.shuffle(fiches)
        piles[faux] = tourner(fiches)

    bots = [f"u_{n:05d}" for n in hasard.sample(range(20_000), reglage["comptes"])]
    ips_bots = [ip_simulee(n) for n in hasard.sample(range(131_072), reglage["ips"])]
    # Une rafale démarre avec la probabilité qui donne la bonne part de faux en moyenne.
    p, r = reglage["part_faux"], reglage["rafale"]
    depart = p / (p + r * (1 - p))
    reste, ip_rafale = 0, None

    for numero in itertools.count():
        if reste == 0 and hasard.random() < depart:
            reste, ip_rafale = r, hasard.choice(ips_bots)
        faux = int(reste > 0)
        invalide = hasard.random() < PART_INVALIDE
        reste -= faux
        fiche, reprise = ({"texte_id": -1, "texte": "Broken event.", "note": 3, "categorie": "Books_5",
                           "auteur": "invalide"}, False) if invalide else next(piles[faux])
        evenement = {
            "review_id": f"{mode[0]}-{graine}-{numero:06d}", "event_time": None,
            "account_id": hasard.choice(bots) if faux else f"u_{hasard.randrange(20_000):05d}",
            "ip": ip_rafale if faux else ip_simulee(hasard.randrange(131_072)),
            "product_id": f"p_{hasard.randrange(500):04d}", "category": fiche["categorie"],
            "rating": int(fiche["note"]), "text": fiche["texte"],
        }
        verite = {"review_id": evenement["review_id"], "faux": faux, "auteur": fiche["auteur"],
                  "texte_id": int(fiche["texte_id"]), "reprise": int(reprise)}
        yield evenement, verite, abimer(evenement, hasard) if invalide else None


def encoder(evenement, defaut, heure):
    """Le message Kafka. Il ne contient jamais la réponse (D5)."""
    if evenement["event_time"] is None:
        evenement["event_time"] = heure
    message = json.dumps(evenement, ensure_ascii=False)
    return (message[: len(message) // 2] if defaut == "json" else message).encode()


def empreinte(mode, graine, n, stock):
    """SHA-256 des n premiers avis, sans rien envoyer."""
    somme = hashlib.sha256()
    for evenement, _, defaut in itertools.islice(suite(mode, graine, stock), n):
        somme.update(encoder(evenement, defaut, "-"))
    return somme.hexdigest()


def reserver(serie, n):
    """Continue la série là où le lancement précédent s'est arrêté : aucun identifiant n'est réutilisé."""
    from avis.base import ecrire, lire

    deja = lire("SELECT prochain FROM envois WHERE serie = %s", (serie,), compte="generateur")
    premier = deja[0]["prochain"] if deja else 0
    ecrire("envois", [{"serie": serie, "prochain": premier + n}], compte="generateur")
    return premier


def envoyer(options, stock):
    from kafka import KafkaProducer

    from avis.base import ecrire

    # Producteur idempotent : une panne de Kafka retarde les envois sans en perdre ni en doubler.
    producteur = KafkaProducer(bootstrap_servers=KAFKA, acks="all", enable_idempotence=True, linger_ms=10,
                               delivery_timeout_ms=600_000, max_block_ms=600_000)
    premier = reserver(f"{options.mode}-{options.graine}", options.n)
    avis = itertools.islice(suite(options.mode, options.graine, stock), premier, premier + options.n)
    accuses, envoyes, debut = [], 0, time.monotonic()
    while paquet := list(itertools.islice(avis, max(options.debit, 1000 if not options.debit else 1))):
        # La vérité est rangée avant l'envoi ; un essai technique ne sert jamais aux mesures.
        ecrire("verite", [v | {"reprise": 1} if options.essai else v for _, v, _ in paquet],
               compte="generateur", ignorer=True)
        for evenement, _, defaut in paquet:
            if options.debit:
                time.sleep(max(0, debut + envoyes / options.debit - time.monotonic()))
            heure = datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            accuses.append(producteur.send(TOPIC, key=evenement["account_id"].encode(),
                                           value=encoder(evenement, defaut, heure)))
            envoyes += 1
    producteur.flush()
    for accuse in accuses:
        accuse.get(timeout=600)  # lève une erreur si un seul avis n'est pas confirmé par Kafka
    print(json.dumps({"serie": f"{options.mode}-{options.graine}", "premier": premier, "envoyes": envoyes,
                      "duree_s": round(time.monotonic() - debut, 1)}))


if __name__ == "__main__":
    analyseur = argparse.ArgumentParser()
    analyseur.add_argument("--mode", choices=MODES, required=True)
    analyseur.add_argument("--graine", type=int, default=GRAINE)
    analyseur.add_argument("--n", type=int, default=1200)
    analyseur.add_argument("--debit", type=int, default=5, help="avis par seconde ; 0 : aussi vite que possible")
    analyseur.add_argument("--essai", action="store_true", help="avis exclus des étiquettes et des mesures")
    analyseur.add_argument("--a-blanc", action="store_true", help="affiche l'empreinte sans rien envoyer")
    choix = analyseur.parse_args()
    flux = pd.read_parquet(PREPARE, filters=[("partie", "==", "flux")])
    if choix.a_blanc:
        print(empreinte(choix.mode, choix.graine, choix.n, flux))
    else:
        envoyer(choix, flux)
