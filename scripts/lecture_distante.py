#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# lecture_distante.py — lire un fichier local ou une adresse https publique (sans
# jeton, sauf celui de la CI pour l'API de GitHub), pour les contrôles qui comparent
# le site à CoproFirst (verifier-comptes-demo.py, version-produit.py), et le code
# HTTP d'une adresse (verifier-renvois.py) ou sa réponse sans suivre de redirection
# (verifier-association-apps.py). Module, pas commande.
#
# Un fichier d'un dépôt de GitHub, demandé par son adresse brute, ne se lit pas là :
# lire() récupère le dépôt en une fois (copie_depots.py) et rend le fichier depuis le
# disque, sans que le contrôle le sache. Son dépôt en panne : INCONNU, jamais l'adresse
# brute en secours.
#
# Tout échec de lecture lève Illisible : le contrôle qui l'appelle rend INCONNU
# (standards/04 §1), jamais un vert faute d'avoir pu lire.
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import Message
from pathlib import Path

import copie_depots

# Une erreur passagère de GitHub (500, 502, 504, push refusé, limite de débit) ne doit
# pas ouvrir un ticket « CI rouge » : des essais espacés (coprofirst-site#63 : trois
# tickets en 36 h, chaque fois verts à la relance).
ATTENTES = (2, 6)  # secondes avant le 2ᵉ et le 3ᵉ essai
# Un serveur en panne (500 et plus, 429) l'est souvent plus de 8 secondes : deux essais
# de plus (coprofirst-site#321 : trois tickets pour des 503, le 25/12/2026).
ATTENTES_PANNE = (*ATTENTES, 20, 45)
# Le total des attentes d'un passage, tous fichiers confondus : au-delà, une panne qui
# touche chaque fichier n'est plus attendue, et le verdict reste INCONNU.
PLAFOND_ATTENTE = 150  # secondes
_attendu = 0.0
_plafond_atteint = False  # une attente a été refusée : les échecs suivants ne sont plus réessayés
_echecs_copie: dict[tuple[str, str], str] = {}  # (dépôt, version) → pourquoi sa copie a échoué
HOTE_AVEC_JETON = "api.github.com"  # le seul hôte à qui un jeton d'environnement est envoyé


class Illisible(Exception):
    """Une entrée ne se lit pas : le verdict est INCONNU, jamais OK."""


