"""Mesure la boucle complète à partir de la base et de MLflow, puis écrit resultats/boucle.json.

Lancé dans le conteneur airflow, seul à posséder le compte du modérateur, donc l'accès à la vérité.
"""
import pandas as pd
from mlflow import MlflowClient

from avis import registre
from avis.base import lire
from avis.config import NOM_MODELE
from avis.modele import lire_partie, noter


def deepseek_jamais_etiquetes():
    """Faux DeepSeek du flux que personne n'avait étiquetés quand la dernière version a été promue.

    La borne de temps compte : ensuite, le modérateur relit tous les avis *signalés*. Les textes restés sans
    étiquette à la fin sont donc surtout ceux que le modèle rate, et la détection y serait sous-estimée.
    """
    relus = {r["texte_id"] for r in lire(
        """SELECT DISTINCT v.texte_id FROM etiquettes e JOIN verite v USING (review_id)
           WHERE e.cree_le <= (SELECT MAX(decide_le) FROM promotions WHERE verdict = 'promu')""", compte="moderateur")}
    faux = lire_partie("flux", ["deepseek"])
    return faux[~faux["texte_id"].isin(relus)]


def versions():
    return sorted(MlflowClient().search_model_versions(f"name = '{NOM_MODELE}'"), key=lambda v: int(v.version))


def taux(serie):
    return float(serie.mean()) if len(serie) else None


def mesurer():
    avis = pd.DataFrame(lire(
        """SELECT p.review_id, p.event_time, p.version_modele, p.decision, v.faux, v.auteur, v.reprise
           FROM predictions p JOIN verite v USING (review_id)
           WHERE p.review_id LIKE 'n-42-%%' OR p.review_id LIKE 'd-42-%%' ORDER BY p.event_time""", compte="moderateur"))
    avis["signale"] = avis["decision"] != "publier"
    neufs = avis[avis["reprise"] == 0]
    nouveaux = deepseek_jamais_etiquetes()
    service = []
    for v in versions():
        numero = int(v.version)
        promotion = lire("SELECT * FROM promotions WHERE version_modele = %s", (numero,))[0]
        scores = noter(registre.charger_version(numero), nouveaux["texte"])
        vus = neufs[neufs["version_modele"] == numero]
        fiche = {
            "version": numero, "origine": promotion["origine"], "run_id": promotion["run_id"],
            "f1_test": promotion["f1_test"], "fausses_alertes_test": promotion["fausses_alertes"],
            "f1_recent": promotion["f1_recent"], "f1_recent_service": promotion["f1_recent_service"],
            "etiquettes": promotion["etiquettes"],
            "nouveaux_bots_detectes": float((scores > float(v.tags["seuil_moderer"])).mean()),
            "flux": {"avis": len(vus), "deepseek_detectes": taux(vus.loc[vus["auteur"] == "deepseek", "signale"]),
                     "deepseek": int((vus["auteur"] == "deepseek").sum()),
                     "gpt2_detectes": taux(vus.loc[vus["auteur"] == "gpt2", "signale"]),
                     "vrais": int((vus["faux"] == 0).sum()),
                     "fausses_alertes": taux(vus.loc[vus["faux"] == 0, "signale"])},
        }
        if promotion["derive_id"]:
            demande = lire("SELECT mesure_le FROM derive WHERE id = %s", (promotion["derive_id"],))[0]["mesure_le"]
            etiquette = lire("SELECT MAX(cree_le) AS t FROM etiquettes WHERE cree_le <= %s", (demande,))[0]["t"]
            premier = lire("SELECT MIN(scored_at) AS t FROM predictions WHERE version_modele = %s", (numero,))[0]["t"]
            fiche["demande_a_promotion_s"] = (promotion["decide_le"] - demande).total_seconds()
            fiche["demande_a_service_s"] = (premier - demande).total_seconds()
            fiche["derniere_etiquette_a_service_s"] = (premier - etiquette).total_seconds()
        service.append(fiche)

    # La figure du rapport : blocs de 200 avis jamais vus, dans l'ordre d'arrivée.
    blocs = []
    for _, bloc in neufs.groupby(pd.RangeIndex(len(neufs)) // 200):
        blocs.append({"avis": int((blocs[-1]["avis"] if blocs else 0) + len(bloc)),
                      "detectes": taux(bloc.loc[bloc["faux"] == 1, "signale"]),
                      "fausses_alertes": taux(bloc.loc[bloc["faux"] == 0, "signale"]) if (bloc["faux"] == 0).sum() >= 20 else None,
                      "version": int(bloc["version_modele"].mode()[0])})
    premier_derive = avis.loc[avis["review_id"].str.startswith("d-"), "event_time"].min()
    alerte = lire("SELECT mesure_le, distance_score, part_colonnes FROM derive WHERE alerte = 1 ORDER BY id LIMIT 1")[0]
    registre.ecrire_resultat("boucle", {
        "versions": service,
        "sabote": lire("""SELECT run_id, f1_test, fausses_alertes, raison FROM promotions
                          WHERE origine = 'sabote' ORDER BY id DESC LIMIT 1""")[0],
        "nouveaux_bots_testes": len(nouveaux), "blocs_de_200": blocs,
        "avis_avant_derive": int(neufs["review_id"].str.startswith("n-").sum()),
        "avis_a_l_alerte": int((neufs["event_time"] <= alerte["mesure_le"]).sum()),
        "derive_a_alerte_s": (alerte["mesure_le"] - premier_derive).total_seconds(),
        "distance_a_l_alerte": alerte["distance_score"], "part_colonnes_a_l_alerte": alerte["part_colonnes"],
        "distance_normale_max": lire("SELECT MAX(distance_score) AS d FROM derive WHERE fin_fenetre < %s",
                                     (premier_derive,))[0]["d"],
        "avis_rejetes": lire("SELECT COUNT(*) AS n FROM avis_rejetes")[0]["n"],
        "ip_en_rafale": lire("SELECT COUNT(DISTINCT ip_pseudo) AS n FROM rafales_ip")[0]["n"],
    })
    for fiche in service:
        print(fiche)


if __name__ == "__main__":
    mesurer()
