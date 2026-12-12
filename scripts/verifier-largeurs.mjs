// SPDX-FileCopyrightText: 2026 Philippe TRESSARD
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// verifier-largeurs.mjs — aucune page du site ne défile horizontalement, à aucune
// largeur de fenêtre, et son pied tient sur une ligne sur un écran d'ordinateur.
//
// Un débordement ne se voit qu'à la largeur où il se produit : l'en-tête de l'accueil
// débordait de 53 px entre 441 et 552 px, plage qu'aucun essai à 375 ni à 1280 px ne
// traverse (coprofirst-site#200). Et une traduction allonge les libellés : le pied
// anglais ne tenait plus sur une ligne, à aucune largeur. Ce contrôle ouvre CHAQUE page
// de site/ (les pages anglaises comprises) dans un vrai navigateur et la mesure :
//   - DEBORDE : à chaque largeur de LARGEURS — de 320 à 1400 px par pas de 6 (PAS), plus
//     chaque seuil @media des feuilles et des pages, à ±1 px —, la page n'est pas plus
//     large que sa fenêtre (scrollWidth ≤ clientWidth) ;
//   - PIED : à 1280 px, le pied d'une page traduite tient sur une ligne si celui de
//     sa page française y tient (site/en/x.html ↔ site/x.html) — une traduction
//     n'allonge pas un libellé au point de changer la mise en page.
// La fenêtre porte une barre de défilement de 17 px (la plus large, celle de Windows)
// à partir de 500 px — en dessous, c'est un téléphone, qui n'en a pas. Une règle @media
// juge la largeur de la fenêtre, la page se met en forme dans ce qui reste : c'est dans
// cet écart qu'un seuil calculé « au pixel » déborde encore.
//
// Sans dépendance : Node pilote le navigateur par son protocole de débogage (WebSocket
// natif, Node 22 ou plus), et sert site/ lui-même. Navigateur : scripts/navigateur.mjs
// (cheminNavigateur). Lancé par la CI (ci.yml), pas par le pre-commit : il lui faut un
// navigateur, et 30 à 60 secondes.
//
// Ce qu'il ne couvre pas (standards/04 §12) : un contenu qui déborde DANS un conteneur
// qui le rogne (overflow:hidden), le zoom du texte, un autre moteur que Chromium, et un
// vrai téléphone (standards/11 §10). Les libellés sont dans la police du système : la
// CI mesure avec celle de Linux, plus large que celle de macOS. Pour le voir depuis un
// Mac avant de pousser :  LARGEURS_POLICE=Verdana node scripts/verifier-largeurs.mjs
// (la valeur remplace --sans, la police de texte du site).
//
// Verdicts (standards/04 §1) : 0 = conforme, 1 = écart, 2 = INCONNU — navigateur absent
// ou muet, Node trop ancien, aucune page. Jamais OK faute d'avoir mesuré. Un démarrage
// raté du navigateur (port de débogage muet, processus arrêté) est relancé UNE fois, et
// la sortie le dit ; un second raté rend INCONNU (coprofirst-site#231). Le selftest suit
// les mêmes verdicts : un cas qu'il n'a pas pu juger est INCONNU (2), jamais ÉCHEC (1).
//
//   node scripts/verifier-largeurs.mjs              tout le site
//   node scripts/verifier-largeurs.mjs --selftest   des pages jetables, justes et fausses
import { spawn } from 'node:child_process';
import { existsSync, mkdtempSync, mkdirSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { dirname, extname, join, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';
import { cheminNavigateur } from './navigateur.mjs';

const RACINE = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const BARRE = 17;           // px : la barre de défilement la plus large (Windows)
const SANS_BARRE = 500;     // px : en dessous, un téléphone — pas de barre
const PAS = 6;              // px : le pas du balayage, de 320 à 1400 px
const LARGEUR_PIED = 1280;  // px : un écran d'ordinateur ; le pied y tient sur une ligne
const HAUTEUR = 900;
const ATTENTE = 20000;      // ms : au-delà, le navigateur est tenu pour muet
const TYPES = { '.html': 'text/html; charset=utf-8', '.css': 'text/css', '.js': 'text/javascript', '.svg': 'image/svg+xml',
  '.png': 'image/png', '.jpg': 'image/jpeg', '.woff2': 'font/woff2', '.json': 'application/json', '.txt': 'text/plain' };

class Inconnu extends Error {}

function fichiers(dossier, extension) {
  return readdirSync(dossier, { recursive: true }).map(String).filter((f) => f.endsWith(extension)).sort();
}

// Les largeurs mesurées : un balayage, et les seuils @media du site à ±1 px.
function largeurs(site, pas) {
  const liste = new Set();
  for (let l = 320; l <= 1400; l += pas) liste.add(l);
  for (const f of [...fichiers(site, '.css'), ...fichiers(site, '.html')]) {
    for (const m of readFileSync(join(site, f), 'utf8').matchAll(/(?:max|min)-width:\s*(\d+)px/g)) {
      for (const d of [-1, 0, 1]) liste.add(Number(m[1]) + d);
    }
  }
  liste.add(LARGEUR_PIED);
  return [...liste].filter((l) => l >= 320 && l <= 1400).sort((a, b) => a - b);
}

// Le site servi sur 127.0.0.1, port libre : les pages anglaises appellent « /commun.css ».
function servir(site) {
  const serveur = createServer((requete, reponse) => {
    let chemin = decodeURIComponent(new URL(requete.url, 'http://x').pathname);
    if (chemin.endsWith('/')) chemin += 'index.html';
    const fichier = resolve(site, '.' + chemin);
    try {
      if (!fichier.startsWith(site + sep)) throw new Error('hors du site');
      const corps = readFileSync(fichier);
      reponse.writeHead(200, { 'Content-Type': TYPES[extname(fichier)] || 'application/octet-stream' }).end(corps);
    } catch { reponse.writeHead(404).end(); }
  });
  return new Promise((ok) => serveur.listen(0, '127.0.0.1', () => ok(serveur)));
}

// Le navigateur, piloté par son protocole de débogage : une session sur un onglet.
// attente : le délai du port de débogage, en ms (ATTENTE ; le selftest l'abrège pour
// un faux navigateur muet).
async function ouvrir(executable, attente) {
  const profil = mkdtempSync(join(tmpdir(), 'largeurs-'));
  const options = ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profil}`, '--no-first-run', '--disable-gpu',
    ...(process.env.CI ? ['--no-sandbox'] : []), 'about:blank'];
  const processus = spawn(executable, options, { stdio: ['ignore', 'ignore', 'pipe'] });
  const fermer = () => { processus.kill(); try { rmSync(profil, { recursive: true, force: true, maxRetries: 5 }); } catch { /* le profil se libère après */ } };
  try {
    const adresse = await new Promise((ok, echec) => {
      let journal = '';
      const minuterie = setTimeout(() => echec(new Inconnu(`le navigateur n'a pas ouvert son port de débogage — ${journal.slice(-300).trim()}`)), attente);
      processus.stderr.on('data', (d) => {
        journal += d;
        const m = journal.match(/DevTools listening on (ws:\/\/\S+)/);
        if (m) { clearTimeout(minuterie); ok(m[1]); }
      });
      processus.on('error', (e) => { clearTimeout(minuterie); echec(new Inconnu(`le navigateur ne se lance pas (${e.message})`)); });
      processus.on('exit', (code) => { clearTimeout(minuterie); echec(new Inconnu(`le navigateur s'est arrêté (code ${code}) — ${journal.slice(-300).trim()}`)); });
    });
    const prise = new WebSocket(adresse);
    await new Promise((ok, echec) => { prise.onopen = ok; prise.onerror = () => echec(new Inconnu('port de débogage injoignable')); });
    let numero = 0;
    const attentes = new Map();
    const ecouteurs = new Map();
    prise.onmessage = (message) => {
      const m = JSON.parse(message.data);
      if (m.id && attentes.has(m.id)) {
        const { ok, echec } = attentes.get(m.id);
        attentes.delete(m.id);
        if (m.error) echec(new Inconnu(`navigateur : ${m.error.message}`)); else ok(m.result);
      } else if (m.method && ecouteurs.has(m.method)) {
        ecouteurs.get(m.method)(m.params);
        ecouteurs.delete(m.method);
      }
    };
    let session;
    const envoyer = (method, params = {}) => new Promise((ok, echec) => {
      const id = ++numero;
      const minuterie = setTimeout(() => { attentes.delete(id); echec(new Inconnu(`navigateur muet (${method})`)); }, ATTENTE);
      attentes.set(id, { ok: (r) => { clearTimeout(minuterie); ok(r); }, echec: (e) => { clearTimeout(minuterie); echec(e); } });
      prise.send(JSON.stringify({ id, method, params, ...(session ? { sessionId: session } : {}) }));
    });
    const { targetId } = await envoyer('Target.createTarget', { url: 'about:blank' });
    session = (await envoyer('Target.attachToTarget', { targetId, flatten: true })).sessionId;
    await envoyer('Page.enable');
    return {
      fermer: () => { prise.close(); fermer(); },
      taille: (largeur) => envoyer('Emulation.setDeviceMetricsOverride', { width: largeur, height: HAUTEUR, deviceScaleFactor: 1, mobile: false }),
      async aller(url) {
        const charge = new Promise((ok, echec) => {
          const minuterie = setTimeout(() => echec(new Inconnu(`${url} ne finit pas de charger`)), ATTENTE);
          ecouteurs.set('Page.loadEventFired', () => { clearTimeout(minuterie); ok(); });
        });
        const { errorText } = await envoyer('Page.navigate', { url });
        if (errorText) throw new Inconnu(`${url} : ${errorText}`);
        await charge;
      },
      async mesurer(expression) {
        const { result, exceptionDetails } = await envoyer('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
        if (exceptionDetails) throw new Inconnu(`mesure impossible (${exceptionDetails.text})`);
        return result.value;
      },
    };
  } catch (e) { fermer(); throw e; }
}

