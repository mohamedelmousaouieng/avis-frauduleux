"""M2, M3 et M7 : Optuna, comparaison de cinq modèles, bootstrap, essai de l'alerte et erreurs à lire.

Usage : python -m avis.comparaison
"""
import time
from pathlib import Path

import mlflow
import numpy as np
import optuna
import pandas as pd
from joblib import Parallel, delayed
from sklearn.dummy import DummyClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import FeatureUnion, make_pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler

from avis import registre
from avis.config import ALPHA_MODERER, FENETRE, GRAINE
from avis.derive import comparer, depasse
from avis.entrainement import table_reference
from avis.modele import creer_modele, descripteurs, lire_partie, mesurer, noter, seuil_conforme

ERREURS = Path("docs/erreurs.csv")


def temoins():
    """Du plus naïf au modèle du cahier des charges."""
    mots = {"ngram_range": (1, 2), "min_df": 2, "sublinear_tf": True}
    return {
        "tout déclarer faux": DummyClassifier(strategy="constant", constant=1),
        "descripteurs simples": make_pipeline(
            FunctionTransformer(descripteurs), StandardScaler(), LogisticRegression(max_iter=1000)),
        "TF-IDF mots": make_pipeline(
            TfidfVectorizer(**mots), LogisticRegression(C=10, solver="liblinear", random_state=GRAINE)),
        "cahier : mots 1-2 et caractères 2-4": make_pipeline(
            FeatureUnion([
                ("mots", TfidfVectorizer(**mots)),
                ("caracteres", TfidfVectorizer(analyzer="char", ngram_range=(2, 4), min_df=5, max_features=400_000,
                                               sublinear_tf=True)),
            ],), LogisticRegression(C=10, solver="liblinear", random_state=GRAINE)),
    }


def validation_croisee(df, parametres):
    """F1 au seuil conforme sur 3 plis ; un groupe reste entier dans un pli."""
    groupes = df["groupe"].fillna("g" + df["texte_id"].astype(str))
    resultats = []
    for appris, tenu in GroupKFold(3, shuffle=True, random_state=GRAINE).split(df, groups=groupes):
        appris, tenu = df.iloc[appris], df.iloc[tenu]
        scores = noter(creer_modele(**parametres).fit(appris["texte"], appris["faux"]), tenu["texte"])
        seuil = seuil_conforme(scores[tenu["faux"] == 0], ALPHA_MODERER)
        resultats.append(mesurer(tenu["faux"], scores, seuil)["f1"])
    return resultats


def regler(essais=20, taille=8000):
    """Optuna autour de la recette, sur l'entraînement seul. Chaque essai est un run imbriqué."""
    df = lire_partie("entrainement").sample(taille, random_state=GRAINE)
    recette = {"C": 10.0, "n_max": 3, "min_df": 2, "min_df_car": 5}

    def essai(tirage):
        parametres = {
            "C": tirage.suggest_float("C", 3, 30, log=True), "n_max": tirage.suggest_int("n_max", 2, 3),
            "min_df": tirage.suggest_int("min_df", 1, 3), "min_df_car": tirage.suggest_int("min_df_car", 3, 10),
        }
        with mlflow.start_run(run_name=f"optuna-{tirage.number:02d}", nested=True):
            plis = validation_croisee(df, parametres)
            mlflow.set_tag("type", "optuna")
            mlflow.log_params(parametres)
            mlflow.log_metrics({"f1_cv": float(np.mean(plis)), "f1_cv_ecart_type": float(np.std(plis))})
        tirage.set_user_attr("ecart_type", float(np.std(plis)))
        print(f"essai {tirage.number:02d} : F1 {np.mean(plis):.4f} {parametres}", flush=True)
        return float(np.mean(plis))

    optuna.logging.set_verbosity(optuna.logging.WARNING)
    debut = time.time()
    with mlflow.start_run(run_name="optuna"):
        etude = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=GRAINE))
        etude.enqueue_trial(recette)
        etude.optimize(essai, n_trials=essais)
        depart, meilleur = etude.trials[0], etude.best_trial
        # La recette reste en place si le gain ne dépasse pas la variation d'un pli à l'autre.
        change = meilleur.value - depart.value > depart.user_attrs["ecart_type"]
        retenus = meilleur.params if change else recette
        mlflow.set_tag("type", "optuna-parent")
        mlflow.log_params(retenus)
        mlflow.log_metrics({"f1_cv_recette": depart.value, "f1_cv_meilleur": meilleur.value})
    registre.ecrire_resultat("optuna", {
        "essais": len(etude.trials), "duree_min": (time.time() - debut) / 60, "f1_cv_recette": depart.value,
        "ecart_type_recette": depart.user_attrs["ecart_type"], "f1_cv_meilleur": meilleur.value,
        "meilleur": meilleur.params, "recette_gardee": not change, "retenus": retenus})
    return retenus


def bootstrap(faux, scores, seuil, tirages=1000):
    hasard, faux = np.random.default_rng(GRAINE), np.asarray(faux)
    f1 = [mesurer(faux[i], scores[i], seuil)["f1"] for i in hasard.integers(0, len(faux), (tirages, len(faux)))]
    return [float(b) for b in np.percentile(f1, [2.5, 97.5])]


