#!/bin/bash
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# verifier-depot.sh — ce que Windows abîme sans un mot (standards/08 §3, standards/10) :
#   - un BOM UTF-8 en tête de fichier texte ;
#   - des fins de ligne CRLF dans un dépôt écrit en LF (.gitattributes) — sauf les
#     scripts .cmd, qui doivent au contraire être entièrement en CRLF ;
#   - un script .sh ou .py, ou un hook de .githooks/, sans bit d'exécution dans l'index
#     (Windows avale `chmod +x`) ;
#   - un script dont la syntaxe est fausse (`bash -n`) ;
#   - un script ou un hook qui écrit en dur le chemin d'un poste (le dossier Dev du PC,
#     vu de Windows ou de Git Bash, ou celui du Mac) : il ment sur l'autre poste. Le chemin se lit dans
#     ~/.claude/projets.json (.claude/env-report.sh criait « répertoire inattendu » à
#     chaque session sur le Mac, 05/11/2026) ;
#   - un nom de domaine qui n'est ni un vrai domaine du site (liste blanche) ni un nom
#     réservé (example.com, .test, .example, .invalid) : un hôte fictif inventé est
#     souvent le domaine d'un tiers (standards/03 §8 quater, 15/11/2026).
# Et, par son module scripts/regles-site.sh, ce que la page publiée doit à la loi et à
# ses visiteurs (standards/14 §3, §4, §9) :
#   - les pages Mentions légales et Confidentialité existent ;
#   - chaque page du site y renvoie, sans lien mort (`href="#"`), avec le même pied et
#     la même partie commune d'en-tête (marque, bouton de thème) ;
#   - aucune ressource chargée depuis un autre site (police, script, traceur) : ni par
#     une page, ni par une feuille de style, ni par un script, ni par un SVG ; et la
#     politique de sécurité du contenu (CSP) du Caddyfile ne nomme que le site ;
#   - ni « ® » (la marque n'est qu'une demande), ni balisage d'avis (Review, Rating).
# Et ce qui tient les dépendances à jour (standards/07 §7 bis, coprofirst-site#127) :
#   - .github/dependabot.yml nomme chaque écosystème du dépôt (docker si un Dockerfile,
#     github-actions si un workflow, pip si un requirements*.txt) ;
#   - l'image Caddy ne s'écrit qu'au FROM du Dockerfile : un workflow la lit, il ne la
#     recopie pas (Dependabot ne monterait que l'une des deux).
# Et aucun fichier texte de plus de 500 lignes (standards/02 §6, coprofirst-site#259),
# hors exceptions nommées et fichiers générés.
# Lit l'INDEX git : en pre-commit, c'est ce qui va partir ; en CI, ce qui est parti.
#
# Usage : bash scripts/verifier-depot.sh            (sortie non nulle = écart)
#         bash scripts/verifier-depot.sh --selftest (la règle, sans dépôt)
set -uo pipefail

# Extensions qui ne sont pas du texte : aucune vérification d'encodage.
BINAIRES='\.(png|jpe?g|gif|webp|ico|pdf|woff2?)$'

# Les règles du site publié vivent dans leur module (coprofirst-site#259).
# shellcheck source=regles-site.sh
source "$(dirname "${BASH_SOURCE[0]}")/regles-site.sh" || { echo "INCONNU : scripts/regles-site.sh illisible"; exit 2; }

