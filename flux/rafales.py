"""S6 : repère les IP qui envoient au moins 10 avis en 10 minutes.

Second flux de la même session Spark : un second processus coûterait 1 Go de mémoire.
"""
from pyspark.sql import functions as F

from avis.base import ecrire
from avis.vie_privee import pseudonyme

SEUIL_RAFALE = 10


def ecrire_rafales(df, _lot):
    # Peu de lignes ici : seules les fenêtres au-dessus du seuil sortent de l'agrégation.
    ecrire("rafales_ip", [ligne.asDict() for ligne in df.collect()])


def demarrer(evenements, checkpoint):
    # L'IP est pseudonymisée avant l'agrégation, car Spark écrit l'état des fenêtres sur le disque.
    pseudo = F.pandas_udf(lambda s: s.map(pseudonyme), "string")
    comptes = (
        evenements.where("event_time IS NOT NULL AND ip IS NOT NULL")
        .select("event_time", pseudo("ip").alias("ip_pseudo"))
        .withWatermark("event_time", "2 minutes")
        .groupBy("ip_pseudo", F.window("event_time", "10 minutes", "2 minutes"))
        .agg(F.count("*").cast("int").alias("nb_avis"))
        .where(F.col("nb_avis") >= SEUIL_RAFALE)
        .select("ip_pseudo", F.col("window.start").alias("debut_fenetre"),
                F.col("window.end").alias("fin_fenetre"), "nb_avis")
    )
    return (comptes.writeStream.queryName("rafales").outputMode("update").foreachBatch(ecrire_rafales)
            .option("checkpointLocation", checkpoint).trigger(processingTime="15 seconds").start())
