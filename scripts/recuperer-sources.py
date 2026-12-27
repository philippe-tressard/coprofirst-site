#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# recuperer-sources.py — au début d'un passage de concordance (comptes-demo.yml), copie en
# une fois ce que ses contrôles liront : coprofirst et les deux apps à main, et chaque app
# à sa dernière étiquette publiée (coprofirst-site#296). Les réessais et l'emplacement de
# la copie : lecture_distante.py et copie_depots.py.
#
# Une version oubliée ici ne fausse rien : le contrôle qui la demande la copie lui-même.
# Au poste, rien à lancer d'abord : chaque contrôle copie ce qu'il lit. Pour les jouer
# tous sur une seule copie, la poser dans un dossier neuf (elle ne se rafraîchit pas) :
#   export COPIE_DEPOTS=$(mktemp -d) ; python3 scripts/recuperer-sources.py
#
# Sortie : 0 copié, 2 INCONNU (standards/04 §1), jamais un vert faute d'avoir pu lire.
import sys

import copie_depots
from lecture_distante import Illisible, copier
from section_apps import etiquette_publiee

# Le dépôt, et s'il se lit aussi à sa dernière étiquette publiée (verifier-app-*.py).
DEPOTS = {
    "philippe-tressard/coprofirst": False,
    "philippe-tressard/coprofirst-ios": True,
    "philippe-tressard/coprofirst-android": True,
}


def main() -> int:
    for depot, publie in DEPOTS.items():
        try:
            versions = ["main"] + ([etiquette_publiee(depot)] if publie else [])
            copier(depot, versions)
        except Illisible as e:
            print(f"INCONNU : {e}")
            return 2
        print(f"{depot} : " + ", ".join(f"{v} ({copie_depots.commit(depot, v)})" for v in versions))
    return 0


if __name__ == "__main__":
    sys.exit(main())
