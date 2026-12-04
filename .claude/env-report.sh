#!/bin/bash
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# env-report.sh — rapport d'environnement injecté au démarrage de session.
# L'étiquette et la banque de mémoire découlent du répertoire de lancement, pas de
# la demande : une session ouverte ailleurs écrit ses mémoires au mauvais endroit
# (~/.claude/CLAUDE.md §3).
#
# Il n'affiche que l'état VIVANT : répertoire, dépôt et branche, l'alerte de
# répertoire, l'emplacement de CoproFirst. Le projet, l'étiquette, la banque de
# mémoire et les garde-fous, le hook global les affiche depuis le registre : recopiés
# ici, ils divergeaient au premier changement (skill nouveau-projet §2,
# coprofirst-site#192). Le site n'a pas de session cloud, où ce hook ne tourne pas.
# Garde-fou : `bash .claude/env-report.sh --selftest`, lancé par scripts/controles.sh.
#
# Le répertoire attendu et l'emplacement de CoproFirst se
# lisent dans ~/.claude/projets.json, pour le poste courant (clé « macos » ou
# « windows ») : recopiés ici, ils annonçaient le chemin Windows sur le Mac et
# criaient « répertoire inattendu » à chaque session (05/11/2026). Registre
# illisible : INCONNU, jamais une alerte ni un silence de complaisance.
set -uo pipefail

# Autotest (coprofirst-site#192) : le rapport est EXÉCUTÉ, pas relu, contre un registre
# factice posé dans un HOME temporaire — la CI n'a ni le registre ni le dossier du poste.
# Compatible avec le bash 3.2 d'Apple. Sortie : 0 tout juste, 1 un écart, 2 INCONNU.
if [ "${1:-}" = "--selftest" ]; then
  ok=0; ko=0
  script="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/$(basename "${BASH_SOURCE[0]}")"
  tmp=$(mktemp -d) || { echo "INCONNU : mktemp a échoué" >&2; exit 2; }
  trap 'rm -rf "$tmp"' EXIT
  mkdir -p "$tmp/maison/.claude" "$tmp/sans" "$tmp/projet" "$tmp/ailleurs"
  # Python écrit le chemin du projet sous SA forme (C:\… sous Git Bash, celle que le
  # rapport relit) et le rend : un /tmp/… de bash ne se comparerait pas.
  ( cd "$tmp/projet" && python3 - "$tmp/maison/.claude/projets.json" > "$tmp/chemin" <<'PY'
import json, os, sys
ici = os.getcwd(); r = {"macos": ici, "windows": ici}
json.dump({"projets": [
    {"nom": "CoproFirst-Site", "repertoire": r, "etiquette": "etiquette-factice", "memoire": "banque-factice"},
    {"nom": "5Hostachy", "repertoire": r}]}, open(sys.argv[1], "w", encoding="utf-8"))
print(ici)
PY
  ) || { echo "INCONNU : registre factice non écrit" >&2; exit 2; }
  projet=$(cat "$tmp/chemin")
  [ -n "$projet" ] || { echo "INCONNU : chemin du projet factice vide" >&2; exit 2; }
  cas() { # cas <libellé> <répertoire> <HOME> <motif> <0 absent | 1 présent>
    local n; n=$(cd "$2" && HOME="$3" bash "$script" | grep -cE "$4")
    if { [ "$5" = 0 ] && [ "$n" -eq 0 ]; } || { [ "$5" = 1 ] && [ "$n" -gt 0 ]; }; then ok=$((ok+1))
    else ko=$((ko+1)); echo "KO : $1 ($n ligne(s))" >&2; fi
  }
  # Ce que le hook global affiche depuis le registre ne se recopie pas ici
  # (skill nouveau-projet §2) : une recopie diverge au premier changement.
  for h in maison sans; do
    cas "$h : ni projet ni étiquette" "$tmp/projet" "$tmp/$h" '^  (Projet|Étiquette) +:|etiquette-factice' 0
    cas "$h : pas de banque"          "$tmp/projet" "$tmp/$h" '^  Mémoire +:|banque-factice' 0
    cas "$h : pas de garde-fou"       "$tmp/projet" "$tmp/$h" '^  Écrans +:' 0
    cas "$h : le dépôt et la branche" "$tmp/projet" "$tmp/$h" '^  Dépôt/branche +:' 1
  done
  # L'état vivant, lui, reste.
  cas "concordant : aucune alerte"   "$tmp/projet"   "$tmp/maison" 'RÉPERTOIRE' 0
  cas "discordant : l'alerte"        "$tmp/ailleurs" "$tmp/maison" 'RÉPERTOIRE INATTENDU' 1
  cas "registre absent : INCONNU"    "$tmp/projet"   "$tmp/sans"   'RÉPERTOIRE : INCONNU' 1
  cas "le produit lu au registre"    "$tmp/projet"   "$tmp/maison" "^  Produit décrit: $projet " 1
  echo "env-report --selftest : $ok OK, $ko KO"
  # Aucun cas jugé n'est pas un succès (standards/04 §2) : l'autotest n'a pas tourné.
  [ "$ok" -gt 0 ] || { echo "INCONNU : aucun cas jugé" >&2; exit 2; }
  [ "$ko" -eq 0 ] || exit 1
  exit 0
fi

COURANT=$(pwd)
REGISTRE=$(python3 - "$HOME/.claude/projets.json" <<'PY' 2>/dev/null
import json, os, sys
poste = "windows" if sys.platform.startswith(("win", "cygwin", "msys")) else "macos"
d = json.load(open(sys.argv[1], encoding="utf-8"))
projets = {p["nom"]: p for p in (d["projets"] if isinstance(d, dict) and "projets" in d else d)}
site, produit = projets["CoproFirst-Site"], projets["5Hostachy"]
attendu = site["repertoire"][poste]
# Python lit le répertoire courant sous la même forme que le registre (C:\… sous
# Windows, là où le pwd de Git Bash rend /c/…) : la comparaison se fait ici.
egal = os.path.normcase(os.path.realpath(os.getcwd())) == os.path.normcase(os.path.realpath(attendu))
print(attendu); print(produit["repertoire"][poste]); print("oui" if egal else "non")
PY
)
if [ -n "$REGISTRE" ]; then
  { read -r ATTENDU; read -r PRODUIT; read -r ICI; } <<< "$REGISTRE"
else
  ATTENDU=""; PRODUIT="INCONNU"
fi
echo "═══════════════ ENVIRONNEMENT DE TRAVAIL ═══════════════"
echo "  Répertoire    : $COURANT"
echo "  Dépôt/branche : $(git config --get remote.origin.url 2>/dev/null || echo 'aucun dépôt distant') [$(git branch --show-current 2>/dev/null)]"
echo "  Produit décrit: $PRODUIT (CoproFirst) — vérifier chaque affirmation dans son README"
if [ -z "$ATTENDU" ]; then
  echo "  ⚠️  RÉPERTOIRE : INCONNU (registre illisible) — vérifie-le avant d'agir."
elif [ "$ICI" != "oui" ]; then
  echo "  ⚠️  RÉPERTOIRE INATTENDU (attendu $ATTENDU) — signale-le à l'utilisateur"
  echo "      AVANT d'agir : mémoires et étiquette partiront au mauvais endroit."
fi
echo "  → Reprends cette ligne en tête de ta 1ʳᵉ réponse."
echo "════════════════════════════════════════════════════════"
