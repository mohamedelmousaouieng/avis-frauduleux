"""Outils des scripts lancés sur l'hôte. Bibliothèque standard seulement : rien à installer."""
import json
import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
RESULTATS = RACINE / "resultats"
os.chdir(RACINE)


def lancer(*commande, **options):
    """Exécute une commande et rend sa sortie ; lève une erreur lisible si elle échoue."""
    fini = subprocess.run(commande, capture_output=True, text=True, **options)
    if fini.returncode:
        raise RuntimeError(f"{' '.join(commande)[:200]}\n{fini.stdout[-1500:]}{fini.stderr[-1500:]}")
    return fini.stdout


def compose(*arguments, **options):
    return lancer("docker", "compose", *arguments, **options)


def dedans(service, *commande):
    return compose("exec", "-T", service, *commande)


def sql(requete, compte="lecteur"):
    """Lignes de MySQL en dictionnaires de chaînes (None pour NULL)."""
    client = f'mysql -u{compte} -p"$MDP_{compte.upper()}" --default-character-set=utf8mb4 --batch avis 2>/dev/null'
    lignes = compose("exec", "-T", "mysql", "sh", "-c", client, input=requete).splitlines()
    if not lignes:
        return []
    colonnes = lignes[0].split("\t")
    return [{c: None if v == "NULL" else v for c, v in zip(colonnes, ligne.split("\t"))} for ligne in lignes[1:]]


def valeur(requete, compte="lecteur"):
    lignes = sql(requete, compte)
    return next(iter(lignes[0].values())) if lignes else None


def generer(**options):
    """Lance le générateur en arrière-plan, dans son propre conteneur."""
    arguments = " ".join(f"--{cle}" if v is True else f"--{cle} {v}" for cle, v in options.items())
    compose("up", "-d", "--no-deps", "--force-recreate", "generateur", env={**os.environ, "GENERATEUR_ARGS": arguments})


def attendre_generateur():
    code = lancer("docker", "wait", compose("ps", "-aq", "generateur").strip()).strip()
    sortie = compose("logs", "--no-log-prefix", "generateur")
    if code != "0":
        raise RuntimeError(f"le générateur a échoué :\n{sortie[-2000:]}")
    return json.loads(sortie.strip().splitlines()[-1])


def port(nom):
    """Port d'un service sur l'hôte, lu dans .env."""
    env = dict(ligne.split("=", 1) for ligne in (RACINE / ".env").read_text().splitlines() if re.match(r"\w+=", ligne))
    return env[f"PORT_{nom}"]


def sauver(nom, contenu):
    contenu = {"mesure_le": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), **contenu}
    (RESULTATS / f"{nom}.json").write_text(json.dumps(contenu, indent=2, ensure_ascii=False) + "\n")
    print(f"resultats/{nom}.json :", json.dumps(contenu, ensure_ascii=False))
