"""Injecte les mesures de resultats/ dans le rapport, le README, COMPRENDRE.md et BILAN.md.

Dans les fichiers Markdown, chaque chiffre est entre deux commentaires invisibles : <!--=nom-->0,9<!--/-->.
"""
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from scripts import bareme
from scripts.bareme import nombre, pourcent

BLEU, ORANGE, ENCRE, GRIS, GRILLE = "#257de0", "#f47230", "#191919", "#666666", "#e4e4e4"
MARKDOWN = ("README.md", "docs/COMPRENDRE.md", "BILAN.md")


def texte(x, y, contenu, couleur=GRIS, ancre="middle", gras=False):
    return (f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{ancre}" fill="{couleur}"'
            f'{" font-weight=\"600\"" if gras else ""}>{contenu}</text>')


def cadre(largeur, hauteur, corps):
    return (f'<svg viewBox="0 0 {largeur} {hauteur}" font-size="11.5" font-family="Liberation Sans, Arial, sans-serif">'
            + "".join(corps) + "</svg>")


def grille(x0, x1, y, valeurs):
    return [f'<line x1="{x0}" x2="{x1}" y1="{y(v):.1f}" y2="{y(v):.1f}" stroke="{GRILLE}"/>'
            + texte(x0 - 8, y(v) + 4, f"{v:.0%}".replace("%", " %"), ancre="end") for v in valeurs]


def trace(points, couleur):
    """Une ligne, interrompue là où la mesure manque."""
    chemin, leve = "", True
    for x, y in points:
        if y is None:
            leve = True
            continue
        chemin += f"{'M' if leve else 'L'}{x:.1f},{y:.1f} "
        leve = False
    return f'<path d="{chemin}" fill="none" stroke="{couleur}" stroke-width="2" stroke-linejoin="round"/>'


def figure_boucle(boucle):
    """La détection s'effondre puis remonte ; les fausses alertes ne bougent pas."""
    blocs, x0, x1, y0, y1 = boucle["blocs_de_200"], 46, 700, 40, 240
    total = blocs[-1]["avis"]
    x, y = (lambda n: x0 + (x1 - x0) * n / total), (lambda v: y1 - (y1 - y0) * v)
    corps = grille(x0, x1, y, (0, 0.25, 0.5, 0.75, 1))
    centres = [(b["avis"] + (a["avis"] if a else 0)) / 2 for a, b in zip([None, *blocs], blocs)]
    changements = [(boucle["avis_avant_derive"], "les bots changent"), (boucle["avis_a_l_alerte"], "alerte")]
    changements += [(a["avis"], f"v{b['version']} en service") for a, b in zip(blocs, blocs[1:]) if a["version"] != b["version"]]
    for rang, (n, nom) in enumerate(changements):
        corps.append(f'<line x1="{x(n):.1f}" x2="{x(n):.1f}" y1="{y0 - 6}" y2="{y1}" stroke="{ENCRE}" stroke-dasharray="3 3"/>')
        corps.append(texte(x(n) + (4 if rang else -4), y0 - 10 - 13 * (rang == 1), nom, ENCRE, "start" if rang else "end"))
    for cle, couleur in (("detectes", BLEU), ("fausses_alertes", ORANGE)):
        corps.append(trace([(x(c), None if b[cle] is None else y(b[cle])) for c, b in zip(centres, blocs)], couleur))
    corps += [f'<rect x="{x1 + 12}" y="{y(0.86) - 9:.1f}" width="10" height="10" rx="2" fill="{BLEU}"/>',
              texte(x1 + 27, y(0.86), "faux avis", ENCRE, "start"), texte(x1 + 27, y(0.86) + 14, "détectés", ENCRE, "start"),
              f'<rect x="{x1 + 12}" y="{y(0.12) - 9:.1f}" width="10" height="10" rx="2" fill="{ORANGE}"/>',
              texte(x1 + 27, y(0.12), "vrais avis", ENCRE, "start"), texte(x1 + 27, y(0.12) + 14, "signalés à tort", ENCRE, "start")]
    corps += [texte(x(n), y1 + 17, nombre(n, 0)) for n in range(0, total + 1, 1000)]
    corps.append(texte((x0 + x1) / 2, y1 + 33, "avis traités, textes jamais vus seulement"))
    return cadre(820, 280, corps)


