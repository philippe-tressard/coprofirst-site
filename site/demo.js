// SPDX-FileCopyrightText: 2026 Philippe TRESSARD
// SPDX-License-Identifier: AGPL-3.0-or-later
//
// Page Démo : les boutons « Copier » des identifiants. Ils sont cachés dans le HTML
// et ne s'affichent que si le navigateur offre le presse-papiers ; sinon, chaque
// identifiant se sélectionne d'un clic (user-select: all). Aucun texte ici : ceux
// qu'il affiche sont des attributs data-* de #annonce-copie, dans la langue de la
// page (scripts/pages-anglaises.py les traduit avec elle). Fichier séparé : la
// politique de sécurité du serveur (deploiement/Caddyfile) n'admet que les scripts
// du site.
addEventListener('DOMContentLoaded', () => {
  if (!navigator.clipboard) return;
  const annonce = document.getElementById('annonce-copie');
  for (const bouton of document.querySelectorAll('.copier')) {
    const valeur = bouton.previousElementSibling;
    const libelle = bouton.querySelector('span');
    const repos = libelle.textContent;
    let minuterie;
    bouton.hidden = false;
    bouton.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(valeur.textContent.trim());
      } catch {
        // Presse-papiers refusé (permission, cadre intégré) : le texte est
        // sélectionné, il reste à le copier au clavier.
        getSelection().selectAllChildren(valeur);
        annonce.textContent = annonce.dataset.refus;
        return;
      }
      clearTimeout(minuterie);
      bouton.classList.add('fait');
      libelle.textContent = annonce.dataset.fait;
      annonce.textContent = annonce.dataset.annonce.replace('{quoi}', bouton.dataset.quoi);
      minuterie = setTimeout(() => {
        bouton.classList.remove('fait');
        libelle.textContent = repos;
      }, 1800);
    });
  }
});