# Un hôte fictif se prend dans un nom réservé, jamais dans un domaine qui existe
# (standards/03 §8 quater) : la vitrine donnait des adresses de résidence sous le
# domaine « exemple » point « fr », qui répond en DNS — un visiteur qui recopie
# l'exemple y envoie sa saisie (15/11/2026).
# Tout nom de domaine écrit dans un fichier versionné, sous l'un des suffixes publics
# ci-dessous, doit être un vrai domaine du site (DOMAINES_REELS, ou l'un de leurs
# sous-domaines) ou un nom réservé de la RFC 2606 (example.com/.org/.net). Les suffixes
# réservés de la RFC 6761 (.test, .example, .invalid, .localhost) ne sont pas dans
# SUFFIXES : ils passent d'office. `.sh` et `.site` n'y sont pas non plus : un nom de
# script et un attribut Python (args.site) les portent.
SUFFIXES='fr|com|org|net|eu|io|dev|app|info|ai|cloud|be|ch|de|uk|co|me|xyz'
# Liste blanche : chaque domaine réel que le site cite ou charge. Rien d'autre n'y entre.
DOMAINES_REELS='coprofirst\.fr|github\.com|githubusercontent\.com|apple\.com|schema\.org|sitemaps\.org|w3\.org|gnu\.org|fsf\.org|spdx\.org|sil\.org|cnil\.fr|cloudflare\.com|indexnow\.org|llmstxt\.org|contentsignals\.org|git-scm\.com|google\.com|gcr\.io'
RESERVES='example\.(com|org|net)'
# L'identifiant des apps (paquet Android, bundle iOS), que son dernier mot fait lire comme
# un domaine : ce n'en est pas un. Mot pour mot, seul ou derrière l'équipe Apple.
IDENTIFIANT_APP='([a-z0-9]{10}\.)?fr\.coprofirst\.app'

# hotes_inconnus <chemin> — fonction PURE : un domaine hors liste blanche par ligne.
hotes_inconnus() {
  grep -oiE "\b([a-z0-9-]+\.)+($SUFFIXES)\b" "$1" | tr 'A-Z' 'a-z' | sort -u \
    | grep -vE "^(([a-z0-9-]+\.)*($DOMAINES_REELS|$RESERVES)|$IDENTIFIANT_APP)$"
}

