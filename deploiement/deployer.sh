#!/bin/bash
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# deployer.sh — publie le site du commit courant sur l'instance Oracle, puis
# vérifie que chaque fichier servi est octet pour octet celui du dépôt.
#
#   bash deploiement/deployer.sh                 déployer HEAD, qui doit être origin/main, et les avis
#   bash deploiement/deployer.sh --export CHEMIN déployer avec cet export des avis
#   bash deploiement/deployer.sh --garder-avis   déployer HEAD en gardant les avis déjà en ligne
#   bash deploiement/deployer.sh --verifier      vérifier seulement, sans déployer
#                                                (l'origine, puis ce que reçoit le public :
#                                                scripts/verifier-public.sh)
#   bash deploiement/deployer.sh --selftest      la garde d'origin/main, sur des dépôts jetables
#
# Depuis PowerShell ou d'un double-clic : deploiement\deployer.cmd (mêmes options).
#
# Ne déploie que origin/main, exactement : une copie en retard, en avance ou divergente
# est refusée (garde_origin_main), et la page en ligne est toujours la dernière version
# fusionnée sur GitHub. Une exception, voulue : site/avis.json,
# l'export des avis de l'application, n'est PAS versionné (un accord retiré ne doit
# pas survivre dans l'historique public). Il part du poste,
# après scripts/verifier-avis.py ; sans lui, le déploiement refuse, sauf
# --garder-avis. Le dernier export téléchargé (avis-coprofirst-*.json, dans les
# Téléchargements) est installé d'office par scripts/recuperer-avis.py, qui efface
# ensuite ces copies. Accès : la clé dédiée à l'instance, et elle seule (BatchMode,
# IdentitiesOnly, et l'IdentityFile de l'alias) — jamais d'autre clé ni identifiant.
set -euo pipefail

# garde_origin_main — la copie courante doit être exactement origin/main, relue par un
# fetch. Une copie en retard passait (le 07/12/2026, coprofirst-site#217).
# Rend 0, 1 (refus) ou 2 (INCONNU) ; ne touche jamais à la copie : l'avancer seule
# serait un geste implicite, un refus clair dit quoi faire.
garde_origin_main() {
  local tete distante retard avance
  git fetch -q origin || { echo "INCONNU : git fetch origin a échoué — rien n'est déployé." >&2; return 2; }
  # La référence complète : une branche ou une étiquette locale « origin/main » ne la masque pas.
  local om=refs/remotes/origin/main
  tete=$(git rev-parse HEAD) && distante=$(git rev-parse --verify -q "$om^{commit}") \
    || { echo "INCONNU : HEAD ou origin/main illisible — rien n'est déployé." >&2; return 2; }
  [ "$tete" = "$distante" ] && return 0
  retard=$(git rev-list --count "HEAD..$om") && avance=$(git rev-list --count "$om..HEAD") \
    || { echo "INCONNU : écart avec origin/main incalculable — rien n'est déployé." >&2; return 2; }
  if [ "$avance" -eq 0 ]; then
    echo "REFUS : la copie est en retard de $retard commit(s) sur origin/main (${tete:0:7} au lieu de ${distante:0:7})." >&2
    echo "  Lancer : git pull --ff-only — puis relancer le déploiement." >&2
  elif [ "$retard" -eq 0 ]; then
    echo "REFUS : HEAD a $avance commit(s) absents d'origin/main — pousser (et fusionner) d'abord." >&2
  else
    echo "REFUS : HEAD et origin/main ont divergé ($avance commit(s) locaux, $retard distants) — rien n'est déployé." >&2
  fi
  return 1
}

