#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
"""pages-anglaises.py — les pages traduites (site/en/) sont GÉNÉRÉES des pages françaises.

Un site sans build recopie sa structure page par page ; une traduction écrite à la
main serait une seconde copie de chaque page, qui divergerait à la première retouche
(coprofirst-site#198). Ici la page française reste la seule source de la structure :
ce script la relit, remplace chaque texte par sa traduction (traductions/<langue>.json)
et écrit site/<langue>/<page>. Les pages concernées et leurs adresses : pages_du_site.py.

Une UNITÉ de traduction est, telle qu'elle est écrite dans la source :
  - un texte ; ou le contenu entier d'un élément qui mêle texte et balises en ligne
    (« Voir <a href="demo.html">la démo</a>. ») — une phrase ne se traduit pas par morceaux ;
  - la valeur d'un attribut lu ou affiché (ATTRIBUTS, METAS) ;
  - une chaîne du JSON-LD (JSONLD).
Le catalogue : {"identiques": [unités gardées telles quelles], "textes": {français: traduction}}.

Une image nommée pour le français (« badge-app-store-fr.svg ») cède la place à celle de
la langue (« …-en.svg »), aux dimensions de son fichier ; si elle manque, écart IMAGE :
une page traduite ne montre pas l'image d'une autre langue (coprofirst-site#203). Une
adresse signée ?v= (les .jpg : empreintes.py) rend IMAGE aussi : ce cas n'est pas géré,
il ne passe pas en silence. Un SVG sans width ni height garde les dimensions du français.

Marques posées dans la page française :
  data-fr              l'élément n'existe qu'en français (les avis : leur mention légale
                       renvoie à une page qui n'est pas traduite) ;
  data-traduction      l'inverse : caché (hidden) en français, montré traduit (l'avis de FOI) ;
  data-autre-langue    le lien vers l'autre langue, retourné dans la page traduite ;
                       commun.css y montre un drapeau à la place du mot, choisi par hreflang ;
  data-version-produit, translate="no", <code>, <svg>   recopiés tels quels.

Écarts (1) : SANS (unité sans traduction — c'est aussi ce que donne une phrase
française retouchée), ORPHELINE (traduction que plus aucune page n'emploie), NOMBRE
(les nombres diffèrent entre les deux langues : un fait du produit mal recopié),
BALISE (une traduction n'a pas les balises de sa source : le catalogue ne peut ajouter
ni lien ni script — seulement <span lang="fr">…</span> autour d'un mot français cité dans
un texte, pour qu'un lecteur d'écran le prononce juste, coprofirst-site#201), LANGUE (un
mot accentué hors de ce span : un mot français cité sans sa langue ; un mot sans accent,
« syndic », échappe à ce contrôle et se marque à la relecture ; un nom propre accentué
n'a pas d'exception : en déclarer une ici le jour où il s'en présente un), PERIME (la page dit encore l'application ou sa démo en français seulement),
DIVERGE ou ABSENTE (le fichier servi n'est pas celui que donne la génération), DRAPEAU
(une langue sans dessin : son lien, dont le mot sort du cadre, ne se verrait plus), PROPRE
(la page garde une adresse propre au français : image de partage, vitrine App Store, coprofirst-site#215),
FOI (lien vers une page en français seulement sans l'avis visible, pages_du_site.AVIS_FRANCAIS, coprofirst-site#223).
INCONNU (2) : page française ou catalogue illisible — jamais OK faute d'avoir lu.

Ce qu'il ne couvre pas (standards/04 §12) : la justesse de l'anglais, qui se relit.

  python3 scripts/pages-anglaises.py               contrôle (pre-commit, CI)
  python3 scripts/pages-anglaises.py --ecrire      réécrit les pages et avance leur lastmod
  python3 scripts/pages-anglaises.py --manquantes  les unités sans traduction, en JSON
  python3 scripts/pages-anglaises.py --selftest
"""
import argparse
import html
import json
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from arbre_html import Brut, Element, Texte, lire_page
from lecture_distante import Illisible
from pages_du_site import (AVIS_FRANCAIS, DESSIN, IMAGES_DE_PARTAGE, LANGUE_SOURCE, ORIGINE, PAGES_D_ERREUR, PAGES_TRADUITES, TRADUCTIONS, adresse, adresses,
                           avancer_lastmod, dans_la_langue, page_d_erreur, propres_a_la_langue, sans_avis_de_foi, drapeaux)

