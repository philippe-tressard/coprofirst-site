#!/bin/bash
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# verifier-service.sh — l'image du site SE COMPORTE-T-ELLE comme le Caddyfile le
# promet ? Construit l'image (deploiement/Dockerfile), la démarre, et l'interroge :
#   - page et 404 : code, en-têtes de sécurité, Cache-Control no-transform, pas de
#     Server, et le corps octet pour octet celui du dépôt (index.html, 404.html) ;
#   - chaque langue sa 404 : une adresse inconnue sous /en/ reçoit site/en/404.html,
#     /enx/… la française (coprofirst-site#215) — chaque site/<langue>/404.html ;
#   - la CSP servie est, mot pour mot, celle que verifier-depot.sh juge dans le
#     Caddyfile (aucune source tierce) : présente ne suffit pas (coprofirst-site#121) ;
#   - compression : gzip quand le navigateur l'accepte — page,
#     feuille de style, 404 —, jamais sur une image JPEG, et rien sans
#     Accept-Encoding (c'est ce que reçoit deployer.sh --verifier) ;
#   - www.coprofirst.fr redirige vers coprofirst.fr ;
#   - le retour de la connexion des apps et leurs fichiers d'association : types, octets,
#     aucune redirection, politique de la page (verifier-association-apps.py --servi, le
#     contrôle joué chaque jour sur le site, coprofirst-site#315) ;
#   - avis.json porte X-Robots-Tag: noindex, et la page non : un avis dont l'accord est
#     retiré ne doit pas survivre dans l'index d'un moteur (coprofirst-site#288). Le
#     fichier n'est jamais dans l'image (deployer.sh l'envoie) : un export factice, sans
#     avis, est copié dans le conteneur le temps du contrôle.
# Un Caddyfile peut être valide (caddy validate) et ne pas faire ce qu'on croit :
# l'ordre de `encode` et de `header` en est l'exemple — encode s'abstient devant
# no-transform si l'en-tête est posé trop tôt. Seul le comportement le dit.
#
# En CI seulement : le poste n'a pas Docker. Sortie 0 conforme, 1 écart,
# 2 INCONNU (Docker absent, conteneur muet).
#
#   bash scripts/verifier-service.sh
set -uo pipefail

racine=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "INCONNU : pas un dépôt git"; exit 2; }
cd "$racine" || exit 2
command -v docker >/dev/null 2>&1 || { echo "INCONNU : Docker absent — rien n'a été vérifié"; exit 2; }

PORT=18080
CSP=$(bash scripts/verifier-depot.sh --csp)
[ -n "$CSP" ] || { echo "INCONNU : aucune CSP lue dans le Caddyfile"; exit 2; }
IMAGE=coprofirst-site:verification
t=$(mktemp -d)
conteneur=""
nettoyer() { [ -n "$conteneur" ] && docker rm -f "$conteneur" >/dev/null 2>&1; rm -rf "$t"; }
trap nettoyer EXIT

docker build -q -f deploiement/Dockerfile -t "$IMAGE" . >/dev/null \
  || { echo "ÉCART : l'image ne se construit pas (Caddyfile invalide ?)"; exit 1; }
conteneur=$(docker run -d -p "127.0.0.1:$PORT:8080" "$IMAGE") || { echo "INCONNU : le conteneur ne démarre pas"; exit 2; }
for _ in $(seq 1 40); do curl -s -o /dev/null "http://127.0.0.1:$PORT/" && break; sleep 0.25; done
curl -s -o /dev/null "http://127.0.0.1:$PORT/" || { echo "INCONNU : le conteneur ne répond pas"; docker logs "$conteneur" | tail -5; exit 2; }

ecarts=0
ecart() { echo "  ÉCART   $1"; ecarts=$((ecarts + 1)); }

# L'étiquette sur laquelle deployer.sh filtre sa purge (claude-config#774) : absente,
# la purge ne nettoierait plus rien, sans un signal (standards/03 §7).
[ "$(docker image inspect "$IMAGE" --format '{{index .Config.Labels "fr.coprofirst.projet"}}')" = coprofirst-site ] \
  || ecart "l'image ne porte pas l'étiquette fr.coprofirst.projet=coprofirst-site (purge de deployer.sh)"

# demander <nom> <chemin> [options curl…] — en-têtes dans $t/<nom>.h, corps dans $t/<nom>.c
demander() {
  local nom=$1 chemin=$2; shift 2
  curl -s -D "$t/$nom.h" -o "$t/$nom.c" "$@" "http://127.0.0.1:$PORT$chemin"
  tr -d '\r' < "$t/$nom.h" > "$t/$nom.hh"
}
code() { head -1 "$t/$1.hh" | cut -d' ' -f2; }
entete() { grep -i "^$2:" "$t/$1.hh" | head -1 | cut -d' ' -f2-; }
empreinte() { sha256sum < "$1" | cut -d' ' -f1; }

# securite <nom> [CSP attendue, celle du site par défaut] — les en-têtes que toute
# réponse doit porter
securite() {
  local nom=$1 csp=${2:-$CSP} e
  for e in Content-Security-Policy Strict-Transport-Security X-Content-Type-Options Referrer-Policy Permissions-Policy; do
    [ -n "$(entete "$nom" "$e")" ] || ecart "$nom : en-tête $e absent"
  done
  [ "$(entete "$nom" Content-Security-Policy)" = "$csp" ] || ecart "$nom : CSP servie différente de celle du Caddyfile"
  case "$(entete "$nom" Cache-Control)" in *no-transform*) ;; *) ecart "$nom : Cache-Control sans no-transform" ;; esac
  [ -z "$(entete "$nom" Server)" ] || ecart "$nom : en-tête Server présent"
}