def figure_cout(cout):
    points, x0, x1, y0, y1 = cout["points"], 46, 330, 16, 150
    x, y = (lambda n: x0 + (x1 - x0) * n / 3500), (lambda v: y1 - (y1 - y0) * v)
    corps = grille(x0, x1, y, (0, 0.5, 1))
    corps.append(trace([(x(p["etiquettes"]), y(p["nouveaux_bots_detectes"])) for p in points], BLEU))
    for p in points:
        corps.append(f'<circle cx="{x(p["etiquettes"]):.1f}" cy="{y(p["nouveaux_bots_detectes"]):.1f}" r="4" fill="{BLEU}" stroke="#fff" stroke-width="2"/>')
        if p["etiquettes"] in (200, 1500, 3500):
            decale = (20, -2) if p["etiquettes"] == 200 else (0, 18)  # le premier point touche l'axe
            corps.append(texte(x(p["etiquettes"]) + decale[0], y(p["nouveaux_bots_detectes"]) + decale[1], pourcent(p["nouveaux_bots_detectes"], 0), ENCRE))
    corps += [texte(x(n), y1 + 16, nombre(n, 0)) for n in (0, 1000, 2000, 3000)]
    corps.append(texte((x0 + x1) / 2, y1 + 32, "étiquettes relues"))
    return cadre(350, 188, corps)


def valeurs(r):
    """Les chiffres cités dans les fichiers Markdown."""
    v1, v2, v3 = r["boucle"]["versions"][:3]
    noms = {f"{cle}_{v['version']}": f(v[champ]) for v in (v1, v2, v3) for cle, champ, f in (
        ("f1", "f1_test", nombre), ("fausses", "fausses_alertes_test", pourcent), ("bots", "nouveaux_bots_detectes", pourcent))}
    modeles = {m["modele"].split(" :")[0]: m for m in r["comparaison"]["modeles"]}
    return noms | {
        "mesures": f"\n\n{bareme.markdown(r)}\n\n", "rouge": r["github"]["rouge"], "vert": r["github"]["vert"],
        "service_2": nombre(v2["demande_a_service_s"], 0) + " s", "service_3": nombre(v3["demande_a_service_s"], 0) + " s",
        "strict_2": nombre(v2["derniere_etiquette_a_service_s"], 0) + " s",
        "strict_3": nombre(v3["derniere_etiquette_a_service_s"], 0) + " s",
        "debit": nombre(r["debit"]["avis_par_seconde"], 0), "p95": nombre(r["delai"]["p95_s"], 2) + " s",
        "recent_2": nombre(v2["f1_recent"], 2), "recent_service_2": nombre(v2["f1_recent_service"], 2),
        "f1_naif": nombre(modeles["tout déclarer faux"]["f1_test"], 2), "f1_mots": nombre(modeles["TF-IDF mots"]["f1_test"]),
        "f1_cahier": nombre(modeles["cahier"]["f1_test"]), "f1_simples": nombre(modeles["descripteurs simples"]["f1_test"], 2),
        "ic_bas": nombre(r["comparaison"]["f1_test_ic95"][0]), "ic_haut": nombre(r["comparaison"]["f1_test_ic95"][1]),
        "alerte_delai": nombre(r["boucle"]["derive_a_alerte_s"], 0) + " s",
        "alerte_distance": nombre(r["boucle"]["distance_a_l_alerte"], 2),
        "normales": f"{r['alerte']['alertes_normales']} sur {r['alerte']['fenetres']}",
        "derivees": f"{r['alerte']['alertes_a_moitie_derivees']} sur {r['alerte']['fenetres']}",
        "normales_promotion": f"{r['alerte']['alertes_normales_promotion']} sur {r['alerte']['fenetres']}",
        "derivees_promotion": f"{r['alerte']['alertes_a_moitie_derivees_promotion']} sur {r['alerte']['fenetres']}",
        "ci": nombre(r["ci"]["f1"]), "glm_1": pourcent(r["bots_inconnus"]["versions"][0]["glm"], 0),
        "glm_3": pourcent(r["bots_inconnus"]["versions"][2]["glm"], 0), "lfm_3": pourcent(r["bots_inconnus"]["versions"][2]["lfm"], 0),
    }


def injecter(chemin, noms):
    def remplacer(trouve):
        return f"<!--={trouve[1]}-->{noms[trouve[1]]}<!--/-->"  # un nom inconnu arrête tout : KeyError

    contenu = Path(chemin).read_text()
    Path(chemin).write_text(re.sub(r"<!--=(\w+)-->.*?<!--/-->", remplacer, contenu, flags=re.S))


if __name__ == "__main__":
    resultats = bareme.charger()
    modele = Environment(loader=FileSystemLoader("docs"), undefined=StrictUndefined, autoescape=False,
                         trim_blocks=True, lstrip_blocks=True)
    modele.filters |= {"n": nombre, "pct": pourcent}
    page = modele.get_template("rapport.modele.html").render(
        **resultats, v=resultats["boucle"]["versions"], mesures=bareme.lignes(resultats),
        architecture=Path("docs/architecture.svg").read_text(), figure_boucle=figure_boucle(resultats["boucle"]),
        figure_cout=figure_cout(resultats["cout_relecture"]))
    Path("data/rapport.html").write_text(page)
    noms = valeurs(resultats)
    for fichier in MARKDOWN:
        injecter(fichier, noms)
    print("data/rapport.html écrit, chiffres injectés dans", ", ".join(MARKDOWN))
