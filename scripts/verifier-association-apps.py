#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
"""verifier-association-apps.py — le retour de la connexion par le navigateur ne mène-t-il
qu'à l'app CoproFirst ? (coprofirst-site#315)

L'app d'une installation auto-hébergée se connecte dans le navigateur du téléphone, qui
la rappelle à https://coprofirst.fr/app/retour#code=… Le système ne livre cette adresse
qu'à l'app que déclarent deux fichiers de ce site. Qui les modifierait recevrait les
codes ; qui ajouterait un script à la page de repli les lirait. Spécification : coprofirst,
specs/architecture/connexion-app-par-navigateur.md, §4.1 et §5 (M3, M5).

Trois adresses, servies sans redirection (ADRESSES) :
  /.well-known/apple-app-site-association  application/json — l'app iOS, pour /app/retour
                                           seul ; applinks ET webcredentials, tant que
                                           les essais n'ont pas dit lequel iOS exige ;
  /.well-known/assetlinks.json             application/json — l'app Android, signée par
                                           les clés de Google Play, JAMAIS par celle de
                                           débogage du poste ;
  /app/retour                              la page de repli : aucun script, et sa propre
                                           politique (CSP), default-src 'none'.

Les deux fichiers sont GÉNÉRÉS : les identifiants (équipe et paquet, clés de Google Play)
vivent dans coprofirst (branche main, SOURCES), jamais retouchés ici.

  python3 scripts/verifier-association-apps.py             hors réseau : les deux fichiers
        sont mot pour mot ce que leurs propres identifiants donnent (rien de plus), sans
        clé de débogage ; la page et sa politique dans le Caddyfile (controles.sh)
  … --produit          les identifiants sont ceux de coprofirst (CI, et chaque jour)
  … --servi [BASE]     ce que sert BASE (https://coprofirst.fr/ par défaut) est ce que
        porte le dépôt : code 200 sans redirection, type, octets, politique de la page.
        Chaque jour sur le site ; à chaque PR sur l'image (verifier-service.sh)
  … --ecrire           réécrit les deux fichiers depuis coprofirst
  … --csp              la politique de la page, lue dans le Caddyfile
  … --adresses         « adresse fichier », un par ligne (verifier-public.sh)
  … --selftest

Verdicts (standards/04 §1) : 0 conforme, 1 écart, 2 INCONNU (source ou site injoignable).
Ne couvre pas : ce que le système du téléphone fait de ces fichiers (essais sur appareils).
"""
import argparse
import ast
import json
import re
import sys
import urllib.parse
from html.parser import HTMLParser
from pathlib import Path

from lecture_distante import Illisible, lire, reponse_directe
from lieux_pages import normaliser

RACINE = Path(__file__).resolve().parent.parent
SITE = RACINE / "site"
CADDYFILE = RACINE / "deploiement" / "Caddyfile"
BASE = "https://coprofirst.fr/"
APPLE, ANDROID, PAGE = ".well-known/apple-app-site-association", ".well-known/assetlinks.json", "app/retour.html"
RETOUR = "app/retour"
# Adresse → (fichier sous site/, type servi).
ADRESSES = {
    APPLE: (APPLE, "application/json"),
    ANDROID: (ANDROID, "application/json"),
    RETOUR: (PAGE, "text/html; charset=utf-8"),
}
PRODUIT = "https://raw.githubusercontent.com/philippe-tressard/coprofirst/main/"
SOURCES = {"apple": "front/static/" + APPLE, "android": "front/static/" + ANDROID, "cles": "api/app/auth/origines_apps.py"}
PAQUET = "fr.coprofirst.app"
# Le certificat de débogage du poste, que les fichiers des installations déclarent pour
# leurs essais : une app signée de lui recevrait ici les codes.
CLE_DEBOGAGE = "DC:C2:DA:73:1A:A7:D7:FB:39:BA:36:67:DC:24:13:45:8D:B8:0F:78:C1:BA:CD:A8:90:86:9B:79:04:9E:1A:B1"
CLE = re.compile(r"(?:[0-9A-F]{2}:){31}[0-9A-F]{2}")
APP_APPLE = re.compile(r"[A-Z0-9]{10}\." + re.escape(PAQUET))
PHRASE = "Revenez dans l'app CoproFirst et recommencez la connexion."
# La politique de la page : tout est fermé, sauf ses feuilles, son logo et sa police.
CSP_FERMEES = {"default-src", "base-uri", "form-action", "frame-ancestors"}
CSP_DU_SITE = {"style-src", "img-src", "font-src"}
BALISES_REFUSEES = {"script", "style", "iframe", "frame", "object", "embed", "form", "base", "applet"}
OK, ECART, INCONNU = 0, 1, 2


