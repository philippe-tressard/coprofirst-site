#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# signaler-echec-ci.py — un workflow rouge sur main, ou un passage planifié qui
# échoue, ouvre un ticket : la trace qu'on ne peut pas manquer (standards/07 §1).
#
# Le 30/10/2026, la CI était rouge sur main depuis cinq jours, et le passage
# quotidien de la concordance depuis sept, sans que personne ne le voie : le
# courriel de GitHub sur un workflow planifié ne partait pas, ou ne se lisait pas.
# Un ticket, lui, compte parmi les issues ouvertes que chaque
# session trie.
#
# Quand : un passage planifié (schedule, toujours sur main), ou un push ou un
# lancement à la main (workflow_dispatch) sur main. Jamais sur une PR ni une autre
# branche — la branche du robot de version-produit.yml comprise, dont la CI tourne
# sur sa PR : son auteur voit le rouge là où il travaille.
# Dédoublonnage : un seul ticket ouvert par workflow, reconnu à son titre exact ; un
# échec suivant y ajoute un commentaire, au plus un toutes les DELAI_HEURES PAR CAUSE
# (job et étape, contrôle nommé, ou panne distante) : un passage horaire en échec ferait
# sinon 24 messages par jour. Une cause neuve, ou illisible, s'écrit tout de suite ; un
# commentaire à la main ne prolonge aucun silence (standards/07 §3, coprofirst-ios#841).
# Le ticket se ferme à la main, avec le passage revenu au vert qui le prouve.
#
# Usage (le pas final de chaque job, `if: failure()`, GH_TOKEN et ETAPES posés ; chaque
# autre pas porte un `id`, sans quoi son échec ne se nommerait pas) :
#         python3 scripts/signaler-echec-ci.py --signaler
#         python3 scripts/signaler-echec-ci.py --verifier   chaque job a ce pas final
#         python3 scripts/signaler-echec-ci.py --selftest
# Sortie : 0 rien à signaler ou signalé, 1 écart (--verifier) ou envoi impossible.
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
WORKFLOWS = RACINE / ".github" / "workflows"
SCRIPT = "scripts/signaler-echec-ci.py"
ETIQUETTES = ("bug", "priorité haute")
DELAI_HEURES = 12
PANNE = "panne d'un serveur distant"
ROBOT = ("github-actions", "app/github-actions")  # l'auteur d'un commentaire, celui d'un ticket


def titre(workflow: str) -> str:
    return f"CI rouge : {workflow}"


def causes(env: dict) -> list[str]:
    """Fonction PURE. Ce qui est tombé, une cause par étape en échec : job et étape, avec le
    contrôle que l'étape nomme (sortie `cause`). Une panne de serveur distant (sortie
    `panne`, lecture_distante.py) est la même cause où qu'elle frappe, sauf si l'étape a
    aussi trouvé un écart. Liste vide : illisible. ETAPES : le contexte `steps` en JSON."""
    try:
        etapes = json.loads(env.get("ETAPES", ""))
        tombees = {nom: e.get("outputs") or {} for nom, e in etapes.items() if e.get("outcome") == "failure"}
    except (ValueError, AttributeError):
        return []
    trouvees = set()
    for nom, sorties in tombees.items():
        if sorties.get("panne") and not sorties.get("ecart"):
            trouvees.add(PANNE)
        else:
            detail = f" / {sorties['cause']}" if sorties.get("cause") else ""
            trouvees.add(f"{env.get('GITHUB_JOB', '?')} / {nom}{detail}")
    return sorted(trouvees)


def marque(cause: str) -> str:
    """Ce qui fait reconnaître une cause dans un signalement : une empreinte, qu'aucun
    texte de la cause ne peut casser."""
    return f"<!-- alerte-ci {hashlib.sha256(cause.encode()).hexdigest()[:16]} -->"


def tues(ticket: dict, lesquelles: list[str], maintenant: datetime) -> list[str]:
    """Fonction PURE. Les causes que l'alerte a signalées au ticket il y a moins de
    DELAI_HEURES. Seuls comptent ses écrits à elle : ni la dernière modification du
    ticket, ni un commentaire écrit à la main (coprofirst-ios#841)."""
    limite, recents = maintenant - timedelta(hours=DELAI_HEURES), ""
    for ecrit in [ticket, *ticket.get("comments", [])]:
        date = datetime.fromisoformat(ecrit.get("createdAt", "1970-01-01T00:00:00Z").replace("Z", "+00:00"))
        if (ecrit.get("author") or {}).get("login") in ROBOT and date > limite:
            recents += ecrit.get("body", "")
    return [c for c in lesquelles if marque(c) in recents]


