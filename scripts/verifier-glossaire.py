#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# verifier-glossaire.py — l'anglais du site emploie-t-il encore une traduction que le
# glossaire de CoproFirst a RETIRÉE (coprofirst-site#234) ?
#
# Le glossaire unique (api/app/contrat/glossaire.json de CoproFirst, servi par
# GET /api/glossaire) donne pour chaque terme sa traduction et, depuis sa v2
# (coprofirst#3344), les formes écartées : « council » seul (la collectivité locale
# au Royaume-Uni), « lobby », « survey » (aussi un questionnaire), « fob » sans
# « access », « GM »… Ce contrôle les cherche dans tout ce que le site écrit en
# anglais : les traductions de traductions/en*.json (dont site/en/ est généré), les
# textes de l'image de partage (generer-image-partage.mjs) et le contenu anglais de la
# vitrine des apps (site/en/contenu.json, coprofirst-site#243) — absent, INCONNU.
#
# La règle de lecture est celle du serveur, aides_glossaire.formes_retirees (dépôt
# coprofirst, api/tests/) : une forme admise qui CONTIENT la forme retirée
# (« co-owners' council » pour « council », « access fob » pour « fob ») est masquée
# d'abord ; un pluriel en -s ou -es compte ; un sigle (« GM ») se lit à la casse près.
#
# Pourquoi en CI et pas en pre-commit : la source vit dans un autre dépôt, et un terme
# s'y retire sans commit ici. Le passage quotidien (comptes-demo.yml) l'attrape.
#
# Verdicts (standards/04 §1) : 0 = conforme, 1 = écart, 2 = INCONNU — glossaire
# injoignable, de format inconnu ou sans aucune forme retirée (le vert serait vide),
# catalogue illisible.
#
# Ce qu'il ne couvre pas (standards/04 §12) : qu'un terme français soit traduit par sa
# forme admise. Ce contrôle positif, celui du serveur, sonne à tort sur la prose
# commerciale (« suivre sa résolution » → « until it is resolved ») : il se relit.
#
# Usage : python3 scripts/verifier-glossaire.py
#         python3 scripts/verifier-glossaire.py --source CHEMIN_OU_URL
#         python3 scripts/verifier-glossaire.py --selftest
import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

from lecture_distante import Illisible, lire
from pages_du_site import catalogues

URL_SOURCE = (
    "https://raw.githubusercontent.com/philippe-tressard/coprofirst/main/"
    "api/app/contrat/glossaire.json"
)
RACINE = Path(__file__).resolve().parent.parent
CATALOGUES = catalogues(RACINE / "traductions", "en")
TEXTES_BRUTS = (RACINE / "scripts" / "generer-image-partage.mjs", RACINE / "site" / "en" / "contenu.json")
FORMAT = 1
OK, ECART, INCONNU = 0, 1, 2


def _apostrophes(texte: str) -> str:
    return texte.replace("’", "'").replace("ʼ", "'")


def _motif(forme: str) -> re.Pattern:
    """Une forme anglaise, au pluriel près ; un sigle à la casse près."""
    drapeaux = 0 if forme.isupper() else re.IGNORECASE
    corps = r"\s+".join(re.escape(mot) for mot in _apostrophes(forme).split())
    return re.compile(rf"(?<![\w-]){corps}(?:s|es)?(?![\w-])", drapeaux)


def termes(texte: str) -> list[dict]:
    """Les termes du glossaire. Illisible si sa forme n'est pas celle qu'on sait lire, ou
    s'il ne retire rien : un contrôle qui n'a rien à chercher serait un vert vide."""
    try:
        glossaire = json.loads(texte)
    except json.JSONDecodeError as e:
        raise Illisible(f"glossaire : {e}")
    if not isinstance(glossaire, dict) or glossaire.get("format") != FORMAT:
        raise Illisible(f"glossaire : format {glossaire.get('format') if isinstance(glossaire, dict) else '?'}, attendu {FORMAT}")
    if not isinstance(glossaire.get("termes"), dict):
        raise Illisible("glossaire : « termes » n'est pas un dictionnaire")
    liste = list(glossaire["termes"].values())
    if not all(isinstance(t, dict) and isinstance(t.get("en"), str)
               and isinstance(t.get("retirees", []), list) for t in liste):
        raise Illisible("glossaire : un terme sans traduction « en », ou des « retirees » hors liste")
    if not any(t.get("retirees") for t in liste):
        raise Illisible("glossaire : aucune forme retirée — rien à chercher")
    return liste


def formes_retirees(anglais: str, liste: list[dict]) -> list[str]:
    """Les traductions retirées que `anglais` emploie encore (aides_glossaire.formes_retirees)."""
    admises = {a for t in liste for a in (t["en"], t.get("court")) if a}
    texte_lu = _apostrophes(anglais)
    trouvees = set()
    for terme in liste:
        for forme in terme.get("retirees", ()):
            motif = _motif(forme)
            texte = texte_lu
            for admise in sorted(admises, key=lambda a: -len(a)):
                if admise.lower() != forme.lower() and motif.search(_apostrophes(admise)):
                    texte = _motif(admise).sub(" ", texte)
            if motif.search(texte):
                trouvees.add(forme)
    return sorted(trouvees)