# ── Les deux fichiers ──
def fichier_apple(app: str) -> str:
    return _json({"applinks": {"details": [{"appIDs": [app], "components": [{"/": "/" + RETOUR}]}]},
                  "webcredentials": {"apps": [app]}})


def fichier_android(paquet: str, cles: list[str]) -> str:
    # Pas de get_login_creds : aucune passkey n'appartient à coprofirst.fr.
    return _json([{"relation": ["delegate_permission/common.handle_all_urls"],
                   "target": {"namespace": "android_app", "package_name": paquet, "sha256_cert_fingerprints": cles}}])


def _json(document) -> str:
    return json.dumps(document, indent=2) + "\n"


def app_apple(texte: str, quoi: str) -> str:
    """L'unique app d'un fichier d'association Apple. Illisible sinon."""
    try:
        (app,) = json.loads(texte)["webcredentials"]["apps"]
    except (ValueError, KeyError, TypeError) as e:
        raise Illisible(f"{quoi} : une app attendue dans webcredentials ({e!r})")
    return str(app)


def cible_android(texte: str, quoi: str) -> tuple[str, list[str]]:
    """(paquet, clés) de l'unique app d'un assetlinks.json. Illisible sinon."""
    try:
        (declaration,) = json.loads(texte)
        cible = declaration["target"]
        return str(cible["package_name"]), [str(c) for c in cible["sha256_cert_fingerprints"]]
    except (ValueError, KeyError, TypeError) as e:
        raise Illisible(f"{quoi} : une app attendue ({e!r})")


def cles_google_play(module: str) -> list[str]:
    """EMPREINTES_GOOGLE_PLAY, lue dans origines_apps.py de coprofirst sans l'exécuter."""
    try:
        for n in ast.parse(module).body:
            cibles = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
            if any(isinstance(c, ast.Name) and c.id == "EMPREINTES_GOOGLE_PLAY" for c in cibles):
                cles = list(ast.literal_eval(n.value))
                if cles and all(isinstance(c, str) for c in cles):
                    return cles
    except (SyntaxError, ValueError, TypeError) as e:
        raise Illisible(f"{SOURCES['cles']} : {e}")
    raise Illisible(f"{SOURCES['cles']} : EMPREINTES_GOOGLE_PLAY introuvable")


def juger_fichiers(apple: str, android: str) -> list[str]:
    """Fonction PURE : ce que les fichiers déclarent, jugé sans source extérieure. Ils se
    comparent au texte que donnent leurs propres identifiants : une app, un chemin, une
    relation ou une clé JSON de plus est un écart."""
    ecarts = []
    try:
        app = app_apple(apple, APPLE)
        if not APP_APPLE.fullmatch(app):
            ecarts.append(f"{APPLE} : « {app} » n'est pas l'app {PAQUET}")
        if apple != fichier_apple(app):
            ecarts.append(f"{APPLE} : autre chose que l'app et /{RETOUR} (--ecrire le régénère)")
    except Illisible as e:
        ecarts.append(str(e))
    try:
        paquet, cles = cible_android(android, ANDROID)
        if paquet != PAQUET:
            ecarts.append(f"{ANDROID} : « {paquet} » n'est pas l'app {PAQUET}")
        if CLE_DEBOGAGE in [c.upper() for c in cles]:
            ecarts.append(f"{ANDROID} : la clé de DÉBOGAGE — une app signée du poste recevrait les codes")
        if not cles or len(set(cles)) != len(cles) or not all(CLE.fullmatch(c) for c in cles):
            ecarts.append(f"{ANDROID} : clés absentes, en double ou hors du format SHA-256 « AA:BB:… »")
        if android != fichier_android(paquet, cles):
            ecarts.append(f"{ANDROID} : autre chose que l'app et ses clés (--ecrire le régénère)")
    except Illisible as e:
        ecarts.append(str(e))
    return ecarts


