#!/bin/bash
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# regles-site.sh — ce que le site PUBLIÉ (site/) doit à la loi et à ses visiteurs
# (standards/14 §3, §4, §9) : pages obligatoires, pied commun, aucune ressource tierce,
# CSP du Caddyfile, ni « ® » ni balisage d'avis. Module de scripts/verifier-depot.sh,
# qui le charge (source) et le lance ; séparé pour que le contrôle reste sous 500
# lignes (coprofirst-site#259). selftest_site s'appuie sur attendre(), de verifier-depot.sh.
#
# Ne se lance pas seul : bash scripts/verifier-depot.sh [--selftest].

# Ressource tierce (standards/14 §4 : ni police externe ni traceur, donc pas de bandeau).
# Une page la charge par une balise (juger_page) ; une feuille par url() ou @import ;
# un SVG par href ; un script par tout appel réseau — fetch, import, sendBeacon,
# WebSocket, .src = — d'une adresse absolue : un script du site n'a aucune raison d'en
# écrire une (un lien vit dans la page). Les coches de commun.css, en URI data:, portent
# « http://www.w3.org » dans leur texte sans rien charger : les motifs les épargnent.
# Jusqu'au 23/11/2026, seules les pages étaient lues (coprofirst-site#121).
TIERS_CSS='url\([[:space:]]*["'"'"']?(https?:)?//|@import[[:space:]]+(url\()?[[:space:]]*["'"'"']?(https?:)?//'
TIERS_JS='["'"'"'`](https?:)?//[a-z0-9]'
TIERS_SVG='href="(https?:)?//'
# La marque n'est qu'une demande (n° 5307183) : « ® » serait une fausse mention
# d'enregistrement. Le jour où elle est enregistrée (rendez-vous coprofirst#1804),
# MARQUE_ENREGISTREE passe à oui et la règle tombe.
MARQUE_ENREGISTREE=non
SYMBOLE_R='®|&reg;|&#0*174;|&#x0*ae;'
# Les avis sont choisis par l'éditeur parmi les 4 et 5 étoiles : une note balisée
# tromperait les moteurs (CLAUDE.md, Référencement). Aucun type ni propriété d'avis.
BALISES_AVIS='[Aa]ggregateRating|reviewCount|ratingValue|reviewRating|schema\.org/(Review|Rating)\b|"(Review|Rating)"'
# L'application dit « Dossier » depuis coprofirst v3.155.0 (coprofirst#3643) : un fichier
# servi qui dit encore « affaire », dans son texte ou son nom, décrit un écran qui
# n'existe plus (coprofirst-site#285). Reste vraie l'adresse affaire@ d'une résidence.
VOCABULAIRE_PERIME='affaires?([^@]|$)'
# L'écran de hall, que le conseil appairait, est coupé par le serveur (coprofirst#3185) et
# retiré de l'app Apple TV : confidentialite.html le promettait encore le 25/12/2026.
FONCTION_RETIREE='crans? de hall'

# juger_publie <chemin> — fonction PURE : ce qu'un fichier servi (site/) ne doit pas
# porter, quel que soit son type. Un écart par ligne.
juger_publie() {
  local f="$1"
  case "$f" in
    *.css) grep -Eiq "$TIERS_CSS" "$f" && echo "TIERS    $f (url() ou @import vers un autre site)" ;;
    *.js|*.mjs) grep -Eiq "$TIERS_JS" "$f" && echo "TIERS    $f (adresse absolue dans un script : tout chargement reste sur le site)" ;;
    *.svg) grep -Eiq "$TIERS_SVG" "$f" && echo "TIERS    $f (href vers un autre site)" ;;
  esac
  printf '%s\n' "${f##*/}" | grep -Eiq "$VOCABULAIRE_PERIME" && echo "PERIME   $f (nom : l'application dit « dossier »)"
  [[ "$f" =~ $BINAIRES ]] && return 0
  grep -Eiq "$VOCABULAIRE_PERIME" "$f" && echo "PERIME   $f (« affaire » : l'application dit « dossier », coprofirst-site#285)"
  grep -Eiq "$FONCTION_RETIREE" "$f" && echo "PERIME   $f (écran de hall : retiré du produit, coprofirst#3185)"
  if [ "$MARQUE_ENREGISTREE" = non ]; then
    grep -Eiq "$SYMBOLE_R" "$f" && echo "MARQUE   $f (® : la marque n'est qu'une demande, n° 5307183)"
  fi
  grep -Eq "$BALISES_AVIS" "$f" && echo "AVIS     $f (balisage d'avis ou de note : jamais sur ces avis choisis)"
  return 0
}

