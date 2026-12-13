#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
"""verifier-llms.py — les « Faits utiles » de site/llms.txt disent-ils encore ce que dit
l'accueil ?

llms.txt résume l'accueil pour les assistants IA, à la main : ses puces paraphrasent,
mais reprennent des passages de l'accueil mot pour mot. Le jour où l'accueil change, le
résumé ment sans que rien ne le dise (« sans mise à jour automatique », amputé de « ni
services du registre », coprofirst-site#257). REPRISES déclare chaque passage repris et
l'élément de l'accueil (data-contenu) qui le porte : il doit figurer dans les DEUX.
  - absent de l'accueil : l'accueil a changé — relire la puce de llms.txt, puis la
    reprise ;
  - absent de llms.txt : la puce a changé — la reprise ne sert plus, ou la puce a
    perdu un fait.
Les nombres écrits par les deux, eux, se lisent dans le code du produit
(verifier-faits-produit.py, verifier-comptes-demo.py).

Ce qu'il ne couvre pas (standards/04 §12) : le sens d'une paraphrase, et un fait
nouveau de l'accueil que llms.txt ne dit pas encore.

  python3 scripts/verifier-llms.py              0 conforme, 1 écart, 2 INCONNU
  python3 scripts/verifier-llms.py --selftest
"""
import sys
from pathlib import Path

from lecture_distante import Illisible
from lieux_pages import normaliser, section

SITE = Path(__file__).resolve().parent.parent / "site"

# (data-contenu de l'accueil, passage repris mot pour mot par llms.txt)
REPRISES = (
    ("heros", "Une offre hébergée, payante, est à l'étude"),
    ("cout", "Restent à la charge de la résidence le serveur qui l'héberge et, si elle l'active, "
             "l'assistant IA, facturé par le fournisseur qu'elle choisit, avec sa propre clé"),
    ("cout", "rien n'est encore proposé à la vente"),
    ("cout", "tant que son inscription au registre de CoproFirst n'est pas validée"),
    ("questions", "sa réponse est versée au fil de l'affaire"),
    ("conservation", "une affaire close perd ses pièces jointes et ses auteurs après 2, 5 ou 10 "
                     "exercices selon sa catégorie"),
    ("conservation", "compte inactif depuis deux ans est prévenu, puis supprimé"),
    ("installation", "5 comptes actifs au plus, sans compter ses deux comptes techniques, "
                     "sans mise à jour automatique ni services du registre"),
    ("installation", "transmet les coordonnées de l'administrateur de l'installation et, "
                     "chaque nuit, un rapport sur son état"),
    ("installation", "Une installation sert une copropriété, ou plusieurs"),
    ("installations", "chacune dans sa base, avec ses fichiers et ses textes"),
)


def juger(accueil: str, llms: str, reprises=REPRISES) -> list:
    """Fonction PURE : un écart par ligne. Lève Illisible si un élément manque."""
    llms = normaliser(llms)
    ecarts = []
    for ident, passage in reprises:
        if passage not in section(accueil, f"contenu:{ident}", "index.html"):
            ecarts.append(f"ACCUEIL  data-contenu « {ident} » ne dit plus « {passage} » : relire la puce "
                          "de llms.txt qui le reprend, puis REPRISES")
        if passage not in llms:
            ecarts.append(f"LLMS     llms.txt ne reprend plus « {passage} » (data-contenu « {ident} ») : "
                          "un fait perdu, ou une reprise à retirer de REPRISES")
    return ecarts


def selftest() -> list:
    accueil = ('<p data-contenu="a">Un compte inactif&nbsp;depuis deux ans est prévenu.</p>'
               '<p data-contenu="b">Sans mise à jour ni services.</p>')
    reprises = (("a", "inactif depuis deux ans"), ("b", "mise à jour ni services"))
    echecs = []
    for nom, page, llms, attendu in (
            ("conforme", accueil, "- inactif depuis deux ans ; mise à jour ni services.", []),
            ("puce amputée", accueil, "- inactif depuis deux ans ; mise à jour.", ["LLMS"]),
            ("accueil changé", accueil.replace("deux ans", "trois ans"),
             "- inactif depuis deux ans ; mise à jour ni services.", ["ACCUEIL"])):
        obtenu = [e.split()[0] for e in juger(page, llms, reprises)]
        if obtenu != attendu:
            echecs.append(f"{nom} : {obtenu}, attendu {attendu}")
    try:
        juger("<p>rien</p>", "", reprises)
        echecs.append("élément absent : pas d'INCONNU")
    except Illisible:
        pass
    #  Les fichiers réels se lisent (le contrôle lui-même dit s'ils concordent).
    try:
        juger((SITE / "index.html").read_text(encoding="utf-8"), (SITE / "llms.txt").read_text(encoding="utf-8"))
    except (OSError, Illisible) as exc:
        echecs.append(f"fichiers réels illisibles : {exc}")
    return echecs


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:] == ["--selftest"]:
        e = selftest()
        print("\n".join(e) if e else "verifier-llms : selftest OK")
        sys.exit(1 if e else 0)
    try:
        ecarts = juger((SITE / "index.html").read_text(encoding="utf-8"),
                       (SITE / "llms.txt").read_text(encoding="utf-8"))
    except (OSError, Illisible) as exc:
        print(f"verifier-llms : INCONNU — {exc}")
        sys.exit(2)
    print("\n".join(ecarts + [f"verifier-llms : {f'{len(ecarts)} écart(s)' if ecarts else 'OK'} "
                              f"({len(REPRISES)} reprises)"]))
    sys.exit(1 if ecarts else 0)