def du_produit(sources: dict) -> tuple[str, str]:
    """Les deux fichiers que donnent les identifiants de coprofirst. La clé de débogage
    n'y entre pas : elle n'est pas dans EMPREINTES_GOOGLE_PLAY."""
    paquet, _ = cible_android(sources["android"], "coprofirst " + SOURCES["android"])
    return (fichier_apple(app_apple(sources["apple"], "coprofirst " + SOURCES["apple"])),
            fichier_android(paquet, cles_google_play(sources["cles"])))


# ── La page de repli et sa politique ──
class _Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ecarts, self.noindex = [], False

    def handle_starttag(self, tag, attrs):
        d = {n: v or "" for n, v in attrs}
        if tag in BALISES_REFUSEES:
            self.ecarts.append(f"{PAGE} : balise <{tag}>")
        if tag == "meta" and "http-equiv" in d:
            self.ecarts.append(f"{PAGE} : <meta http-equiv>")
        self.noindex |= tag == "meta" and d.get("name") == "robots" and "noindex" in d.get("content", "")
        for n, v in d.items():
            if n.startswith("on") or n == "style" or re.match(r"\s*(javascript|data):", v, re.I):
                self.ecarts.append(f"{PAGE} : <{tag} {n}> (ni script ni style en ligne)")


def juger_page(texte: str) -> list[str]:
    """Fonction PURE : une page sans script, fermée aux moteurs, qui dit quoi faire."""
    page = _Page()
    page.feed(texte)
    if not page.noindex:
        page.ecarts.append(f"{PAGE} : pas de noindex")
    if PHRASE not in normaliser(re.sub(r"<[^>]+>", "", texte)):
        page.ecarts.append(f"{PAGE} : ne dit pas « {PHRASE} »")
    return page.ecarts


def csp_de_la_page(caddyfile: str) -> str:
    politiques = re.findall(r'^\s*header @retour >Content-Security-Policy "([^"]*)"', caddyfile, re.M)
    if len(politiques) != 1:
        raise Illisible(f"Caddyfile : {len(politiques)} politique(s) pour @retour, une attendue")
    return politiques[0]


def juger_csp(politique: str) -> list[str]:
    """Fonction PURE : exactement les directives déclarées ci-dessus, chacune à sa valeur."""
    lues = [d.split() for d in politique.split(";") if d.strip()]
    attendues = {**{d: ["'none'"] for d in CSP_FERMEES}, **{d: ["'self'"] for d in CSP_DU_SITE}}
    ecarts = [f"CSP de /{RETOUR} : « {' '.join(d)} » non admis" for d in lues if attendues.get(d[0]) != d[1:]]
    noms = [d[0] for d in lues]
    return ecarts + [f"CSP de /{RETOUR} : {d} absent ou en double" for d in sorted(attendues) if noms.count(d) != 1]


# ── Ce qui est servi ──
def juger_reponse(adresse: str, code: int, entetes, corps: bytes, attendu: bytes, csp: str) -> list[str]:
    """Fonction PURE : une réponse, redirection non suivie, contre le fichier du dépôt."""
    if code in (403, 429) or code >= 500:
        raise Illisible(f"/{adresse} : HTTP {code}")
    if code != 200:
        return [f"/{adresse} : HTTP {code}, 200 attendu sans redirection"]
    ecarts, type_attendu = [], ADRESSES[adresse][1]
    if entetes.get_all("Content-Type") != [type_attendu]:
        ecarts.append(f"/{adresse} : Content-Type {entetes.get_all('Content-Type')}, « {type_attendu} » attendu")
    if corps != attendu:
        ecarts.append(f"/{adresse} : octets différents de site/{ADRESSES[adresse][0]}")
    if adresse == RETOUR and entetes.get_all("Content-Security-Policy") != [csp]:
        ecarts.append(f"/{adresse} : CSP servie {entetes.get_all('Content-Security-Policy')}, celle du Caddyfile attendue")
    return ecarts