def textes_anglais(fichiers: list[Path], bruts: tuple[Path, ...]) -> list[tuple[str, str]]:
    """(où, texte) : chaque traduction et chaque unité identique des catalogues, puis chaque
    fichier brut entier."""
    textes = []
    for catalogue in fichiers:
        try:
            donnees = json.loads(lire(str(catalogue)))
        except json.JSONDecodeError as e:
            raise Illisible(f"{catalogue} : {e}")
        traductions = donnees.get("textes") if isinstance(donnees, dict) else None
        if not isinstance(traductions, dict) or not traductions:
            raise Illisible(f"{catalogue} : aucune traduction lue")
        textes += [(f"{catalogue.name} « {fr[:50]} »", en) for fr, en in traductions.items()]
        # Les unités gardées telles quelles sont servies telles quelles sur site/en/.
        textes += [(f"{catalogue.name} identique « {u[:50]} »", u) for u in donnees.get("identiques", [])]
    return textes + [(f.relative_to(RACINE).as_posix() if f.is_relative_to(RACINE) else f.name, lire(str(f))) for f in bruts]


def juger(liste: list[dict], textes: list[tuple[str, str]]) -> list[str]:
    ecarts = []
    for ou, texte in textes:
        for forme in formes_retirees(texte, liste):
            admises = [t["en"] for t in liste if forme in t.get("retirees", ())]
            ecarts.append(f"RETIRÉE  {ou} : « {forme} » — le glossaire dit « {' » ou « '.join(admises)} »")
    return ecarts


def selftest() -> int:
    echecs = []

    def verifie(nom: str, ok: bool) -> None:
        if not ok:
            echecs.append(nom)

    glossaire = {"format": 1, "termes": {
        "cs": {"fr": "CS", "en": "co-owners' council", "retirees": ["council"]},
        "badge": {"fr": "badge", "en": "access fob", "retirees": ["fob"]},
        "ag": {"fr": "AG", "en": "general meeting", "court": "Meeting", "retirees": ["GM", "AGM"]},
        "diag": {"fr": "diagnostics", "en": "property reports", "retirees": ["survey"]},
        "hall": {"fr": "affiche de hall", "en": "hall notice", "retirees": ["lobby"]},
    }}
    liste = termes(json.dumps(glossaire))
    verifie("forme admise qui contient la retirée", formes_retirees("The co-owners’ council approves", liste) == [])
    verifie("forme retirée seule", formes_retirees("The council approves", liste) == ["council"])
    verifie("pluriel de la forme admise", formes_retirees("Two access fobs handed over", liste) == [])
    verifie("pluriel de la forme retirée", formes_retirees("2 fobs handed over", liste) == ["fob"])
    verifie("pluriel en -es", formes_retirees("Property surveyes", liste) == ["survey"])
    verifie("sigle à la casse près", formes_retirees("gm and GMs", liste) == ["GM"])
    verifie("mot qui ne fait que contenir la forme", formes_retirees("councillor, surveyor", liste) == [])
    verifie("les deux dans un texte", formes_retirees("co-owners' council, then the council", liste) == ["council"])
    for nom, faux in (("format inconnu", {"format": 2, "termes": {}}),
                      ("sans forme retirée", {"format": 1, "termes": {"a": {"fr": "a", "en": "b"}}}),
                      ("terme sans en", {"format": 1, "termes": {"a": {"fr": "a", "retirees": ["x"]}}}),
                      ("termes en liste", {"format": 1, "termes": [{"fr": "a", "en": "b", "retirees": ["x"]}]}),
                      ("retirees en texte", {"format": 1, "termes": {"a": {"fr": "a", "en": "b", "retirees": "x"}}})):
        try:
            termes(json.dumps(faux))
            echecs.append(f"INCONNU attendu : {nom}")
        except Illisible:
            pass
    with tempfile.TemporaryDirectory() as d:
        cat, brut = Path(d) / "en.json", Path(d) / "image.mjs"
        cat.write_text(json.dumps({"identiques": ["Lobby"], "textes": {"Badge confié": "Fob handed over",
                                                                 "Conseil syndical": "Co-owners' council"}}), encoding="utf-8")
        brut.write_text("p: 'The council and the managing agent'", encoding="utf-8")
        ecarts = juger(liste, textes_anglais([cat], (brut,)))
        verifie("écarts du catalogue et du fichier brut", len(ecarts) == 3 and "fob" in ecarts[0] and "lobby" in ecarts[1] and "image.mjs" in ecarts[2])
        vide = Path(d) / "en-juridique.json"
        vide.write_text(json.dumps({"textes": {}}), encoding="utf-8")
        try:
            textes_anglais([cat, vide], ())
            echecs.append("INCONNU attendu : second catalogue vide")
        except Illisible:
            pass
    if echecs:
        print("verifier-glossaire --selftest : ÉCHEC — " + " ; ".join(echecs))
        return ECART
    print("verifier-glossaire --selftest : OK")
    return OK


def main() -> int:
    for flux in (sys.stdout, sys.stderr):
        flux.reconfigure(encoding="utf-8")  # Windows : la console n'est pas en UTF-8
    parseur = argparse.ArgumentParser(description="L'anglais du site emploie-t-il une traduction retirée du glossaire ?")
    parseur.add_argument("--selftest", action="store_true")
    parseur.add_argument("--source", default=URL_SOURCE, help="fichier ou URL https de glossaire.json")
    options = parseur.parse_args()
    if options.selftest:
        return selftest()
    try:
        liste = termes(lire(options.source))
        textes = textes_anglais(CATALOGUES, TEXTES_BRUTS)
    except Illisible as e:
        print(f"INCONNU : {e} — rien n'a été comparé")
        return INCONNU
    ecarts = juger(liste, textes)
    if ecarts:
        print("\n".join(ecarts))
        print(f"verifier-glossaire : {len(ecarts)} écart(s) — corriger le catalogue cité de traductions/, "
              "puis python3 scripts/pages-anglaises.py --ecrire")
        return ECART
    print(f"verifier-glossaire : OK ({len(textes)} textes, {len(liste)} termes, source : {options.source})")
    return OK


if __name__ == "__main__":
    sys.exit(main())