# --selftest : la garde jouée sur des dépôts jetables (un « origin » nu et sa copie),
# sans réseau ni alias SSH. Chaque cas est une copie dans un état donné.
selftest() {
  local t echecs=0 sortie r
  t=$(mktemp -d)
  # Développé tout de suite : t est locale, et le trap joue après le retour.
  trap "rm -rf '$t'" EXIT
  # Hermétique : rien du dépôt appelant (hook, GIT_DIR…), ni signature, ni hook global.
  unset $(git rev-parse --local-env-vars)
  g() { git -c user.name=selftest -c user.email=selftest@invalid -c commit.gpgsign=false \
          -c core.hooksPath=/dev/null "$@"; }
  { g init -q --bare -b main "$t/origine.git" && g clone -q "$t/origine.git" "$t/copie" 2>/dev/null \
    && ( cd "$t/copie" && g commit -q --allow-empty -m un && g push -q origin HEAD:main ); } \
    || { echo "deployer --selftest : INCONNU (dépôts jetables impossibles à préparer)"; return 2; }
  # cas <nom> <code attendu> <motif attendu dans la sortie, ou vide>
  cas() {
    local avant apres
    avant=$(git -C "$t/copie" rev-parse HEAD)
    sortie=$(cd "$t/copie" && garde_origin_main 2>&1) && r=0 || r=$?
    apres=$(git -C "$t/copie" rev-parse HEAD)
    if [ "$r" -ne "$2" ]; then echo "  ÉCHEC  $1 : code $r, attendu $2 — $sortie"; echecs=$((echecs + 1))
    elif [ -n "$3" ] && ! grep -qF -- "$3" <<<"$sortie"; then echo "  ÉCHEC  $1 : « $3 » absent de : $sortie"; echecs=$((echecs + 1))
    elif [ "$avant" != "$apres" ]; then echo "  ÉCHEC  $1 : la garde a déplacé HEAD"; echecs=$((echecs + 1))
    else echo "  ok     $1"; fi
  }
  # 1. En retard d'un commit — le cas du 07/12/2026, écrit en premier.
  g clone -q "$t/origine.git" "$t/autre" 2>/dev/null
  ( cd "$t/autre" && g commit -q --allow-empty -m deux && g push -q origin HEAD:main )
  cas "copie en retard d'un commit" 1 "en retard de 1 commit"
  cas "copie en retard : la commande à lancer" 1 "git pull --ff-only"
  # 2. À jour.
  ( cd "$t/copie" && g pull -q --ff-only )
  cas "copie à jour" 0 ""
  # 3. En avance : un commit local jamais poussé.
  ( cd "$t/copie" && g commit -q --allow-empty -m local )
  cas "copie en avance (non poussée)" 1 "pousser"
  # 4. Divergente : le commit local, et origin/main avancé ailleurs.
  ( cd "$t/autre" && g pull -q --ff-only && g commit -q --allow-empty -m trois && g push -q origin HEAD:main )
  cas "copie divergente" 1 "divergé"
  # 5. origin injoignable : rien n'a été comparé (une copie neuve, à jour).
  rm -rf "$t/copie" && g clone -q "$t/origine.git" "$t/copie"
  g -C "$t/copie" remote set-url origin "$t/absent.git"
  cas "origin injoignable" 2 "INCONNU"
  [ "$echecs" -eq 0 ] && echo "deployer --selftest : OK" || { echo "deployer --selftest : $echecs ÉCHEC(S)"; return 1; }
}
if [ "${1:-}" = "--selftest" ]; then selftest; exit $?; fi

# La cible — adresse, compte et clé — n'est pas écrite dans ce dépôt public : elle vit
# dans la configuration SSH du poste, sous un alias (COPROFIRST_SITE_HOTE, défaut
# « coprofirst-site ») qui porte HostName, User, IdentityFile et IdentitiesOnly. Sans
# lui, rien ne part. verifier-depot.sh refuse une adresse IPv4 publique dans le dépôt.
HOTE="${COPROFIRST_SITE_HOTE:-coprofirst-site}"
DISTANT='~/coprofirst-site'
SSH=(ssh -o BatchMode=yes -o IdentitiesOnly=yes -o ConnectTimeout=15 "$HOTE")
if [ "$(ssh -G "$HOTE" 2>/dev/null | awk '$1 == "hostname" {print $2}')" = "$HOTE" ]; then
  echo "INCONNU : l'alias SSH « $HOTE » n'est pas défini (~/.ssh/config) — rien n'a été fait." >&2
  exit 2
fi

racine=$(git rev-parse --show-toplevel)
cd "$racine"
commit=$(git rev-parse HEAD)
AVIS=site/avis.json