def comparer_modeles(retenus):
    base, validation, test = (lire_partie(p) for p in ("entrainement", "validation", "test"))
    calibration = lire_partie("calibration", ["humain"])
    nouveaux = lire_partie("flux", ["deepseek"])
    lignes = []
    for nom, modele in {**temoins(), "retenu : casse, ponctuation, mots 1-3": creer_modele(**retenus)}.items():
        debut = time.time()
        with mlflow.start_run(run_name=nom):
            modele.fit(base["texte"], base["faux"])
            naif = isinstance(modele, DummyClassifier)
            seuil = 0.5 if naif else seuil_conforme(noter(modele, calibration["texte"]), ALPHA_MODERER)
            scores = noter(modele, test["texte"])
            mesure = mesurer(test["faux"], scores, seuil)
            ligne = {
                "f1_validation": mesurer(validation["faux"], noter(modele, validation["texte"]), seuil)["f1"],
                "f1_test": mesure["f1"], "fausses_alertes": mesure["fausses_alertes"],
                "nouveaux_faux_detectes": float((noter(modele, nouveaux["texte"]) > seuil).mean()),
                "duree_s": time.time() - debut,
            }
            mlflow.set_tag("type", "comparaison")
            mlflow.log_metrics(ligne)
        lignes.append({"modele": nom, **ligne})
        print(lignes[-1], flush=True)
    bas, haut = bootstrap(test["faux"], scores, seuil)
    registre.ecrire_resultat("comparaison", {"modeles": lignes, "f1_test_ic95": [bas, haut],
                                             "avis_test": len(test)})
    return modele, seuil, test.assign(score=scores)


def essayer_alerte(modele, fenetres=60):
    """Combien de fenêtres normales, puis à moitié dérivées, déclenchent l'alerte ?

    Deux références : celle de la version 1, puis 1 000 avis comme après une promotion. La seconde est
    retirée au sort pour chaque fenêtre, car le résultat dépend du tirage.
    """
    hasard, hasard_reference = np.random.RandomState(GRAINE), np.random.RandomState(GRAINE)

    def table(df):
        return table_reference(df["texte"], df["note"], noter(modele, df["texte"]))

    validation, flux = lire_partie("validation"), lire_partie("flux", ["humain", "gpt2", "deepseek"])
    vrais = validation[validation["faux"] == 0]
    faux = validation[validation["faux"] == 1].sample(len(vrais) // 4, random_state=GRAINE)
    table_vrais, table_faux = table(vrais), table(faux)
    reference = pd.concat([table_vrais, table_faux])
    tables = {auteur: table(flux[flux["auteur"] == auteur]) for auteur in ("humain", "gpt2", "deepseek")}

    def fenetre(derives):
        normaux = FENETRE - derives
        parts = {"humain": int(0.8 * normaux + 0.6 * derives), "gpt2": int(0.2 * normaux), "deepseek": int(0.4 * derives)}
        return pd.concat([tables[a].sample(n, random_state=hasard) for a, n in parts.items()])

    def reference_promotion():
        return pd.concat([table_vrais.sample(FENETRE * 4 // 5, random_state=hasard_reference),
                          table_faux.sample(FENETRE // 5, random_state=hasard_reference)])

    def alertes(paires):
        return sum(depasse(*mesure) for mesure in Parallel(n_jobs=2)(delayed(comparer)(*p) for p in paires))

    comptes = {}
    for nom, derives in (("normales", 0), ("a_moitie_derivees", FENETRE // 2)):
        tirees = [fenetre(derives) for _ in range(fenetres)]
        comptes[f"alertes_{nom}"] = alertes([(f, reference) for f in tirees])
        comptes[f"alertes_{nom}_promotion"] = alertes([(f, reference_promotion()) for f in tirees])
    registre.ecrire_resultat("alerte", {
        "fenetres": fenetres, "reference": len(reference), "reference_promotion": FENETRE, **comptes})


def extraire_erreurs(test, seuil, nombre=30):
    """M7 : 30 faux manqués et 30 vrais accusés, à lire. Les catégories déjà posées sont gardées."""
    manques = test[(test["faux"] == 1) & (test["score"] <= seuil)].sample(nombre, random_state=GRAINE)
    accuses = test[(test["faux"] == 0) & (test["score"] > seuil)].sample(nombre, random_state=GRAINE)
    erreurs = pd.concat([manques.assign(erreur="faux manqué"), accuses.assign(erreur="vrai accusé")])
    connues = {}
    if ERREURS.exists():
        connues = pd.read_csv(ERREURS).set_index("texte_id")["categorie"].dropna().to_dict()
    erreurs["categorie"] = erreurs["texte_id"].map(connues)
    erreurs["score"] = erreurs["score"].round(4)
    erreurs[["texte_id", "erreur", "categorie", "score", "note", "texte"]].to_csv(ERREURS, index=False)
    comptes = erreurs.groupby(["erreur", "categorie"]).size().sort_values(ascending=False)
    registre.ecrire_resultat("erreurs", {
        "faux_manques_total": int(((test["faux"] == 1) & (test["score"] <= seuil)).sum()),
        "vrais_accuses_total": int(((test["faux"] == 0) & (test["score"] > seuil)).sum()),
        "longueur_mediane_manques": float(manques["texte"].str.len().median()),
        "longueur_mediane_accuses": float(accuses["texte"].str.len().median()),
        "longueur_mediane_test": float(test["texte"].str.len().median()),
        "classees": int(erreurs["categorie"].notna().sum()),
        "categories": [{"erreur": e, "categorie": c, "nombre": int(n)} for (e, c), n in comptes.items()]})


if __name__ == "__main__":
    registre.ouvrir_experience()
    choix = regler()
    retenu, seuil_retenu, test_note = comparer_modeles(choix)
    essayer_alerte(retenu)
    extraire_erreurs(test_note, seuil_retenu)
