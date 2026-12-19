#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# verifier-app-ios.py — ce que site/confidentialite.html dit de l'application
# iPhone (section #t-application, coprofirst-site#43) est-il encore vrai ?
#
# Depuis coprofirst-site#110, la section est commune à l'iPhone et à Android, écarts
# déclarés : verifier-app-android.py la confronte à l'autre app, et ce qui leur est
# commun (section, mots, tiers, permissions, selftest) vit dans section_apps.py.
#
# La page est l'adresse de confidentialité que cite la fiche App Store. Deux de ses
# affirmations se lisent dans le dépôt de l'app (philippe-tressard/coprofirst-ios,
# public, à sa dernière étiquette publiée vX.Y.Z — l'app que les gens ont, pas la branche main,
# coprofirst-site#296) et deviendraient fausses sans que rien d'autre ne le dise :
#
#   1. « aucun code d'un tiers autre qu'Apple » : chaque paquet de la section
#      « Embarquées dans l'application » de DEPENDANCES.md est un apple/…, ou un
#      tiers DÉCLARÉ dans TIERS_ADMIS — et alors la section le nomme, avec ses
#      licences, qui sont exactement celles de DEPENDANCES.md. Un tiers non déclaré
#      est un écart tant que la page ne le décrit pas ; un tiers déclaré qui n'est
#      plus embarqué aussi (une exception qui ne sert plus se retire) ;
#   2. les permissions de l'iPhone qu'elle demande : les clés NS…UsageDescription de
#      project.yml sont EXACTEMENT celles de PERMISSIONS, et la section nomme chacune.
#      Une permission ajoutée (localisation, contacts, photos…) est un écart tant
#      que la page ne la décrit pas ; une permission retirée aussi, pour que la
#      page et cette liste ne gardent pas une ligne qui ne sert plus ;
#   3. la durée de la consultation hors ligne : la section dit « N jours », N étant
#      `LectureGardee.joursMax` de HorsLigne.swift (coprofirst-site#92). Le
#      chiffre se lit dans le code, il n'est pas recopié ici ;
#   4. les appareils : chaque plateforme de project.yml autre que l'iPhone (watchOS,
#      tvOS) est nommée par la section (« Apple Watch », « Apple TV ») ; et la
#      liaison iPhone ↔ Apple Watch : tant que `LiaisonMontre.active` (MessageLiaison.swift)
#      est éteint, le bloc « Apple Watch » dit « pas encore en service » ; allumé, il ne le
#      dit plus — comme Wear OS côté Android (coprofirst-site#124) ;
#   5. les appareils que montre l'accueil (site/index.html, la liste `.appareils` de la
#      tuile « telephone ») : « iPhone » toujours, « iPad » si une TARGETED_DEVICE_FAMILY
#      de project.yml contient 2, « Apple Watch » si l'app a une cible watchOS ;
#      « iPhone Duo », un iPhone, est admis sans plus ; « Apple TV », admise s'il y a une
#      cible tvOS, n'est jamais exigée : construite n'est pas publiée (la 1.2 est sortie
#      sans elle, coprofirst-ios#427), et ce qui est publié ne se lit que dans App Store
#      Connect — elle est nommée depuis sa publication en 1.3 (coprofirst-ios#320), et la
#      retirer de l'accueil se déciderait ici, à la main, comme l'ajouter. Tout autre nom
#      est un écart tant qu'il n'est pas déclaré dans APPAREILS_ACCUEIL.
#
# « project.yml » s'entend avec les fichiers qu'il inclut (`include:` de XcodeGen), tous,
# conditionnels compris : les cibles de l'Apple Watch vivent dans project-montre.yml depuis
# coprofirst-ios#688 (coprofirst-site#293). Une inclusion illisible, imbriquée ou hors du
# dossier du projet rend INCONNU (projet_entier).
#
# Ce qu'il ne couvre pas (standards/04 §12) : les notifications push, qui ont leur
# section #t-notifications, décrite par la spécification de CoproFirst
# (specs/architecture/notifications-push.md §5, §11, §12) et dont le texte fixe et la
# durée se relisent par verifier-faits-produit.py ; le comportement du code au-delà de ces deux déclarations —
# qu'un tiers admis ne soit que des dessins, sans code ni connexion, se relit dans le
# dépôt de l'app (REUSE.toml, le catalogue d'images) avant de l'ajouter à TIERS_ADMIS ;
# le reste de ce que l'app garde sur l'iPhone, tenu ligne à ligne par la fiche de
# coprofirst-ios (confidentialite.md §3, verifier-confidentialite.py) : le recopier ici
# en ferait une seconde liste.
#
# En CI seulement, à chaque poussée et chaque jour (.github/workflows/comptes-demo.yml) :
# la dérive naît dans l'autre dépôt, comme pour verifier-comptes-demo.py.
#
# Verdicts (standards/04 §1) : 0 = conforme, 1 = écart, 2 = INCONNU — source
# injoignable, section ou clés introuvables (forme changée). Jamais un vert faute
# d'avoir pu lire.
#
# Usage : python3 scripts/verifier-app-ios.py
#         python3 scripts/verifier-app-ios.py --dependances X --projet Y --page Z --lecture W --liaison V --accueil A
#         python3 scripts/verifier-app-ios.py --selftest
import argparse
import html
import re
import sys
from pathlib import Path