deployer() {
  if [ -n "$(git status --porcelain -- site deploiement)" ]; then
    echo "REFUS : site/ ou deploiement/ ont des modifications non committées." >&2; exit 1
  fi
  garde_origin_main || exit $?
  local garder="${1:-}" export="${2:-}"
  if [ -z "$garder" ]; then
    # Le dernier export téléchargé, s'il y en a un : vérifié, installé, puis effacé
    # des Téléchargements. Un export refusé laisse site/avis.json intact.
    python3 scripts/recuperer-avis.py ${export:+--export "$export"} || { echo "REFUS : rien n'est déployé." >&2; exit 1; }
    if [ ! -f "$AVIS" ]; then
      echo "REFUS : $AVIS absent. Dans l'application : Communauté → ⭐ Avis → « Exporter les avis" >&2
      echo "  retenus pour coprofirst.fr », puis relancer le déploiement." >&2
      echo "  Pour déployer sans toucher aux avis en ligne : --garder-avis." >&2
      exit 1
    fi
    python3 scripts/verifier-avis.py --fichier "$AVIS" || { echo "REFUS : $AVIS non conforme (ci-dessus)." >&2; exit 1; }
    if grep -q '"avis": *\[ *\]' "$AVIS"; then echo "Attention : aucun avis dans $AVIS — la section des avis sera masquée."; fi
  fi
  echo "Déploiement de ${commit:0:7} sur ${HOTE}…"
  # Le commit, plus l'export des avis (non versionné) ajouté à l'archive.
  archive=$(mktemp)
  trap 'rm -f "$archive"' EXIT
  git archive --format=tar -o "$archive" "$commit" site deploiement
  if [ -z "$garder" ]; then tar --append -f "$archive" "$AVIS"; fi
  # Arborescence remplacée en bloc, puis image reconstruite : rien ne survit d'un
  # déploiement précédent (sauf avis.json avec --garder-avis), rien ne se modifie à
  # la main sur le serveur.
  "${SSH[@]}" "
    set -e
    rm -rf $DISTANT.nouveau && mkdir -p $DISTANT.nouveau
    tar -x -C $DISTANT.nouveau
    if [ -n '$garder' ]; then
      [ -f $DISTANT/$AVIS ] && cp $DISTANT/$AVIS $DISTANT.nouveau/$AVIS || echo 'Aucun avis en ligne à garder.'
    fi
    echo $commit > $DISTANT.nouveau/COMMIT
    rm -rf $DISTANT && mv $DISTANT.nouveau $DISTANT
    cd $DISTANT && docker compose -f deploiement/compose.yaml up -d --build --remove-orphans
    docker image inspect coprofirst-site:courant --format '{{index .Config.Labels \"fr.coprofirst.projet\"}}' | grep -qx coprofirst-site \\
      || echo '⚠️ image sans étiquette fr.coprofirst.projet : la purge ne nettoie plus rien'
    docker image prune -f --filter label=fr.coprofirst.projet=coprofirst-site >/dev/null" < "$archive"
}

# verifier_avis — avis.json n'est pas dans le commit : on compare ce que le conteneur
# sert à l'export du poste (ou, à défaut, à celui déposé sur le serveur), et on le
# soumet à scripts/verifier-avis.py. Écrit « ok »/« ÉCART »/« INCONNU » ; rend 0, 1 ou 2.
verifier_avis() {
  local servi attendu source t r=0
  t=$(mktemp)
  if ! "${SSH[@]}" "curl -fsS http://127.0.0.1:8080/avis.json" > "$t" 2>/dev/null; then
    if "${SSH[@]}" "test -f $DISTANT/$AVIS"; then echo "  ÉCART   avis.json (déposé mais pas servi)"; rm -f "$t"; return 1; fi
    echo "  ok      avis.json absent du serveur (section des avis masquée)"; rm -f "$t"; return 0
  fi
  servi=$(sha256sum < "$t" | cut -d' ' -f1)
  if [ -f "$AVIS" ]; then source="l'export du poste"; attendu=$(sha256sum < "$AVIS" | cut -d' ' -f1)
  else source="celui déposé sur le serveur"; attendu=$("${SSH[@]}" "sha256sum < $DISTANT/$AVIS" 2>/dev/null | cut -d' ' -f1) || attendu=""; fi
  if [ -z "$attendu" ]; then echo "  INCONNU avis.json (aucune référence à comparer)"; r=2
  elif [ "$servi" = "$attendu" ]; then echo "  ok      avis.json (identique à $source)"
  else echo "  ÉCART   avis.json (différent de $source)"; r=1; fi
  python3 scripts/verifier-avis.py --fichier "$t" >/dev/null || { echo "  ÉCART   avis.json servi non conforme (scripts/verifier-avis.py)"; r=1; }
  rm -f "$t"
  return $r
}

