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


def pseudonyme_sql(colonne):
    """Le même HMAC-SHA256, écrit en fonctions Spark : l'agrégation des rafales évite ainsi Python."""
    from pyspark.sql import functions as F

    cle = os.environ["CLE_HMAC"].encode()
    cle = (hashlib.sha256(cle).digest() if len(cle) > 64 else cle).ljust(64, b"\0")
    interne, externe = (F.lit(bytearray(octet ^ masque for octet in cle)) for masque in (0x36, 0x5C))
    empreinte = F.sha2(F.concat(interne, F.col(colonne).cast("binary")), 256)
    return F.sha2(F.concat(externe, F.unhex(empreinte)), 256)


def masquer(contenu):
    """Efface IP et comptes d'un message rejeté, qui n'est pas toujours du JSON lisible."""
    return re.sub(r"\b\d{1,3}(\.\d{1,3}){3}\b|\bu_\d+\b", "***", contenu or "")