# juger_dependances <racine> — fonction PURE : Dependabot couvre chaque écosystème, et
# aucun workflow ne recopie l'image du Dockerfile.
juger_dependances() {
  local r="$1" d="$1/.github/dependabot.yml" eco
  for eco in docker github-actions pip; do
    case "$eco" in
      docker) [ -n "$(find "$r" -name Dockerfile -not -path '*/.git/*' -not -path '*/maquettes/*' | head -1)" ] || continue ;;
      github-actions) grep -qs 'uses:' "$r"/.github/workflows/*.yml || continue ;;
      pip) [ -n "$(find "$r" -name 'requirements*.txt' -not -path '*/.git/*' | head -1)" ] || continue ;;
    esac
    grep -qsE "package-ecosystem: *\"?$eco\"?" "$d" \
      || echo "DEPENDANCES .github/dependabot.yml ne suit pas « $eco » (présent dans le dépôt)"
  done
  grep -lsE 'caddy:[0-9]' "$r"/.github/workflows/*.yml | while read -r f; do
    echo "DEPENDANCES ${f#"$r"/} recopie l'image Caddy : la lire au FROM de deploiement/Dockerfile"
  done
  return 0
}

# juger_consignes <racine> — fonction PURE : le CLAUDE.md du projet reste court (il est
# chargé à chaque session : standards/13 §1, coprofirst-site#129) et dit qui fusionne et
# qui déploie ; aucun workflow ni script ne donne ces gestes à une autre personne que
# celle qu'il nomme (coprofirst-site#120 : deux consignes contraires lues à la suite).
PLAFOND_CLAUDE_MD=10000
juger_consignes() {
  local r="$1" c="$1/CLAUDE.md" taille
  [ -f "$c" ] || { echo "CONSIGNE CLAUDE.md absent"; return 0; }
  taille=$(wc -c < "$c" | tr -d ' ')
  [ "$taille" -le "$PLAFOND_CLAUDE_MD" ] \
    || echo "CONSIGNE CLAUDE.md : $taille octets, plafond $PLAFOND_CLAUDE_MD — le détail va dans l'en-tête des scripts"
  grep -q '^## Fusion et déploiement' "$c" || echo "CONSIGNE CLAUDE.md : aucune section « Fusion et déploiement »"
  grep -lsiE '(fusion|déploiement)[^.]*((restent?|revient) à|reste celle de) [[:upper:]][[:lower:]]+' \
      "$r"/.github/workflows/*.yml "$r"/scripts/*.sh "$r"/scripts/*.py | while read -r f; do
    echo "CONSIGNE ${f#"$r"/} attribue la fusion ou le déploiement à une personne : renvoyer à CLAUDE.md"
  done
  return 0
}

# juger_branchement <racine> — fonction PURE : chaque scripts/verifier-* est lancé par
# scripts/controles.sh ou par un workflow. Un contrôle écrit et jamais lancé ne protège
# rien (standards/05 §2 ; coprofirst-site#130).
juger_branchement() {
  local r="$1" f nom
  for f in "$r"/scripts/verifier-*; do
    [ -f "$f" ] || continue
    nom=${f##*/}
    grep -qsF "scripts/$nom" "$r/scripts/controles.sh" "$r"/.github/workflows/*.yml \
      || echo "BRANCHE  scripts/$nom n'est lancé ni par scripts/controles.sh ni par un workflow"
  done
  return 0
}

# juger_rythme <workflow> — fonction PURE : le robot de la version affichée passe au
# plus une fois par jour, et se lance aussi à la demande. Chaque heure, il faisait 65 %
# des commits du dépôt (coprofirst-site#261) ; par workflow_dispatch, le conducteur de
# CoproFirst le lance après chaque mise en production (coprofirst#3753).
juger_rythme() {
  grep -q '^  workflow_dispatch:' "$1" || echo "RYTHME   $1 : workflow_dispatch absent (le conducteur de CoproFirst ne peut plus lancer la PR « version » après une MEP)"
  awk '/^ *- cron:/ { gsub(/"/, ""); if ($4 !~ /^[0-9]+$/) { print; exit 1 } }' "$1" >/dev/null \
    || echo "RYTHME   $1 : un cron plus d'une fois par jour (l'heure doit être un nombre)"
  return 0
}

# juger_workflows <racine> — fonction PURE (coprofirst-site#260) : un commit de branche
# de PR ne joue chaque workflow qu'une fois. Un workflow qui écoute pull_request ne
# porte pas un push sans branches (il jouait deux fois chaque commit). Et un selftest
# que scripts/controles.sh lance déjà (la CI joue controles.sh --selftest) ne se
# rejoue pas dans un workflow, sauf PRÉALABLE déclaré : le robot de version rejoue le
# sien avant d'agir, dans un passage planifié où controles.sh ne tourne pas. Une
# exception qui ne sert plus fait échouer. Lit les deux écritures de « on: », en bloc
# et en liste sur une ligne ; une table en ligne (on: {push: …}) n'est pas lue.
PREALABLES='version-produit.yml:proposer-version.sh'
juger_workflows() {
  local r="$1" f nom s e
  for f in "$r"/.github/workflows/*.yml; do
    [ -f "$f" ] || continue
    nom=${f##*/}
    # La ligne qui suit « push: », commentaires et lignes vides sautés.
    if grep -q '^  pull_request:' "$f" && grep -q '^  push:' "$f" \
       && ! awk '/^  push:/ { p = 1; next } p && !/^ *(#|$)/ { vu = 1; exit !/^    branches:/ } END { if (!vu) exit 1 }' "$f"; then
      echo "DECLENCHE .github/workflows/$nom (push sans branches et pull_request : deux passages par commit de PR — push: branches: [main])"
    elif grep -qE '^on: *\[.*\bpush\b' "$f" && grep -qE '^on: *\[.*\bpull_request\b' "$f"; then
      echo "DECLENCHE .github/workflows/$nom (on: [push, pull_request] : deux passages par commit de PR — push: branches: [main])"
    fi
    for s in $(grep -oE 'scripts/[a-z_.-]+ --selftest' "$f" | sed 's/ --selftest//; s|scripts/||'); do
      # Les seules lignes de commande de controles.sh : entre guillemets, hors commentaire.
      [ "$s" != controles.sh ] && grep -E '^ *"' "$r/scripts/controles.sh" | grep -qF "scripts/$s" || continue
      [[ " $PREALABLES " == *" $nom:$s "* ]] \
        || echo "DOUBLON  .github/workflows/$nom (scripts/$s --selftest : scripts/controles.sh le lance déjà)"
    done
  done
  for e in $PREALABLES; do
    grep -qF "scripts/${e#*:} --selftest" "$r/.github/workflows/${e%%:*}" 2>/dev/null \
      || echo "DOUBLON  $e (préalable déclaré qui ne sert plus : le retirer de PREALABLES)"
  done
  return 0
}

