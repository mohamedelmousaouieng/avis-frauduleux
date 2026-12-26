"""Le tableau « mesure contre barre », rempli depuis resultats/. Rien n'y est recopié à la main."""
import json
from pathlib import Path

DOSSIER = Path(__file__).resolve().parent.parent / "resultats"


def charger():
    return {f.stem: json.loads(f.read_text()) for f in sorted(DOSSIER.glob("*.json"))}


def nombre(valeur, decimales=3):
    return f"{valeur:,.{decimales}f}".replace(",", " ").replace(".", ",")


def pourcent(valeur, decimales=1):
    return nombre(100 * valeur, decimales) + " %"


def lignes(r):
    """(mesure, barre, valeur affichée, barre tenue, source)."""
    v1, v2, v3 = r["boucle"]["versions"][:3]
    versions = (v1, v2, v3)
    delais = [v["demande_a_service_s"] for v in (v2, v3)]
    panne, alertes = r["panne"], [v["fausses_alertes_test"] for v in versions]
    f1_apres = [v["f1_test"] for v in (v2, v3)]
    return [
        ("F1 de test, modèle initial", "≥ 0,92", nombre(v1["f1_test"]), v1["f1_test"] >= 0.92, "boucle.json"),
        ("F1 de test après réentraînement", "≥ 0,90", " et ".join(nombre(f) for f in f1_apres) + " (v2, v3)",
         min(f1_apres) >= 0.90, "boucle.json"),
        (f"Nouveaux bots détectés, 1er réentraînement ({nombre(v2['etiquettes'], 0)} étiquettes)", "≥ 77 %",
         pourcent(v2["nouveaux_bots_detectes"]), v2["nouveaux_bots_detectes"] >= 0.77, "boucle.json"),
        (f"Nouveaux bots détectés, 2e réentraînement ({nombre(v3['etiquettes'], 0)} étiquettes)", "≥ 88 %",
         pourcent(v3["nouveaux_bots_detectes"]), v3["nouveaux_bots_detectes"] >= 0.88, "boucle.json"),
        ("Vrais avis signalés à tort (test, v1, v2, v3)", "4 à 6 %", " ; ".join(pourcent(a) for a in alertes),
         all(0.04 <= a <= 0.06 for a in alertes), "boucle.json"),
        (f"Délai p95 à {r['delai']['avis_par_seconde']} avis/s", "≤ 3 s", nombre(r["delai"]["p95_s"], 2) + " s",
         r["delai"]["p95_s"] <= 3, "delai.json"),
        ("Débit de scoring, écriture MySQL comprise", "≥ 1 200 avis/s",
         f"{nombre(r['debit']['avis_par_seconde'], 0)} avis/s", r["debit"]["avis_par_seconde"] >= 1200, "debit.json"),
        ("Arrêt brutal de Spark, puis de Kafka", "5 000 sur 5 000",
         f"{nombre(panne['retrouves'], 0)} sur {nombre(panne['envoyes'], 0)}, {panne['doublons']} doublon",
         panne["retrouves"] == panne["envoyes"] == 5000 and panne["perdus"] == panne["doublons"] == 0, "panne.json"),
        ("De l'alerte (étiquettes prêtes) au modèle en service", "≤ 60 s",
         " et ".join(nombre(d, 0) + " s" for d in delais) + " (v2, v3)", max(delais) <= 60, "boucle.json"),
        ("F1 du quality gate de la CI, 3 000 avis", "≥ 0,80", nombre(r["ci"]["f1"]), r["ci"]["f1"] >= 0.80, "ci.json"),
    ]


def markdown(r):
    tableau = ["| Mesure | Barre exigée | Mesuré ici | Barre | Source |", "|---|---|---|---|---|"]
    tableau += [f"| {m} | {b} | **{v}** | {'tenue' if ok else 'MANQUÉE'} | `resultats/{s}` |" for m, b, v, ok, s in lignes(r)]
    return "\n".join(tableau)


if __name__ == "__main__":
    print(markdown(charger()))