// demarrer(executable, attente) — l'onglet d'ouvrir, relancé UNE fois si le démarrage
// rate : Chromium n'ouvrait pas toujours son port sur le runner, et la CI virait au
// rouge au hasard (coprofirst-site#231). Relancer est sans risque (standards/04 §20) :
// rien n'a encore été mesuré, et le second essai part d'un profil neuf. Un raté pendant
// les mesures, lui, n'est jamais relancé : il rend INCONNU.
async function demarrer(executable, attente = ATTENTE) {
  if (typeof WebSocket !== 'function') throw new Inconnu(`Node ${process.version} n'a pas de WebSocket natif (22 ou plus)`);
  try { return await ouvrir(executable, attente); } catch (e) {
    if (!(e instanceof Inconnu)) throw e;
    console.log(`relance du navigateur, une seule fois — ${e.message}`);
    return ouvrir(executable, attente);
  }
}

// Dans la page. La barre : dessinée par la page, elle prend sa place dans la mise en
// forme sur tous les systèmes (une barre flottante, celle de macOS, n'en prend pas).
const POLICE = process.env.LARGEURS_POLICE ? `:root{--sans:${JSON.stringify(process.env.LARGEURS_POLICE)},sans-serif}` : '';
const POSER_BARRE = `(() => {
  const police = document.createElement('style'); police.textContent = ${JSON.stringify(POLICE)};
  const barre = document.createElement('style'); barre.id = 'barre-de-mesure';
  document.head.append(police, barre);
})()`;
const MESURER = (barre, pied) => `(async () => {
  document.getElementById('barre-de-mesure').textContent = ${barre ? `'html{overflow-y:scroll}::-webkit-scrollbar{width:${BARRE}px}'` : `''`};
  await new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok)));
  const racine = document.documentElement, large = racine.clientWidth;
  const mesure = { deborde: racine.scrollWidth - large, barre: innerWidth - large, qui: '', pied: null };
  if (mesure.deborde > 0) {
    const fautifs = [...document.querySelectorAll('body *')].filter((e) => e.getBoundingClientRect().right > large + 0.5
      && !e.closest('[hidden]') && getComputedStyle(e).position !== 'fixed');
    mesure.qui = fautifs.filter((e) => !fautifs.some((f) => f !== e && e.contains(f))).slice(0, 3)
      .map((e) => e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.trim().split(/\\s+/).join('.') : '')).join(', ');
  }
  if (${pied}) {
    const marque = document.querySelector('footer .pied-marque'), liens = document.querySelector('footer nav');
    if (marque && liens) mesure.pied = liens.getBoundingClientRect().top < marque.getBoundingClientRect().bottom;
  }
  return mesure;
})()`;

