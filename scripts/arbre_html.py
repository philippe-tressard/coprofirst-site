#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# arbre_html.py — une page HTML en arbre, chaque nœud gardant sa SOURCE telle qu'elle
# est écrite : relue, la page se réécrit à l'octet. Module de pages-anglaises.py (qui en
# prouve le comportement par son selftest), séparé pour que le générateur reste sous
# 500 lignes (coprofirst-site#201).
#
# lire_page(source) rend la racine, ou lève Illisible si la page ne se relit pas à
# l'identique (balise non fermée, entité sans « ; ») : on ne transforme pas une page
# qu'on ne sait pas rendre telle quelle.
import re
from html.parser import HTMLParser

from lecture_distante import Illisible

VIDES = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
ATTR = re.compile(r'\s([^\s=<>"\'/]+)(?:="([^"]*)")?')


class Texte:
    def __init__(self, source):
        self.source = source


class Brut(Texte):  # commentaire ou déclaration
    pass


class Element:
    def __init__(self, balise, ouvrante):
        self.balise, self.ouvrante, self.enfants, self.fermante = balise, ouvrante, [], ""
        self.attrs = {m[1]: m[2] or "" for m in ATTR.finditer(ouvrante)}

    @property
    def interieur(self):
        return "".join(e.source for e in self.enfants)

    @property
    def source(self):
        return self.ouvrante + self.interieur + self.fermante


class Arbre(HTMLParser):
    """La page en arbre, chaque nœud gardant sa source : relue, elle se réécrit à l'octet."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.racine = Element("", "")
        self.pile = [self.racine]

    def _texte(self, source):
        freres = self.pile[-1].enfants
        if freres and type(freres[-1]) is Texte:
            freres[-1].source += source
        else:
            freres.append(Texte(source))

    def handle_starttag(self, balise, attrs):
        e = Element(balise, self.get_starttag_text())
        self.pile[-1].enfants.append(e)
        if balise not in VIDES:
            self.pile.append(e)

    def handle_startendtag(self, balise, attrs):
        self.pile[-1].enfants.append(Element(balise, self.get_starttag_text()))

    def handle_endtag(self, balise):
        if self.pile[-1].balise != balise:
            raise Illisible(f"</{balise}> ferme <{self.pile[-1].balise}>")
        self.pile.pop().fermante = f"</{balise}>"

    def handle_data(self, donnees):
        self._texte(donnees)

    def handle_entityref(self, nom):
        self._texte(f"&{nom};")

    def handle_charref(self, nom):
        self._texte(f"&#{nom};")

    def handle_comment(self, donnees):
        self.pile[-1].enfants.append(Brut(f"<!--{donnees}-->"))

    def handle_decl(self, decl):
        self.pile[-1].enfants.append(Brut(f"<!{decl}>"))


def lire_page(source: str) -> Element:
    arbre = Arbre()
    arbre.feed(source)
    arbre.close()
    if len(arbre.pile) != 1 or arbre.racine.source != source:
        raise Illisible("la page ne se relit pas à l'identique (balise non fermée, entité sans « ; »)")
    return arbre.racine
