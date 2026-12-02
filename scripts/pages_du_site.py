#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# pages_du_site.py — LA correspondance entre une page du site, sa langue et son adresse.
# Module de verifier-referencement.py (qui lance son selftest), de pages-anglaises.py
# et de version-produit.py : aucun des trois ne la réécrit (coprofirst-site#198).
#
# Le site est en français ; l'accueil et la démo existent aussi en anglais, sous
# site/en/, GÉNÉRÉS des pages françaises par scripts/pages-anglaises.py. Une page se
# désigne par son nom : son chemin sous site/ (« demo.html », « en/demo.html »).
# Ajouter une langue = une entrée de TRADUCTIONS, son dossier, son catalogue.
import re
from pathlib import Path

from lecture_distante import Illisible

ORIGINE = "https://coprofirst.fr/"
LANGUE_SOURCE, LOCALE_SOURCE = "fr", "fr_FR"
# Dossier sous site/ (c'est aussi le code de langue) → og:locale.
TRADUCTIONS = {"en": "en_GB"}
# Les pages qui existent dans chaque langue. Les autres (mentions légales,
# confidentialité, suppression de compte, 404) ne sont qu'en français.
PAGES_TRADUITES = ("index.html", "demo.html")
# L'image de partage (og:image) de chaque langue, sous site/.
IMAGES_DE_PARTAGE = {"fr": "partage.png", "en": "partage-en.png"}


def pages(site: Path) -> list[Path]:
    """Toutes les pages servies : celles de site/, puis celles de chaque langue."""
    return sorted(site.glob("*.html")) + [p for d in sorted(TRADUCTIONS) for p in sorted((site / d).glob("*.html"))]


def nom(site: Path, page: Path) -> str:
    return page.relative_to(site).as_posix()


def langue(nom_de_page: str) -> str:
    dossier = nom_de_page.split("/")[0] if "/" in nom_de_page else ""
    return dossier if dossier in TRADUCTIONS else LANGUE_SOURCE


def adresse(nom_de_page: str) -> str:
    """L'adresse canonique : l'accueil d'un dossier se sert à son adresse, sans index.html."""
    return ORIGINE + re.sub(r"(^|/)index\.html$", r"\1", nom_de_page)


def versions(nom_de_page: str) -> dict:
    """{langue: nom de page} de toutes les versions d'une page traduite, elle comprise ;
    {} pour une page qui n'existe qu'en français."""
    source = nom_de_page.split("/", 1)[1] if langue(nom_de_page) != LANGUE_SOURCE else nom_de_page
    if source not in PAGES_TRADUITES:
        return {}
    return {LANGUE_SOURCE: source, **{d: f"{d}/{source}" for d in TRADUCTIONS}}


def fichier_du_site(site: Path, url: str):
    """Le fichier que sert une adresse de coprofirst.fr, ou None si elle sort du site."""
    if not url.startswith(ORIGINE):
        return None
    chemin = url[len(ORIGINE):].split("#")[0].split("?")[0]
    return site / (chemin + "index.html" if chemin == "" or chemin.endswith("/") else chemin)


def avancer_lastmod(sitemap: str, adresse_de_page: str, jour: str) -> str:
    """Fonction PURE : le sitemap dont le lastmod de cette adresse vaut au moins `jour`
    (AAAA-MM-JJ). Jamais reculé : un lastmod plus récent reste tel quel."""
    motif = re.compile(r"(<loc>" + re.escape(adresse_de_page) + r"</loc>\s*<lastmod>)(\d{4}-\d{2}-\d{2})(</lastmod>)")
    trouves = motif.findall(sitemap)
    if len(trouves) != 1:
        raise Illisible(f"sitemap : {len(trouves)} lastmod pour {adresse_de_page}, 1 attendu")
    return motif.sub(lambda m: m[1] + max(m[2], jour) + m[3], sitemap)


def selftest() -> int:
    echecs = 0

    def cas(libelle, obtenu, attendu):
        nonlocal echecs
        print(f"  {'ok    ' if obtenu == attendu else 'ÉCHEC '}  {libelle} → {obtenu!r}")
        echecs += obtenu != attendu

    site = Path("/s")
    cas("accueil", adresse("index.html"), ORIGINE)
    cas("page", adresse("demo.html"), ORIGINE + "demo.html")
    cas("accueil anglais", adresse("en/index.html"), ORIGINE + "en/")
    cas("page anglaise", adresse("en/demo.html"), ORIGINE + "en/demo.html")
    cas("langue d'une page française", langue("demo.html"), "fr")
    cas("langue d'une page anglaise", langue("en/demo.html"), "en")
    cas("un dossier inconnu n'est pas une langue", langue("xx/demo.html"), "fr")
    cas("versions d'une page traduite", versions("en/demo.html"), {"fr": "demo.html", "en": "en/demo.html"})
    cas("versions depuis le français", versions("index.html"), {"fr": "index.html", "en": "en/index.html"})
    cas("page en français seulement", versions("mentions-legales.html"), {})
    cas("fichier de l'accueil", fichier_du_site(site, ORIGINE), site / "index.html")
    cas("fichier de l'accueil anglais", fichier_du_site(site, ORIGINE + "en/"), site / "en" / "index.html")
    cas("fichier d'une page, ancre et requête ôtées", fichier_du_site(site, ORIGINE + "en/demo.html?x=1#cs"), site / "en" / "demo.html")
    cas("adresse hors du site", fichier_du_site(site, "https://example.com/"), None)
    carte = f"<url><loc>{ORIGINE}</loc><lastmod>2026-01-01</lastmod></url><url><loc>{ORIGINE}en/</loc><lastmod>2026-01-05</lastmod></url>"
    cas("lastmod avancé, l'autre intact", avancer_lastmod(carte, ORIGINE, "2026-01-03"), carte.replace("2026-01-01", "2026-01-03"))
    cas("lastmod jamais reculé", avancer_lastmod(carte, ORIGINE + "en/", "2026-01-03"), carte)
    try:
        avancer_lastmod(carte, ORIGINE + "absente.html", "2026-01-03")
        cas("adresse absente du sitemap → Illisible", "rien levé", "Illisible")
    except Illisible:
        cas("adresse absente du sitemap → Illisible", "Illisible", "Illisible")
    print("selftest pages_du_site : OK" if echecs == 0 else f"selftest pages_du_site : {echecs} ÉCHEC(S)")
    return 1 if echecs else 0
