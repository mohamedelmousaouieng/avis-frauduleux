"""D1 : préparation des données en Spark batch.

`nettoyer` sert à l'entraînement et dans le flux : le modèle lit partout le même texte.
"""
import re
import sys

import numpy as np
import pandas as pd

from avis.config import BRUT, GRAINE, PARTS, PREPARE

TYPO = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "—": "-", "–": "-", "…": "..."})
FICHIERS = {
    "gpt2": "fake reviews dataset.csv",
    "deepseek": "modern_reviews_deepseek.csv",
    "glm": "modern_reviews_glm.csv",
    "lfm": "modern_reviews_lfm.csv",
}


def normaliser(texte):
    return re.sub(r"\s+", " ", str(texte).translate(TYPO)).strip()


def couper(texte):
    """Garde le texte jusqu'à la dernière phrase complète.

    Les faux de GPT-2 sont tronqués. Sans cette coupe, le modèle apprend ce défaut
    au lieu du style, et son F1 monte pour une mauvaise raison.
    """
    fins = list(re.finditer(r"[.!?](?=\s|$|[\"')])", texte))
    return texte[: fins[-1].end()] if fins and fins[-1].end() >= 20 else texte


def nettoyer(texte):
    return couper(normaliser(texte))


def repartir(cles, graine=GRAINE):
    """Tire une partie (entraînement, validation...) pour chaque clé, toujours la même."""
    cles = np.array(sorted(cles))
    np.random.default_rng(graine).shuffle(cles)
    bornes = np.round(np.cumsum(list(PARTS.values())) * len(cles)).astype(int)
    noms = np.repeat(list(PARTS), np.diff(bornes, prepend=0))
    return dict(zip(cles.tolist(), noms.tolist()))


def preparer():
    from pyspark.sql import SparkSession
    from pyspark.sql import functions as F

    spark = (
        SparkSession.builder.master("local[2]").appName("preparation")
        .config("spark.driver.memory", "1g").config("spark.sql.shuffle.partitions", 4)
        .config("spark.ui.enabled", "false").getOrCreate()
    )
    propre = F.pandas_udf(lambda s: s.map(nettoyer), "string")

    def lire(auteur):
        df = spark.read.csv(str(BRUT / FICHIERS[auteur]), header=True, multiLine=True, escape='"')
        groupe = F.col("source_group") if "source_group" in df.columns else F.lit(None)
        return df.select(
            propre("text_").alias("texte"), F.col("rating").cast("double").cast("int").alias("note"),
            F.col("category").alias("categorie"), groupe.cast("string").alias("groupe"),
            F.when(F.col("label") == "OR", "humain").otherwise(auteur).alias("auteur"),
        )

    # Les vrais avis viennent du seul fichier DeepSeek ; les autres n'apportent que leurs faux.
    df = lire("deepseek")
    for auteur in ("gpt2", "glm", "lfm"):
        df = df.unionByName(lire(auteur).where(F.col("auteur") == auteur))
    df = df.where(F.length("texte") > 0).withColumn("faux", (F.col("auteur") != "humain").cast("int"))
    pdf = df.toPandas()
    spark.stop()

    # Tri complet : deux exécutions donnent le même fichier, donc la même empreinte DVC.
    pdf = pdf.sort_values(["auteur", "texte", "groupe", "note"], ignore_index=True)
    lus = len(pdf)
    pdf["partie"] = pdf["groupe"].map(repartir(pdf["groupe"].dropna().unique()))
    # GPT-2 n'a pas de source_group : chaque texte est son propre groupe, mêmes proportions.
    gpt2 = pdf["auteur"] == "gpt2"
    pdf.loc[gpt2, "partie"] = pdf.loc[gpt2, "texte"].map(repartir(pdf.loc[gpt2, "texte"].unique()))
    # Les faux récents (DeepSeek, GLM, LFM) hors flux ne servent jamais.
    recents = pdf["auteur"].isin(["deepseek", "glm", "lfm"])
    pdf = pdf[~recents | (pdf["partie"] == "flux")]
    # Doublons retirés sur tout le jeu : aucun texte n'est commun à deux parties.
    pdf = pdf.drop_duplicates("texte", ignore_index=True)
    pdf.insert(0, "texte_id", np.arange(len(pdf), dtype="int32"))

    PREPARE.parent.mkdir(parents=True, exist_ok=True)
    pdf.to_parquet(PREPARE, index=False)
    print(f"{lus} lignes lues, {len(pdf)} gardées")
    print(pd.crosstab(pdf["partie"], pdf["auteur"]).to_string())


if __name__ == "__main__":
    sys.exit(preparer())
