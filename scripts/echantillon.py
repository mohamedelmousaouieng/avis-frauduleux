"""C2 : 3 000 avis de la partie entraînement, gardés dans Git car la CI n'a pas accès au stockage DVC local."""
import pandas as pd

from avis.config import ECHANTILLON, GRAINE
from avis.modele import lire_partie

avis = lire_partie("entrainement")
tirage = pd.concat([avis[avis["faux"] == f].sample(1500, random_state=GRAINE) for f in (0, 1)])
tirage.sort_values("texte_id").to_parquet(ECHANTILLON, index=False)
