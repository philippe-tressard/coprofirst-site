#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# pages_du_site.py — LA correspondance entre une page du site, sa langue et son adresse.
# Module de verifier-referencement.py (qui lance son selftest), de pages-anglaises.py
# et de version-produit.py : aucun des trois ne la réécrit (coprofirst-site#198).
#
# Le site est en français ; l'accueil, la démo et la 404 existent aussi en anglais, sous
# site/en/, GÉNÉRÉS des pages françaises par scripts/pages-anglaises.py. Une page se
# désigne par son nom : son chemin sous site/ (« demo.html », « en/demo.html »).
# Ajouter une langue = une entrée de TRADUCTIONS, son dossier, son catalogue, et sa 404
# dans deploiement/Caddyfile (scripts/verifier-service.sh le vérifie).
import re
from pathlib import Path

from lecture_distante import Illisible

ORIGINE = "https://coprofirst.fr/"
LANGUE_SOURCE, LOCALE_SOURCE = "fr", "fr_FR"
# Dossier sous site/ (c'est aussi le code de langue) → og:locale.
TRADUCTIONS = {"en": "en_GB"}
# Les pages qui existent dans chaque langue. Les autres (mentions légales,
# confidentialité, suppression de compte) ne sont qu'en français.
PAGES_TRADUITES = ("index.html", "demo.html")
# Les pages servies sur une erreur (deploiement/Caddyfile, handle_errors) : jamais
# indexées, hors du sitemap, sans hreflang. Elles sont traduites aussi : une adresse
# /en/… inconnue reçoit site/en/404.html (coprofirst-site#215).
PAGES_D_ERREUR = ("404.html",)
# L'image de partage (og:image) de chaque langue, sous site/.
IMAGES_DE_PARTAGE = {"fr": "partage.png", "en": "partage-en.png"}
# Les langues du site, qui sont celles de l'application (CLAUDE.md, coprofirst-site#221).
LANGUES_DU_SITE = {LANGUE_SOURCE, *TRADUCTIONS}
# L'avis d'une page traduite qui renvoie à une page en français seulement (coprofirst-site#223).
# Divergence DÉCLARÉE de la phrase de l'application (coprofirst publication._AVIS_FRANCAIS,
# coprofirst#3303), décidée le 19/12/2026 : l'app la montre au-dessus d'UN texte légal (« This
# text… »), le site sous des liens, où « This text » ne désigne rien. L'esprit reste — le français
# fait foi — et verifier-faits-produit.py rougit si l'app cesse de dire « the authoritative version ».
AVIS_FRANCAIS = "Les textes légaux sont en français, la version qui fait foi."


def sans_toutes_les_langues(x) -> list[str]:
    """Les nœuds WebSite ou SoftwareApplication d'un bloc JSON-LD dont l'inLanguage omet une langue du site."""
    if isinstance(x, list):
        return [n for v in x for n in sans_toutes_les_langues(v)]
    if not isinstance(x, dict):
        return []
    liste = lambda v: v if isinstance(v, list) else [v]  # noqa: E731 — schema.org admet valeur seule ou liste
    langues = {l.split("-")[0].lower() for l in liste(x.get("inLanguage")) if isinstance(l, str)}  # « fr-FR » vaut « fr »
    vise = {"WebSite", "SoftwareApplication"} & set(t for t in liste(x.get("@type")) if isinstance(t, str))
    ici = [f"{x['@type']} {x.get('inLanguage')!r}"] if vise and not LANGUES_DU_SITE <= langues else []
    return ici + [n for v in x.values() for n in sans_toutes_les_langues(v)]