# ipv4_publiques <chemin> — fonction PURE : chaque adresse IPv4 qui n'est ni de boucle
# locale, ni privée (RFC 1918), ni 0.0.0.0. Une adresse publique dans ce dépôt public
# désigne une machine — l'origine du site derrière Cloudflare, par exemple : la cible
# du déploiement vit dans la configuration SSH du poste (deploiement/deployer.sh).
ipv4_publiques() {
  grep -oE '(^|[^0-9.])([0-9]{1,3}\.){3}[0-9]{1,3}([^0-9.]|$)' "$1" | grep -oE '([0-9]{1,3}\.){3}[0-9]{1,3}' \
    | awk -F. '$1<=255 && $2<=255 && $3<=255 && $4<=255 \
        && !($1==127 || $1==10 || $1==0 || ($1==192 && $2==168) || ($1==172 && $2>=16 && $2<=31))' | sort -u
}

# La règle des 500 lignes (standards/02 §6, coprofirst-site#259) : tout fichier texte
# suivi. Exceptions NOMMÉES, chacune avec sa raison : les deux maquettes au-delà sont
# des archives jamais servies, qu'on ne corrige pas (CLAUDE.md) ; une exception qui
# repasse sous le plafond, ou qui quitte l'index, fait échouer : elle ne sert plus.
# Les fichiers GÉNÉRÉS ne se mesurent pas, leur source l'est : contenu.json, projection
# de l'accueil (contenu-accueil.py), et site/en/, traduction des pages (pages-anglaises.py).
PLAFOND_LIGNES=500
EXCEPTIONS_LONGUEUR='maquettes/D-pastel-assistant-carrousel.html maquettes/E-residence-en-vitrine.html'
GENERES='site/contenu.json site/en/'

# juger_longueur <chemin> — fonction PURE : un fichier texte au-delà du plafond, ou une
# exception qui ne le dépasse plus.
juger_longueur() {
  local f="$1" n g
  [[ "$f" =~ $BINAIRES ]] && return 0
  [ -f "$f" ] || return 0
  for g in $GENERES; do [[ "$f" == "$g"* ]] && return 0; done
  n=$(awk 'END { print NR }' "$f") # wc -l oublie une dernière ligne sans saut
  if [[ " $EXCEPTIONS_LONGUEUR " == *" $f "* ]]; then
    [ "$n" -gt "$PLAFOND_LIGNES" ] || echo "LONGUEUR $f ($n lignes : exception qui ne sert plus, la retirer d'EXCEPTIONS_LONGUEUR)"
  elif [ "$n" -gt "$PLAFOND_LIGNES" ]; then
    echo "LONGUEUR $f ($n lignes, plafond $PLAFOND_LIGNES : découper en modules indépendants — standards/02 §6)"
  fi
  return 0
}

# juger_declares — fonction PURE : lit la liste des fichiers suivis sur l'entrée ; chaque
# exception et chaque préfixe généré y désigne encore un fichier.
juger_declares() {
  local suivis e; suivis=$(cat)
  for e in $EXCEPTIONS_LONGUEUR $GENERES; do
    awk -v e="$e" 'index($0, e) == 1 { t = 1 } END { exit !t }' <<< "$suivis" || echo "LONGUEUR $e (déclaré dans verifier-depot.sh, absent de l'index : le retirer)"
  done
  return 0
}