def decider(evenement: str, ref: str, workflow: str, ticket: dict | None, lesquelles: list[str], maintenant: datetime):
    """Fonction PURE. ("rien", raison) | ("creer", titre) | ("commenter", numéro).
    ticket : celui du workflow s'il est ouvert, {number, body, createdAt, author, comments}."""
    if evenement != "schedule" and not (evenement in ("push", "workflow_dispatch") and ref == "refs/heads/main"):
        return ("rien", f"{evenement} sur {ref} : le rouge se voit là où l'on travaille")
    if ticket is None:
        return ("creer", titre(workflow))
    if lesquelles and tues(ticket, lesquelles, maintenant) == lesquelles:
        return ("rien", f"{' ; '.join(lesquelles)} : déjà signalé au ticket {ticket['number']} "
                        f"il y a moins de {DELAI_HEURES} h")
    return ("commenter", ticket["number"])


def corps(env: dict) -> str:
    """L'exécution courante, et elle seule (standards/07 §4)."""
    adresse = f"{env.get('GITHUB_SERVER_URL', 'https://github.com')}/{env.get('GITHUB_REPOSITORY', '?')}"
    lesquelles = causes(env)
    dites = "\n".join(f"- `{c.replace('`', '')}`" for c in lesquelles) or "- illisible : l'étape tombée n'a pas pu être lue"
    return (f"Le workflow « {env.get('GITHUB_WORKFLOW', '?')} » a échoué "
            f"({env.get('GITHUB_EVENT_NAME', '?')}, commit {env.get('GITHUB_SHA', '?')[:7]}) : "
            f"{adresse}/actions/runs/{env.get('GITHUB_RUN_ID', '?')}\n\n"
            f"Cause :\n{dites}\n\n"
            f"Signalé par `{SCRIPT}`. Un échec suivant du même workflow s'ajoute ici en "
            f"commentaire, au plus un par cause toutes les {DELAI_HEURES} h ; fermer quand il est "
            f"revenu au vert, avec le passage qui le prouve.\n" + "\n".join(map(marque, lesquelles)))


def ticket_ouvert(depot: str, workflow: str, gh) -> dict | None:
    """Le ticket ouvert du workflow, avec ses commentaires. S'ils ne se lisent pas, le
    ticket seul : rien ne prouve alors un signalement, et l'alerte parle."""
    for t in json.loads(gh(["issue", "list", "-R", depot, "--state", "open",
                            "--limit", "200", "--json", "number,title"])):
        if t.get("title") == titre(workflow):
            try:
                return {**json.loads(gh(["issue", "view", str(t["number"]), "-R", depot,
                                         "--json", "body,createdAt,author,comments"])), "number": t["number"]}
            except (ValueError, TypeError, subprocess.CalledProcessError) as e:
                print(f"signaler-echec-ci : commentaires du ticket {t['number']} illisibles ({e}), l'alerte part")
                return {"number": t["number"]}
    return None


def signaler(env: dict, gh) -> int:
    """gh(liste d'arguments) -> stdout, ou lève CalledProcessError. Injecté pour le selftest."""
    depot = env.get("GITHUB_REPOSITORY", "")
    workflow = env.get("GITHUB_WORKFLOW", "")
    if not depot or not workflow:
        print("::error::GITHUB_REPOSITORY ou GITHUB_WORKFLOW absent : rien n'a été signalé")
        return 1
    try:
        geste, valeur = decider(env.get("GITHUB_EVENT_NAME", ""), env.get("GITHUB_REF", ""), workflow,
                                ticket_ouvert(depot, workflow, gh), causes(env), datetime.now(timezone.utc))
        if geste == "rien":
            print(f"signaler-echec-ci : rien à signaler ({valeur})")
            return 0
        if geste == "commenter":
            gh(["issue", "comment", str(valeur), "-R", depot, "--body", corps(env)])
            print(f"signaler-echec-ci : commentaire ajouté au ticket {depot}#{valeur}")
            return 0
        base = ["issue", "create", "-R", depot, "--title", valeur, "--body", corps(env)]
        try:
            print(gh(base + [a for e in ETIQUETTES for a in ("--label", e)]).strip())
        except subprocess.CalledProcessError:
            # Une étiquette renommée ne doit pas taire l'alerte : le ticket part sans elle.
            print(gh(base).strip())
        return 0
    except (OSError, ValueError, subprocess.CalledProcessError) as e:
        print(f"::error::signaler-echec-ci : le ticket n'a pas pu être ouvert ({e})")
        return 1