# csp_du_caddyfile — la politique du site (@site) que pose le Caddyfile ; celle de
# /app/retour (@retour), plus fermée, est jugée par verifier-association-apps.py.
csp_du_caddyfile() { sed -n 's/^[[:space:]]*header @site >Content-Security-Policy "\(.*\)".*/\1/p' deploiement/Caddyfile | head -1; }

# juger_csp <valeur> — fonction PURE : la politique ne nomme que le site lui-même. Toute
# source autre que 'self' et 'none' est un écart, sauf deux, déclarées : 'unsafe-inline'
# dans style-src (les attributs style= des pages) et data: dans img-src (les coches de
# commun.css). Une CSP élargie avec le CSS laisserait passer ce que TIERS refuse.
juger_csp() {
  [ -n "$1" ] || { echo "CSP      (aucune politique dans le Caddyfile)"; return 0; }
  local d nom s
  local -a sources
  while IFS= read -r d; do
    read -r nom d <<< "$d"
    [ -n "${nom:-}" ] || continue
    read -r -a sources <<< "$d"
    for s in ${sources[@]+"${sources[@]}"}; do
      case "$nom:$s" in
        *:"'self'"|*:"'none'"|style-src:"'unsafe-inline'"|img-src:data:) ;;
        *) echo "CSP      $nom $s (admis : 'self', 'none' ; 'unsafe-inline' en style-src, data: en img-src)" ;;
      esac
    done
  done < <(tr ';' '\n' <<< "$1")
  grep -q 'default-src' <<< "$1" || echo "CSP      (default-src absent : une source non nommée serait admise)"
  return 0
}

# Les pages SANS AUCUN script, theme.js compris (exception déclarée le 25/12/2026,
# coprofirst-site#315) : l'adresse de /app/retour peut porter un code de connexion, qu'un
# script lirait. Elle reste au thème par défaut, sans interrupteur. verifier-association-apps.py
# exige qu'elle n'ait pas de script ; une exception sans fichier fait échouer (juger_site).
PAGES_SANS_SCRIPT='site/app/retour.html'

