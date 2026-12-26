"""S1 à S4 : lit Kafka, valide, pseudonymise, score, décide et écrit dans MySQL.

Le modèle @production est relu à chaque lot : une promotion prend effet sans redémarrage.
"""
import os
import time

import pandas as pd
from pyspark.sql import SparkSession
from pyspark.sql import functions as F

from avis import registre
from avis.base import ecrire, maintenant
from avis.config import KAFKA, TOPIC
from flux import rafales
from flux.notation import noteur, service

COEURS = int(os.getenv("COEURS_SPARK", "2"))
SCHEMA_AVIS = """review_id string, event_time string, account_id string, ip string, product_id string,
    category string, rating string, text string"""
CACHE = "/tmp/modeles"


def creer_session():
    return (
        SparkSession.builder.master(f"local[{COEURS}]").appName("avis")
        .config("spark.driver.memory", "1g").config("spark.ui.enabled", "false")
        .config("spark.sql.session.timeZone", "UTC").config("spark.sql.shuffle.partitions", 2)
        # Peu de calcul côté Java : le compilateur rapide suffit et laisse les cœurs à Python.
        .config("spark.driver.extraJavaOptions", "-XX:TieredStopAtLevel=1 -XX:+UseSerialGC").getOrCreate()
    )


def lire_kafka(spark, avis_par_lot):
    return (
        spark.readStream.format("kafka").option("kafka.bootstrap.servers", KAFKA).option("subscribe", TOPIC)
        .option("startingOffsets", "earliest").option("maxOffsetsPerTrigger", avis_par_lot)
        # Un gros lot est découpé en petites tâches, pour occuper tous les cœurs jusqu'au bout.
        .option("maxRecordsPerPartition", 1_700).load()
        .select(F.col("partition").alias("partition_kafka"), F.col("offset").alias("offset_kafka"),
                F.col("value").cast("string").alias("contenu"))
        .withColumn("a", F.from_json("contenu", SCHEMA_AVIS))
        .select("partition_kafka", "offset_kafka", "contenu", "a.*")
        .withColumn("event_time", F.expr("try_to_timestamp(event_time)"))
        .withColumn("rating", F.expr("try_cast(rating AS int)"))
    )


def valider(evenements):
    """La raison du rejet, ou NULL si l'avis est valide. Un avis invalide n'arrête jamais le flux."""
    raison = (
        F.when(F.col("review_id").isNull() | F.col("text").isNull(), "JSON illisible ou champ absent")
        .when(F.col("event_time").isNull(), "date illisible")
        .when(F.col("account_id").isNull() | F.col("ip").isNull() | F.col("product_id").isNull()
              | F.col("category").isNull(), "champ obligatoire absent")
        .when(F.col("rating").isNull() | ~F.col("rating").between(1, 5), "note hors de 1 à 5")
        .when(F.length("text") > 20_000, "texte de plus de 20 000 caractères")
    )
    return evenements.withColumn("raison", raison).withColumnRenamed("text", "texte")


class ModeleEnService:
    """Le modèle en service, vu du pilote."""

    def __init__(self):
        self.version = self.reglage = None

    def actualiser(self):
        try:
            trouve = registre.version_en_service()
        except Exception as erreur:  # MLflow en panne : le flux continue avec le modèle déjà chargé
            print(f"MLflow injoignable, version {self.version} gardée : {erreur}")
            trouve = None
        if trouve and int(trouve.version) != self.version:
            chemin = registre.telecharger(trouve.version, CACHE)
            self.reglage = (chemin, float(trouve.tags["seuil_moderer"]), float(trouve.tags["seuil_bloquer"]))
            self.version = int(trouve.version)
            print(f"modèle version {self.version} en service", flush=True)
        return self.version


def prechauffer(spark, reglage):
    """Charge le modèle dans chaque worker avant d'ouvrir le flux : sinon le premier lot prend 7 secondes."""
    exemple = pd.DataFrame({"raison": [None], "texte": ["Great product, works well."], "contenu": [None],
                            "account_id": ["u"], "ip": ["0"]})

    def essai(paquets):
        for _ in paquets:
            list(noteur(*reglage)(iter([exemple.copy()])))
            time.sleep(2)  # occupe le cœur, pour que chaque worker reçoive sa part
            yield pd.DataFrame({"ok": [1]})

    spark.range(COEURS, numPartitions=COEURS).mapInPandas(essai, "ok int").collect()


def main():
    demarrage, spark = maintenant(), creer_session()
    spark.sparkContext.setLogLevel("ERROR")
    modele = ModeleEnService()
    while modele.actualiser() is None:
        print("en attente d'un modèle @production (make train)", flush=True)
        time.sleep(5)
    prechauffer(spark, modele.reglage)

    def traiter(df, lot):
        debut, version = maintenant(), modele.actualiser()
        ecrits = df.mapInPandas(service(modele.reglage, lot, version), "avis int").collect()
        ecrire("lots", [{"lot": lot, "debut": debut, "fin": maintenant(), "avis": sum(e.avis for e in ecrits),
                         "version_modele": version, "demarrage": demarrage}])

    (valider(lire_kafka(spark, 20_000)).writeStream.queryName("scoring").foreachBatch(traiter)
     .option("checkpointLocation", "/etat/checkpoints/scoring").trigger(processingTime="2 seconds").start())
    # Lots plus petits pour les rafales : après une panne, le scoring rattrape son retard en premier.
    rafales.demarrer(lire_kafka(spark, 4_000), "/etat/checkpoints/rafales")
    print("flux ouvert", flush=True)
    # Si un flux s'arrête, le processus s'arrête aussi ; Docker le relance depuis le checkpoint.
    spark.streams.awaitAnyTermination()


if __name__ == "__main__":
    main()