RACINE = Path(__file__).resolve().parent.parent
OK, ECART, INCONNU = 0, 1, 2
SOURDS = {"script", "style", "svg"}  # aucun texte à traduire dedans
BLOCS = {"p", "div", "ul", "ol", "li", "section", "article", "h1", "h2", "h3", "h4", "table", "dl", "figure"}
ATTRIBUTS = ("alt", "aria-label", "title", "placeholder", "data-quoi", "data-fait", "data-annonce", "data-refus")
METAS = {"description", "og:title", "og:description", "og:image:alt"}
JSONLD = {"name", "description", "featureList", "applicationSubCategory", "operatingSystem", "softwareRequirements"}
NOM_DE_LA_SOURCE = "Français"  # le texte du lien de langue, dans une page traduite
# Ce qu'une page traduite ne dit plus : l'application et sa démo sont en anglais aussi (coprofirst-site#221).
PERIME = {"en": re.compile(r"\b(?:application|app|demo)\b[^.<]{0,40}\b(?:is|are) in French\b|\bin French, like the (?:application|app)\b", re.I)}
# Le seul balisage qu'une traduction peut ajouter : la langue d'un mot cité (WCAG 3.1.2).
MOT_CITE = re.compile(rf'<span lang="{LANGUE_SOURCE}">([^<]*)</span>')
# Et le seul qu'elle peut retirer : la marque d'un mot de SA langue, cité dans la source.
MOT_DE_LA_LANGUE = '<span lang="{}">([^<]*)</span>'
BALISE = re.compile(r"<[^>]+>")


def sans_balises(source: str) -> str:
    return html.unescape(BALISE.sub(" ", source))


def lettres(source: str) -> bool:
    return any(c.isalpha() for c in sans_balises(source))


def nombres(source: str) -> list:
    return sorted(re.findall(r"\d+", sans_balises(source)))


def balises(fragment: str) -> list:
    """Les balises d'un fragment, valeurs des attributs traduisibles ôtées, triées :
    une traduction peut déplacer un lien dans la phrase, pas en ajouter un."""
    attributs = "|".join(map(re.escape, ATTRIBUTS))
    return sorted(re.sub(rf'(\s(?:{attributs})=")[^"]*', r"\1", b) for b in BALISE.findall(fragment))


def a_du_texte(n) -> bool:
    if type(n) is Texte:
        return lettres(n.source)
    return isinstance(n, Element) and n.balise not in SOURDS and any(a_du_texte(e) for e in n.enfants)


def mixte(e: Element) -> bool:
    """Du texte ET un enfant qui en porte : l'unité est le contenu entier de l'élément."""
    return any(type(c) is Texte and lettres(c.source) for c in e.enfants) \
        and any(isinstance(c, Element) and a_du_texte(c) for c in e.enfants)


def poser(ouvrante: str, attribut: str, valeur: str) -> str:
    return re.sub(r'(\s' + re.escape(attribut) + r'=")[^"]*', lambda m: m[1] + valeur, ouvrante, count=1)


