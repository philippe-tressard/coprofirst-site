#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# copie_depots.py — la copie locale des dépôts publics que les contrôles lisent
# (coprofirst, coprofirst-ios, coprofirst-android) : git la récupère en une fois, puis
# chaque fichier se lit sur le disque. Une trentaine de fichiers demandés un par un à
# GitHub, et un seul 503 qui dure rendait la concordance INCONNU (coprofirst-site#321).
# Module, pas commande : lecture_distante.lire() y mène seule une adresse brute de
# GitHub, et porte les réessais. Ici, UN essai, et la lecture.
#
# La copie est superficielle (le dernier commit) et sans filtre : mesuré le 27/12/2026,
# 3 requêtes par dépôt et 16 Mo pour les trois. Un filtre laisserait des fichiers absents,
# que git irait chercher un par un : une liste de dossiers à tenir, pour 3 secondes.
#
# Où elle vit : COPIE_DEPOTS si elle est posée ; en CI, RUNNER_TEMP, vidé à chaque passage
# et commun à toutes ses étapes ; au poste, un dossier jetable par commande. Jamais dans
# le dépôt du site : le jeton qu'actions/checkout y laisse ne doit pas partir d'ici.
#
# Ce qu'elle ne sait pas lire (standards/04 §12) : une branche dont le nom porte un « / ».
import os
import re
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

GITHUB = "https://github.com"
BRUTE = re.compile(r"https://raw\.githubusercontent\.com/([\w.-]+/[\w.-]+)/([\w.-]+)/(.+)")
DELAI = 90  # secondes pour un essai ; un échange figé est coupé par http.lowSpeedTime avant
# Ce que git dit d'un refus, et non d'une panne : y revenir ne changerait rien.
DEFINITIF = re.compile(r"couldn't find remote ref|repository .* not found|could not read Username|returned error: 4(?!29)\d\d")
_jetable: tempfile.TemporaryDirectory | None = None


class Echec(Exception):
    """La récupération a échoué ; `passager` : un nouvel essai peut réussir."""

    def __init__(self, message: str, passager: bool):
        super().__init__(message)
        self.passager = passager


class Absent(Exception):
    """Le dépôt est lu, et ce fichier n'y est pas : un fait, pas une panne."""


def adresse_brute(origine: str) -> tuple[str, str, str] | None:
    """(dépôt, version, chemin) d'une adresse de raw.githubusercontent.com, ou None."""
    m = BRUTE.fullmatch(origine)
    return m.groups() if m else None


def _depot_local(depot: str) -> Path:
    global _jetable
    dossier = os.environ.get("COPIE_DEPOTS")
    if not dossier and os.environ.get("RUNNER_TEMP"):
        dossier = os.path.join(os.environ["RUNNER_TEMP"], "copie-depots")
    if not dossier:
        _jetable = _jetable or tempfile.TemporaryDirectory(prefix="copie-depots-")
        dossier = _jetable.name
    return Path(dossier) / (depot.replace("/", "__") + ".git")


def _git(*args: str) -> tuple[int, bytes, str]:
    """(code, sortie, erreurs) de git, sans rien du dépôt courant (un hook exporte GIT_DIR),
    sans question posée ni identifiant envoyé."""
    env = {c: v for c, v in os.environ.items() if not c.startswith("GIT_") or c.startswith("GIT_TRACE")}
    env |= {"LC_ALL": "C", "GIT_TERMINAL_PROMPT": "0"}
    try:
        p = subprocess.Popen(["git", "-c", "credential.helper=", "-c", "http.lowSpeedLimit=1000", "-c", "http.lowSpeedTime=20", *args],
                             env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    except OSError as e:
        raise Echec(f"git ne se lance pas ({e})", passager=False)
    try:
        sortie, erreurs = p.communicate(timeout=DELAI)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)  # git et son git-remote-https, qui tiendrait la sortie ouverte
        p.communicate()
        raise Echec(f"git n'a pas fini en {DELAI} s", passager=True)
    return p.returncode, sortie, erreurs.decode("utf-8", "replace").strip()


def copier(depot: str, versions: list[str]) -> None:
    """UN essai : le dernier commit de chaque version (branche ou étiquette), ensemble."""
    local = _depot_local(depot)
    if not (local / "HEAD").exists():
        local.parent.mkdir(parents=True, exist_ok=True)
        code, _, erreurs = _git("init", "-q", "--bare", str(local))
        if code:
            raise Echec(f"{local} : {erreurs}", passager=False)
    for verrou in local.glob("*.lock"):  # laissé par un essai coupé
        verrou.unlink()
    code, _, erreurs = _git("-C", str(local), "fetch", "-q", "--depth", "1", "--no-tags", f"{GITHUB}/{depot}",
                            *(f"+{v}:refs/copie/{v}" for v in versions))
    if code:
        raise Echec(" ; ".join(erreurs.splitlines()) or f"git fetch : code {code}", passager=not DEFINITIF.search(erreurs))