from lecture_distante import Illisible, lire
from section_apps import (ECART, INCONNU, OK, PAGE, RACINE, completer, conclure, ecarts_de_liaison, ecarts_des_permissions,
                          ecarts_des_tiers, nomme, rejouer, section_application)

DEPOT = "philippe-tressard/coprofirst-ios"
# Chaque source, lue dans DEPOT à sa dernière étiquette publiée (section_apps.completer).
CHEMINS = {
    "dependances": "DEPENDANCES.md",
    "projet": "project.yml",
    "lecture": "CoproFirst/Session/LectureGardee/HorsLigne.swift",
    "liaison": "CoproFirst/Fonctions/Notifications/Montre/MessageLiaison.swift",
}

# Chaque permission que l'app demande, et le mot qui la nomme dans la section.
PERMISSIONS = {
    "NSCameraUsageDescription": "caméra",  # QR code de la fiche d'arrivée (05/11/2026)
    "NSFaceIDUsageDescription": "Face ID",  # session gardée au Trousseau (05/11/2026)
}

# Ce que l'app embarque qui ne vient pas d'Apple : son nom (le premier mot de la
# colonne Paquet) et ses licences. La section doit nommer l'un et les autres.
TIERS_ADMIS = {
    # Pictogrammes du fil d'activité : 14 dessins (SVG d'un catalogue d'images, tracés
    # repris du site de CoproFirst), ni code ni connexion ; licences affichées dans
    # l'app, Plus › À propos › Composants tiers (relu dans coprofirst-ios le 11/11/2026).
    "Lucide": {"ISC", "MIT"},
}

# Chaque plateforme de project.yml autre que l'iPhone, et le mot du <h3> qui la décrit.
APPAREILS = {"watchOS": "Apple Watch", "tvOS": "Apple TV"}

# Les noms admis dans la liste des appareils de l'accueil (point 5 de l'en-tête).
ACCUEIL = RACINE / "site" / "index.html"
APPAREILS_ACCUEIL = {"iPhone", "iPhone Duo", "iPad", "Apple Watch", "Apple TV"}


def licences(cellule: str) -> set[str]:
    """« ISC, MIT (part issue de Feather) » → {ISC, MIT} : parenthèses ôtées."""
    return {l.strip() for l in re.split(r",|\bet\b|\bAND\b", re.sub(r"\([^)]*\)", "", cellule)) if l.strip()}


