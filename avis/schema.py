"""D2 : Pandera refuse toute donnée abîmée et dit pourquoi.

Usage : python -m avis.schema fichier.parquet
"""
import sys

import pandas as pd
import pandera.pandas as pa

from avis.config import PARTS

SCHEMA = pa.DataFrameSchema(
    {
        "texte": pa.Column(str, pa.Check.str_length(1, 20_000), nullable=False),
        "note": pa.Column(int, pa.Check.isin([1, 2, 3, 4, 5]), coerce=True, nullable=False),
        "faux": pa.Column(int, pa.Check.isin([0, 1]), coerce=True, nullable=False),
        "auteur": pa.Column(str, pa.Check.isin(["humain", "gpt2", "deepseek", "glm", "lfm"]), required=False),
        "partie": pa.Column(str, pa.Check.isin(list(PARTS)), required=False),
    }
)


def valider(df):
    """Rend le tableau validé, ou lève ValueError avec les raisons du refus."""
    try:
        df = SCHEMA.validate(df, lazy=True)
    except pa.errors.SchemaErrors as erreur:
        cas = erreur.failure_cases.groupby(["column", "check"], dropna=False).size()
        raisons = "; ".join(f"{colonne} : {controle} ({nb} cas)" for (colonne, controle), nb in cas.items())
        raise ValueError(f"données refusées - {raisons}") from None
    if "partie" in df and df.groupby("texte")["partie"].nunique().max() > 1:
        raise ValueError("données refusées - un texte est commun à deux parties")
    return df


if __name__ == "__main__":
    try:
        valide = valider(pd.read_parquet(sys.argv[1]))
    except ValueError as erreur:
        sys.exit(str(erreur))
    print(f"{len(valide)} lignes valides dans {sys.argv[1]}")