# corps <nom> <fichier du dépôt> [gzip] — le corps (décompressé si gzip) est le fichier
corps() {
  local nom=$1 attendu=$2 recu="$t/$1.c"
  if [ "${3:-}" = gzip ]; then gzip -dc < "$t/$1.c" > "$t/$1.d" 2>/dev/null || { ecart "$nom : corps gzip illisible"; return; }; recu="$t/$1.d"; fi
  [ "$(empreinte "$recu")" = "$(empreinte "$attendu")" ] || ecart "$nom : corps différent de $attendu"
}

# encodage <nom> <attendu : gzip ou vide>
encodage() {
  local recu; recu=$(entete "$1" Content-Encoding)
  [ "$recu" = "$2" ] || ecart "$1 : Content-Encoding « ${recu:-aucun} », attendu « ${2:-aucun} »"
}

css=$(grep -o 'commun\.css?v=[0-9a-f]*' site/index.html | head -1)
jpg=$(grep -o 'captures/[a-z-]*\.jpg?v=[0-9a-f]*' site/index.html | head -1)

demander page /
[ "$(code page)" = 200 ] || ecart "page : code $(code page), attendu 200"
securite page; encodage page ""; corps page site/index.html

demander page-gzip / -H "Accept-Encoding: gzip"
securite page-gzip; encodage page-gzip gzip; corps page-gzip site/index.html gzip

demander css-gzip "/$css" -H "Accept-Encoding: gzip"
encodage css-gzip gzip; corps css-gzip site/commun.css gzip

demander image-gzip "/$jpg" -H "Accept-Encoding: gzip"
encodage image-gzip ""; corps image-gzip "site/${jpg%%\?*}"

demander introuvable /nexistepas
[ "$(code introuvable)" = 404 ] || ecart "introuvable : code $(code introuvable), attendu 404"
securite introuvable; encodage introuvable ""; corps introuvable site/404.html

demander introuvable-gzip /a/b/x -H "Accept-Encoding: gzip"
[ "$(code introuvable-gzip)" = 404 ] || ecart "introuvable-gzip : code $(code introuvable-gzip), attendu 404"
securite introuvable-gzip; encodage introuvable-gzip gzip; corps introuvable-gzip site/404.html gzip

# Chaque site/<langue>/404.html (pages-anglaises.py la génère) répond sous /<langue>/, profonde
# et compressée comprise ; un dossier voisin (/enx/) garde la française.
langues=0
for f in site/*/404.html; do
  [ -f "$f" ] || continue
  d=${f#site/}; d=${d%/404.html}; langues=$((langues + 1))
  demander "introuvable-$d" "/$d/nexistepas"
  [ "$(code "introuvable-$d")" = 404 ] || ecart "introuvable-$d : code $(code "introuvable-$d"), attendu 404"
  securite "introuvable-$d"; corps "introuvable-$d" "$f"
  demander "introuvable-$d-gzip" "/$d/a/b/x" -H "Accept-Encoding: gzip"
  encodage "introuvable-$d-gzip" gzip; corps "introuvable-$d-gzip" "$f" gzip
  demander "introuvable-${d}x" "/${d}x/y"
  [ "$(code "introuvable-${d}x")" = 404 ] || ecart "introuvable-${d}x : code $(code "introuvable-${d}x"), attendu 404"
  corps "introuvable-${d}x" site/404.html
done
[ "$langues" -gt 0 ] || ecart "aucune site/<langue>/404.html : la 404 d'une langue n'est pas vérifiée"

printf '{"genere_le": "2026-01-01", "avis": []}' > "$t/avis.json"
docker cp "$t/avis.json" "$conteneur:/srv/avis.json" >/dev/null || { echo "INCONNU : avis.json factice non copié dans le conteneur"; exit 2; }
demander avis /avis.json
[ "$(code avis)" = 200 ] || ecart "avis : code $(code avis), attendu 200"
case "$(entete avis X-Robots-Tag)" in *noindex*) ;; *) ecart "avis : X-Robots-Tag sans noindex — les moteurs indexent les avis (coprofirst-site#288)" ;; esac
[ -z "$(entete page X-Robots-Tag)" ] || ecart "page : X-Robots-Tag « $(entete page X-Robots-Tag) » — l'accueil se fermerait aux moteurs"

csp_retour=$(python3 scripts/verifier-association-apps.py --csp) || { echo "$csp_retour"; exit 2; }
sortie=$(python3 scripts/verifier-association-apps.py --servi "http://127.0.0.1:$PORT/") || ecart "retour des apps : $sortie"
# L'adresse avec extension mène aussi à la page : même politique, sans quoi elle contournerait l'autre.
for p in /app/retour /app/retour.html; do
  demander "retour" "$p" -H "Accept-Encoding: gzip"
  [ "$(code retour)" = 200 ] || ecart "$p : code $(code retour), attendu 200"
  securite retour "$csp_retour"; corps retour site/app/retour.html gzip
done
while read -r adresse fichier; do
  case "$adresse" in .well-known/*) demander association "/$adresse"; securite association; corps association "site/$fichier" ;; esac
done < <(python3 scripts/verifier-association-apps.py --adresses)

demander www / -H "Host: www.coprofirst.fr"
case "$(code www)" in 301|308) ;; *) ecart "www : code $(code www), attendu une redirection permanente" ;; esac
[ "$(entete www Location)" = "https://coprofirst.fr/" ] || ecart "www : Location « $(entete www Location) »"

if [ "$ecarts" -gt 0 ]; then echo "verifier-service : $ecarts écart(s)"; exit 1; fi
echo "verifier-service : OK (page, feuille de style, image, 404 profonde, 404 de $langues langue(s), www, retour des apps, avis.json en noindex ; avec et sans compression)"