def paquets_embarques(texte: str) -> list[tuple[str, str]]:
    """Le tableau « Embarquées dans l'application » : (paquet, cellule Licence)."""
    bloc = re.search(r"^## Embarquées dans l'application\n(.*?)(?=^## |\Z)", texte, re.M | re.S)
    if not bloc:
        raise Illisible("DEPENDANCES.md : section « Embarquées dans l'application » introuvable")
    lignes = [l for l in bloc.group(1).splitlines() if l.startswith("|")]
    cellules = [[c.strip() for c in l.split("|")[1:-1]] for l in lignes]
    if len(cellules) < 3:  # en-tête, séparateur, au moins un paquet
        raise Illisible("DEPENDANCES.md : tableau des paquets embarqués vide ou illisible")
    if "Licence" not in cellules[0]:
        raise Illisible("DEPENDANCES.md : colonne « Licence » introuvable (forme changée ?)")
    rang = cellules[0].index("Licence")
    if any(len(c) <= rang for c in cellules[2:]):
        raise Illisible("DEPENDANCES.md : une ligne du tableau n'a pas de cellule Licence")
    return [(c[0], c[rang]) for c in cellules[2:]]


def tiers(paquets: list[tuple[str, str]]) -> list[tuple[str, set[str]]]:
    """Hors d'Apple : (premier mot du paquet, licences). La page dit « aucun code d'un
    tiers autre qu'Apple » : tout autre paquet est un écart tant qu'il n'est pas déclaré."""
    return [(p.split(" ", 1)[0], licences(c)) for p, c in paquets if not p.startswith("apple/")]


def permissions(texte: str) -> set[str]:
    cles = set(re.findall(r"^\s*(NS\w+UsageDescription)\s*:", texte, re.M))
    if not cles:
        raise Illisible("project.yml : aucune clé NS…UsageDescription (forme changée ?)")
    return cles


def jours_max(texte: str) -> int:
    """`static let joursMax = 7` → 7 : la durée de la lecture gardée hors ligne."""
    trouve = re.findall(r"^\s*static let joursMax\s*=\s*(\d+)\s*$", texte, re.M)
    if len(trouve) != 1:
        raise Illisible("HorsLigne.swift : `static let joursMax = N` introuvable ou en double (forme changée ?)")
    return int(trouve[0])


def inclusions(texte: str) -> list[str]:
    """Les fichiers du bloc `include:` de XcodeGen, `- path: x.yml` ou `- x.yml` ; chacun un nom
    nu, lu à côté de project.yml — jamais ailleurs, le chemin vient du dépôt de l'app."""
    bloc = re.search(r"^include:(.*)\n((?:[ #-].*\n|\n)*)", texte, re.M)
    if not bloc:
        return []
    if bloc.group(1).split("#", 1)[0].strip():
        raise Illisible("project.yml : « include: » écrit sur une ligne (forme changée ?)")
    elements = [e.split(" #", 1)[0] for e in re.findall(r"^ *- (.*)$", bloc.group(2), re.M)]
    noms = [m.group(1) for e in elements
            if (m := re.fullmatch(r"""(?:path:\s*)?["']?([\w-][\w.-]*\.ya?ml)["']?\s*""", e))]
    if not elements or len(noms) != len(elements):
        raise Illisible(f"project.yml : inclusion illisible ou hors du dossier du projet ({elements})")
    return noms


def projet_entier(projet: str) -> str:
    """project.yml suivi de TOUS les fichiers qu'il inclut (coprofirst-site#293), conditionnels
    compris : l'archive publiée les active. Les lectures de ce script sont des lignes, une
    concaténation suffit — le lecteur de l'iOS (scripts/projet_entier.py) fusionne les blocs,
    mais il vit dans un autre dépôt, sous une autre licence, et l'exécuter d'ici lancerait du
    code distant. Une inclusion illisible ou qui en inclut une autre : Illisible."""
    texte = lire(projet)
    dossier = projet.rsplit("/", 1)[0] if projet.startswith("https://") else str(Path(projet).parent)
    for nom in inclusions(texte):
        inclus = lire(f"{dossier}/{nom}")
        if re.search(r"^include:", inclus, re.M):
            raise Illisible(f"{nom} : inclusion imbriquée, que ce script ne lit pas")
        texte += "\n" + inclus
    return texte