class Traduction:
    """Une page rendue dans une langue ; relève les unités employées, manquantes et fautives."""

    def __init__(self, nom: str, langue: str, catalogue: dict, site: Path | None = None):
        self.nom, self.langue, self.site = nom, langue, site
        self.textes, self.identiques = catalogue["textes"], set(catalogue["identiques"])
        self.employees, self.manquantes, self.ecarts = set(), [], []

    def traduire(self, cle: str, genre: str = "attribut") -> str:
        """genre : « texte », « fragment » (texte et balises en ligne) ou « attribut »
        (aussi les métas et le JSON-LD, qui n'admettent aucune balise)."""
        self.employees.add(cle)
        if cle in self.identiques:
            return cle
        if cle not in self.textes:
            if cle not in self.manquantes:
                self.manquantes.append(cle)
            return cle
        rendu = self.textes[cle]
        if nombres(cle) != nombres(rendu):
            self.ecarts.append(f"NOMBRE   {self.nom} : {nombres(cle)} devient {nombres(rendu)} dans « {rendu[:70]} »")
        nu = rendu if genre == "attribut" else MOT_CITE.sub(r"\1", rendu)
        accentues = re.findall(r"\w*[^\W\d_\x00-\x7f]\w*", sans_balises(MOT_CITE.sub("", rendu))) if genre != "attribut" else []
        if accentues:
            self.ecarts.append(f"LANGUE   {self.nom} : {', '.join(accentues)} hors de <span lang=\"{LANGUE_SOURCE}\"> — « {rendu[:70]} »")
        source = re.sub(MOT_DE_LA_LANGUE.format(self.langue), r"\1", cle)
        if (balises(source) != balises(nu)) if genre == "fragment" else ("<" in nu or '"' in nu):
            self.ecarts.append(f"BALISE   {self.nom} : la traduction n'a pas les balises de sa source — « {rendu[:70]} »")
        return rendu

    def unite(self, source: str, fragment: bool = False) -> str:
        coeur = source.strip()
        if not coeur or not lettres(coeur):
            return source
        debut = source[:len(source) - len(source.lstrip())]
        return debut + self.traduire(coeur, "fragment" if fragment else "texte") + source[len(source.rstrip()):]

    def image(self, o: str, src: str) -> str:
        """« x-fr.svg » → « x-<langue>.svg », largeur et hauteur lues dans le fichier."""
        m = re.fullmatch(rf"(.*)-{LANGUE_SOURCE}(\.\w+)(\?.*)?", src)
        if not m or self.site is None or "://" in src or src.startswith("//"):
            return o
        jumelle = f"{m[1]}-{self.langue}{m[2]}"
        fichier = self.site / jumelle.lstrip("/")  # « /x.svg » se cherche sous site/, pas à la racine du disque
        if not fichier.is_file() or m[3]:
            self.ecarts.append(f"IMAGE    {self.nom} : {src} est l'image du français, "
                               + (f"site/{jumelle.lstrip('/')} manque" if not fichier.is_file() else "et une adresse signée ?v= ne se remplace pas"))
            return o
        o = poser(o, "src", jumelle)
        racine = re.search(r"<svg\b[^>]*>", fichier.read_text(encoding="utf-8")) if m[2] == ".svg" else None
        for cote in ("width", "height"):
            taille = re.search(rf'\s{cote}="([\d.]+)"', racine[0]) if racine else None
            if taille:
                o = poser(o, cote, str(round(float(taille[1]))))
        return o

    def ouvrante(self, e: Element) -> str:
        o, a = e.ouvrante, e.attrs
        if e.balise == "img":
            o = self.image(o, a.get("src", ""))
        if "data-traduction" in a:
            o = re.sub(r'("[^"]*")|\shidden(?:="[^"]*")?(?=[\s>])', lambda m: m[1] or "", o)  # jamais dans une valeur
        for attribut in ATTRIBUTS:
            if lettres(a.get(attribut, "")):
                o = poser(o, attribut, self.traduire(a[attribut]))
        if e.balise == "html":
            o = poser(o, "lang", self.langue)
        elif e.balise == "link" and a.get("rel") == "canonical":
            o = poser(o, "href", adresse(f"{self.langue}/{self.nom}"))
        elif e.balise == "meta":
            cle = a.get("name") or a.get("property")
            if cle in METAS:
                o = poser(o, "content", self.traduire(a["content"]))
            elif cle == "og:url":
                o = poser(o, "content", adresse(f"{self.langue}/{self.nom}"))
            elif cle == "og:locale":
                o = poser(o, "content", TRADUCTIONS[self.langue])
            elif cle == "og:image":
                o = poser(o, "content", ORIGINE + IMAGES_DE_PARTAGE[self.langue])
        return o

    def jsonld(self, source: str) -> str:
        try:
            donnees = json.loads(source)
        except json.JSONDecodeError as e:
            raise Illisible(f"JSON-LD illisible ({e})")
        francaises = {adresse(p): adresse(f"{self.langue}/{p}") for p in PAGES_TRADUITES}

        def passer(v, cle=None):
            if isinstance(v, dict):
                return {k: passer(x, k) for k, x in v.items()}
            if isinstance(v, list):
                return [passer(x, cle) for x in v]
            if isinstance(v, str) and cle in JSONLD and lettres(v):
                return self.traduire(v)
            if isinstance(v, str):  # le fil d'Ariane suit la langue, l'image aussi
                return francaises.get(v, v) if cle == "item" else dans_la_langue(v, self.langue)
            return v
        return "\n" + json.dumps(passer(donnees), ensure_ascii=False, indent=1) + "\n"

    def rendre(self, n) -> str:
        if isinstance(n, Brut):
            return n.source
        if isinstance(n, Texte):
            return self.unite(n.source)
        if "data-fr" in n.attrs:
            return ""
        if "data-version-produit" in n.attrs or n.attrs.get("translate") == "no":
            return n.source
        if "data-autre-langue" in n.attrs:  # « en/demo.html » → « /demo.html » ; « en/ », « /en/ » → « / »
            retour = "/" + n.attrs["href"].split(f"{self.langue}/", 1)[-1]
            o = poser(poser(poser(n.ouvrante, "href", retour), "lang", LANGUE_SOURCE), "hreflang", LANGUE_SOURCE)
            return o + NOM_DE_LA_SOURCE + n.fermante
        if n.balise == "script" and n.attrs.get("type") == "application/ld+json":
            contenu = self.jsonld(n.interieur)
        elif n.balise in SOURDS or n.balise == "code":
            contenu = n.interieur
        elif mixte(n):
            blocs = sorted({b for b in re.findall(r"<([a-z0-9]+)", n.interieur) if b in BLOCS})
            if blocs:
                self.ecarts.append(f"BLOC     {self.nom} : <{n.balise}> mêle du texte et des blocs {blocs} — l'envelopper dans un élément")
            contenu = self.unite(n.interieur, fragment=True)
        else:
            contenu = "".join(self.rendre(e) for e in n.enfants)
        return self.ouvrante(n) + contenu + n.fermante

    def page(self, source: str) -> str:
        rendu = "".join(self.rendre(e) for e in lire_page(source).enfants)
        rendu = BALISE.sub(lambda b: b[0] if "data-autre-langue" in b[0] else  # son retour est déjà posé
                           adresses(b[0], self.langue), rendu)
        avis = (f"<!-- Générée par scripts/pages-anglaises.py depuis site/{self.nom} et "
                f"traductions/{self.langue}.json : ne pas la modifier à la main. -->\n")
        coupe = rendu.find("<html")
        if coupe < 0:
            raise Illisible("page sans <html>")
        rendu = rendu[:coupe] + avis + rendu[coupe:]
        restes = [s for s in propres_a_la_langue(self.langue) if s in rendu]
        if restes:
            self.ecarts.append(f"PROPRE   {self.nom} : {', '.join(restes)} est propre au français (pages_du_site.propres_a_la_langue)")
        if seules := sans_avis_de_foi(rendu, self.textes.get(AVIS_FRANCAIS, AVIS_FRANCAIS)):
            self.ecarts.append(f"FOI      {self.nom} : renvoie à {', '.join(seules)} sans l'avis visible que le français fait foi")
        if perime := PERIME[self.langue].search(sans_balises(rendu)):
            self.ecarts.append(f"PERIME   {self.nom} : « {perime[0]} » (l'application et sa démo sont aussi en anglais)")
        return rendu