def servi(base: str) -> list[str]:
    csp = csp_de_la_page(CADDYFILE.read_text(encoding="utf-8"))
    return [e for a, (f, _) in ADRESSES.items()
            for e in juger_reponse(a, *reponse_directe(urllib.parse.urljoin(base, a)), (SITE / f).read_bytes(), csp)]


def selftest() -> int:
    from email.message import Message

    echecs = 0

    def cas(libelle, obtenu, attendu):
        nonlocal echecs
        echecs += obtenu != attendu
        print(f"  {'ok    ' if obtenu == attendu else 'ÉCHEC '}  {libelle} → {obtenu!r}")

    def refuse(libelle, ecarts):
        cas(libelle, bool(ecarts), True)

    app, cles = "ABCDE12345." + PAQUET, [":".join([o] * 32) for o in ("0A", "1B")]
    apple, android = fichier_apple(app), fichier_android(PAQUET, cles)
    cas("les deux fichiers générés", juger_fichiers(apple, android), [])
    refuse("la clé de débogage", juger_fichiers(apple, fichier_android(PAQUET, [*cles, CLE_DEBOGAGE])))
    refuse("aucune clé", juger_fichiers(apple, fichier_android(PAQUET, [])))
    refuse("clé tronquée", juger_fichiers(apple, fichier_android(PAQUET, [cles[0][:-3]])))
    refuse("un autre paquet", juger_fichiers(apple, fichier_android("test.autre.invalid", cles)))
    refuse("une seconde app Android", juger_fichiers(apple, _json(json.loads(android) * 2)))
    refuse("une relation de plus", juger_fichiers(apple, android.replace('urls"', 'urls", "delegate_permission/common.get_login_creds"')))
    refuse("une autre app iOS", juger_fichiers(fichier_apple("ABCDE12345.test.autre.invalid"), android))
    deux = json.loads(apple)
    deux["applinks"]["details"][0]["appIDs"].append("ZZZZZ12345.test.autre.invalid")
    refuse("une seconde app iOS, dans applinks seul", juger_fichiers(_json(deux), android))
    refuse("un chemin de plus", juger_fichiers(apple.replace("/app/retour", "/*"), android))
    refuse("JSON illisible", juger_fichiers("{", android))
    refuse("BOM", juger_fichiers("\ufeff" + apple, android))

    module = f'"""Doc."""\nAUTRE = 1\nEMPREINTES_GOOGLE_PLAY: tuple[str, ...] = ({cles[0]!r}, {cles[1]!r},)\n'
    sources = {"apple": _json({"applinks": {}, "webcredentials": {"apps": [app]}}),
               "android": fichier_android(PAQUET, [*cles, CLE_DEBOGAGE]), "cles": module}
    cas("du produit : ses identifiants, sans sa clé de débogage", du_produit(sources), (apple, android))
    for libelle, faux in (("sans la liste des clés", {"cles": "X = 1\n"}), ("deux apps iOS", {"apple": _json({"webcredentials": {"apps": [app, app]}})})):
        try:
            du_produit({**sources, **faux})
            cas(f"produit {libelle}", "rien levé", "Illisible")
        except Illisible:
            cas(f"produit {libelle}", "Illisible", "Illisible")

    page = f'<html><head><meta name="robots" content="noindex"></head><body><p>{PHRASE}</p></body></html>'
    cas("page sans script", juger_page(page), [])
    for libelle, ajout in (("<script>", "<script src='/theme.js'></script>"), ("onclick", "<p onclick='x()'>a</p>"), ("lien javascript:", "<a href=' javascript:x()'>a</a>"),
                           ("cadre", "<iframe src='/'></iframe>"), ("meta refresh", "<meta http-equiv='refresh' content='0'>"), ("style en ligne", "<p style='x'>a</p>")):
        refuse(f"page avec {libelle}", juger_page(page.replace("<p>", ajout + "<p>", 1)))
    refuse("page indexable", juger_page(page.replace("noindex", "index")))
    refuse("page sans la phrase", juger_page(page.replace("recommencez", "reprenez")))

    csp = "default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    cas("politique de la page", juger_csp(csp), [])
    for libelle, fausse in (("script-src", csp + "; script-src 'self'"), ("default-src 'self'", csp.replace("default-src 'none'", "default-src 'self'")),
                            ("sans default-src", csp.replace("default-src 'none'; ", "")), ("style en ligne", csp.replace("style-src 'self'", "style-src 'self' 'unsafe-inline'"))):
        refuse(f"politique : {libelle}", juger_csp(fausse))
    cas("politique lue dans le Caddyfile", csp_de_la_page(f'\theader @site >Content-Security-Policy "x"\n\theader @retour >Content-Security-Policy "{csp}"\n'), csp)

    def reponse(type_, *politiques):
        m = Message()
        m["Content-Type"] = type_
        for p in politiques:
            m["Content-Security-Policy"] = p
        return m
    html, js = "text/html; charset=utf-8", "application/json"
    cas("fichier servi tel quel", juger_reponse(APPLE, 200, reponse(js, "x"), b"a", b"a", csp), [])
    cas("page servie telle quelle", juger_reponse(RETOUR, 200, reponse(html, csp), b"a", b"a", csp), [])
    refuse("redirection", juger_reponse(APPLE, 301, reponse(js), b"a", b"a", csp))
    refuse("404", juger_reponse(APPLE, 404, reponse(js), b"a", b"a", csp))
    refuse("type absent", juger_reponse(APPLE, 200, Message(), b"a", b"a", csp))
    refuse("type text/plain", juger_reponse(APPLE, 200, reponse("text/plain"), b"a", b"a", csp))
    refuse("octets modifiés", juger_reponse(ANDROID, 200, reponse(js), b"b", b"a", csp))
    refuse("page sous la politique du site", juger_reponse(RETOUR, 200, reponse(html, "default-src 'self'"), b"a", b"a", csp))
    refuse("deux politiques", juger_reponse(RETOUR, 200, reponse(html, csp, csp), b"a", b"a", csp))
    try:
        juger_reponse(APPLE, 503, reponse(js), b"a", b"a", csp)
        cas("site en panne", "rien levé", "Illisible")
    except Illisible:
        cas("site en panne", "Illisible", "Illisible")
    print("verifier-association-apps --selftest : " + ("OK" if echecs == 0 else f"{echecs} ÉCHEC(S)"))
    return ECART if echecs else OK