# juger_fichier <chemin> <mode git> — fonction PURE : lit le fichier, n'écrit rien.
# Écrit un écart par ligne ; rien si le fichier est conforme.
juger_fichier() {
  local f="$1" mode="$2"
  [[ "$f" =~ $BINAIRES ]] && return 0
  [ -f "$f" ] || return 0
  if [ "$(head -c 3 "$f" | od -An -tx1 | tr -d ' \n')" = "efbbbf" ]; then
    echo "BOM      $f"
  fi
  # Compter les octets CR : le grep de Git Bash retire le CR avant de comparer
  if [[ "$f" == *.cmd ]]; then
    # Autant de CR que de LF : chaque ligne finit en CRLF (cmd.exe lit mal le LF seul)
    [ "$(tr -cd '\r' < "$f" | wc -c)" -eq "$(tr -cd '\n' < "$f" | wc -c)" ] || echo "LF       $f (un script .cmd s'écrit en CRLF)"
  elif [ "$(tr -cd '\r' < "$f" | wc -c)" -gt 0 ]; then
    echo "CRLF     $f"
  fi
  # Les hooks git n'ont pas d'extension, mais s'exécutent comme les scripts
  if [[ "$f" == *.sh || "$f" == *.py || "$f" == .githooks/* ]]; then
    [ "$mode" = "100755" ] || echo "MODE     $f ($mode, attendu 100755 : git update-index --chmod=+x $f)"
  fi
  # Les crochets empêchent le motif de se trouver lui-même dans ce fichier.
  if [[ "$f" == *.sh || "$f" == *.py || "$f" == *.cmd || "$f" == *.mjs || "$f" == .githooks/* || "$f" == .claude/* ]]; then
    grep -qE '/[c]/Dev/|[A-Za-z]:[\\]+Dev[\\]|/Volumes/Data/[D]ev/' "$f" && echo "POSTE    $f (chemin d'un poste écrit en dur : le lire dans ~/.claude/projets.json)"
  fi
  # maquettes/ : archives jamais servies, qu'on ne corrige pas (CLAUDE.md du site).
  if [[ "$f" != maquettes/* ]]; then
    local h
    for h in $(ipv4_publiques "$f"); do
      echo "IPV4     $f (adresse publique $h : une cible se nomme dans la configuration SSH du poste, pas ici)"
    done
    for h in $(hotes_inconnus "$f"); do
      echo "HOTE     $f ($h : domaine hors liste blanche — un hôte fictif se prend dans example.com, .test, .example ou .invalid ; un vrai domaine du site s'ajoute à DOMAINES_REELS)"
    done
  fi
  # L'instance sert aussi la démo : une purge Docker nue détruirait ses images
  # (standards/03 §7, claude-config#774). Les crochets : le motif ne se trouve pas ici.
  if [[ "$f" == *.sh || "$f" == *.py || "$f" == *.yml || "$f" == *.yaml || "$f" == .githooks/* ]]; then
    grep -nE 'docker [a-z ]*[p]rune' "$f" | grep -qv -- '--filter' \
      && echo "PRUNE    $f (purge Docker sans --filter : l'hôte est partagé avec la démo, filtrer par label du projet)"
  fi
  # Un script Python prouve sa syntaxe par son --selftest, lancé en CI
  if [[ "$f" == *.sh || "$f" == .githooks/* ]]; then
    bash -n "$f" 2>/dev/null || echo "SYNTAXE  $f (bash -n)"
  fi
}

# attendre <attendu> <commande…> — un cas de selftest : les codes d'écart (premier mot de
# chaque ligne) que rend la commande. La seule comparaison des selftests de ce dépôt
# (scripts/regles-site.sh compris) : cinq aides jumelles avant coprofirst-site#259.
attendre() {
  local attendu="$1" obtenu libelle; shift
  obtenu=$("$@" | awk '{print $1}' | tr '\n' ' '); libelle="$*"
  if [ "$obtenu" = "$attendu" ]; then echo "  ok      ${libelle:0:70} → «$attendu»"
  else echo "  ÉCHEC   $libelle → «${obtenu}», attendu «$attendu»"; echecs=$((echecs + 1)); fi
}

selftest() {
  local t echecs=0; t=$(mktemp -d)
  cd "$t" || return 2
  printf 'ok\n' > "bon.html"
  printf '\xef\xbb\xbfok\n' > "bom.html"
  printf 'ok\r\n' > "crlf.css"
  printf '@echo off\r\nexit /b 0\r\n' > "bon.cmd"
  printf '@echo off\nexit /b 0\n' > "lf.cmd"
  printf '#!/bin/bash\necho ok\n' > "bon.sh"
  printf '#!/bin/bash\nif then\n' > "faux.sh"
  printf '\x89PNG\r\n' > "image.png"
  printf '#!/usr/bin/env python3\n' > "outil.py"
  # Les chemins des cas fautifs s'assemblent, sinon ce fichier se refuserait lui-même.
  local d=Dev
  printf '#!/bin/bash\nA=/c/%s/Projet\n' "$d" > "poste-bash.sh"
  printf 'racine = r"C:\\%s\\Projet"\n' "$d" > "poste-win.py"
  printf 'const r = "/Volumes/Data/%s/Projet";\n' "$d" > "poste-mac.mjs"
  # Hôtes : le domaine tiers s'assemble aussi, pour que ce fichier passe son propre contrôle.
  local tld=fr
  printf '<li>75015-les-tilleuls.exemple.%s</li>\n' "$tld" > "hote-tiers.html"
  printf 'courriel = "a.g@exemple.%s"\n' "$tld" > "hote-courriel.py"
  printf '<li>Residence-Des-Chenes.%s</li>\n' "FR" > "hote-majuscules.html"
  printf 'https://api.github.com.evil.example/x https://coprofirst.fr.exemple.%s/\n' "$tld" > "hote-imite.py"
  printf '%s\n' '<a href="https://demo.coprofirst.fr/">démo</a> <a href="https://www.cnil.fr/">CNIL</a>' \
    'https://raw.githubusercontent.com/x https://apps.apple.com/fr/app/x' \
    '<li>75015-les-tilleuls.example.com</li> vous@example.org h.example.net' \
    'residence.test site.invalid fonts.example localhost' \
    'bash deployer.sh ; args.site ; self.site' > "hote-admis.html"
  attendre "" juger_fichier bon.html 100644
  attendre "BOM " juger_fichier bom.html 100644
  attendre "CRLF " juger_fichier crlf.css 100644
  attendre "" juger_fichier bon.cmd 100644
  attendre "LF " juger_fichier lf.cmd 100644
  attendre "" juger_fichier bon.sh 100755
  attendre "MODE " juger_fichier bon.sh 100644
  attendre "SYNTAXE " juger_fichier faux.sh 100755
  attendre "" juger_fichier image.png 100644
  attendre "" juger_fichier outil.py 100755
  attendre "MODE " juger_fichier outil.py 100644
  attendre "POSTE " juger_fichier poste-bash.sh 100755
  attendre "POSTE " juger_fichier poste-win.py 100755
  attendre "POSTE " juger_fichier poste-mac.mjs 100644
  attendre "HOTE " juger_fichier hote-tiers.html 100644
  attendre "HOTE " juger_fichier hote-courriel.py 100755
  attendre "HOTE " juger_fichier hote-majuscules.html 100644
  attendre "HOTE " juger_fichier hote-imite.py 100755
  attendre "" juger_fichier hote-admis.html 100644
  printf '"ABCDE12345.fr.coprofirst.app" "fr.coprofirst.app"\n' > identifiant.json
  printf 'https://coprofirst.%s/ https://www.%s/\n' app fr.coprofirst.app > hote-app.html
  attendre "" juger_fichier identifiant.json 100644
  attendre "HOTE HOTE " juger_fichier hote-app.html 100644
  printf 'docker image pru''ne -f\n' > purge-nue.sh; printf 'docker image pru''ne -f --filter label=x=y\n' > purge-filtree.sh
  attendre "PRUNE " juger_fichier purge-nue.sh 100755
  attendre "" juger_fichier purge-filtree.sh 100755
  # Adresses IPv4 : publique refusée ; boucle locale, privées et versions admises.
  printf 'curl http://127.0.0.1:8080/ 192.168.1.2 10.0.0.1 172.16.0.1 0.0.0.0 v2.11.7 1.2.3.4.5\n' > "ip-admises.sh"
  printf 'HOTE=ubuntu@%s.%s.113.10\n' 203 0 > "ip-publique.sh"
  attendre "" juger_fichier ip-admises.sh 100755
  attendre "IPV4 " juger_fichier ip-publique.sh 100755
  selftest_site
  # Longueur (coprofirst-site#259) : 501 lignes refusées ; une exception sous le plafond aussi.
  mkdir -p maquettes site/en
  seq 500 > court.py; seq 501 > long.py; { seq 500; printf 501; } > sans-saut.py; seq 501 > site/contenu.json; seq 501 > site/en/index.html
  seq 501 > maquettes/E-residence-en-vitrine.html; seq 10 > maquettes/D-pastel-assistant-carrousel.html
  attendre "" juger_longueur court.py
  attendre "LONGUEUR " juger_longueur long.py
  attendre "LONGUEUR " juger_longueur sans-saut.py
  attendre "" juger_longueur image.png
  attendre "" juger_longueur site/contenu.json
  attendre "" juger_longueur site/en/index.html
  attendre "" juger_longueur maquettes/E-residence-en-vitrine.html
  attendre "LONGUEUR " juger_longueur maquettes/D-pastel-assistant-carrousel.html
  printf '%s\n' maquettes/D-pastel-assistant-carrousel.html maquettes/E-residence-en-vitrine.html site/contenu.json site/en/index.html > suivis
  attendre "" juger_declares < suivis
  attendre "LONGUEUR " juger_declares < <(grep -v E-residence suivis)
  attendre "LONGUEUR " juger_declares < <(sed 's/contenu.json/contenuXjson.bak/' suivis) # chaîne fixe
  printf 'on:\n  schedule:\n    - cron: "41 5 * * *"\n  workflow_dispatch:\n' > quotidien.yml
  attendre "" juger_rythme quotidien.yml
  sed 's/41 5/41 */' quotidien.yml > horaire.yml; sed 's#41 5#0 */6#' quotidien.yml > six-heures.yml
  grep -v dispatch quotidien.yml > sans-main.yml
  attendre "RYTHME " juger_rythme horaire.yml
  attendre "RYTHME " juger_rythme six-heures.yml
  attendre "RYTHME " juger_rythme sans-main.yml
  # Dependabot et l'image Caddy (coprofirst-site#127) : un dépôt jetable par cas.
  local r
  for r in complet sans-docker sans-dependabot recopie; do
    mkdir -p "$r/deploiement" "$r/.github/workflows"
    printf 'FROM caddy:2@sha256:0\n' > "$r/deploiement/Dockerfile"
    printf 'steps:\n  - uses: actions/checkout@0\n  - run: docker run "$(sed -n s/^FROM.//p deploiement/Dockerfile)"\n' > "$r/.github/workflows/ci.yml"
    printf 'updates:\n  - package-ecosystem: docker\n  - package-ecosystem: "github-actions"\n' > "$r/.github/dependabot.yml"
  done
  printf 'updates:\n  - package-ecosystem: github-actions\n' > "sans-docker/.github/dependabot.yml"
  rm "sans-dependabot/.github/dependabot.yml"
  printf '  - run: docker run caddy:2@sha256:0 caddy validate\n' >> "recopie/.github/workflows/ci.yml"
  attendre "" juger_dependances complet
  attendre "DEPENDANCES " juger_dependances sans-docker
  attendre "DEPENDANCES DEPENDANCES " juger_dependances sans-dependabot
  attendre "DEPENDANCES " juger_dependances recopie
  printf 'reuse==1\n' > "complet/.github/requirements-ci.txt"
  attendre "DEPENDANCES " juger_dependances complet
  # Déclencheurs et selftests rejoués (coprofirst-site#260).
  mkdir -p wf/scripts wf/.github/workflows
  printf 'bash scripts/proposer-version.sh --selftest\nbash scripts/a.sh --selftest\n' > wf/scripts/controles.sh
  printf 'on:\n  push:\n    branches: [main]\n  pull_request:\n  run: bash scripts/controles.sh --selftest\n' > wf/.github/workflows/ci.yml
  printf 'on:\n  schedule:\njobs:\n  run: bash scripts/proposer-version.sh --selftest\n' > wf/.github/workflows/version-produit.yml
  attendre "" juger_workflows wf
  printf 'on:\n  push:\n  pull_request:\n  run: bash scripts/b.sh --selftest\n' > wf/.github/workflows/x.yml
  attendre "DECLENCHE " juger_workflows wf
  printf 'on: [pull_request, push]\n' > wf/.github/workflows/x.yml
  attendre "DECLENCHE " juger_workflows wf
  printf 'on:\n  push:\n    # main seulement\n    branches: [main]\n  pull_request:\n' > wf/.github/workflows/x.yml
  attendre "" juger_workflows wf
  printf 'on:\n  pull_request:\n  push:\n' > wf/.github/workflows/x.yml
  attendre "DECLENCHE " juger_workflows wf
  printf 'on:\n  pull_request:\n# scripts/b.sh, cité\n  run: bash scripts/c.sh --selftest\n' > wf/.github/workflows/x.yml
  printf '# scripts/c.sh, seulement cité\n"bash scripts/a.sh --selftest"\n' >> wf/scripts/controles.sh
  attendre "" juger_workflows wf
  printf 'on:\n  pull_request:\n  run: bash scripts/a.sh --selftest\n' > wf/.github/workflows/x.yml
  attendre "DOUBLON " juger_workflows wf
  printf 'on:\n  schedule:\n' > wf/.github/workflows/version-produit.yml; rm wf/.github/workflows/x.yml
  attendre "DOUBLON " juger_workflows wf
  # Branchement des contrôles (coprofirst-site#130).
  mkdir -p "branche/scripts" "branche/.github/workflows"
  : > "branche/scripts/verifier-a.sh"; : > "branche/scripts/verifier-b.py"
  printf 'bash scripts/verifier-a.sh\n' > "branche/scripts/controles.sh"
  printf '  run: python3 scripts/verifier-b.py\n' > "branche/.github/workflows/x.yml"
  attendre "" juger_branchement branche
  : > "branche/scripts/verifier-c.py"
  attendre "BRANCHE " juger_branchement branche
  # Consignes (coprofirst-site#120, coprofirst-site#129).
  mkdir -p "consignes/scripts" "consignes/.github/workflows"
  printf '## Fusion et déploiement\nCourt.\n' > "consignes/CLAUDE.md"
  attendre "" juger_consignes consignes
  printf '# La fusion et le déploiement restent à %s.\n' "Bob" > "consignes/.github/workflows/v.yml"
  head -c 10001 /dev/zero | tr '\0' 'x' >> "consignes/CLAUDE.md"
  attendre "CONSIGNE CONSIGNE " juger_consignes consignes # trop long, fusion donnée à Bob
  printf 'rien\n' > "consignes/CLAUDE.md"
  attendre "CONSIGNE CONSIGNE " juger_consignes consignes # sans section de fusion
  cd / && rm -rf "$t"
  [ "$echecs" -eq 0 ] && echo "selftest : OK" || { echo "selftest : $echecs ÉCHEC(S)"; return 1; }
}

if [ "${1:-}" = "--selftest" ]; then selftest; exit $?; fi

racine=$(git rev-parse --show-toplevel 2>/dev/null) || { echo "INCONNU : pas un dépôt git"; exit 2; }
cd "$racine" || exit 2
# --csp : la politique du Caddyfile, que verifier-service.sh compare à celle servie.
if [ "${1:-}" = "--csp" ]; then csp_du_caddyfile; exit 0; fi
nb=$(git ls-files | wc -l)
# Cas zéro : un index vide ne prouve rien (standards/04 §2)
[ "$nb" -gt 0 ] || { echo "INCONNU : aucun fichier dans l'index — rien n'a été vérifié"; exit 2; }

ecarts=$(git ls-files -s | while read -r mode _ _ f; do
           juger_fichier "$f" "$mode"; juger_longueur "$f"
           [[ "$f" == site/* && -f "$f" ]] && juger_publie "$f"
         done; juger_site; juger_csp "$(csp_du_caddyfile)"; juger_dependances "$racine"; juger_branchement "$racine"; juger_consignes "$racine"; juger_workflows "$racine"; juger_rythme .github/workflows/version-produit.yml; git ls-files | juger_declares)
if [ -n "$ecarts" ]; then
  echo "$ecarts"
  echo "verifier-depot : $(echo "$ecarts" | wc -l) écart(s) sur $nb fichiers"
  exit 1
fi
echo "verifier-depot : OK ($nb fichiers)"
