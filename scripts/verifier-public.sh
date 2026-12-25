#!/bin/bash
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# verifier-public.sh — ce que le PUBLIC reçoit sur https://coprofirst.fr est-il le commit
# déployé ? deployer.sh --verifier juge l'origine (le conteneur, par SSH) ; la périphérie
# de Cloudflare peut servir l'ancienne version un moment après un déploiement (20 s à
# 2 min, constaté le 14/10/2026), et l'origine seule disait OK pendant ce temps
# (coprofirst-site#131). deployer.sh l'appelle à la fin de chaque vérification.
#
# Lit, sans contourner le cache (c'est ce que voit le visiteur) : chaque accueil — l'adresse
# de chaque dossier qui porte un index.html dans le commit, « / » et « /en/ »
# (coprofirst-site#202 : la page anglaise n'était comparée qu'à la main) — et la
# feuille commun.css à l'adresse exacte, empreinte ?v= comprise, que l'accueil du commit
# appelle, et les adresses du retour de connexion des apps (verifier-association-apps.py
# --adresses, coprofirst-site#315). Chacune doit être octet pour octet celle du commit (Caddy pose no-transform :
# Cloudflare ne réécrit rien). Un écart est réessayé ESSAIS fois, ATTENTE secondes
# d'intervalle (6 × 30 s par défaut), le temps que la périphérie se renouvelle.
#
# Sortie : 0 identique ; 1 ÉCART qui persiste ; 2 INCONNU (adresse injoignable à chaque
# essai, commit ou feuille illisible) — jamais OK faute d'avoir lu (standards/04 §1).
#
#   bash scripts/verifier-public.sh COMMIT
#   bash scripts/verifier-public.sh --accueils COMMIT   les dossiers servis, un par ligne
#                                   (« » pour la racine) : deployer.sh les lit pour l'origine
#   bash scripts/verifier-public.sh --selftest   (une périphérie simulée, sans réseau)
set -uo pipefail

BASE="${BASE:-https://coprofirst.fr/}"
ESSAIS="${ESSAIS:-6}"
ATTENTE="${ATTENTE:-30}"

lire_url() { curl -fsS --max-time 15 "$1"; }
empreinte() { shasum -a 256 2>/dev/null | cut -d' ' -f1 || sha256sum | cut -d' ' -f1; }

# juger <adresse relative> <empreinte attendue> — un écart par ligne, code 0/1/2.
juger() {
  local chemin="$1" attendu="$2" i corps lu=0 servi=""
  for i in $(seq 1 "$ESSAIS"); do
    # pipefail (en tête) : une lecture en échec fait échouer l'affectation.
    if corps=$(lire_url "$BASE$chemin" | empreinte); then
      lu=1; servi="$corps"
      [ "$servi" = "$attendu" ] && { echo "  ok      public /$chemin"; return 0; }
    fi
    [ "$i" -lt "$ESSAIS" ] && sleep "$ATTENTE"
  done
  if [ "$lu" = 0 ]; then echo "  INCONNU public /$chemin (injoignable à chacun des $ESSAIS essais)"; return 2; fi
  echo "  ÉCART   public /$chemin (le public reçoit autre chose que le commit, après $ESSAIS essais)"
  return 1
}

# accueils <commit> — les dossiers de site/ qui portent un index.html, relatifs au site,
# un par ligne : « » (la racine), « en/ ». Leur adresse sert cet index.html.
accueils() { git ls-tree -r --name-only "$1" -- site 2>/dev/null | sed -n 's|^site/\(\(.*/\)\{0,1\}\)index\.html$|\1|p' | LC_ALL=C sort; }

# verifier <commit> — chaque accueil, la feuille commune et le retour des apps ; le pire des codes.
verifier() {
  local commit="$1" css code=0 r d n=0 a f adresses
  local accueil; accueil=$(git show "$commit:site/index.html" 2>/dev/null) || { echo "  INCONNU public (site/index.html illisible dans $commit)"; return 2; }
  css=$(grep -o 'commun\.css?v=[0-9a-f]*' <<<"$accueil" | head -1)
  [ -n "$css" ] || { echo "  INCONNU public (l'accueil n'appelle pas commun.css?v=)"; return 2; }
  # L'empreinte du fichier lui-même : $(…) retirerait son saut de ligne final.
  while IFS= read -r d; do
    n=$((n + 1))
    juger "$d" "$(git show "$commit:site/${d}index.html" | empreinte)"; r=$?; [ "$r" -gt "$code" ] && code=$r
  done < <(accueils "$commit")
  [ "$n" -gt 0 ] || { echo "  INCONNU public (aucun index.html sous site/ dans $commit)"; return 2; }
  juger "$css" "$(git show "$commit:site/commun.css" | empreinte)"; r=$?; [ "$r" -gt "$code" ] && code=$r
  adresses=$(python3 "$(dirname "${BASH_SOURCE[0]}")/verifier-association-apps.py" --adresses) && [ -n "$adresses" ] \
    || { echo "  INCONNU public (adresses du retour des apps illisibles)"; return 2; }
  while read -r a f; do
    # Un commit d'avant ces fichiers n'a rien à comparer.
    git cat-file -e "$commit:site/$f" 2>/dev/null || continue
    juger "$a" "$(git show "$commit:site/$f" | empreinte)"; r=$?; [ "$r" -gt "$code" ] && code=$r
  done <<<"$adresses"
  return "$code"
}