// juger(site, pas, attente) — { ecarts, pages, mesures, largeurs } ; lève Inconnu. pas :
// celui du balayage, en px (PAS pour le site ; le selftest, qui vise des seuils, balaie
// plus large). attente : celle du port de débogage (demarrer).
async function juger(site, pas = PAS, attente = ATTENTE) {
  site = resolve(site);
  let pages;
  try { pages = fichiers(site, '.html'); } catch (e) { throw new Inconnu(`${site} illisible (${e.message})`); }
  if (pages.length === 0) throw new Inconnu(`aucune page .html sous ${site}`);
  const executable = cheminNavigateur(RACINE);
  if (!executable) throw new Inconnu('aucun navigateur Chromium (Chrome, Chromium, Edge, ou celui de Playwright) — variable NAVIGATEUR');
  const liste = largeurs(site, pas);
  const serveur = await servir(site);
  const onglet = await demarrer(executable, attente).catch((e) => { serveur.close(); throw e; });
  const ecarts = [], pieds = new Map();
  let mesures = 0, barreVue = 0;
  try {
    for (const page of pages) {
      const nom = page.split(sep).join('/');
      await onglet.taille(liste[0]);
      await onglet.aller(`http://127.0.0.1:${serveur.address().port}/${nom}`);
      await onglet.mesurer(POSER_BARRE);
      let debut = null, pire = 0, qui = '', precedente = null;
      const clore = () => {
        if (debut !== null) ecarts.push(`DEBORDE  ${nom} : de ${debut} à ${precedente} px de large, jusqu'à ${pire} px de trop${qui ? ` (${qui})` : ''}`);
        debut = null; pire = 0; qui = '';
      };
      for (const largeur of liste) {
        await onglet.taille(largeur);
        const m = await onglet.mesurer(MESURER(largeur >= SANS_BARRE, largeur === LARGEUR_PIED));
        mesures += 1;
        barreVue = Math.max(barreVue, m.barre);
        if (m.deborde > 0) {
          if (debut === null) debut = largeur;
          if (m.deborde > pire) { pire = m.deborde; qui = m.qui; }
        } else clore();
        if (m.pied !== null) pieds.set(nom, m.pied);
        precedente = largeur;
      }
      clore();
    }
  } finally { onglet.fermer(); serveur.close(); }
  // La page française d'une page traduite : la même, hors de son dossier de langue.
  for (const [nom, uneLigne] of pieds) {
    const source = nom.includes('/') ? nom.slice(nom.indexOf('/') + 1) : null;
    if (!uneLigne && source && pieds.get(source) === true) {
      ecarts.push(`PIED     ${nom} : à ${LARGEUR_PIED} px, les liens du pied passent sous la marque, pas dans ${source} (libellés trop longs ?)`);
    }
  }
  if (barreVue !== BARRE) throw new Inconnu(`la barre de défilement mesurée fait ${barreVue} px, ${BARRE} attendus — la plage des fenêtres d'ordinateur n'a pas été jugée`);
  return { ecarts, pages: pages.length, mesures, largeurs: liste.length };
}