def propres_a_la_langue(langue_cible: str) -> dict:
    """{ce qui, dans une adresse, est propre à la source : ce qui le remplace dans une page
    traduite} — l'image de partage, et la vitrine de l'App Store du pays de la locale
    (fr_FR → /fr/, en_GB → /gb/). Une page traduite n'en garde aucun (coprofirst-site#215)."""
    pays = lambda locale: locale.split("_")[1].lower()  # noqa: E731
    return {"/" + IMAGES_DE_PARTAGE[LANGUE_SOURCE]: "/" + IMAGES_DE_PARTAGE[langue_cible],
            f"apps.apple.com/{pays(LOCALE_SOURCE)}/": f"apps.apple.com/{pays(TRADUCTIONS[langue_cible])}/"}


def dans_la_langue(valeur: str, langue_cible: str) -> str:
    for propre, remplacant in propres_a_la_langue(langue_cible).items():
        valeur = valeur.replace(propre, remplacant)
    return valeur


def lien(valeur: str, langue_cible: str) -> str:
    """Une adresse écrite pour site/<page>, vue de site/<langue>/<page> : relative, elle-même
    si elle mène à une page traduite, sinon la même depuis la racine (feuilles, scripts,
    captures, pages restées en français) ; absolue vers une page traduite (« / »,
    « /demo.html » : la 404, coprofirst-site#215), sa version dans la langue."""
    chemin = re.split(r"[?#]", valeur, maxsplit=1)[0]
    if not valeur or valeur.startswith(("#", "//", "mailto:", "data:")) or "://" in valeur:
        pass
    elif chemin.startswith("/"):
        valeur = f"/{langue_cible}{valeur}" if chemin[1:] in ("", *PAGES_TRADUITES) else valeur
    elif chemin not in ("", "./", *PAGES_TRADUITES):
        valeur = "/" + valeur
    return dans_la_langue(valeur, langue_cible)  # après : « partage.png » est devenue « /partage.png »


def adresses(balise: str, langue_cible: str) -> str:
    """Les adresses d'une balise (href, src, et chaque candidat d'un srcset), vues de
    site/<langue>/ par lien() : un srcset laissé relatif viserait site/en/captures/
    (coprofirst-site#262)."""
    balise = re.sub(r'(\s(?:href|src)=")([^"]*)', lambda m: m[1] + lien(m[2], langue_cible), balise)
    return re.sub(r'(\ssrcset=")([^"]*)', lambda m: m[1] + ", ".join(
        " ".join([lien(c.split()[0], langue_cible), *c.split()[1:]]) for c in m[2].split(",") if c.strip()), balise)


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


def page_source(nom_de_page: str) -> str:
    """La page française dont une page est la version (« en/demo.html » → « demo.html »)."""
    return nom_de_page.split("/", 1)[1] if langue(nom_de_page) != LANGUE_SOURCE else nom_de_page


def page_d_erreur(nom_de_page: str) -> bool:
    return page_source(nom_de_page) in PAGES_D_ERREUR


def versions(nom_de_page: str) -> dict:
    """{langue: nom de page} de toutes les versions d'une page traduite, elle comprise ;
    {} pour une page qui n'existe qu'en français, et pour une page d'erreur."""
    source = page_source(nom_de_page)
    if source not in PAGES_TRADUITES:
        return {}
    return {LANGUE_SOURCE: source, **{d: f"{d}/{source}" for d in TRADUCTIONS}}


def fichier_du_site(site: Path, url: str):
    """Le fichier que sert une adresse de coprofirst.fr, ou None si elle sort du site."""
    if not url.startswith(ORIGINE):
        return None
    chemin = url[len(ORIGINE):].split("#")[0].split("?")[0]
    return site / (chemin + "index.html" if chemin == "" or chemin.endswith("/") else chemin)