class _MemeHote(urllib.request.HTTPRedirectHandler):
    """Une requête à jeton ne suit jamais une redirection vers un autre hôte :
    l'en-tête Authorization ne doit pas la suivre (standards/03)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if req.has_header("Authorization") and urllib.parse.urlsplit(newurl).hostname != urllib.parse.urlsplit(req.full_url).hostname:
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    """Une redirection est rendue telle quelle (301, 302…), jamais suivie."""

    def redirect_request(self, *_):
        return None


_OUVREUR = urllib.request.build_opener(_MemeHote)
_OUVREUR_DIRECT = urllib.request.build_opener(_SansRedirection)


def _requete(url: str, jeton: str | None = None) -> urllib.request.Request:
    """Le jeton explicite part toujours ; celui de l'environnement (GH_TOKEN, posé par
    la CI) ne part qu'à l'API de GitHub : sans lui, l'IP partagée du runner épuise la
    limite des appels anonymes (403, coprofirst-site#69)."""
    if not jeton and urllib.parse.urlsplit(url).hostname == HOTE_AVEC_JETON:
        jeton = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    entetes = {"User-Agent": "coprofirst-site-ci"}
    if jeton:
        entetes["Authorization"] = f"Bearer {jeton}"
    return urllib.request.Request(url, headers=entetes)


def noter_ci(cle: str) -> None:
    """Pose `cle=oui` dans les sorties de l'étape de CI, que lit signaler-echec-ci.py.
    Hors de la CI, rien. `panne` : un serveur distant n'a pas répondu, malgré les essais.
    `ecart` : le contrôle a, lui, trouvé un écart — la panne ne doit pas le taire."""
    if sortie := os.environ.get("GITHUB_OUTPUT"):
        with open(sortie, "a", encoding="utf-8") as f:
            f.write(f"{cle}=oui\n")


def _en_panne(code: int) -> bool:
    """Le serveur est en panne ou débordé : il mérite les attentes longues."""
    return code >= 500 or code == 429


def _attendre(secondes: float) -> bool:
    """Attend, si le plafond du passage le permet encore ; False sinon."""
    global _attendu, _plafond_atteint
    if _attendu + secondes > PLAFOND_ATTENTE:
        _plafond_atteint = True
        return False
    _attendu += secondes
    time.sleep(secondes)
    return True


def _reessayer(essais: int, attentes: tuple) -> bool:
    """Attend avant l'essai suivant ; False s'il n'y en a plus, ou si le plafond l'interdit."""
    return essais <= len(attentes) and _attendre(attentes[essais - 1])


def _passagere(code: int, entetes) -> bool:
    """Un code qui vaut la peine d'un nouvel essai : serveur en panne, trop de requêtes,
    limite de débit (403 avec un quota épuisé). 404, 410, 403 ordinaire : non."""
    return _en_panne(code) or (code == 403 and entetes.get("x-ratelimit-remaining") == "0")


def _ouvrir(url: str, jeton: str | None = None, ouvreur=_OUVREUR) -> tuple[int, Message, bytes]:
    """(code, en-têtes, corps) d'une URL, erreurs HTTP comprises. Réessaie ce qui est
    passager ; une erreur HTTP qui dure est rendue telle quelle, un serveur qui ne répond
    pas lève Illisible (une réponse absente n'est pas un code)."""
    resultat: tuple[int, Message, bytes] | None = None
    erreur = ""
    essais = 0
    while True:
        essais += 1
        attentes = ATTENTES
        try:
            with ouvreur.open(_requete(url, jeton), timeout=30) as reponse:
                return reponse.status, reponse.headers, reponse.read()
        except urllib.error.HTTPError as e:
            resultat, erreur = (e.code, e.headers, e.read()), f"HTTP {e.code}"
            if not _passagere(e.code, e.headers):
                return resultat
            if _en_panne(e.code):
                attentes = ATTENTES_PANNE
        except ValueError as e:
            raise Illisible(f"{url} : {e}")
        except OSError as e:  # URLError, délai dépassé, connexion coupée
            resultat, erreur = None, str(e)
        if not _reessayer(essais, attentes):
            break
    noter_ci("panne")
    if resultat is not None:
        return resultat
    raise Illisible(f"{url} : {erreur} (après {essais} essais)")


def statut(url: str, jeton: str | None = None) -> int:
    """Le code HTTP d'une URL https, erreurs comprises (404, 410…). Illisible si le
    serveur ne répond pas : une réponse absente n'est pas un code."""
    return _ouvrir(url, jeton)[0]


def reponse_directe(url: str) -> tuple[int, Message, bytes]:
    """(code, en-têtes, corps) de l'adresse elle-même : une redirection n'est pas suivie,
    son code est rendu."""
    return _ouvrir(url, ouvreur=_OUVREUR_DIRECT)


def _plafond_dit() -> str:
    """Sans le dire, une panne rendue sans attente se lit comme un défaut de réessai."""
    return f" (plafond de {PLAFOND_ATTENTE} s d'attente du passage atteint)" if _plafond_atteint else ""


def oublier() -> None:
    """Comme un passage neuf : ni attente comptée, ni échec de copie retenu."""
    global _attendu, _plafond_atteint
    _attendu, _plafond_atteint = 0.0, False
    _echecs_copie.clear()


def copier(depot: str, versions: list[str]) -> None:
    """Récupère ces versions d'un dépôt de GitHub, en une fois, avec les attentes d'une
    panne. Illisible sinon, et l'échec se retient : le fichier suivant ne rappelle pas."""
    essais = 0
    while True:
        essais += 1
        try:
            return copie_depots.copier(depot, versions)
        except copie_depots.Echec as e:
            if e.passager and _reessayer(essais, ATTENTES_PANNE):
                continue
            if e.passager:
                noter_ci("panne")
            message = f"{depot} : {e} (après {essais} essai{'s' * (essais > 1)}){_plafond_dit() if e.passager else ''}"
            _echecs_copie.update({(depot, v): message for v in versions})
            raise Illisible(message)


def _lire_copie(origine: str, depot: str, version: str, chemin: str) -> bytes:
    """Un fichier d'un dépôt de GitHub, copié d'abord s'il ne l'est pas encore. Absent de
    cette version : Illisible, noté comme un écart — un fichier déplacé n'est pas une panne."""
    if (depot, version) in _echecs_copie:
        raise Illisible(f"{origine} : {_echecs_copie[depot, version]}")
    try:
        if not copie_depots.commit(depot, version):
            copier(depot, [version])
        return copie_depots.contenu(depot, version, chemin)
    except copie_depots.Absent as e:
        noter_ci("ecart")
        raise Illisible(f"{origine} : {e}")
    except copie_depots.Echec as e:
        raise Illisible(f"{origine} : copie locale illisible ({e})")


def lire(origine: str) -> str:
    """Le texte d'un fichier local ou d'une URL https. Illisible sinon."""
    try:
        if brute := copie_depots.adresse_brute(origine):
            octets = _lire_copie(origine, *brute)
        elif origine.startswith("https://"):
            code, _, octets = _ouvrir(origine)
            if code != 200:
                raise Illisible(f"{origine} : HTTP {code}{_plafond_dit() if _en_panne(code) else ''}")
        else:
            octets = Path(origine).read_bytes()
        return octets.decode("utf-8")
    except Illisible:
        raise
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise Illisible(f"{origine} : {e}")


def une_fois(lecteur):
    """Le même lecteur, qui ne lit chaque origine qu'une fois par passage : la suite rend
    le même texte, ou relève le même Illisible. Relire un fichier pour chaque fait qu'il
    porte multipliait les 503 et vidait le plafond d'attente (58 faits pour 28 fichiers,
    trois passages INCONNU de suite le 26/12/2026)."""
    lus: dict[tuple, str | Illisible] = {}

    def lire_une_fois(*origine: str) -> str:
        if origine not in lus:
            try:
                lus[origine] = lecteur(*origine)
            except Illisible as e:
                lus[origine] = e
        lu = lus[origine]
        if isinstance(lu, Illisible):
            raise Illisible(str(lu))
        return lu

    return lire_une_fois


def selftest() -> int:
    """Un serveur local qui échoue de façon contrôlée : chaque règle de réessai est jouée."""
    from http.server import BaseHTTPRequestHandler, HTTPServer

    appels: dict[str, int] = {}
    entetes_vus: dict[str, str | None] = {}

    class Serveur(BaseHTTPRequestHandler):
        def do_GET(self):
            n = appels[self.path] = appels.get(self.path, 0) + 1
            entetes_vus[self.path] = self.headers.get("Authorization")
            code, extra = 200, {}
            if self.path == "/panne-passagere" and n <= 2:
                code = 502
            elif self.path == "/panne-longue" and n <= 4:
                code = 503
            elif self.path == "/debordee" and n == 1:
                code = 429
            elif self.path == "/coupure" and n == 1:
                self.close_connection = True  # rien n'est répondu : la connexion tombe
                return
            elif self.path == "/toujours-500":
                code = 500
            elif self.path == "/limite" and n == 1:
                code, extra = 403, {"x-ratelimit-remaining": "0"}
            elif self.path == "/interdit":
                code = 403
            elif self.path == "/absent":
                code = 404
            elif self.path == "/ailleurs":
                code, extra = 302, {"Location": f"http://localhost:{self.server.server_port}/arrivee"}
            self.send_response(code)
            for cle, valeur in extra.items():
                self.send_header(cle, valeur)
            self.end_headers()
            self.wfile.write(b"ok")

        def log_message(self, *_):
            pass

    serveur = HTTPServer(("127.0.0.1", 0), Serveur)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{serveur.server_port}"
    global ATTENTES, ATTENTES_PANNE, PLAFOND_ATTENTE, _attendu, _plafond_atteint
    avant = ATTENTES, ATTENTES_PANNE, PLAFOND_ATTENTE
    ATTENTES, ATTENTES_PANNE = (0, 0), (0, 0, 0, 0)
    echecs = 0
    environ = os.environ.copy()
    dossier = tempfile.TemporaryDirectory()
    sortie = Path(dossier.name) / "sorties"
    os.environ["GITHUB_OUTPUT"] = str(sortie)  # jamais celles de la vraie étape

    def notee() -> bool:
        """Une panne a-t-elle été notée depuis la dernière question ?"""
        lu = sortie.read_text(encoding="utf-8") if sortie.exists() else ""
        sortie.unlink(missing_ok=True)
        return "panne=oui\n" in lu

    def verifie(nom, ok):
        nonlocal echecs
        echecs += not ok
        print(f"  {'ok     ' if ok else 'ÉCHEC  '} {nom}")

    try:
        verifie("200 d'emblée : un seul appel", statut(base + "/ok") == 200 and appels["/ok"] == 1)
        verifie("502 deux fois puis 200 → 200 au 3ᵉ essai", statut(base + "/panne-passagere") == 200 and appels["/panne-passagere"] == 3)
        verifie("503 quatre fois puis 200 → 200 au 5ᵉ essai", statut(base + "/panne-longue") == 200 and appels["/panne-longue"] == 5)
        verifie("429 puis 200 → réessayé", statut(base + "/debordee") == 200 and appels["/debordee"] == 2)
        verifie("connexion coupée puis 200 → réessayée", statut(base + "/coupure") == 200 and appels["/coupure"] == 2)
        verifie("les attentes d'une panne couvrent plus de 10 secondes", sum(avant[1]) > 10 and avant[1][:2] == avant[0])
        verifie("pannes surmontées → aucune panne notée pour l'alerte", not notee())
        verifie("500 qui dure → 500 rendu après 5 essais", statut(base + "/toujours-500") == 500 and appels["/toujours-500"] == 5)
        verifie("… et la panne notée pour l'alerte", notee())
        # Le plafond du passage : une attente qui le dépasserait n'a pas lieu.
        ATTENTES_PANNE, PLAFOND_ATTENTE, _attendu = (0.01, 5), 1, 0.0
        appels.pop("/toujours-500")
        verifie("plafond du passage atteint → plus d'attente, l'erreur est rendue", statut(base + "/toujours-500") == 500 and appels["/toujours-500"] == 2)
        verifie("… et le plafond atteint est retenu pour le message", _plafond_atteint)
        ATTENTES_PANNE, PLAFOND_ATTENTE, _attendu, _plafond_atteint = (0, 0, 0, 0), avant[2], 0.0, False
        # Une source, une lecture : le texte comme l'échec se retiennent.
        lectures: list[str] = []

        def compte(origine: str) -> str:
            lectures.append(origine)
            if origine == "panne":
                raise Illisible("panne : HTTP 503")
            return f"texte de {origine}"

        lecteur, rendus = une_fois(compte), []
        for origine in ("a", "a", "b", "panne", "panne"):
            try:
                rendus.append(lecteur(origine))
            except Illisible as e:
                rendus.append(str(e))
        verifie("une_fois : chaque origine lue une fois, échec compris", lectures == ["a", "b", "panne"])
        verifie("une_fois : même texte et même Illisible à chaque demande",
                rendus == ["texte de a", "texte de a", "texte de b", "panne : HTTP 503", "panne : HTTP 503"])
        verifie("403 limite de débit puis 200 → réessayé", statut(base + "/limite") == 200 and appels["/limite"] == 2)
        verifie("403 ordinaire → rendu sans réessai", statut(base + "/interdit") == 403 and appels["/interdit"] == 1)
        notee()
        verifie("404 → rendu sans réessai", statut(base + "/absent") == 404 and appels["/absent"] == 1)
        verifie("… ce n'est pas une panne", not notee())
        verifie("redirection vers un autre hôte suivie sans jeton", statut(base + "/ailleurs") == 200)
        verifie("… jamais avec un jeton", statut(base + "/ailleurs", "secret") == 302 and entetes_vus.get("/arrivee") is None)
        code, entetes, _ = reponse_directe(base + "/ailleurs")
        verifie("reponse_directe : la redirection rendue, pas suivie", code == 302 and entetes["Location"].endswith("/arrivee"))
        code, _, corps = reponse_directe(base + "/ok")
        verifie("reponse_directe : code et corps", (code, corps) == (200, b"ok"))
        port_mort = HTTPServer(("127.0.0.1", 0), Serveur)
        adresse_morte = f"http://127.0.0.1:{port_mort.server_port}/"
        port_mort.server_close()
        try:
            statut(adresse_morte)
            verifie("serveur injoignable → Illisible", False)
        except Illisible:
            verifie("serveur injoignable → Illisible, jamais un code", True)
            verifie("… et c'est une panne", notee())
    finally:
        ATTENTES, ATTENTES_PANNE, PLAFOND_ATTENTE = avant
        _attendu, _plafond_atteint = 0.0, False
        serveur.shutdown()
    try:
        os.environ["GH_TOKEN"] = "jeton-ci"
        verifie("jeton d'environnement envoyé à api.github.com", _requete("https://api.github.com/x").get_header("Authorization") == "Bearer jeton-ci")
        verifie("… et à aucun autre hôte", _requete("https://raw.githubusercontent.com/x").get_header("Authorization") is None)
        verifie("… ni à un hôte qui l'imite", _requete("https://api.github.com.evil.example/x").get_header("Authorization") is None)
        verifie("jeton explicite toujours envoyé", _requete("https://example.com/x", "a").get_header("Authorization") == "Bearer a")
    finally:
        os.environ.clear()
        os.environ.update(environ)
        dossier.cleanup()
    print("selftest : OK" if echecs == 0 else f"selftest : {echecs} ÉCHEC(S)")
    return 1 if echecs else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    print("Module. Usage : python3 scripts/lecture_distante.py --selftest")
    sys.exit(1)
