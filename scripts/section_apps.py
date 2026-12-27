#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# section_apps.py — ce que verifier-app-ios.py et verifier-app-android.py ont en commun :
# ils confrontent LA MÊME section de site/confidentialite.html (#t-application, commune
# aux deux apps depuis coprofirst-site#110) au dépôt de chaque app. Module, pas commande.
#
# Une section commune a un revers, déclaré ici (standards/04 §12) : un mot exigé par un
# contrôle peut être satisfait par le texte de l'autre app (« caméra », « 7 jours »). Les
# mots qui distinguent une app (Face ID, Keystore, Google Play services…) se choisissent
# dans chaque contrôle.
import html
import json
import re
import tempfile
from pathlib import Path

from lecture_distante import Illisible, lire

RACINE = Path(__file__).resolve().parent.parent
PAGE = RACINE / "site" / "confidentialite.html"
# L'accueil montre les appareils de chaque app, une liste `ul.appareils` chacune,
# distinguée par `data-app` (ios, android) : l'ordre des listes n'y joue pas.
ACCUEIL = RACINE / "site" / "index.html"
ANCRE = "t-application"
OK, ECART, INCONNU = 0, 1, 2
# Ce que le bloc d'une montre dit tant que sa liaison est éteinte.
EN_SERVICE = "pas encore en service"


def nomme(section: str, mot: str) -> bool:
    """Le mot entier figure dans la section (« MIT » n'est pas dans « LIMITE »)."""
    return re.search(rf"(?<!\w){re.escape(mot)}(?!\w)", section) is not None


def section_application(texte: str) -> str:
    """Le texte de la section #t-application, entités résolues, insécables en espaces."""
    bloc = re.search(rf'<section aria-labelledby="{ANCRE}">(.*?)</section>', texte, re.S)
    if not bloc:
        raise Illisible(f"confidentialite.html : section #{ANCRE} introuvable")
    return html.unescape(bloc.group(1)).replace("\xa0", " ")


def appareils_accueil(texte: str, app: str) -> list[str]:
    """Les noms de la liste `ul.appareils[data-app=<app>]` de l'accueil, dans l'ordre."""
    listes = re.findall(rf'<ul class="appareils" data-app="{re.escape(app)}"[^>]*>(.*?)</ul>', texte, re.S)
    if len(listes) != 1:
        raise Illisible(f'index.html : {len(listes)} liste(s) ul.appareils[data-app="{app}"], une attendue')
    noms = [html.unescape(re.sub(r"<[^>]+>", "", li)).replace("\xa0", " ").strip()
            for li in re.findall(r"<li>(.*?)</li>", listes[0], re.S)]
    if not noms:
        raise Illisible(f'index.html : liste des appareils « {app} » vide (forme changée ?)')
    return noms


def bloc(section: str, mot: str) -> str | None:
    """Le bloc de la section qui commence au <h3> nommant `mot` et finit au <h3> suivant ;
    None s'il n'y en a pas. Deux montres, deux blocs : le « pas encore en service » de
    l'une ne vaut pas pour l'autre (coprofirst-site#124)."""
    for morceau in re.split(r"(?=<h3)", section):
        titre = morceau.split("</h3>", 1)[0] if morceau.startswith("<h3") else ""
        if titre and nomme(re.sub(r"<[^>]+>", "", titre), mot):
            return morceau
    return None


def ecarts_de_liaison(section: str, montre: str, active: bool, drapeau: str) -> list[str]:
    """La montre a son bloc (un <h3> qui la nomme) ; liaison éteinte, il dit EN_SERVICE ;
    allumée, il ne le dit plus."""
    texte = bloc(section, montre)
    if texte is None:
        return [f"la section #{ANCRE} n'a pas de bloc (<h3>) qui nomme « {montre} »"]
    if active and nomme(texte, EN_SERVICE):
        return [f"la liaison avec la montre « {montre} » est en service ({drapeau}) : son bloc dit encore « {EN_SERVICE} »"]
    if not active and not nomme(texte, EN_SERVICE):
        return [f"la liaison avec la montre « {montre} » est éteinte ({drapeau}) : son bloc ne dit pas « {EN_SERVICE} »"]
    return []