def sans_avis_de_foi(rendu: str, avis: str) -> list[str]:
    """Fonction PURE : les pages en français seulement auxquelles une page traduite renvoie
    sans montrer l'avis — aucun élément sans `hidden` qui commence par lui ; [] sinon. Ne voit
    ni une feuille de style ni un ancêtre qui le cacherait (standards/04 §12)."""
    seules = {p for p in re.findall(r'href=["\'](?:\.?/)?([\w-]+\.html)', rendu) if p not in (*PAGES_TRADUITES, *PAGES_D_ERREUR)}
    visible = any(not re.search(r"\shidden[\s=>]", re.sub(r'"[^"]*"', '""', o[0]))  # « hidden » dans une valeur ne cache rien
                  for o in re.finditer(r"<\w+[^>]*>(?=\s*" + re.escape(avis) + ")", rendu))
    return [] if visible else sorted(seules)


DESSIN = '[hreflang="{0}"]::before{{background-image:url("drapeau-{0}.svg")}}'  # la règle de commun.css


def drapeaux(site: Path) -> list[str]:
    """Chaque langue a son drapeau, dans commun.css et dans site/ (pages-anglaises.py, écart
    DRAPEAU). Lève OSError (feuille illisible)."""
    feuille = (site / "commun.css").read_text(encoding="utf-8")
    return [f"DRAPEAU  {x} : commun.css n'a pas « {DESSIN.format(x)} », ou site/drapeau-{x}.svg manque — le lien de langue ne se verrait plus"
            for x in (LANGUE_SOURCE, *TRADUCTIONS) if DESSIN.format(x) not in feuille or not (site / f"drapeau-{x}.svg").is_file()]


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
    cas("pages d'erreur, la traduite comprise", [page_d_erreur(n) for n in ("404.html", "en/404.html", "en/demo.html")], [True, True, False])
    cas("une page d'erreur n'a pas de versions (hreflang)", versions("en/404.html"), {})
    cas("liens d'une page traduite : relatifs, absolus vers une page traduite ou non",
        [lien(v, "en") for v in ("demo.html", "captures/a.jpg", "/", "/demo.html#cs", "/mentions-legales.html", "//x.example/", "#a")],
        ["demo.html", "/captures/a.jpg", "/en/", "/en/demo.html#cs", "/mentions-legales.html", "//x.example/", "#a"])
    cas("ce qui est propre au français cède la place (#215)",
        [lien(v, "en") for v in (ORIGINE + "partage.png", "partage.png", "https://apps.apple.com/fr/app/x/id1", "https://apps.apple.com/frx/")],
        [ORIGINE + "partage-en.png", "/partage-en.png", "https://apps.apple.com/gb/app/x/id1", "https://apps.apple.com/frx/"])
    cas("fichier de l'accueil", fichier_du_site(site, ORIGINE), site / "index.html")
    cas("fichier de l'accueil anglais", fichier_du_site(site, ORIGINE + "en/"), site / "en" / "index.html")
    cas("fichier d'une page, ancre et requête ôtées", fichier_du_site(site, ORIGINE + "en/demo.html?x=1#cs"), site / "en" / "demo.html")
    cas("adresse hors du site", fichier_du_site(site, "https://example.com/"), None)
    liens = '<a href="/mentions-legales.html">M</a><a href="/demo.html">D</a><a href="https://x.example/c.html">X</a>'
    cas("avis de foi : lien vers une page en français seulement, sans avis", sans_avis_de_foi(liens + "<a href='./confidentialite.html#t'>C</a>", "Avis."),
        ["confidentialite.html", "mentions-legales.html"])
    cas("avis de foi : avis caché, ou seulement cité dans une phrase", [sans_avis_de_foi(liens + a, "Avis.") for a in (
        '<p data-traduction hidden>Avis.</p>', '<p class="x" hidden="">Avis.</p>', "<p>Voir : Avis.</p>")], [["mentions-legales.html"]] * 3)
    cas("avis de foi : avis visible, ou aucun lien en français seulement", [sans_avis_de_foi(liens + '<p data-traduction class="pied-foi hidden-x hidden y">\n Avis.</p>', "Avis."),
        sans_avis_de_foi('<a href="demo.html">D</a><a href="/404.html">E</a>', "Avis.")], [[], []])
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
