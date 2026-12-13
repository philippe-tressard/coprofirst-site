// SPDX-FileCopyrightText: 2026 Philippe TRESSARD
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// declinaisons-captures.mjs — de chaque capture du héros (site/captures/<nom>.jpg, prise
// en double densité par generer-captures.mjs), les déclinaisons que la page propose par
// srcset (coprofirst-site#262) : <nom>-1x.jpg, la simple densité, et <nom>.webp,
// <nom>-1x.webp, le WebP des deux. Un écran à simple densité, ou un téléphone pour la
// capture d'ordinateur réduite à 480 px, ne télécharge plus les 2360 px en JPEG.
// Le JPEG d'origine reste le src : celui que lisent les apps (contenu.json).
//
// Encodées par le Chromium de Playwright (canvas), sans outil de plus : la même qualité
// que les prises (QUALITE). generer-captures.mjs les refait après chaque prise ; seul,
// ce script les refait des JPEG présents.
//
//   node scripts/declinaisons-captures.mjs
//
// Sortie : 0 = déclinaisons écrites ; 2 = INCONNU (outil absent, image illisible).
import { readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { chargerPlaywright, lancer } from './navigateur.mjs';

const RACINE = resolve(dirname(fileURLToPath(import.meta.url)), '..');
export const CAPTURES = join(RACINE, 'site', 'captures');
const QUALITE = 0.74;
const inconnu = (m) => { console.log(`INCONNU : ${m} — aucune déclinaison écrite`); process.exit(2); };

// Les captures d'origine : <nom>.jpg, hors déclinaisons.
export const originales = (dossier) => readdirSync(dossier).filter((f) => /^[\w-]+\.jpg$/.test(f) && !f.endsWith('-1x.jpg'));

// decliner(dossier) — écrit les trois déclinaisons de chaque capture d'origine.
export async function decliner(dossier = CAPTURES) {
  const { chromium } = chargerPlaywright(RACINE, inconnu);
  const navigateur = await lancer(chromium, inconnu);
  const ecrites = [];
  try {
    const page = await navigateur.newPage();
    for (const fichier of originales(dossier)) {
      const source = `data:image/jpeg;base64,${readFileSync(join(dossier, fichier)).toString('base64')}`;
      const sorties = await page.evaluate(async ([src, q]) => {
        const img = new Image();
        img.src = src;
        await img.decode();
        const encoder = (echelle, type) => {
          const c = document.createElement('canvas');
          c.width = Math.round(img.naturalWidth * echelle); c.height = Math.round(img.naturalHeight * echelle);
          const g = c.getContext('2d');
          g.imageSmoothingQuality = 'high';
          g.drawImage(img, 0, 0, c.width, c.height);
          return c.toDataURL(type, q);
        };
        return { '-1x.jpg': encoder(0.5, 'image/jpeg'), '.webp': encoder(1, 'image/webp'), '-1x.webp': encoder(0.5, 'image/webp') };
      }, [source, QUALITE]);
      for (const [suffixe, url] of Object.entries(sorties)) {
        if (!url.startsWith(`data:image/${suffixe.endsWith('webp') ? 'webp' : 'jpeg'};`)) throw new Error(`${fichier} : ${suffixe} non encodé`);
        const nom = fichier.replace(/\.jpg$/, suffixe);
        const octets = Buffer.from(url.split(',')[1], 'base64');
        writeFileSync(join(dossier, nom), octets);
        ecrites.push(`${nom} (${Math.round(octets.length / 1024)} Ko)`);
      }
    }
  } catch (e) {
    await navigateur.close();
    inconnu(e.message.split('\n')[0]);
  }
  await navigateur.close();
  if (!ecrites.length) inconnu(`aucune capture dans ${dossier}`);
  console.log(`declinaisons-captures : ${ecrites.join(', ')}`);
}

if (process.argv[1] === fileURLToPath(import.meta.url)) await decliner();