async function principal(site, attente) {
  try {
    const { ecarts, pages, mesures, largeurs: nombre } = await juger(site, PAS, attente);
    for (const e of ecarts) console.log(e);
    if (ecarts.length) { console.log(`verifier-largeurs : ${ecarts.length} écart(s)`); return 1; }
    console.log(`verifier-largeurs : OK (${pages} pages, ${nombre} largeurs de 320 à 1400 px, ${mesures} mesures, barre de ${BARRE} px dès ${SANS_BARRE} px)`);
    return 0;
  } catch (e) {
    if (!(e instanceof Inconnu)) throw e;
    console.log(`INCONNU : ${e.message} — rien n'a été jugé`);
    return 2;
  }
}

async function selftest() {
  const t = mkdtempSync(join(tmpdir(), 'largeurs-test-'));
  const page = (corps, style = '') => `<!doctype html><html lang="fr"><head><meta name="viewport" content="width=device-width, initial-scale=1">
<style>body{margin:0}footer .c{display:flex;flex-wrap:wrap;justify-content:space-between}.pied-marque{margin:0}${style}</style></head>
<body><div style="height:2000px"></div>${corps}<footer><div class="c"><p class="pied-marque">Marque</p><nav><a href="#x">Lien</a></nav></div></footer></body></html>`;
  const cas = [
    ['page souple', page('<p>Un texte qui se replie.</p>'), []],
    ['bloc de 600 px : déborde sous cette largeur', page('<div class="fixe" style="width:600px">x</div>'), ['DEBORDE']],
    // 520 px de bloc dans une fenêtre de 530 : tient sans barre, plus avec — la plage qu'un seuil « au pixel » oublie.
    ['seuil au pixel, barre de défilement oubliée', page('<div class="juste">x</div>', '.juste{width:520px}@media (max-width:529px){.juste{width:auto}}'), ['DEBORDE']],
    ['le même seuil, barre comptée', page('<div class="juste">x</div>', `.juste{width:520px}@media (max-width:${529 + BARRE}px){.juste{width:auto}}`), []],
    ['débordement rogné par son conteneur : hors de portée', page('<div style="overflow:hidden"><div style="width:3000px">x</div></div>'), []],
    ['pied traduit sur deux lignes, pas le français', page('', 'footer nav{width:1300px;max-width:100%}'), ['PIED']],
    ['pied sur deux lignes dans les deux langues : admis', page('', 'footer nav{width:1300px;max-width:100%}'), [], page('', 'footer nav{width:1300px;max-width:100%}')],
  ];
  // Un cas que le navigateur n'a pas laissé juger est INCONNU, pas ÉCHEC : compté à
  // part, il rend 2 (coprofirst-site#231 : un démarrage raté de Chromium rendait 1, comme
  // un vrai défaut). Après lui, les cas qui ont besoin du navigateur ne sont pas lancés.
  let echecs = 0, inconnus = 0, muet = null;
  const verdict = (libelle, obtenu, attendu) => {
    const ok = JSON.stringify(obtenu) === JSON.stringify(attendu);
    echecs += !ok;
    console.log(`  ${ok ? 'ok    ' : 'ÉCHEC '}  ${libelle} → ${JSON.stringify(obtenu)}`);
  };
  const nonJuge = (libelle, e) => {
    if (!(e instanceof Inconnu)) throw e;
    const premier = muet === null;
    inconnus += 1; muet ??= e.message;
    console.log(`  INCONNU ${libelle} → ${premier ? e.message : `non lancé (${muet})`}`);
  };
  // Un faux navigateur : un script sh qui compte ses lancements, puis fait corps.
  // q : un chemin entre apostrophes pour sh.
  const q = (chemin) => `'${chemin.replaceAll("'", "'\\''")}'`;
  const faux = (nom, corps) => {
    const chemin = join(t, nom);
    writeFileSync(chemin, `#!/bin/sh\necho x >> ${q(`${chemin}.lancements`)}\n${corps}\n`, { mode: 0o755 });
    return { chemin, lancements: () => (existsSync(`${chemin}.lancements`) ? readFileSync(`${chemin}.lancements`, 'utf8').split('\n').length - 1 : 0) };
  };
  const avecNavigateur = async (chemin, action) => {
    const garde = process.env.NAVIGATEUR;
    process.env.NAVIGATEUR = chemin;
    try { return await action(); } finally { if (garde === undefined) delete process.env.NAVIGATEUR; else process.env.NAVIGATEUR = garde; }
  };
  const BUS = `echo '[ERROR:bus.cc(407)] Failed to connect to the bus' >&2`;  // le journal du raté du runner
  try {
    for (const [libelle, html, attendu, source = page('<p>Accueil.</p>')] of cas) {
      const site = join(t, String(cas.findIndex((c) => c[0] === libelle)));
      mkdirSync(join(site, 'en'), { recursive: true });
      writeFileSync(join(site, 'index.html'), source);
      writeFileSync(join(site, 'en', 'index.html'), html);  // la page traduite, dans son dossier de langue
      if (muet) { nonJuge(libelle, new Inconnu(muet)); continue; }
      try { verdict(libelle, [...new Set((await juger(site, 60)).ecarts.map((e) => e.split(/\s+/)[0]))], attendu); }
      catch (e) { nonJuge(libelle, e); }
    }
    mkdirSync(join(t, 'vide'));
    verdict('dossier sans page → INCONNU', await principal(join(t, 'vide')), 2);
    verdict('navigateur introuvable → INCONNU, jamais OK', await avecNavigateur(join(t, 'absent'), () => principal(join(t, '0'))), 2);
    // Muet à chaque lancement : relancé une fois, puis INCONNU — ni OK, ni écart.
    const sansSh = process.platform === 'win32' ? 'faux navigateurs : scripts sh, pas sous Windows' : null;
    if (sansSh) nonJuge('navigateur toujours muet → une relance, puis INCONNU', new Inconnu(sansSh));
    else {
      const toujours = faux('toujours-muet', `${BUS}\nexec sleep 30`);
      verdict('navigateur toujours muet → une relance, puis INCONNU', [await avecNavigateur(toujours.chemin, () => principal(join(t, '0'), 1500)), toujours.lancements()], [2, 2]);
    }
    // Le raté du runner : muet au premier lancement, puis le vrai navigateur — la page est jugée.
    const vrai = cheminNavigateur(RACINE);
    if (muet || !vrai) nonJuge('premier démarrage raté → relancé, puis jugé', new Inconnu(muet || 'aucun navigateur Chromium'));
    else {
      const unefois = faux('rate-une-fois', `if [ ! -e ${q(join(t, 'rate'))} ]; then touch ${q(join(t, 'rate'))}; ${BUS}; exit 1; fi\nexec ${q(vrai)} "$@"`);
      try { verdict('premier démarrage raté → relancé, puis jugé', [(await avecNavigateur(unefois.chemin, () => juger(join(t, '0'), 60))).ecarts, unefois.lancements()], [[], 2]); }
      catch (e) { nonJuge('premier démarrage raté → relancé, puis jugé', e); }
    }
  } finally { rmSync(t, { recursive: true, force: true }); }
  if (echecs) { console.log(`selftest : ${echecs} ÉCHEC(S)${inconnus ? `, ${inconnus} cas non jugé(s)` : ''}`); return 1; }
  if (inconnus) { console.log(`selftest : INCONNU — ${inconnus} cas non jugé(s), rien n'est vert`); return 2; }
  console.log('selftest : OK');
  return 0;
}

const args = process.argv.slice(2);
if (args.length > 1 || (args.length === 1 && args[0] !== '--selftest')) {
  console.log('Usage : node scripts/verifier-largeurs.mjs [--selftest]');
  process.exit(1);
}
process.exit(args[0] === '--selftest' ? await selftest() : await principal(join(RACINE, 'site')));