def etiquettes(depot: str) -> list[str]:
    """Les étiquettes du dépôt distant, sans rien copier. UN essai."""
    code, sortie, erreurs = _git("ls-remote", "--tags", "--refs", f"{GITHUB}/{depot}")
    if code:
        raise Echec(" ; ".join(erreurs.splitlines()) or f"git ls-remote : code {code}", passager=not DEFINITIF.search(erreurs))
    return [ligne.split("refs/tags/", 1)[1] for ligne in sortie.decode().splitlines() if "refs/tags/" in ligne]


def commit(depot: str, version: str) -> str | None:
    """Le commit copié pour cette version, abrégé ; None si elle n'est pas là."""
    local = _depot_local(depot)
    if not (local / "HEAD").exists():
        return None
    code, sortie, _ = _git("-C", str(local), "rev-parse", "-q", "--verify", f"refs/copie/{version}^{{commit}}")
    return sortie.decode()[:7] if code == 0 else None


def contenu(depot: str, version: str, chemin: str) -> bytes:
    """Le fichier, d'une version déjà copiée. Absent s'il n'y est pas."""
    local, objet = str(_depot_local(depot)), f"refs/copie/{version}:{chemin}"
    if _git("-C", local, "rev-parse", "-q", "--verify", objet)[0]:
        raise Absent(f"absent du dépôt (commit {commit(depot, version)})")
    code, sortie, erreurs = _git("-C", local, "cat-file", "blob", objet)
    if code:
        raise Echec(erreurs, passager=False)
    return sortie


