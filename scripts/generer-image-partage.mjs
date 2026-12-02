// SPDX-FileCopyrightText: 2026 Philippe TRESSARD
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// generer-image-partage.mjs — photographie scripts/image-partage.html en
// site/partage.png (1200 × 630), l'image que montrent les réseaux sociaux et les
// messageries (balises og:image et twitter:image des pages du site).
//
//   node scripts/generer-image-partage.mjs                   écrit site/partage.png
//   node scripts/generer-image-partage.mjs --langue en       écrit site/partage-en.png
//   node scripts/generer-image-partage.mjs --sortie FICHIER  écrit ailleurs (essai)
//
// Une autre langue (les pages de site/en/, coprofirst-site#198) reprend le MÊME gabarit,
// textes remplacés : le titre est celui de l'accueil, lu dans traductions/<langue>.json
// (un seul exemplaire du slogan) ; TEXTES ne porte que ce qui n'existe que sur l'image.
// Le nom du fichier est celui qu'attend scripts/pages_du_site.py (IMAGES_DE_PARTAGE).
//
// À relancer quand le gabarit change, puis committer l'image. Il faut playwright-core
// et un navigateur (scripts/navigateur.mjs, comme generer-captures.mjs) ; la typographie
// est celle du poste, comme pour un visiteur du site : l'image ne se reconstruit pas à
// l'octet près ailleurs. Il remplace generer-image-partage.sh, qui ne trouvait sur le
// Mac ni navigateur ni Pillow (coprofirst-site#128) : le cadre de 1200 × 630 est ici
// la taille de la page photographiée, sans recadrage.
// Sortie : 0 = image écrite et mesurée ; 1 = image fausse ; 2 = INCONNU (outil absent).
import { readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { chargerPlaywright, lancer } from './navigateur.mjs';

const RACINE = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const LARGEUR = 1200;
const HAUTEUR = 630;
const option = (nom) => { const i = process.argv.indexOf(nom); return i > 0 ? process.argv[i + 1] : null; };
const langue = option('--langue') || 'fr';
const sortie = option('--sortie') ? resolve(option('--sortie'))
  : join(RACINE, 'site', langue === 'fr' ? 'partage.png' : `partage-${langue}.png`);
const TEXTES = {
  en: {
    p: "Open-source software for co-owned buildings: residents, co-owners' council and managing agent in one place.",
    pied: ['Open source · AGPL-3.0', 'coprofirst.fr/en'],
  },
};

function inconnu(message) {
  console.error(`INCONNU : ${message} — aucune image écrite`);
  process.exit(2);
}

// Les textes de la langue, lus avant d'ouvrir un navigateur : rien à moitié fait.
let textes = null;
if (langue !== 'fr') {
  if (!TEXTES[langue]) inconnu(`langue « ${langue} » sans textes (TEXTES)`);
  try {
    textes = { ...TEXTES[langue], titres: JSON.parse(readFileSync(join(RACINE, 'traductions', `${langue}.json`), 'utf8')).textes };
  } catch (e) {
    inconnu(`traductions/${langue}.json illisible (${e.message})`);
  }
}

const { chromium } = chargerPlaywright(RACINE, inconnu);
const navigateur = await lancer(chromium, inconnu);
let octets;
try {
  const page = await navigateur.newPage({ viewport: { width: LARGEUR, height: HAUTEUR }, deviceScaleFactor: 1 });
  await page.goto(pathToFileURL(join(RACINE, 'scripts', 'image-partage.html')).href, { waitUntil: 'load' });
  if (textes) {
    const manque = await page.evaluate(({ textes, langue }) => {
      const h1 = document.querySelector('h1');
      if (!textes.titres[h1.innerHTML]) return h1.innerHTML;
      document.documentElement.lang = langue;
      h1.innerHTML = textes.titres[h1.innerHTML];
      document.querySelector('p').textContent = textes.p;
      document.querySelectorAll('.pied span').forEach((s, i) => { s.textContent = textes.pied[i]; });
      return null;
    }, { textes, langue });
    if (manque) inconnu(`le titre du gabarit (« ${manque} ») n'a pas de traduction dans traductions/${langue}.json`);
  }
  await page.evaluate(() => document.fonts.ready);
  octets = await page.screenshot({ type: 'png' });
} finally {
  await navigateur.close();
}
// Le contrôle porte sur le résultat : l'en-tête PNG dit la taille (IHDR, octets 16 à 23).
const [l, h] = [octets.readUInt32BE(16), octets.readUInt32BE(20)];
if (l !== LARGEUR || h !== HAUTEUR) {
  console.error(`ÉCHEC : image de ${l}x${h}, attendu ${LARGEUR}x${HAUTEUR} — rien d'écrit`);
  process.exit(1);
}
writeFileSync(sortie, octets);
console.log(`${sortie} : ${l}x${h}, ${octets.length} octets`);