def plateformes(texte: str) -> set[str]:
    return set(re.findall(r"^\s*platform:\s*(\w+)\s*$", texte, re.M))


def appareils_accueil(texte: str) -> list[str]:
    """Les noms de la liste `.appareils` de l'accueil, dans l'ordre."""
    bloc = re.search(r'<ul class="appareils"[^>]*>(.*?)</ul>', texte, re.S)
    if not bloc:
        raise Illisible("index.html : liste des appareils (ul.appareils) introuvable")
    noms = [html.unescape(re.sub(r"<[^>]+>", "", li)).replace("\xa0", " ").strip()
            for li in re.findall(r"<li>(.*?)</li>", bloc.group(1), re.S)]
    if not noms:
        raise Illisible("index.html : liste des appareils vide (forme changée ?)")
    return noms


def ecarts_de_l_accueil(noms: list[str], projet: str, cibles: set[str]) -> list[str]:
    familles = re.findall(r"TARGETED_DEVICE_FAMILY:\s*\"?([\d,]+)", projet)
    exiges = {"iPhone"} | ({"iPad"} if any("2" in f.split(",") for f in familles) else set()) \
        | ({"Apple Watch"} if "watchOS" in cibles else set())
    ecarts = [f"project.yml construit pour {n} : l'accueil (ul.appareils) ne le montre pas" for n in sorted(exiges - set(noms))]
    admis = exiges | ({"Apple TV"} if "tvOS" in cibles else set())  # admise, jamais exigée (point 5)
    ecarts += [f"l'accueil montre « {n} », que project.yml ne construit pas"
               for n in sorted({"iPad", "Apple Watch", "Apple TV"} & set(noms) - admis)]
    ecarts += [f"l'accueil montre « {n} », absent de APPAREILS_ACCUEIL (verifier-app-ios.py)" for n in noms if n not in APPAREILS_ACCUEIL]
    return ecarts


def liaison_active(texte: str) -> bool:
    trouve = re.findall(r"^\s*static let active = (true|false)\s*$", texte, re.M)
    if len(trouve) != 1:
        raise Illisible("MessageLiaison.swift : `static let active = …` introuvable ou en double (forme changée ?)")
    return trouve[0] == "true"


def verifier(dependances: str, projet: str, page: str, lecture: str, liaison: str,
             accueil: str = str(ACCUEIL)) -> tuple[int, list[str]]:
    try:
        paquets = paquets_embarques(lire(dependances))
        texte_projet = projet_entier(projet)
        cles = permissions(texte_projet)
        jours = jours_max(lire(lecture))
        active = liaison_active(lire(liaison))
        section = section_application(lire(page))
        noms = appareils_accueil(lire(accueil))
    except Illisible as e:
        return INCONNU, [str(e)]
    cibles = plateformes(texte_projet)
    ecarts = ecarts_des_tiers(tiers(paquets), TIERS_ADMIS, section, "TIERS_ADMIS (verifier-app-ios.py)")
    ecarts += ecarts_des_permissions(cles, PERMISSIONS, section)
    if not nomme(section, f"{jours} jours"):
        ecarts.append(f"la section #t-application ne dit pas « {jours} jours » : c'est la durée de la "
                      "lecture gardée hors ligne dans l'app (LectureGardee.joursMax, HorsLigne.swift)")
    ecarts += [f"project.yml construit pour {p} : la section #t-application ne nomme pas « {mot} »"
               for p, mot in APPAREILS.items() if p in cibles and not nomme(section, mot)]
    if "watchOS" in cibles:
        ecarts += ecarts_de_liaison(section, "Apple Watch", active, "LiaisonMontre.active")
    ecarts += [f"plateforme {p} de project.yml, absente de APPAREILS (verifier-app-ios.py) et de la page"
               for p in sorted(cibles - APPAREILS.keys() - {"iOS"})]
    ecarts += ecarts_de_l_accueil(noms, texte_projet, cibles)
    return (ECART if ecarts else OK), ecarts


