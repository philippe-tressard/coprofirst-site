<!--
SPDX-FileCopyrightText: 2026 Philippe TRESSARD
SPDX-License-Identifier: AGPL-3.0-or-later
-->

# CoproFirst — le site

La page d'accueil de [CoproFirst](https://github.com/philippe-tressard/coprofirst),
l'application libre de gestion de copropriétés : ce qu'elle fait, pour qui, son
assistant IA facultatif, une démonstration en ligne et le lien vers son code.

Servie sur **coprofirst.fr** ; la démonstration est sur **demo.coprofirst.fr**, et la
page `demo.html` en publie les quatre comptes publics.

## Contenu

| Chemin | Rôle |
|---|---|
| `site/index.html` | la page d'accueil — HTML et CSS, sans dépendance ni build |
| `site/contenu.json` | le contenu de l'accueil en JSON, lu par les applications iOS et Android : **extrait** de `index.html` par `scripts/contenu-accueil.py --ecrire`, jamais écrit à la main ; `site/en/contenu.json`, sa version anglaise, l'est de `en/index.html` (même forme, mêmes `id`). Ce qui part, la page le déclare (`data-contenu="<id>"`) ; l'identifiant est un contrat avec les apps (`scripts/verifier-contrat-apps.py`) |
| `site/en/`, `traductions/` | toutes les pages du site en anglais : pages **générées** des pages françaises par `scripts/pages-anglaises.py --ecrire`, jamais écrites à la main ; les textes anglais sont dans `traductions/en.json` (`en-juridique.json` pour les pages juridiques), un par texte français. Une phrase française retouchée sans sa traduction rend la CI rouge. Les pages juridiques y sont des traductions de courtoisie, l'avis en tête le dit : la version française fait foi. L'application est, elle aussi, en français et en anglais |
| `site/demo.html` | la page Démo : les comptes publics de la démonstration, repris de `api/app/demo/personnages.py` de CoproFirst |
| `site/mentions-legales.html`, `site/confidentialite.html` | les pages obligatoires ; la seconde est aussi la politique de confidentialité des apps iPhone et Android |
| `site/supprimer-compte.html` | comment un résident fait supprimer son compte, avec ou sans l'app (l'adresse qu'exige Google Play) |
| `site/404.html` | la page des adresses inconnues, servie avec le code 404 par le Caddyfile (`noindex`, hors du sitemap) |
| `site/app/retour.html`, `site/.well-known/` | le retour de la connexion des apps par le navigateur : la page de repli, sans aucun script, et les deux fichiers d'association qui réservent son adresse aux apps CoproFirst — **générés** des identifiants de coprofirst par `scripts/verifier-association-apps.py --ecrire` ; `security.txt`, où signaler une faille |
| `site/*.css`, `site/*.js` | styles partagés (jetons de couleur, thèmes clair et sombre), des pages de texte et de l'accueil ; `theme.js` (le thème choisi), les scripts de l'accueil et de la page Démo |
| `site/polices/` | Fraunces, la police des titres, servie par le site (SIL Open Font License 1.1, `LICENSES/OFL-1.1.txt`) |
| `site/captures/` | les captures réelles de la démonstration montrées par l'accueil — refaites par `scripts/generer-captures.mjs` |
| `site/logo.svg` | le logo de CoproFirst (licence propre, voir plus bas) |
| `site/robots.txt`, `site/sitemap.xml`, `site/llms.txt` | ce que lisent les moteurs de recherche et les assistants IA : tout le site leur est ouvert |
| `site/partage.png`, `site/apple-touch-icon.png` | l'image des aperçus de lien (Open Graph), l'icône des écrans d'accueil |
| `deploiement/` | le conteneur Caddy qui sert le site, et `deployer.sh` |
| `scripts/` | un script par contrôle ou par geste, chacun décrit par son **en-tête** (usage, ce qu'il vérifie, ce qu'il ne couvre pas) ; `controles.sh` lance ceux qui tournent hors réseau |
| `maquettes/` | les maquettes qui ont mené à la page, archivées telles quelles, jamais servies |

Pour voir le site : `python -m http.server -d site`, puis http://localhost:8000.

## Mise en ligne

Le site est servi sur **https://coprofirst.fr** par un conteneur Caddy
(`deploiement/`) sur une instance Oracle Cloud, derrière un tunnel Cloudflare.
`www.coprofirst.fr` redirige vers `coprofirst.fr`.

```bash
bash deploiement/deployer.sh             # déploie HEAD, qui doit être exactement origin/main
                                         # (en retard : refus, « git pull --ff-only »)
bash deploiement/deployer.sh --verifier  # compare au dépôt ce que sert l'origine, puis https://coprofirst.fr/
```

## Contrôles

```bash
git config core.hooksPath .githooks && git config pull.ff only   # une fois par clone
bash scripts/controles.sh --selftest   # les contrôles hors réseau, leurs selftests d'abord
python -m reuse lint
```

Le `pre-commit` refuse d'abord un commit posé sur une base en retard sur `origin/main`, par
`retard-amont.sh` de claude-config (une seule source, `ALLOW_STALE=1` pour déroger).

`scripts/controles.sh` porte **la** liste des contrôles hors réseau : le `pre-commit`
l'appelle, la CI aussi (`.github/workflows/ci.yml`, avec `reuse lint`,
`verifier-service.sh`, qui exige Docker, et `verifier-largeurs.mjs`, qui ouvre chaque
page dans un navigateur pour s'assurer qu'aucune ne défile horizontalement). Les contrôles en ligne — la concordance du
site avec CoproFirst et ses apps, la version affichée — tournent à chaque poussée et
chaque jour (`comptes-demo.yml`, `version-produit.yml`) : ils sortent en
**2 (INCONNU)** si la source est injoignable, jamais en vert faute d'avoir comparé.
La concordance commence par copier les trois dépôts en une fois (`recuperer-sources.py`),
et ses contrôles lisent cette copie ; au poste, chacun se lance seul et copie ce qu'il lit.
`verifier-depot.sh` refuse un `scripts/verifier-*` que rien ne lance.

## Licences

Le code est sous **AGPL-3.0-or-later**. Le **logo** n'est pas sous l'AGPL : il a sa
licence propre (`LICENSES/LicenseRef-CoproFirst-Logo.txt`), et la police **Fraunces**
la sienne (`LICENSES/OFL-1.1.txt`). « CoproFirst » fait
l'objet de la demande de marque n° 5307183. Le détail par fichier se lit dans
`REUSE.toml` et dans l'en-tête de chaque fichier.
