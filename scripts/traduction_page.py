#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# traduction_page.py — UNE page française rendue dans une autre langue : ses unités, leur
# traduction et leurs écarts. Module de pages-anglaises.py, qui en décrit les règles et en
# prouve le comportement par son selftest ; séparé pour que le générateur reste sous 500
# lignes (coprofirst-site#223). Il ne lit ni catalogue ni page : il reçoit l'un et l'autre.
import html
import json
import re
from pathlib import Path

from arbre_html import Brut, Element, Texte, lire_page
from lecture_distante import Illisible
from pages_du_site import (AVIS_DE_TRADUCTION, IMAGES_DE_PARTAGE, LANGUE_SOURCE, ORIGINE, PAGES_TRADUITES, TRADUCTIONS,
                           adresse, adresses, dans_la_langue, propres_a_la_langue, sans_avis_de_foi)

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
        if sans_avis_de_foi(self.nom, rendu, self.textes.get(AVIS_DE_TRADUCTION, AVIS_DE_TRADUCTION)):
            self.ecarts.append(f"FOI      {self.nom} : page juridique traduite sans l'avis visible que le français fait foi")
        if perime := PERIME[self.langue].search(sans_balises(rendu)):
            self.ecarts.append(f"PERIME   {self.nom} : « {perime[0]} » (l'application et sa démo sont aussi en anglais)")
        return rendu