def selftest() -> int:
    """lecture_distante.lire() devant un vrai serveur git local, qui tombe en panne sur
    commande : ce que le contrôle reçoit, et le nombre de requêtes parties."""
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    import lecture_distante as lecture

    moi = sys.modules["copie_depots"]  # celui que lecture_distante emploie, pas __main__
    echecs, pannes, requetes = 0, [], []

    def verifie(nom: str, ok: bool) -> None:
        nonlocal echecs
        echecs += not ok
        print(f"  {'ok     ' if ok else 'ÉCHEC  '} {nom}")

    class Serveur(BaseHTTPRequestHandler):
        """git http-backend, derrière les pannes de la liste `pannes` (un code par requête,
        « fige » : rien n'est répondu)."""
        protocol_version = "HTTP/1.0"

        def do_GET(self):
            requetes.append((self.path, self.headers.get("Authorization")))
            corps = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            panne = pannes.pop(0) if pannes else None
            if panne == "fige":
                fin.wait(10)
                return
            if panne:
                self.send_error(panne)
                return
            chemin, _, question = self.path.partition("?")
            env = {"PATH": os.environ["PATH"], "GIT_PROJECT_ROOT": str(origines), "GIT_HTTP_EXPORT_ALL": "1", "REQUEST_METHOD": self.command,
                   "PATH_INFO": chemin, "QUERY_STRING": question, "CONTENT_TYPE": self.headers.get("Content-Type", ""),
                   "CONTENT_LENGTH": str(len(corps)), "HTTP_CONTENT_ENCODING": self.headers.get("Content-Encoding", ""),
                   "GIT_PROTOCOL": self.headers.get("Git-Protocol", "")}
            sortie = subprocess.run(["git", "http-backend"], input=corps, env=env, capture_output=True).stdout
            entetes, _, reste = sortie.partition(b"\r\n\r\n")
            lignes = [l.split(": ", 1) for l in entetes.decode().splitlines()]
            code = next((int(v[:3]) for c, v in lignes if c == "Status"), 200)
            self.send_response(code)
            for cle, valeur in lignes:
                self.send_header(cle, valeur)
            self.end_headers()
            self.wfile.write(reste)

        do_POST = do_GET

        def log_message(self, *_):
            pass

    environ, avant = os.environ.copy(), (moi.GITHUB, moi.DELAI, lecture.ATTENTES_PANNE, lecture.PLAFOND_ATTENTE)
    with tempfile.TemporaryDirectory() as d:
        origines, fin, sorties = Path(d) / "origines", threading.Event(), Path(d) / "sorties"
        source = origines / "p" / "d"
        source.mkdir(parents=True)

        def git(*a: str) -> None:
            code, _, erreurs = _git("-C", str(source), "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                                    "-c", "tag.gpgsign=false", "-c", "core.hooksPath=/dev/null", *a)
            if code:
                raise RuntimeError(erreurs)

        git("init", "-q", "-b", "main")
        for n in range(30):
            (source / f"f{n}.txt").write_text(f"publié {n}", encoding="utf-8")
        git("add", "."), git("commit", "-qm", "1"), git("tag", "-am", "v", "v1.2.3")
        for n in range(30):
            (source / f"f{n}.txt").write_text(f"été {n}", encoding="utf-8")
        git("commit", "-qam", "2")

        serveur = ThreadingHTTPServer(("127.0.0.1", 0), Serveur)
        serveur.daemon_threads = True
        threading.Thread(target=serveur.serve_forever, daemon=True).start()

        def jouer(nom: str, *tombe) -> None:
            """Un passage neuf : copie vide, rien de retenu, les pannes de `tombe` à venir."""
            os.environ["COPIE_DEPOTS"] = str(Path(d) / nom)
            lecture.oublier()
            sorties.unlink(missing_ok=True)
            requetes.clear()
            pannes[:] = tombe

        def lu(fichier: str, version: str = "main", depot: str = "p/d") -> str:
            try:
                return lecture.lire(f"https://raw.githubusercontent.com/{depot}/{version}/{fichier}")
            except lecture.Illisible as e:
                return f"Illisible {e}"

        def notes() -> set[str]:
            return set(sorties.read_text(encoding="utf-8").split()) if sorties.exists() else set()

        os.environ["GITHUB_OUTPUT"] = str(sorties)  # jamais celles de la vraie étape
        os.environ["GH_TOKEN"] = "jeton-ci"
        os.environ["GIT_DIR"] = d  # ce qu'un hook exporte : la copie n'en tient pas compte
        moi.GITHUB, lecture.ATTENTES_PANNE = f"http://127.0.0.1:{serveur.server_port}", (0, 0, 0, 0)
        try:
            jouer("sain")
            lecture.copier("p/d", ["main", "v1.2.3"])
            parties = len(requetes)
            verifie(f"deux versions copiées ensemble en {parties} requêtes, trois au plus", 0 < parties <= 3)
            verifie("trente fichiers lus ensuite sur le disque, sans une requête de plus",
                    [lu(f"f{n}.txt") for n in range(30)] == [f"été {n}" for n in range(30)] and len(requetes) == parties)
            verifie("l'étiquette rend son propre texte", lu("f3.txt", "v1.2.3") == "publié 3" and len(requetes) == parties)
            verifie("aucun jeton envoyé", all(jeton is None for _, jeton in requetes))
            verifie("rien noté pour l'alerte", not notes())
            r = lu("parti.txt")
            verifie("fichier absent du dépôt → Illisible, dit absent, sans requête", r.startswith("Illisible") and "absent du dépôt" in r and len(requetes) == parties)
            verifie("… noté comme un écart, pas comme une panne", notes() == {"ecart=oui"})
            verifie("les étiquettes du dépôt se listent", moi.etiquettes("p/d") == ["v1.2.3"])
            jouer("version-absente")
            r = lu("f1.txt", "v9.9.9")
            verifie("version absente → Illisible sans réessai ni panne", r.startswith("Illisible") and len(requetes) <= 2 and "panne=oui" not in notes())
            jouer("depot-absent")
            verifie("dépôt absent → Illisible sans réessai ni panne", lu("f1.txt", depot="p/x").startswith("Illisible") and len(requetes) == 1 and not notes())
            jouer("revenu", 503, 503, 429)
            verifie("en panne trois fois puis revenu → le texte", lu("f1.txt") == "été 1")
            verifie("… et aucune panne notée", not notes())
            jouer("coupe-en-route", None, None, 503)
            verifie("panne au milieu de la récupération, puis revenu → le texte", lu("f1.txt") == "été 1")
            jouer("en-panne", *[503] * 40)
            r = lu("f1.txt")
            verifie("panne qui dure → Illisible après 5 essais, jamais un texte", r.startswith("Illisible") and "503" in r and len(requetes) == 5)
            verifie("… la panne notée pour l'alerte", notes() == {"panne=oui"})
            verifie("… et retenue : le fichier suivant ne rappelle pas le serveur", lu("f2.txt").startswith("Illisible") and len(requetes) == 5)
            lecture.ATTENTES_PANNE, lecture.PLAFOND_ATTENTE = (0.01, 5), 1
            jouer("plafond", *[503] * 40)
            verifie("plafond d'attente atteint → plus d'essai, et le message le dit", "plafond" in lu("f1.txt") and len(requetes) == 2)
            lecture.ATTENTES_PANNE, lecture.PLAFOND_ATTENTE, moi.DELAI = (0, 0, 0, 0), avant[3], 2
            jouer("fige", "fige")
            verifie("serveur figé puis revenu → coupé, réessayé, le texte", lu("f1.txt") == "été 1")
        finally:
            fin.set()
            moi.GITHUB, moi.DELAI, lecture.ATTENTES_PANNE, lecture.PLAFOND_ATTENTE = avant
            lecture.oublier()
            os.environ.clear()
            os.environ.update(environ)
            serveur.shutdown()
    print("selftest : OK" if echecs == 0 else f"selftest : {echecs} ÉCHEC(S)")
    return 1 if echecs else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        import copie_depots
        sys.exit(copie_depots.selftest())
    print("Module. Usage : python3 scripts/copie_depots.py --selftest")
    sys.exit(1)
