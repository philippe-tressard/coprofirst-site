#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# lieux_pages.py — le texte d'un lieu d'une page, tel qu'un lecteur le lit : une section
# (aria-labelledby), un élément de l'accueil (« contenu:<id> », son data-contenu) ou la
# page entière. Module de verifier-faits-produit.py et de verifier-llms.py, qui lisent
# les mêmes lieux (coprofirst-site#257) ; leurs selftests en prouvent le comportement.
import html
import re

from lecture_distante import Illisible


def normaliser(texte: str) -> str:
    """Le texte lu comme un lecteur le lit : entités résolues, espaces insécables et
    retours à la ligne ramenés à une espace."""
    return re.sub(r"\s+", " ", html.unescape(texte).replace("\xa0", " "))


def section(page: str, lieu: str, nom_page: str) -> str:
    """Le texte du lieu : une section (aria-labelledby), un élément « contenu:<id> »
    (data-contenu, jusqu'à la fermeture de sa balise), ou la page entière si vide."""
    if not lieu:
        return normaliser(re.sub(r"<[^>]+>", "", page))
    if lieu.startswith("contenu:"):
        ident = re.escape(lieu.removeprefix("contenu:"))
        bloc = re.search(rf'<(\w+)[^>]*\bdata-contenu="{ident}"[^>]*>(.*?)</\1>', page, re.S)
        texte = bloc.group(2) if bloc else None
    else:
        bloc = re.search(rf'<section aria-labelledby="{re.escape(lieu)}">(.*?)</section>', page, re.S)
        texte = bloc.group(1) if bloc else None
    if texte is None:
        raise Illisible(f"{nom_page} : {lieu} introuvable")
    return normaliser(re.sub(r"<[^>]+>", "", texte))