def ecarts_des_tiers(paquets, admis: dict[str, set[str]], section: str, liste: str,
                     mot=lambda nom: nom, libelle=lambda licence: licence) -> list[str]:
    """paquets : (nom, licences) de ce que l'app embarque hors de son éditeur de système.
    Chaque nom est DÉCLARÉ dans `admis` (la liste `liste` du contrôle), avec ses licences
    exactes, et la section nomme `mot(nom)` et `libelle(licence)` de chacune. Un tiers
    déclaré qui n'est plus embarqué est un écart : une exception qui ne sert plus se retire."""
    ecarts, vus = [], set()
    for nom, lics in paquets:
        if nom not in admis:
            ecarts.append(f"composant embarqué non déclaré : {nom} — le décrire dans #{ANCRE}, "
                          f"puis dans {liste}")
            continue
        vus.add(nom)
        if lics != admis[nom]:
            ecarts.append(f"licences de {nom} : l'app dit {', '.join(sorted(lics))}, {liste} et la page "
                          f"disent {', '.join(sorted(admis[nom]))}")
        ecarts += [f"la section #{ANCRE} ne nomme pas « {m} » ({nom}, embarqué par l'app)"
                   for m in [mot(nom), *sorted(libelle(l) for l in admis[nom])] if not nomme(section, m)]
    ecarts += [f"{nom} n'est plus embarqué par l'app : le retirer de {liste} et de la page"
               for nom in sorted(admis.keys() - vus)]
    return ecarts


def ecarts_des_permissions(cles: set[str], permissions: dict[str, str], section: str) -> list[str]:
    """Les permissions de l'app sont EXACTEMENT les clés de `permissions`, et la section
    nomme le mot de chacune. Ajoutée ou retirée sans la page : écart."""
    ecarts = [f"permission {c} demandée par l'app, absente de PERMISSIONS et de la page"
              for c in sorted(cles - permissions.keys())]
    ecarts += [f"permission {c} retirée de l'app : la retirer de PERMISSIONS et de la page"
               for c in sorted(permissions.keys() - cles)]
    ecarts += [f"la section #{ANCRE} ne nomme pas « {mot} » ({c})"
               for c, mot in permissions.items() if c in cles and not nomme(section, mot)]
    return ecarts


def rejouer(nom: str, cas, verifier) -> int:
    """Le selftest : chaque cas est (libellé, verdict attendu, contenu de chaque source,
    dans l'ordre des arguments de `verifier`). Une source peut être un dictionnaire
    {nom: contenu} : ses fichiers sont posés côte à côte, dans un dossier propre au cas, et
    `verifier` reçoit le premier (un fichier qui en inclut d'autres, coprofirst-site#293).
    Plus un cas où la première source manque, qui doit rendre INCONNU."""
    echecs = 0
    with tempfile.TemporaryDirectory() as dossier:
        for n, (libelle, attendu, *contenus) in enumerate(cas):
            chemins = []
            for i, contenu in enumerate(contenus):
                fichiers = contenu if isinstance(contenu, dict) else {f"{i}.txt": contenu}
                voisins = Path(dossier) / f"{n}-{i}"
                voisins.mkdir()
                for nom_fichier, texte in fichiers.items():
                    (voisins / nom_fichier).write_text(texte, encoding="utf-8")
                chemins.append(str(voisins / next(iter(fichiers))))
            obtenu, _ = verifier(*chemins)
            if obtenu != attendu:
                echecs += 1
                print(f"selftest ÉCHEC : {libelle} — attendu {attendu}, obtenu {obtenu}")
        obtenu, _ = verifier(str(Path(dossier) / "absent"), *chemins[1:])
        if obtenu != INCONNU:
            echecs += 1
            print(f"selftest ÉCHEC : source illisible — attendu {INCONNU}, obtenu {obtenu}")
    print(f"{nom} --selftest : {len(cas) + 1 - echecs}/{len(cas) + 1} cas")
    return 1 if echecs else 0


def conclure(nom: str, verdict: int, messages: list[str]) -> int:
    for m in messages:
        print(("INCONNU : " if verdict == INCONNU else "ÉCART : ") + m)
    print(f"{nom} : " + {OK: "conforme", ECART: f"{len(messages)} écart(s)", INCONNU: "INCONNU"}[verdict])
    return verdict