def principal(args) -> tuple[list[str], str]:
    """(écarts, ce qui a été vérifié)."""
    if args.servi:
        return servi(args.servi), f"{len(ADRESSES)} adresses servies par {args.servi} comme au dépôt"
    if args.produit or args.ecrire:
        voulus = dict(zip((APPLE, ANDROID), du_produit({c: lire(PRODUIT + f) for c, f in SOURCES.items()})))
        if args.ecrire:
            for f, texte in voulus.items():
                (SITE / f).write_text(texte, encoding="utf-8", newline="\n")
        return ([f"{f} : identifiants différents de ceux de coprofirst (--ecrire)" for f, t in voulus.items()
                 if (SITE / f).read_bytes() != t.encode()], "identifiants de coprofirst (main)")
    lu = {f: (SITE / f).read_bytes().decode("utf-8") for f in (APPLE, ANDROID, PAGE)}
    ecarts = juger_fichiers(lu[APPLE], lu[ANDROID]) + juger_page(lu[PAGE]) + juger_csp(csp_de_la_page(CADDYFILE.read_text(encoding="utf-8")))
    return ecarts, "fichiers d'association, page de retour et sa politique"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modes = parser.add_mutually_exclusive_group()
    for mode in ("--produit", "--ecrire", "--csp", "--adresses", "--selftest"):
        modes.add_argument(mode, action="store_true")
    modes.add_argument("--servi", nargs="?", const=BASE, metavar="BASE")
    args = parser.parse_args()
    if args.selftest:
        return selftest()
    if args.adresses:
        print("\n".join(f"{a} {f}" for a, (f, _) in ADRESSES.items()))
        return OK
    try:
        if args.csp:
            print(csp_de_la_page(CADDYFILE.read_text(encoding="utf-8")))
            return OK
        ecarts, quoi = principal(args)
    except (OSError, UnicodeDecodeError, Illisible) as e:
        print(f"INCONNU : {e}")
        return INCONNU
    for e in ecarts:
        print("ÉCART : " + e)
    print("verifier-association-apps : " + (f"OK ({quoi})" if not ecarts else f"{len(ecarts)} écart(s)"))
    return ECART if ecarts else OK


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
