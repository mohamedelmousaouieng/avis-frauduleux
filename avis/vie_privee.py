"""S5 : les IP et les comptes sont remplacés par un HMAC-SHA256 avant toute écriture.

C'est une pseudonymisation : qui possède la clé peut retrouver l'origine en essayant les valeurs.
"""
import hashlib
import hmac
import os
import re


def pseudonyme(valeur, cle=None):
    cle = cle or os.environ["CLE_HMAC"]
    return hmac.new(cle.encode(), str(valeur).encode(), hashlib.sha256).hexdigest()


def masquer(contenu):
    """Efface IP et comptes d'un message rejeté, qui n'est pas toujours du JSON lisible."""
    return re.sub(r"\b\d{1,3}(\.\d{1,3}){3}\b|\bu_\d+\b", "***", contenu or "")