# --selftest : une « périphérie » en mémoire. Chaque adresse répond une suite de corps,
# un par essai ; « - » simule une adresse injoignable.
selftest() {
  local echecs=0 t; t=$(mktemp -d)
  ESSAIS=3; ATTENTE=0; BASE="https://site.example/"
  lire_url() {
    local f="$t/${1#"$BASE"}.reponses" n
    n=$(cat "$f.n" 2>/dev/null || echo 0); n=$((n + 1)); echo "$n" > "$f.n"
    local r; r=$(sed -n "${n}p" "$f"); [ -z "$r" ] && r=$(tail -1 "$f")
    [ "$r" = "-" ] && return 22
    printf '%s' "$r"
  }
  cas() { # <libellé> <code attendu> <réponses, séparées par des espaces>
    local libelle="$1" attendu="$2"; shift 2
    rm -f "$t"/*.reponses "$t"/*.n; printf '%s\n' "$@" > "$t/page.reponses"
    juger page "$(printf 'neuf' | empreinte)" >/dev/null; local obtenu=$?
    if [ "$obtenu" = "$attendu" ]; then echo "  ok      $libelle → $obtenu"
    else echo "  ÉCHEC   $libelle → $obtenu, attendu $attendu"; echecs=$((echecs + 1)); fi
  }
  cas "périphérie à jour" 0 neuf
  cas "périphérie en retard, puis à jour" 0 ancien ancien neuf
  cas "périphérie en retard tout du long" 1 ancien ancien ancien
  cas "injoignable, puis à jour" 0 - neuf
  cas "injoignable à chaque essai" 2 - - -
  cas "injoignable puis en retard" 1 - ancien ancien
  # De bout en bout sur un vrai commit : l'empreinte attendue est celle du fichier, saut
  # de ligne final compris (une version tronquée ne serait jamais égale au public).
  local c; c=$(git rev-parse HEAD 2>/dev/null)
  if [ -n "$c" ]; then
    # Le serveur simulé : une adresse de dossier sert son index.html, comme Caddy.
    servir() { local f="${1#"$BASE"}"; f="${f%%\?*}"; case "$f" in ""|*/) f="${f}index.html" ;; app/retour) f="$f.html" ;; esac; git show "$c:site/$f"; }
    lire_url() { servir "$1"; }
    if verifier "$c" >/dev/null; then echo "  ok      commit $c servi tel quel → 0"
    else echo "  ÉCHEC   commit servi tel quel → non nul"; echecs=$((echecs + 1)); fi
    # coprofirst-site#202 : tous les accueils sont lus, et un seul en retard suffit.
    # La racine et la page anglaise en sont ; une langue de plus n'est pas une faute.
    local liste; liste=$(accueils "$c" | sed 's|^|/|' | tr '\n' ' ')
    if grep -qx '' <(accueils "$c") && grep -qx 'en/' <(accueils "$c"); then echo "  ok      accueils du commit → $liste"
    else echo "  ÉCHEC   accueils du commit → « $liste », « / » et « /en/ » attendus"; echecs=$((echecs + 1)); fi
    lire_url() { case "$1" in "${BASE}en/") printf 'ancienne page anglaise' ;; *) servir "$1" ;; esac; }
    verifier "$c" >/dev/null; local obtenu=$?
    if [ "$obtenu" = 1 ]; then echo "  ok      /en/ en retard, le reste à jour → 1"
    else echo "  ÉCHEC   /en/ en retard → $obtenu, attendu 1"; echecs=$((echecs + 1)); fi
    # Un fichier d'association altéré, ou une page de retour qui n'est plus la nôtre (coprofirst-site#315).
    local altere
    for altere in .well-known/assetlinks.json .well-known/apple-app-site-association app/retour; do
      git cat-file -e "$c:site/app/retour.html" 2>/dev/null || break
      lire_url() { case "$1" in "$BASE$altere") printf 'autre app' ;; *) servir "$1" ;; esac; }
      verifier "$c" >/dev/null; obtenu=$?
      if [ "$obtenu" = 1 ]; then echo "  ok      /$altere altéré → 1"
      else echo "  ÉCHEC   /$altere altéré → $obtenu, attendu 1"; echecs=$((echecs + 1)); fi
    done
    if verifier "0000000000000000000000000000000000000000" >/dev/null; then echo "  ÉCHEC   commit inconnu → 0, attendu INCONNU"; echecs=$((echecs + 1))
    else echo "  ok      commit inconnu → INCONNU, jamais OK"; fi
  fi
  rm -rf "$t"
  [ "$echecs" -eq 0 ] && echo "verifier-public --selftest : OK" || { echo "verifier-public --selftest : $echecs ÉCHEC(S)"; return 1; }
}

case "${1:-}" in
  --selftest) selftest; exit $? ;;
  --accueils) [ -n "${2:-}" ] || { echo "Usage : --accueils COMMIT" >&2; exit 2; }; accueils "$2"; exit 0 ;;
  "") echo "Usage : bash scripts/verifier-public.sh COMMIT | --selftest" >&2; exit 2 ;;
  *) verifier "$1"; exit $? ;;
esac