def lire_catalogue(chemin: Path) -> dict:
    try:
        c = json.loads(chemin.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise Illisible(f"{chemin.name} illisible ({e})")
    if not (isinstance(c, dict) and isinstance(c.get("textes"), dict) and isinstance(c.get("identiques"), list)
            and all(isinstance(x, str) for x in [*c["textes"], *c["textes"].values(), *c["identiques"]])):
        raise Illisible(f"{chemin.name} : attendu {{\"identiques\": [texte…], \"textes\": {{français: traduction}}}}")
    return c


def generer(site: Path, traductions: Path):
    """({chemin: page attendue}, manquantes par langue, écarts). Lève Illisible."""
    pages, manquantes, ecarts = {}, {}, drapeaux(site)
    for langue in TRADUCTIONS:
        catalogue = lire_catalogue(traductions / f"{langue}.json")
        employees, manquantes[langue] = set(), []
        for nom in (*PAGES_TRADUITES, *PAGES_D_ERREUR):
            try:
                source = (site / nom).read_text(encoding="utf-8")
            except OSError as e:
                raise Illisible(f"site/{nom} illisible ({e})")
            t = Traduction(nom, langue, catalogue, site)
            try:
                pages[site / langue / nom] = t.page(source)
            except Illisible as e:
                raise Illisible(f"site/{nom} : {e}")
            employees |= t.employees
            manquantes[langue] += [m for m in t.manquantes if m not in manquantes[langue]]
            ecarts += t.ecarts
        ecarts += [f"SANS     {langue}.json : aucune traduction de « {m[:90]} »" for m in manquantes[langue]]
        ecarts += [f"ORPHELINE {langue}.json : « {c[:90]} » n'est plus dans aucune page"
                   for c in [*catalogue["textes"], *catalogue["identiques"]] if c not in employees]
        ecarts += [f"DOUBLE   {langue}.json : « {c[:90]} » est à la fois identique et traduite"
                   for c in catalogue["identiques"] if c in catalogue["textes"]]
    return pages, manquantes, ecarts


def principal(site: Path, traductions: Path, ecrire: bool = False, manquantes: bool = False) -> int:
    try:
        pages, sans, ecarts = generer(site, traductions)
        sitemap = site / "sitemap.xml"
        carte = sitemap.read_text(encoding="utf-8") if ecrire else ""
    except (Illisible, OSError) as e:
        print(f"INCONNU : {e} — rien n'a été comparé")
        return INCONNU
    if manquantes:
        print(json.dumps({langue: {m: "" for m in liste} for langue, liste in sans.items()}, ensure_ascii=False, indent=1))
        return ECART if any(sans.values()) else OK
    actuelles = {p: p.read_text(encoding="utf-8") if p.is_file() else None for p in pages}
    perimees = [p for p, attendue in pages.items() if actuelles[p] != attendue]
    if ecrire and not ecarts:  # tout ou rien : une page à moitié traduite ne s'écrit pas
        jour = datetime.now(ZoneInfo("Europe/Paris")).strftime("%Y-%m-%d")
        try:
            for p in (p for p in perimees if not page_d_erreur(p.relative_to(site).as_posix())):  # hors du sitemap
                carte = avancer_lastmod(carte, adresse(p.relative_to(site).as_posix()), jour)
        except Illisible as e:
            print(f"INCONNU : {e} — rien n'a été écrit")
            return INCONNU
        for p in perimees:
            p.parent.mkdir(exist_ok=True)
            p.write_text(pages[p], encoding="utf-8", newline="\n")
            print(f"pages-anglaises : {p.relative_to(site)} réécrite" + ("" if page_d_erreur(p.relative_to(site).as_posix()) else f" (lastmod au {jour})"))
        if perimees:
            sitemap.write_text(carte, encoding="utf-8", newline="\n")
        print("pages-anglaises : OK" if perimees else "pages-anglaises : déjà à jour")
        return OK
    ecarts += [f"{'ABSENTE ' if actuelles[p] is None else 'DIVERGE '} site/{p.relative_to(site)} n'est pas ce que donne la génération"
               for p in perimees]
    for e in ecarts:
        print(e)
    if ecarts:
        print(f"pages-anglaises : {len(ecarts)} écart(s) → traduire dans traductions/, puis  python3 scripts/pages-anglaises.py --ecrire")
        return ECART
    print(f"pages-anglaises : OK ({len(pages)} pages)")
    return OK


def selftest() -> int:
    echecs = 0
    tete = '<!doctype html>\n<!-- SPDX -->\n<html lang="fr"><head><title>Titre</title>{tete}</head><body>{corps}</body></html>\n'
    textes = {"Titre": "Title", "Bonjour": "Hello"}

    def rendu(corps, plus=None, tete_plus="", identiques=()):
        t = Traduction("demo.html", "en", {"textes": {**textes, **(plus or {})}, "identiques": list(identiques)})
        try:
            return t.page(tete.format(tete=tete_plus, corps="<p>Bonjour</p>" + corps)), t
        except Illisible:
            return None, t

    def cas(libelle, corps, attendu, plus=None, codes=(), **options):
        nonlocal echecs
        page, t = rendu(corps, plus, **options)
        obtenu = sorted({e.split()[0] for e in t.ecarts} | ({"SANS"} if t.manquantes else set()) | ({"INCONNU"} if page is None else set()))
        ok = obtenu == sorted(codes) and (page is None or attendu in page)
        echecs += not ok
        print(f"  {'ok    ' if ok else 'ÉCHEC '}  {libelle} → {obtenu or 'conforme'}")
        if not ok and page:
            print("          " + page.replace("\n", "\n          "))

    cas("texte simple, langue et avis de génération", "", '<html lang="en"><head><title>Title</title></head><body><p>Hello</p>')
    cas("espaces autour du texte gardés", "<p>\n  Un\n</p>", "<p>\n  One\n</p>", {"Un": "One"})
    cas("phrase à balises : une seule unité", '<p>Voir <a href="demo.html">la démo</a>.</p>', '<p>See <a href="demo.html">the demo</a>.</p>',
        {'Voir <a href="demo.html">la démo</a>.': 'See <a href="demo.html">the demo</a>.'})
    cas("enfant sans texte : le texte reste une unité", "<p><svg><path d=\"M1\"/></svg>Un<span>*</span></p>", '</svg>One<span>*</span></p>', {"Un": "One"})
    cas("attribut lu, attribut non lu", '<img src="a.jpg?v=1" alt="Un" class="Un">', '<img src="/a.jpg?v=1" alt="One" class="Un">', {"Un": "One"})
    cas("méta traduite, adresses et image de la langue",
        "", f'<meta name="description" content="One"><link rel="canonical" href="{ORIGINE}en/demo.html"><meta property="og:locale" content="en_GB"><meta property="og:image" content="{ORIGINE}partage-en.png">',
        {"Un": "One"}, tete_plus=f'<meta name="description" content="Un"><link rel="canonical" href="{ORIGINE}demo.html"><meta property="og:locale" content="fr_FR"><meta property="og:image" content="{ORIGINE}partage.png">')
    cas("JSON-LD : chaînes traduites, fil d'Ariane et image dans la langue", "", f'"name": "One",\n "item": "{ORIGINE}en/demo.html",\n "url": "{ORIGINE}",\n "image": "{ORIGINE}partage-en.png"',
        {"Un": "One"}, tete_plus=f'<script type="application/ld+json">{{"name": "Un", "item": "{ORIGINE}demo.html", "url": "{ORIGINE}", "image": "{ORIGINE}partage.png"}}</script>')
    cas("vitrine App Store de la langue ; ce que le rendu garde du français → PROPRE", '<a href="https://apps.apple.com/fr/app/x">a</a><i data-x="/partage.png"></i>',
        '<a href="https://apps.apple.com/gb/app/x">a</a>', identiques=["a"], codes=["PROPRE"])
    cas("JSON-LD illisible → INCONNU", "", "", codes=["INCONNU"], tete_plus='<script type="application/ld+json">{"name":</script>')
    cas("liens : page traduite gardée, le reste depuis la racine",
        '<a href="./">a</a><a href="demo.html#x">a</a><a href="mentions-legales.html">a</a><a href="#x">a</a><a href="https://x.example/">a</a><a href="/y.html">a</a>',
        '<a href="./">a</a><a href="demo.html#x">a</a><a href="/mentions-legales.html">a</a><a href="#x">a</a><a href="https://x.example/">a</a><a href="/y.html">a</a>',
        identiques=["a"], codes=["FOI"])  # sans l'avis : FOI (coprofirst-site#223)
    for marque, codes in (("data-traduction ", ()), ("", ("FOI",))): cas(f"avis de foi, <p {marque}hidden> → {codes or 'montré traduit'}",
        f'<a href="mentions-legales.html">a</a><p {marque}class="x hidden y" hidden>{AVIS_FRANCAIS}</p>', '<p data-traduction class="x hidden y">Avis.</p>' if marque else "", {AVIS_FRANCAIS: "Avis."}, codes, identiques=["a"])
    cas("srcset : chaque candidat depuis la racine", '<img src="c/a.jpg" srcset="c/a-1x.jpg?v=1 1x, c/a.jpg 2x">',
        '<img src="/c/a.jpg" srcset="/c/a-1x.jpg?v=1 1x, /c/a.jpg 2x">')
    cas("élément réservé au français", '<section data-fr><p>Avis</p></section><i>fin</i>', "</p><i>fin</i>", identiques=["fin"])
    cas("lien de langue retourné (page)", '<a data-autre-langue href="en/demo.html" lang="en" hreflang="en">English</a>',
        '<a data-autre-langue href="/demo.html" lang="fr" hreflang="fr">Français</a>')
    cas("lien de langue retourné (accueil, pied)", '<a data-autre-langue href="/en/" lang="en" hreflang="en">English</a>',
        '<a data-autre-langue href="/" lang="fr" hreflang="fr">Français</a>')
    cas("version, code et translate=no recopiés", '<ul><li data-version-produit><a href="x"><b>Version 1.0.0</b> · 01/01/2026</a></li></ul><code>Un</code><b translate="no">Un</b>',
        '<li data-version-produit><a href="/x"><b>Version 1.0.0</b> · 01/01/2026</a></li></ul><code>Un</code><b translate="no">Un</b>')
    cas("unité identique", "<b>CoproFirst</b>", "<b>CoproFirst</b>", identiques=["CoproFirst"])
    cas("unité sans traduction → SANS", "<p>Nouveau</p>", "<p>Nouveau</p>", codes=["SANS"])
    cas("nombre changé → NOMBRE", "<p>5 comptes</p>", "", {"5 comptes": "6 accounts"}, codes=["NOMBRE"])
    cas("nombre gardé, ordinal compris", "<p>3ᵉ, 2 ou 10</p>", "<p>3rd, 2 or 10</p>", {"3ᵉ, 2 ou 10": "3rd, 2 or 10"})
    cas("balise dans un texte simple → BALISE", "<p>Un</p>", "", {"Un": 'One <a href="https://x.example/">x</a>'}, codes=["BALISE"])
    cas("lien ajouté à une phrase → BALISE", "<p>Un <b>deux</b></p>", "", {"Un <b>deux</b>": 'One <b>two</b><script src="x.js"></script>'}, codes=["BALISE"])
    cas("adresse changée dans une phrase → BALISE", '<p>Un <a href="a.html">a</a></p>', "", {'Un <a href="a.html">a</a>': 'One <a href="https://x.example/">a</a>'}, codes=["BALISE"])
    cas("balises déplacées dans la phrase : admis", "<p><b>Un</b> puis <i>deux</i></p>", "<p><i>Two</i> then <b>one</b></p>",
        {"<b>Un</b> puis <i>deux</i>": "<i>Two</i> then <b>one</b>"})
    cas("mot français cité, marqué dans un texte", "<p>Un</p>", '<p>One (<span lang="fr">un</span>)</p>', {"Un": 'One (<span lang="fr">un</span>)'})
    cas("mot cité marqué dans une phrase à balises", "<p>Un <b>deux</b></p>", '<p>One <b>two</b> (<span lang="fr">deux</span>)</p>',
        {"Un <b>deux</b>": 'One <b>two</b> (<span lang="fr">deux</span>)'})
    cas("span d'une autre sorte, ou qui enveloppe une balise → BALISE", "<p>Un</p><p>Deux</p>", "",
        {"Un": 'One <span lang="fr" onclick="x()">un</span>', "Deux": '<span lang="fr"><a href="https://x.example/">two</a></span>'}, codes=["BALISE"])
    cas("mot anglais marqué dans la source : la traduction lève la marque", '<p>Le <span lang="en">Data Layer</span> de <b>x</b></p>',
        "<p>The Data Layer of <b>x</b></p>", {'Le <span lang="en">Data Layer</span> de <b>x</b>': "The Data Layer of <b>x</b>"})
    cas("mot français cité sans sa langue → LANGUE", "<p>Un</p>", "", {"Un": "One (résidence) ✨ “x”"}, codes=["LANGUE"])
    cas("mot cité marqué dans un attribut → BALISE", '<img alt="Un">', "", {"Un": 'One (<span lang="fr">un</span>)'}, codes=["BALISE"])
    cas("guillemet dans un attribut traduit → BALISE", '<img alt="Un">', "", {"Un": 'One" onload="x'}, codes=["BALISE"])
    cas("texte mêlé à des blocs → BLOC", "<div>Un<p>deux</p></div>", "", {"Un<p>deux</p>": "One<p>two</p>"}, codes=["BLOC"])
    for dit in ("The demo, like the application, is in French.", "Open to all — in French, like the app."): cas(f"« {dit} » → PERIME", "", "", {"Bonjour": dit}, codes=["PERIME"])
    cas("un guide en français, lui, peut le dire", "", "Read the guide (in French).", {"Bonjour": "Read the guide (in French)."})
    cas("balise non fermée → INCONNU", "<p>Un", "", {"Un": "One"}, codes=["INCONNU"])

    # De bout en bout : --ecrire, puis le contrôle ; une phrase retouchée, une traduction orpheline, un fichier retouché.
    with tempfile.TemporaryDirectory() as d:
        site, trad = Path(d, "site"), Path(d, "traductions")
        site.mkdir()
        trad.mkdir()
        for nom in (*PAGES_TRADUITES, *PAGES_D_ERREUR):
            (site / nom).write_text(tete.format(tete="", corps="<p>Bonjour</p>"), encoding="utf-8")
        carte = "".join(f"<url><loc>{adresse(f'en/{n}')}</loc><lastmod>2026-01-01</lastmod></url>" for n in PAGES_TRADUITES)
        (site / "sitemap.xml").write_text(carte, encoding="utf-8")
        for x in (LANGUE_SOURCE, *TRADUCTIONS):
            (site / f"drapeau-{x}.svg").write_text("<svg/>", encoding="utf-8")
        (site / "commun.css").write_text("".join(DESSIN.format(x) for x in (LANGUE_SOURCE, *TRADUCTIONS)), encoding="utf-8")
        catalogue = lambda t: (trad / "en.json").write_text(json.dumps({"identiques": [], "textes": t}), encoding="utf-8")  # noqa: E731

        def bout(libelle, attendu, **options):
            nonlocal echecs
            obtenu = principal(site, trad, **options)
            echecs += obtenu != attendu
            print(f"  {'ok    ' if obtenu == attendu else 'ÉCHEC '}  {libelle} → {obtenu}, attendu {attendu}")

        bout("sans catalogue → INCONNU", INCONNU)
        catalogue(textes)
        bout("pages jamais écrites → écart", ECART)
        bout("--ecrire", OK, ecrire=True)
        ok = "2026-01-01" not in (site / "sitemap.xml").read_text(encoding="utf-8") and (site / "en" / "index.html").is_file()
        echecs += not ok
        print(f"  {'ok    ' if ok else 'ÉCHEC '}  les pages sont écrites, leur lastmod avancé")
        bout("puis le contrôle passe", OK)
        (site / "drapeau-en.svg").rename(site / "ailleurs.svg")
        bout("langue sans drapeau → écart (DRAPEAU)", ECART)
        (site / "ailleurs.svg").rename(site / "drapeau-en.svg")
        feuille = (site / "commun.css").read_text(encoding="utf-8")
        (site / "commun.css").write_text(feuille.replace("drapeau-fr.svg", "autre.svg"), encoding="utf-8")
        bout("feuille qui ne dessine plus une langue → écart (DRAPEAU)", ECART)
        (site / "commun.css").unlink()
        bout("feuille absente → INCONNU, jamais OK", INCONNU)
        (site / "commun.css").write_text(feuille, encoding="utf-8")
        # Une image nommée pour le français cède la place à celle de la langue (coprofirst-site#203).
        (site / "b-fr.svg").write_text('<svg width="126.5" height="40"></svg>', encoding="utf-8")
        (site / "b-en.svg").write_text('<svg id="x" xmlns="http://www.w3.org/2000/svg" width="119.66" height="40" viewBox="0 0 1 1"></svg>', encoding="utf-8")
        image = tete.format(tete="", corps='<p>Bonjour</p><img src="b-fr.svg" width="126" height="40" alt="Titre"><img src="autre.svg">'
                            '<img src="/b-fr.svg"><img src="https://x.example/b-fr.svg">')
        (site / "demo.html").write_text(image, encoding="utf-8")
        bout("image de la langue : --ecrire", OK, ecrire=True)
        ok = ('<img src="/b-en.svg" width="120" height="40" alt="Title"><img src="/autre.svg"><img src="/b-en.svg"><img src="https://x.example/b-fr.svg">'
              in (site / "en" / "demo.html").read_text(encoding="utf-8"))
        echecs += not ok
        print(f"  {'ok    ' if ok else 'ÉCHEC '}  l'image anglaise, à ses dimensions, adresse absolue comprise ; sans langue ou d'un autre site : gardée")
        (site / "demo.html").write_text(tete.format(tete="", corps='<p>Bonjour</p><img src="b-fr.svg?v=1">'), encoding="utf-8")
        bout("image du français à adresse signée → écart (IMAGE), pas un silence", ECART)
        (site / "demo.html").write_text(image, encoding="utf-8")
        (site / "b-en.svg").unlink()
        bout("image de la langue absente → écart (IMAGE)", ECART)
        (site / "demo.html").write_text(tete.format(tete="", corps="<p>Bonjour</p>"), encoding="utf-8")
        bout("retour à la page sans image", OK, ecrire=True)
        (site / "en" / "demo.html").write_text("retouchée à la main", encoding="utf-8")
        bout("page anglaise retouchée à la main → écart", ECART)
        bout("--ecrire la rétablit", OK, ecrire=True)
        (site / "demo.html").write_text(tete.format(tete="", corps="<p>Bonjour</p><p>Phrase retouchée</p>"), encoding="utf-8")
        bout("phrase française retouchée → écart", ECART)
        bout("--ecrire refuse une page à moitié traduite", ECART, ecrire=True)
        catalogue({**textes, "Phrase retouchée": "Edited sentence", "Vieille phrase": "Old sentence"})
        bout("traduction orpheline → écart", ECART)
        (site / "demo.html").unlink()
        bout("page française absente → INCONNU, jamais OK", INCONNU)
    print("selftest : OK" if echecs == 0 else f"selftest : {echecs} ÉCHEC(S)")
    return ECART if echecs else OK


if __name__ == "__main__":
    for flux in (sys.stdout, sys.stderr):
        flux.reconfigure(encoding="utf-8")
    parseur = argparse.ArgumentParser(description="Les pages traduites sont-elles celles que donne la génération ?")
    for option in ("--selftest", "--ecrire", "--manquantes"):
        parseur.add_argument(option, action="store_true")
    options = parseur.parse_args()
    sys.exit(selftest() if options.selftest else
             principal(RACINE / "site", RACINE / "traductions", ecrire=options.ecrire, manquantes=options.manquantes))