# Ce que la page décrit, c'est l'app que les gens ont : chaque app se lit à sa dernière
# étiquette vX.Y.Z, jamais à main (coprofirst-site#296 : la liaison Wear OS, allumée sur
# main, n'était dans aucune version envoyée). Revers déclaré (standards/04 §12) : ce qui
# change sur main ne se voit ici qu'à l'étiquette suivante — la page se met à jour à
# l'envoi au magasin de la version qui le porte.
VERSION = re.compile(r"refs/tags/(v(\d+)\.(\d+)\.(\d+))")


def derniere_etiquette(reponse: str) -> str:
    """PURE : la plus haute étiquette vX.Y.Z d'une réponse de l'API git/matching-refs/tags/v,
    dans l'ordre des nombres ; Illisible s'il n'y en a aucune."""
    try:
        refs = json.loads(reponse)
    except ValueError as e:
        raise Illisible(f"étiquettes : réponse illisible ({e})")
    if not isinstance(refs, list):
        raise Illisible(f"étiquettes : réponse inattendue ({str(refs)[:80]})")
    versions = [(tuple(map(int, m.groups()[1:])), m.group(1)) for r in refs
                if isinstance(r, dict) and (m := VERSION.fullmatch(str(r.get("ref", ""))))]
    if not versions:
        raise Illisible("étiquettes : aucune version vX.Y.Z publiée")
    return max(versions)[1]


def etiquette_publiee(depot: str, lecture=lire) -> str:
    """La dernière étiquette publiée de `depot` (propriétaire/nom), demandée à l'API."""
    return derniere_etiquette(lecture(f"https://api.github.com/repos/{depot}/git/matching-refs/tags/v"))


def source_publiee(depot: str, lecture=lire) -> str:
    """L'adresse brute de `depot` à sa dernière étiquette publiée."""
    return f"https://raw.githubusercontent.com/{depot}/{etiquette_publiee(depot, lecture)}/"


def completer(args, depot: str, chemins: dict[str, str]) -> None:
    """Chaque source que la ligne de commande ne donne pas se lit dans `depot`, à sa dernière
    étiquette publiée (un seul appel à l'API, et seulement s'il en manque une)."""
    manquantes = [cle for cle in chemins if getattr(args, cle) is None]
    if manquantes:
        base = source_publiee(depot)
        for cle in manquantes:
            setattr(args, cle, base + chemins[cle])


def selftest() -> int:
    """La dernière étiquette publiée d'une app (coprofirst-site#296) : l'ordre est celui des
    nombres, pas des lettres ; ce qui n'est pas vX.Y.Z ne compte pas ; rien de lisible → Illisible."""
    def refs(*noms: str) -> str:
        return json.dumps([{"ref": f"refs/tags/{n}", "object": {"type": "tag"}} for n in noms])

    echecs = []
    for libelle, entree, attendu in [
        ("ordre des nombres", refs("v0.8.173", "v0.8.336", "v0.8.40"), "v0.8.336"),
        ("mineure avant correctif", refs("v1.9.9", "v1.10.0", "v1.3.0"), "v1.10.0"),
        ("autres étiquettes ignorées", refs("v0.8.1", "v0.9.0-rc1", "vieux", "archive/v9.9.9"), "v0.8.1"),
        ("aucune étiquette de version", refs("archive/worktree-x"), None),
        ("réponse vide", "[]", None),
        ("réponse illisible", "<html>", None),
        ("réponse qui n'est pas une liste", '{"message": "Not Found"}', None),
    ]:
        try:
            obtenu = derniere_etiquette(entree)
        except Illisible:
            obtenu = None
        if obtenu != attendu:
            echecs.append(f"{libelle} — attendu {attendu}, obtenu {obtenu}")
    if source_publiee("p/d", lambda _: refs("v1.2.3")) != "https://raw.githubusercontent.com/p/d/v1.2.3/":
        echecs.append("source_publiee ne lit pas le dépôt à son étiquette")
    for e in echecs:
        print(f"selftest ÉCHEC : {e}")
    print(f"section_apps --selftest : {8 - len(echecs)}/8 cas")
    return 1 if echecs else 0


if __name__ == "__main__":
    import sys
    sys.exit(selftest() if sys.argv[1:] == ["--selftest"] else 2)