def gh_reel(args: list[str]) -> str:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=True).stdout


def verifier(dossier: Path) -> list[str]:
    """Chaque job de chaque workflow finit par le pas `if: failure()` qui lance ce
    script : un workflow ajouté sans lui serait de nouveau un rouge muet."""
    ecarts = []
    fichiers = sorted(dossier.glob("*.yml")) + sorted(dossier.glob("*.yaml"))
    if not fichiers:
        return [f"INCONNU  aucun workflow dans {dossier}"]
    for f in fichiers:
        texte = f.read_text(encoding="utf-8")
        jobs = len(re.findall(r"^\s+runs-on:", texte, re.M))
        pas = re.findall(r"^\s+- [^\n]*(?:\n(?!\s+- )[^\n]*)*", texte, re.M)
        alertes = [p for p in pas if SCRIPT in p and "--signaler" in p]
        if len(alertes) != jobs or not all(re.search(r"if: failure\(\)\s*$", p, re.M) for p in alertes):
            ecarts.append(f"ALERTE   {f.name} : {jobs} job(s), {len(alertes)} pas `if: failure()` → {SCRIPT} --signaler")
        if any("ETAPES: ${{ toJSON(steps) }}" not in p for p in alertes):
            ecarts.append(f"ETAPES   {f.name} : le pas d'alerte ne reçoit pas `ETAPES: ${{{{ toJSON(steps) }}}}`")
        for p in pas:
            if re.match(r"\s+- (?:name|uses|run|if|id):", p) and p not in alertes and not re.search(r"^\s+(?:- )?id: [\w-]+\s*$", p, re.M):
                ecarts.append(f"ID       {f.name} : « {p.strip().splitlines()[0]} » sans `id`, son échec serait illisible")
        if not re.search(r"^\s+issues: write\s*(?:#.*)?$", texte, re.M):
            ecarts.append(f"DROIT    {f.name} : permissions sans `issues: write`, le ticket ne pourrait pas s'ouvrir")
        # Le pas d'alerte est le dernier de son job : un pas après lui ne serait pas couvert.
        for job in re.split(r"^  [\w-]+:\s*$", texte, flags=re.M)[1:]:
            etapes = re.findall(r"^\s+- (?:name|uses|run|if):", job, re.M)
            if etapes and SCRIPT not in job[job.rfind(etapes[-1]):]:
                ecarts.append(f"ORDRE    {f.name} : le pas d'alerte n'est pas le dernier du job")
    return ecarts