# juger_page <chemin> — fonction PURE : les règles d'une page HTML publiée.
juger_page() {
  local f="$1"
  grep -q 'href="#"' "$f" && echo "LIEN     $f (href=\"#\" : lien qui ne mène nulle part)"
  grep -q 'href="/\?\(en/\)\?mentions-legales.html"' "$f" || echo "MENTIONS $f (pas de lien vers mentions-legales.html)"
  grep -q 'href="/\?\(en/\)\?confidentialite.html"' "$f" || echo "CONFID   $f (pas de lien vers confidentialite.html)"
  # Le thème sombre par défaut vit dans theme.js (chargé avant la feuille de style, sans
  # quoi la page clignote) et dans l'interrupteur de l'en-tête : sans l'un ou l'autre,
  # un visiteur reste coincé dans un thème qu'il n'a pas choisi.
  # (en absolu « /theme.js » dans 404.html, qui répond aussi aux adresses profondes)
  if [[ " $PAGES_SANS_SCRIPT " != *" $f "* ]]; then
    grep -q '<script src="/\?theme.js' "$f" || echo "THEME    $f (theme.js non chargé)"
    grep -q 'data-bascule-theme' "$f" || echo "THEME    $f (pas d'interrupteur de thème)"
  elif grep -qi '<script\|data-bascule-theme' "$f"; then echo "THEME    $f (script ou interrupteur dans une page déclarée sans script)"; fi
  # Ressource tierce : <script src>, <link href>, <img src>, url() ou @import vers http(s).
  # Un <link rel="canonical"> ou « alternate » désigne une adresse, il ne charge rien :
  # il est écarté (une balise par ligne, comme dans les pages du site).
  grep -Eiv '<link rel="(canonical|alternate)"' "$f" \
    | grep -Eiq '<(script|img|iframe)[^>]* src="(https?:)?//|<link[^>]* href="(https?:)?//|url\((["'"'"'])?(https?:)?//|@import' \
    && echo "TIERS    $f (ressource chargée depuis un autre site)"
  # Les deux prises d'une capture, une par thème (coprofirst-site#33), vont par paire ;
  # la claire porte loading="lazy" : une image en display:none se télécharge, sauf lazy.
  local claires sombres
  claires=$(grep -c 'class="vue-clair"' "$f" || true)
  sombres=$(grep -c 'class="vue-sombre"' "$f" || true)
  [ "$claires" = "$sombres" ] || echo "CAPTURE  $f ($claires prise(s) claire(s), $sombres sombre(s) : elles vont par paire)"
  grep 'class="vue-clair"' "$f" | grep -qv 'loading="lazy"' \
    && echo "CAPTURE  $f (prise claire sans loading=\"lazy\" : elle se télécharge même cachée)"
  # Une capture propose ses déclinaisons (simple densité, WebP), et chaque adresse d'un
  # srcset mène à un fichier : sous site/en/, une adresse relative viserait
  # site/en/captures/, qui n'existe pas (coprofirst-site#262).
  grep -oE '<img [^>]*src="[^"]*captures/[^>]*>' "$f" | grep -qv 'srcset=' \
    && echo "CAPTURE  $f (capture sans srcset : tout écran recevrait la double densité)"
  local u racine="${f%site/*}site"; [[ "$f" == *site/* ]] || racine=.
  for u in $(grep -oE 'srcset="[^"]*"' "$f" | sed 's/^srcset="//; s/"$//' | tr ',' '\n' | awk '{print $1}' | sed 's/?.*//'); do
    case "$u" in /*) [ -f "$racine$u" ] ;; *) [ -f "$(dirname "$f")/$u" ] ;; esac \
      || echo "SRCSET   $f ($u : aucun fichier à cette adresse)"
  done
  return 0
}

# pied <chemin> — le pied de page, sans la marque de la page courante.
pied() { sed -n '/<footer>/,/<\/footer>/p' "$1" | sed 's/ aria-current="page"//'; }

# entete <chemin> — la partie commune de l'en-tête (coprofirst-site#263) : le lien de
# marque, adresses neutralisées (404.html les écrit en absolu), et le bouton de thème.
# La navigation diffère à dessein (sommaire de l'accueil, lien « English » de l'accueil
# et de la démo) : elle n'est pas comparée.
entete() {
  local h; h=$(sed -n '/<header>/,/<\/header>/p' "$1" | tr '\n' ' ')
  # Jusqu'au premier </a> : la marque s'écrive-t-elle sur une ligne ou sur plusieurs.
  grep -oE '<a class="marque"([^<]|<[^/]|</[^a])*</a>' <<< "$h" | sed -E 's/ (href|src)="[^"]*"//g; s/> +/>/g; s/ +</</g'
  grep -o '<button class="btn-theme".*</svg></button>' <<< "$h"
}

# juger_communs <page> <référence> — fonction PURE : la page porte le même pied et la
# même partie commune d'en-tête que la référence de son dossier.
juger_communs() {
  [ "$(pied "$1")" = "$(pied "$2")" ] || echo "PIED     $1 (pied de page différent de $2)"
  grep -q 'class="marque"' <<< "$(entete "$1")" || echo "ENTETE   $1 (pas de lien de marque dans <header>)"
  [ "$(entete "$1")" = "$(entete "$2")" ] || echo "ENTETE   $1 (marque ou bouton de thème différent de $2)"
  return 0
}

# juger_site — les pages obligatoires existent, chaque page est conforme, et toutes
# portent le même pied et la même partie commune d'en-tête (un site statique sans build
# les recopie : ce contrôle empêche les copies de diverger). Par langue : les pages d'un
# dossier (site/, site/en/ — générées par pages-anglaises.py) se comparent entre elles.
juger_site() {
  local f ref="" dossier=""
  for f in site/mentions-legales.html site/confidentialite.html; do
    [ -f "$f" ] || echo "MANQUE   $f (page obligatoire)"
  done
  for f in site/*.html site/*/*.html; do
    [ -f "$f" ] || continue
    juger_page "$f"
    if [ "$(dirname "$f")" != "$dossier" ]; then dossier=$(dirname "$f"); ref="$f"
    else juger_communs "$f" "$ref"; fi
  done
  # Seule de son dossier, une page sans script se compare au pied d'une page du site.
  for f in $PAGES_SANS_SCRIPT; do
    [ -f "$f" ] || { echo "MANQUE   $f (déclarée dans PAGES_SANS_SCRIPT, absente)"; continue; }
    [ "$(pied "$f")" = "$(pied site/404.html)" ] || echo "PIED     $f (pied de page différent de site/404.html)"
  done
}

# selftest_site — les cas des règles ci-dessus, dans le dossier jetable de selftest().
selftest_site() {
  # Pied et en-tête communs (coprofirst-site#263) : la navigation peut différer, pas le
  # bouton de thème, la marque ni le pied.
  local bouton='<button class="btn-theme" type="button" data-bascule-theme><svg class="i-soleil"></svg><svg class="i-lune"></svg></button>'
  local marque='<a class="marque" href="./" aria-label="Accueil">'
  haut() { printf '<header>\n%s\n<img src="%s" alt="">\nCoproFirst\n</a>\n<nav>%s%s</nav>\n</header>\n<footer>%s</footer>\n' "${3:-$marque}" "${4:-logo.svg}" "$1" "$bouton" "$2"; }
  haut '<a href="#x">X</a>' 'pied' > ref.html
  haut '<a href="en/">English</a>' 'pied' '<a class="marque" href="/" aria-label="Accueil">' /logo.svg > autre-nav.html
  haut '' 'pied' | sed 's/i-lune/i-nuit/' > autre-bouton.html
  haut '' 'pied' '<a class="marque" href="./" aria-label="Retour">' > autre-marque.html
  haut '' 'autre pied' > autre-pied.html
  haut '' 'pied' '<a class="logo" href="./">' > sans-marque.html
  attendre "" juger_communs autre-nav.html ref.html
  attendre "ENTETE " juger_communs autre-bouton.html ref.html
  attendre "ENTETE " juger_communs autre-marque.html ref.html
  attendre "PIED " juger_communs autre-pied.html ref.html
  attendre "ENTETE ENTETE " juger_communs sans-marque.html ref.html
  awk '/class="marque"/ { printf "%s", $0; next } /<img/ { printf "%s", $0; next } /^CoproFirst$/ { printf "%s", $0; next } 1' \
    autre-nav.html > une-ligne.html # la même marque, écrite sur une ligne
  attendre "" juger_communs une-ligne.html ref.html
  # Règles d'une page publiée
  local theme='<script src="theme.js?v=1"></script><button data-bascule-theme></button>'
  local liens='<a href="mentions-legales.html">M</a><a href="confidentialite.html">C</a>'"$theme"
  printf '%s\n' "<footer>$liens</footer>" > "bonne.html"
  printf '%s\n' '<a href="#">x</a>' "$liens" > "morte.html"
  printf '%s\n' '<a href="mentions-legales.html">M</a>' > "sans-confid.html"
  printf '%s\n' "$liens" '<link rel="stylesheet" href="https://fonts.example/f.css">' > "police.html"
  printf '%s\n' "$liens" '<script src="//traceur.example/t.js"></script>' > "traceur.html"
  printf '%s\n' "$liens" '<a href="https://github.com/x">code</a>' > "lien-sortant.html"
  printf '%s\n' '<a href="mentions-legales.html">M</a><a href="confidentialite.html">C</a>' > "sans-theme.html"
  printf '%s\n' "$liens" '<link rel="canonical" href="https://coprofirst.fr/">' > "canonique.html"
  printf '%s\n' "$liens" '<link rel="canonical" href="https://coprofirst.fr/">' '<link rel="stylesheet" href="https://fonts.example/f.css">' > "canonique-et-police.html"
  attendre "" juger_page bonne.html
  attendre "LIEN " juger_page morte.html
  attendre "CONFID THEME THEME " juger_page sans-confid.html
  attendre "TIERS " juger_page police.html
  attendre "TIERS " juger_page traceur.html
  attendre "" juger_page lien-sortant.html
  attendre "THEME THEME " juger_page sans-theme.html
  mkdir -p site/app; cp sans-theme.html site/app/retour.html
  attendre "" juger_page site/app/retour.html
  cp bonne.html site/app/retour.html
  attendre "THEME " juger_page site/app/retour.html
  printf '%s\n' '<a href="mentions-legales.html">M</a><a href="confidentialite.html">C</a><script src="/theme.js?v=1"></script><button data-bascule-theme></button>' > "theme-absolu.html"
  attendre "" juger_page theme-absolu.html
  printf '%s\n' '<footer><a href="/mentions-legales.html">M</a><a href="/confidentialite.html">C</a></footer><script src="/theme.js?v=1"></script><button data-bascule-theme></button>' > "pied-absolu.html"
  attendre "" juger_page pied-absolu.html
  attendre "" juger_page canonique.html
  attendre "TIERS " juger_page canonique-et-police.html
  local paire='<img class="vue-sombre" src="a-sombre.jpg"><img class="vue-clair" src="a.jpg" loading="lazy">'
  printf '%s\n' "$liens" "$paire" > "capture-paire.html"
  printf '%s\n' "$liens" '<img class="vue-clair" src="a.jpg" loading="lazy">' > "capture-sans-sombre.html"
  printf '%s\n' "$liens" '<img class="vue-sombre" src="a-sombre.jpg"><img class="vue-clair" src="a.jpg">' > "capture-sans-lazy.html"
  attendre "" juger_page capture-paire.html
  attendre "CAPTURE " juger_page capture-sans-sombre.html
  attendre "CAPTURE " juger_page capture-sans-lazy.html
  mkdir -p captures en; : > captures/a-1x.webp; : > captures/a.webp
  local jeu='srcset="captures/a-1x.webp 1x, captures/a.webp?v=1 2x"'
  printf '%s\n' "$liens" "<picture><source $jeu><img class=\"x\" src=\"captures/a.jpg\" $jeu></picture>" > declinee.html
  cp declinee.html en/relative.html; sed 's#captures/#/captures/#g' en/relative.html > en/absolue.html
  attendre "" juger_page declinee.html
  printf '%s\n' "$liens" '<img src="captures/a.jpg">' > non-declinee.html
  attendre "CAPTURE " juger_page non-declinee.html
  attendre "SRCSET SRCSET SRCSET SRCSET " juger_page en/relative.html
  attendre "" juger_page en/absolue.html
  # Fichiers servis : feuilles, scripts, SVG (coprofirst-site#121), marque, avis.
  printf '%s\n' ".a{background:url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg'%3E\")}" '.b{background:url(captures/a.jpg)}' > "coche.css"
  printf '%s\n' '@import url("https://tiers.example/x.css");' > "import.css"
  printf '%s\n' '@import "//tiers.example/x.css";' > "import-nu.css"
  printf '%s\n' '@font-face{font-family:F;src:url(https://cdn.example/f.woff2)}' > "police.css"
  printf '%s\n' "const r = await fetch('avis.json', { cache: 'no-cache' }); // https://exemple sans guillemet" > "local.js"
  printf '%s\n' 'fetch("https://tiers.example/collect");' > "collecte.js"
  printf '%s\n' "navigator.sendBeacon(\`//tiers.example/b\`, d);" > "balise.js"
  printf '%s\n' '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0 0"/></svg>' > "logo.svg"
  printf '%s\n' '<svg xmlns="http://www.w3.org/2000/svg"><image href="https://tiers.example/i.png"/></svg>' > "image-tierce.svg"
  printf '%s\n' '<p>CoproFirst — demande de marque n° 5307183</p>' > "marque.html"
  printf '%s\n' '<p>CoproFirst®</p>' > "marque-r.html"
  printf '%s\n' '<p>CoproFirst&reg;</p>' > "marque-entite.html"
  printf '%s\n' '{"@type": "AggregateRating", "ratingValue": 5}' > "note.json"
  printf '%s\n' '<div itemscope itemtype="https://schema.org/Review">' > "avis-micro.html"
  printf '%s\n' '{"@type": ["Thing", "Review"]}' > "avis-ld.html"
  printf '%s\n' '<p>Chaque Affaire se lit en trois temps.</p>' > "vieux-mot.html"
  printf '%s\n' '<p>Écrivez à affaire@residence.example.com.</p>' > "adresse.html"
  printf '%s\n' "<p>Elle sert aussi d'écran de hall.</p>" > "hall.html"
  printf '%s\n' '<p>Affiches de hall</p>' > "affiche.html"
  printf '%s\n' '<p>Chaque dossier se lit en trois temps.</p>' > "dossier.html"
  printf '%s\n' 'x' > "affaires-ordinateur.jpg"
  attendre "" juger_publie coche.css
  attendre "TIERS " juger_publie import.css
  attendre "TIERS " juger_publie import-nu.css
  attendre "TIERS " juger_publie police.css
  attendre "" juger_publie local.js
  attendre "TIERS " juger_publie collecte.js
  attendre "TIERS " juger_publie balise.js
  attendre "" juger_publie logo.svg
  attendre "TIERS " juger_publie image-tierce.svg
  attendre "" juger_publie marque.html
  attendre "MARQUE " juger_publie marque-r.html
  attendre "MARQUE " juger_publie marque-entite.html
  attendre "AVIS " juger_publie note.json
  attendre "AVIS " juger_publie avis-micro.html
  attendre "AVIS " juger_publie avis-ld.html
  attendre "PERIME " juger_publie vieux-mot.html
  attendre "" juger_publie adresse.html
  attendre "PERIME " juger_publie hall.html
  attendre "" juger_publie affiche.html
  attendre "" juger_publie dossier.html
  attendre "PERIME " juger_publie affaires-ordinateur.jpg
  # La CSP : celle du Caddyfile passe ; chaque élargissement est refusé.
  local base="default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'"
  attendre "" juger_csp "$base"
  attendre "CSP " juger_csp "$base; font-src 'self' https://cdn.example"
  attendre "CSP " juger_csp "default-src 'self'; script-src 'self' 'unsafe-inline'"
  attendre "CSP " juger_csp "default-src 'self'; img-src 'self' data: *"
  attendre "CSP " juger_csp "script-src 'self'"
  attendre "CSP " juger_csp ""
}