# verifier — compare l'empreinte de chaque fichier de site/ (dans le commit) à celle
# que le conteneur sert. Un fichier injoignable compte comme écart : un contrôle
# qui n'a pas pu lire ne dit pas OK.
verifier() {
  local attendu servi ecarts=0 n=0
  # Le commit réellement en ligne, pas celui du poste : --verifier juge le serveur.
  commit=$("${SSH[@]}" "cat $DISTANT/COMMIT" 2>/dev/null) || { echo "INCONNU : aucun déploiement trouvé sur $HOTE"; return 2; }
  git cat-file -e "$commit^{commit}" 2>/dev/null || { echo "INCONNU : commit en ligne $commit absent du clone (git fetch ?)"; return 2; }
  echo "Vérification du commit en ligne ${commit:0:7} :"
  attendu=$(git ls-tree -r --name-only "$commit" -- site | while read -r f; do
    printf '%s %s\n' "$(git show "$commit:$f" | sha256sum | cut -d' ' -f1)" "${f#site/}"
  done)
  [ -n "$attendu" ] || { echo "INCONNU : aucun fichier sous site/ dans $commit"; return 2; }
  servi=$(echo "$attendu" | cut -d' ' -f2 | "${SSH[@]}" '
    set -o pipefail
    for i in $(seq 1 20); do curl -fsS -o /dev/null http://127.0.0.1:8080/ && break; sleep 1; done
    while read -r f; do
      e=$(curl -fsS "http://127.0.0.1:8080/$f" | sha256sum | cut -d" " -f1) || e=injoignable
      echo "$e $f"
    done')
  while read -r empreinte f; do
    n=$((n + 1))
    if grep -qxF "$empreinte $f" <<<"$servi"; then echo "  ok      $f"
    else echo "  ÉCART   $f"; ecarts=$((ecarts + 1)); fi
  done <<<"$attendu"
  # L'adresse de chaque dossier sert son index.html : « / », « /en/ » (coprofirst-site#202).
  # La liste est celle de verifier-public.sh, qui juge les mêmes adresses côté public.
  # ssh lit l'entrée standard : sans </dev/null, il avalerait la suite de la liste.
  local d accueils=0
  while IFS= read -r d; do
    accueils=$((accueils + 1))
    # Le nom part dans une commande jouée sur le serveur : lettres, chiffres, « . _ - / » seulement.
    case "$d" in *[!A-Za-z0-9._/-]*) echo "INCONNU : dossier « $d » au nom inattendu — rien n'est demandé au serveur"; return 2 ;; esac
    if [ "$("${SSH[@]}" "curl -fsS http://127.0.0.1:8080/$d | sha256sum | cut -d' ' -f1" </dev/null)" = \
         "$(git show "$commit:site/${d}index.html" | sha256sum | cut -d' ' -f1)" ]; then echo "  ok      /$d → ${d}index.html"
    else echo "  ÉCART   /$d ne sert pas ${d}index.html"; ecarts=$((ecarts + 1)); fi
  done < <(bash scripts/verifier-public.sh --accueils "$commit")
  # Une liste illisible n'est pas un écart du serveur : rien n'a été comparé (standards/04 §1).
  [ "$accueils" -gt 0 ] || { echo "INCONNU : aucun accueil lu dans $commit (scripts/verifier-public.sh --accueils)"; return 2; }
  local etat_avis=0 etat_public=0
  verifier_avis || etat_avis=$?
  [ "$etat_avis" -eq 1 ] && ecarts=$((ecarts + 1))
  # Ce que reçoit le public, à travers Cloudflare : l'origine seule ne le dit pas
  # (coprofirst-site#131). Réessayé le temps que la périphérie se renouvelle.
  bash scripts/verifier-public.sh "$commit" || etat_public=$?
  [ "$etat_public" -eq 1 ] && ecarts=$((ecarts + 1))
  if [ "$ecarts" -gt 0 ]; then echo "verifier : $ecarts écart(s) sur $n fichiers, avis.json et les adresses publiques"; return 1; fi
  if [ "$etat_avis" -eq 2 ] || [ "$etat_public" -eq 2 ]; then
    echo "verifier : INCONNU — $n fichiers identiques au commit ${commit:0:7} à l'origine ; avis.json ou une adresse publique non vérifiés (lignes INCONNU ci-dessus)"; return 2
  fi
  echo "verifier : OK — $n fichiers servis identiques au commit ${commit:0:7}, avis.json, et côté public, les $accueils accueils, commun.css et le retour des apps"
}

case "${1:-}" in
  --verifier) ;;
  --garder-avis) deployer garder ;;
  --export) [ -n "${2:-}" ] || { echo "Usage : --export CHEMIN" >&2; exit 1; }; deployer "" "$2" ;;
  "") deployer ;;
  *) echo "Usage : bash deploiement/deployer.sh [--export CHEMIN | --garder-avis | --verifier | --selftest]" >&2; exit 1 ;;
esac
verifier