def selftest() -> int:
    echecs = 0

    def cas(libelle, obtenu, attendu):
        nonlocal echecs
        print(f"  {'ok    ' if obtenu == attendu else 'ÉCHEC '}  {libelle} → {obtenu}")
        echecs += obtenu != attendu

    t = datetime(2026, 11, 6, 12, tzinfo=timezone.utc)
    robot = {"author": {"login": "github-actions"}}
    hier = {"number": 7, "title": titre("CI"), "comments": [], "author": {"login": "app/github-actions"},
            "createdAt": "2026-11-05T06:00:00Z", "body": marque("j / a")}
    recent = {**hier, "comments": [{**robot, "createdAt": "2026-11-06T11:30:00Z", "body": marque("j / a")}]}
    ici = ["j / a"]
    cas("push sur main, aucun ticket", decider("push", "refs/heads/main", "CI", None, ici, t)[0], "creer")
    cas("passage planifié, ticket ouvert hier", decider("schedule", "refs/heads/main", "CI", hier, ici, t), ("commenter", 7))
    cas("passage horaire, signalé il y a 30 min", decider("schedule", "refs/heads/main", "CI", recent, ici, t)[0], "rien")
    cas("lancé à la main sur main", decider("workflow_dispatch", "refs/heads/main", "X", None, ici, t)[0], "creer")
    cas("lancé à la main sur une autre branche", decider("workflow_dispatch", "refs/heads/version", "CI", None, ici, t)[0], "rien")
    cas("pull request", decider("pull_request", "refs/pull/3/merge", "CI", None, ici, t)[0], "rien")
    cas("push sur une autre branche", decider("push", "refs/heads/fix/x", "CI", None, ici, t)[0], "rien")
    for libelle, etapes in [("absentes", None), ("vides", ""), ("pas du JSON", "{"), ("une liste", "[]"), ("aucune tombée", "{}")]:
        cas(f"étapes {libelle} : cause illisible", causes({} if etapes is None else {"ETAPES": etapes}), [])

    # L'envoi lui-même, gh simulé : prouve que la commande part, et laquelle.
    env = {"GITHUB_REPOSITORY": "o/d", "GITHUB_WORKFLOW": "CI", "GITHUB_EVENT_NAME": "schedule",
           "GITHUB_REF": "refs/heads/main", "GITHUB_RUN_ID": "42", "GITHUB_SHA": "abcdef0123"}

    def simule(ouverts, refuse_etiquette=False, panne=False, vue_en_panne=False):
        appels = []

        def gh(args):
            appels.append(args)
            if panne:
                raise subprocess.CalledProcessError(1, "gh")
            if args[:2] == ["issue", "list"]:
                return json.dumps(ouverts)
            if args[:2] == ["issue", "view"]:
                if vue_en_panne:
                    raise subprocess.CalledProcessError(1, "gh")
                return json.dumps(ouverts[0])
            if refuse_etiquette and "--label" in args:
                raise subprocess.CalledProcessError(1, "gh")
            return "https://github.com/o/d/issues/9\n"
        return signaler(env, gh), [a[:2] + (["--label"] if "--label" in a else []) for a in appels], appels

    code, gestes, appels = simule([])
    cas("création : la commande part", (code, gestes[-1]), (0, ["issue", "create", "--label"]))
    cas("création : le corps cite le passage", "/o/d/actions/runs/42" in appels[-1][appels[-1].index("--body") + 1], True)
    cas("dédoublonnage : commentaire", simule([hier])[1][-1], ["issue", "comment"])
    cas("un autre ticket ouvert ne compte pas", simule([{**hier, "title": "autre"}])[1][-1], ["issue", "create", "--label"])
    code, gestes, _ = simule([recent], vue_en_panne=True)
    cas("commentaires illisibles : l'alerte part", (code, gestes[-1]), (0, ["issue", "comment"]))
    code, gestes, _ = simule([], refuse_etiquette=True)
    cas("étiquette refusée : le ticket part sans elle", (code, gestes[-1]), (0, ["issue", "create"]))
    cas("gh en panne : sortie 1, jamais un faux succès", simule([], panne=True)[0], 1)
    cas("dépôt absent : sortie 1", signaler({}, lambda a: "[]"), 1)

    # Le silence, sur un GitHub simulé qui garde ses tickets (coprofirst-ios#841) : à chaque
    # passage, les étapes tombées ; entre deux, des heures ou un commentaire à la main.
    def deroule(*suite) -> int:
        """Le nombre d'écritures de l'alerte (création comprise) au fil de la suite."""
        tickets, ecritures = [], 0
        maintenant = lambda: datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        def gh(args):
            nonlocal ecritures
            corps_recu = args[args.index("--body") + 1] if "--body" in args else ""
            robot = {"body": corps_recu, "createdAt": maintenant()}
            if args[:2] == ["issue", "list"]:
                return json.dumps(tickets)
            if args[:2] == ["issue", "view"]:
                return json.dumps(tickets[0])
            ecritures += 1
            if args[:2] == ["issue", "create"]:
                tickets.append({**robot, "number": 1, "title": args[args.index("--title") + 1], "comments": [],
                                "author": {"login": "app/github-actions"}, "updatedAt": maintenant()})
            else:
                tickets[0]["comments"].append({**robot, "author": {"login": "github-actions"}})
                tickets[0]["updatedAt"] = maintenant()
            return ""

        for geste in suite:
            if isinstance(geste, int):  # des heures passent : tout ce qui est écrit vieillit
                for objet in [*tickets, *(c for x in tickets for c in x["comments"])]:
                    for cle in {"createdAt", "updatedAt"} & objet.keys():
                        date = datetime.fromisoformat(objet[cle].replace("Z", "+00:00")) - timedelta(hours=geste)
                        objet[cle] = date.strftime("%Y-%m-%dT%H:%M:%SZ")
            elif isinstance(geste, str):  # un commentaire à la main
                texte = tickets[0]["body"] if geste == "recopie" else geste
                tickets[0]["comments"].append({"body": texte, "createdAt": maintenant(), "author": {"login": "philippe"}})
                tickets[0]["updatedAt"] = maintenant()
            else:
                signaler({**env, "GITHUB_JOB": "j", "ETAPES": geste if isinstance(geste, bytes) else json.dumps(geste)}, gh)
        return ecritures

    def tombe(*etapes, **sorties):
        return {"depot": {"outcome": "success", "outputs": {}},
                **{e: {"outcome": "failure", "outputs": sorties} for e in etapes}}

    panne = {"panne": "oui"}
    cas("deux causes en une heure : deux écritures", deroule(tombe("a"), 1, tombe("b")), 2)
    cas("deux fois la même : une seule", deroule(tombe("a"), 1, tombe("a")), 1)
    cas("la même, 13 h après : elle reparle", deroule(tombe("a"), 13, tombe("a")), 2)
    cas("un commentaire à la main ne prolonge rien", deroule(tombe("a"), 13, "on regarde", tombe("a")), 2)
    cas("… même s'il recopie le signalement", deroule(tombe("a"), 13, "recopie", tombe("a")), 2)
    cas("a, b, puis a : chaque cause a son silence", deroule(tombe("a"), 1, tombe("b"), 1, tombe("a")), 2)
    cas("b ne prolonge pas le silence de a", deroule(tombe("a"), 7, tombe("b"), 6, tombe("a")), 3)
    cas("deux étapes tombées, dont une neuve : elle parle", deroule(tombe("a"), 1, tombe("a", "b"), 1, tombe("b")), 2)
    cas("même étape, un autre contrôle dedans : elle parle",
        deroule(tombe("a", cause="x.py"), 1, tombe("a", cause="y.py")), 2)
    cas("cause illisible : elle parle à chaque fois", deroule({}, 1, {}), 2)
    # Un serveur distant en panne fait tomber une étape puis une autre : c'est la même
    # cause, sinon chaque 503 de GitHub écrirait à son tour (coprofirst-site#321).
    cas("panne distante sur trois étapes : une écriture",
        deroule(tombe("a", **panne), 1, tombe("b", **panne), 1, tombe("c", **panne)), 1)
    cas("un écart pendant la panne : il parle", deroule(tombe("a", **panne), 1, tombe("a", **panne, ecart="oui")), 2)
    cas("panne, puis écart de la même étape : il parle", deroule(tombe("a", **panne), 1, tombe("a")), 2)

    # Le contrôle des workflows, sur des workflows fabriqués.
    pas = (f"      - name: Alerte\n        if: failure()\n        env:\n          GH_TOKEN: x\n"
           "          ETAPES: ${{ toJSON(steps) }}\n"
           f"        run: python3 {SCRIPT} --signaler\n")
    tete = "on: push\npermissions:\n  issues: write\njobs:\n  a:\n    runs-on: u\n    steps:\n      - run: echo\n        id: a\n"
    with tempfile.TemporaryDirectory() as d:
        dossier = Path(d)
        cas("aucun workflow (cas zéro)", [e.split()[0] for e in verifier(dossier)], ["INCONNU"])
        for libelle, texte, attendu in [
            ("workflow conforme", tete + pas, []),
            ("workflow sans alerte", tete, ["ALERTE", "ORDRE"]),
            ("alerte sans if: failure()", tete + pas.replace("        if: failure()\n", ""), ["ALERTE"]),
            ("sans issues: write", (tete + pas).replace("issues: write", "contents: read"), ["DROIT"]),
            ("issues: write suivi d'un commentaire", (tete + pas).replace("issues: write", "issues: write # x"), []),
            ("pas après l'alerte", tete + pas + "      - run: echo fin\n        id: b\n", ["ORDRE"]),
            ("pas sans id", tete.replace("        id: a\n", "") + pas, ["ID"]),
            ("alerte sans les étapes", tete + pas.replace("toJSON(steps)", "github.job"), ["ETAPES"]),
            ("deux jobs, une alerte", tete + pas + "  b:\n    runs-on: u\n    steps:\n      - run: echo\n        id: b\n",
             ["ALERTE", "ORDRE"]),
        ]:
            (dossier / "w.yml").write_text(texte, encoding="utf-8")
            cas(libelle, [e.split()[0] for e in verifier(dossier)], attendu)
    print("selftest : OK" if echecs == 0 else f"selftest : {echecs} ÉCHEC(S)")
    return 0 if echecs == 0 else 1


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--signaler", action="store_true")
    g.add_argument("--verifier", action="store_true")
    g.add_argument("--selftest", action="store_true")
    args = p.parse_args()
    if args.selftest:
        return selftest()
    if args.signaler:
        return signaler(dict(os.environ), gh_reel)
    ecarts = verifier(WORKFLOWS)
    if ecarts:
        print("\n".join(ecarts))
        return 2 if ecarts[0].startswith("INCONNU") else 1
    print("signaler-echec-ci : OK (chaque job finit par l'alerte d'échec)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