def selftest() -> int:
    lucide = "| Lucide (tracés, via `icones-svg.json`) | plancher | ISC, MIT (part issue de Feather) |\n"
    deps = ("# Dépendances\n\n## Embarquées dans l'application\n\n| Paquet | Version | Licence |\n|---|---|---|\n"
            "| apple/swift-openapi-runtime | 1 | Apache-2.0 |\n| apple/swift-http-types | t | Apache-2.0 |\n"
            + lucide + "\n## Outils\n\n| Outil |\n|---|\n| mattpolzin/OpenAPIKit |\n")
    projet = ("    platform: iOS\n    TARGETED_DEVICE_FAMILY: \"1,2\"\n    info:\n      properties:\n        NSCameraUsageDescription: \"x\"\n"
              "        NSFaceIDUsageDescription: \"y\"\n    platform: watchOS\n    platform: tvOS\n")
    eteinte = "enum LiaisonMontre {\n    static let active = false\n}\n"
    accueil = ('<ul class="appareils" aria-label="x"><li><svg aria-hidden="true"><rect/></svg>iPhone</li>'
               '<li>iPhone Duo</li><li>iPad</li><li>Apple&nbsp;Watch</li></ul>')
    lecture = "enum LectureGardee {\n    static let joursMax = 7\n    static var dureeMax: TimeInterval { 1 }\n}\n"
    page = ('<section aria-labelledby="t-application"><li>La caméra</li><li>Face&nbsp;ID</li>'
            '<li>les pictogrammes de Lucide (licences ISC et MIT)</li><li>effacée au bout de 7&nbsp;jours</li>'
            '<h3>La montre Wear&nbsp;OS</h3><p>Ailleurs.</p><h3>L\'Apple&nbsp;Watch</h3><p>Lien&nbsp;: pas encore en service.</p>'
            '<p>L\'Apple&nbsp;TV n\'est pas publiée.</p></section>'
            '<section aria-labelledby="t-droits"></section>')
    sans_montre = projet.replace("    platform: watchOS\n", "")
    montre = "targets:\n  CoproFirstWatch:\n    platform: watchOS\n    TARGETED_DEVICE_FAMILY: \"4\"\n"

    def inclure(suite: str = "") -> str:
        return "name: CoproFirst\ninclude:\n  - path: project-montre.yml\n" + suite + "options:\n  o: 1\n" + sans_montre

    montre_incluse = {"project.yml": inclure(), "project-montre.yml": montre}
    cas = [
        ("conforme (un outil de build tiers ne compte pas)", deps, projet, page, OK),
        ("paquet tiers non déclaré", deps.replace("| apple/swift-http-types", "| firebase/firebase-ios-sdk"), projet, page, ECART),
        ("tiers admis que la page ne nomme pas", deps, projet, page.replace("de Lucide", "libres"), ECART),
        ("licence d'un tiers admis que la page ne nomme pas", deps, projet, page.replace(" et MIT", ""), ECART),
        ("licence d'un tiers admis changée dans l'app", deps.replace("ISC, MIT", "ISC, CC-BY-4.0"), projet, page, ECART),
        ("tiers admis qui n'est plus embarqué", deps.replace(lucide, ""), projet, page, ECART),
        ("un mot plus long ne nomme pas une licence", deps, projet, page.replace(" et MIT", " sans LIMITE"), ECART),
        ("colonne Licence absente", deps.replace("| Licence |", "| Droits |"), projet, page, INCONNU),
        ("permission ajoutée", deps, projet + "        NSLocationWhenInUseUsageDescription: \"z\"\n", page, ECART),
        ("permission retirée", deps, projet.replace("        NSCameraUsageDescription: \"x\"\n", ""), page, ECART),
        ("page qui ne nomme plus la caméra", deps, projet, page.replace("La caméra", "Le QR"), ECART),
        ("section des paquets absente", deps.replace("## Embarquées dans l'application", "## Autre"), projet, page, INCONNU),
        ("tableau des paquets vide", "## Embarquées dans l'application\n\n| Paquet | Licence |\n|---|---|\n", projet, page, INCONNU),
        ("aucune clé de permission", deps, "    info: {}\n", page, INCONNU),
        ("page sans la section", deps, projet, '<section aria-labelledby="t-droits"></section>', INCONNU),
        # La durée de la lecture gardée hors ligne (coprofirst-site#92) : 6e champ, la source.
        ("durée changée dans l'app", deps, projet, page, ECART, lecture.replace("= 7", "= 14")),
        ("page qui ne dit plus la durée", deps, projet, page.replace("7&nbsp;jours", "une semaine"), ECART),
        ("« 17 jours » ne dit pas « 7 jours »", deps, projet, page.replace("7&nbsp;jours", "17&nbsp;jours"), ECART),
        ("durée introuvable dans le code", deps, projet, page, INCONNU, lecture.replace("joursMax", "dureeJours")),
        ("durée écrite deux fois dans le code", deps, projet, page, INCONNU, lecture + "    static let joursMax = 7\n"),
        # La montre et l'Apple TV (coprofirst-site#124) : 7e champ, le drapeau de la liaison.
        ("liaison allumée, bloc qui dit « pas encore »", deps, projet, page, ECART, lecture, eteinte.replace("false", "true")),
        ("liaison éteinte, bloc qui ne le dit plus", deps, projet, page.replace("pas encore en service", "reliée"), ECART),
        ("liaison allumée et bloc à jour", deps, projet, page.replace("pas encore en service", "reliée"), OK,
         lecture, eteinte.replace("false", "true")),
        ("« pas encore » dit pour Wear OS seulement", deps, projet,
         page.replace("pas encore en service", "reliée").replace("Ailleurs", "Lien : pas encore en service"), ECART),
        ("montre embarquée, page sans bloc Apple Watch", deps, projet, page.replace("Apple&nbsp;Watch", "montre"), ECART),
        ("Apple TV construite, page qui ne la nomme pas", deps, projet, page.replace("Apple&nbsp;TV", "télé"), ECART),
        ("plateforme inconnue (visionOS)", deps, projet + "    platform: visionOS\n", page, ECART),
        ("sans cible watchOS, le drapeau ne juge rien", deps, projet.replace("    platform: watchOS\n", ""),
         page.replace("pas encore en service", "reliée"), OK, lecture, eteinte,
         accueil.replace("<li>Apple&nbsp;Watch</li>", "")),
        ("accueil avec l'Apple Watch, sans cible watchOS", deps, projet.replace("    platform: watchOS\n", ""),
         page.replace("pas encore en service", "reliée"), ECART),
        ("drapeau introuvable", deps, projet, page, INCONNU, lecture, "enum LiaisonMontre {}"),
        # Les appareils de l'accueil : 8e champ, index.html.
        ("accueil sans l'iPad, que l'app vise", deps, projet, page, ECART, lecture, eteinte,
         accueil.replace("<li>iPad</li>", "")),
        ("accueil avec l'iPad, que l'app ne vise plus", deps, projet.replace('"1,2"', '"1"'), page, ECART),
        ("app sans iPad, accueil sans iPad", deps, projet.replace('"1,2"', '"1"'), page, OK, lecture, eteinte,
         accueil.replace("<li>iPad</li>", "")),
        ("accueil sans l'Apple Watch, cible watchOS", deps, projet, page, ECART, lecture, eteinte,
         accueil.replace("<li>Apple&nbsp;Watch</li>", "")),
        ("accueil qui montre un appareil non déclaré (Mac)", deps, projet, page, ECART, lecture, eteinte,
         accueil.replace("</ul>", "<li>Mac</li></ul>")),
        ("accueil avec l'Apple TV, cible tvOS", deps, projet, page, OK, lecture, eteinte,
         accueil.replace("</ul>", "<li>Apple&nbsp;TV</li></ul>")),
        ("accueil avec l'Apple TV, sans cible tvOS", deps, projet.replace("    platform: tvOS\n", ""),
         page.replace("<p>L'Apple&nbsp;TV n'est pas publiée.</p>", ""), ECART, lecture, eteinte,
         accueil.replace("</ul>", "<li>Apple&nbsp;TV</li></ul>")),
        ("accueil sans la liste", deps, projet, page, INCONNU, lecture, eteinte, "<ul></ul>"),
        # Les inclusions de project.yml (coprofirst-site#293) : la montre vit dans project-montre.yml.
        ("cible watchOS dans un fichier inclus", deps, montre_incluse, page, OK),
        ("cible watchOS incluse, page et accueil sans l'Apple Watch", deps, montre_incluse,
         page.replace("Apple&nbsp;Watch", "montre"), ECART, lecture, eteinte, accueil.replace("<li>Apple&nbsp;Watch</li>", "")),
        ("cible watchOS incluse, liaison allumée, bloc qui dit « pas encore »", deps, montre_incluse, page, ECART,
         lecture, eteinte.replace("false", "true")),
        ("inclusion conditionnelle (enable:) lue aussi : l'archive publiée l'active", deps,
         {"project.yml": inclure("    enable: ${ARCHIVE}\n"), "project-montre.yml": montre}, page, OK),
        ("inclusion sous forme courte (- fichier.yml)", deps,
         {"project.yml": inclure().replace("  - path: ", "  - "), "project-montre.yml": montre}, page, OK),
        ("inclusion suivie d'un commentaire", deps,
         {"project.yml": inclure().replace("montre.yml\n", "montre.yml  # #675\n", 1), "project-montre.yml": montre}, page, OK),
        ("liste d'inclusions sans retrait", deps,
         {"project.yml": inclure().replace("  - path: ", "- path: "), "project-montre.yml": montre}, page, OK),
        ("fichier inclus absent", deps, {"project.yml": inclure()}, page, INCONNU),
        ("inclusion imbriquée", deps, {"project.yml": inclure(), "project-montre.yml": montre + "include:\n  - path: x.yml\n",
                                       "x.yml": ""}, page, INCONNU),
        ("inclusion hors du dossier du projet", deps, {"project.yml": inclure().replace("project-montre", "../montre")}, page, INCONNU),
        ("inclusion de forme inconnue", deps, {"project.yml": inclure().replace("  - path: project-montre.yml", "  - relative: oui")},
         page, INCONNU),
        ("inclusion en ligne (include: [...])", deps, {"project.yml": "include: [project-montre.yml]\n" + sans_montre,
                                                       "project-montre.yml": montre}, page, INCONNU),
    ]
    return rejouer("verifier-app-ios", [(nom, attendu, d, p, h, *(list(sources) + [lecture, eteinte, accueil][len(sources):]))
                                        for nom, d, p, h, attendu, *sources in cas], verifier)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for cle in CHEMINS:
        parser.add_argument(f"--{cle}")
    parser.add_argument("--page", default=str(PAGE))
    parser.add_argument("--accueil", default=str(ACCUEIL))
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    try:
        completer(args, DEPOT, CHEMINS)
    except Illisible as e:
        return conclure("verifier-app-ios", INCONNU, [str(e)])
    return conclure("verifier-app-ios", *verifier(args.dependances, args.projet, args.page, args.lecture, args.liaison, args.accueil))

if __name__ == "__main__":
    sys.exit(main())
