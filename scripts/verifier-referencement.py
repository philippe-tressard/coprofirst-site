#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# verifier-referencement.py — ce que les moteurs de recherche, les assistants IA et
# les aperçus de lien lisent du site est-il complet et cohérent ?
#
# Un site sans build recopie ses balises de tête page par page : une page ajoutée
# sans adresse canonique, un sitemap qui oublie une page, un JSON-LD qui ne se lit
# plus ou une balise `noindex` oubliée ne se voient pas à l'écran. Ce contrôle les
# attrape avant le commit (pre-commit) et en CI.
#
# Pour chaque page du site (pages_du_site.py : site/*.html, et site/en/*.html, les
# pages anglaises que génère pages-anglaises.py — coprofirst-site#198) :
#   - <html lang> de sa langue, un seul <title>, une meta description, un seul <h1> ;
#   - une adresse canonique absolue sur https://coprofirst.fr, et og:url identique ;
#   - si la page existe dans une autre langue : les <link rel="alternate" hreflang>
#     de toutes ses versions, elle comprise, et x-default vers la française — les
#     mêmes dans chaque version (un renvoi à sens unique est ignoré des moteurs) ;
#   - og:title, og:description, og:image (fichier présent, PNG 1200 × 630), twitter:card ;
#   - aucun `noindex` ;
#   - chaque bloc application/ld+json est du JSON valide, avec un @context schema.org, et
#     ses nœuds WebSite et SoftwareApplication déclarent en inLanguage toutes les langues
#     du site, qui sont celles de l'application (coprofirst-site#221 : « fr » seul est faux) ;
# Les pages d'ERREUR (pages_du_site.PAGES_D_ERREUR : 404.html et ses traductions, servies
# par le Caddyfile) suivent la règle inverse : `noindex` obligatoire, ni canonique, ni Open Graph, ni sitemap.
# Elles sont nommées, jamais déduites de leur `noindex` : un `noindex` oublié sur une
# vraie page doit rester un écart, pas une exemption.
# Puis, pour le site :
#   - sitemap.xml liste exactement les adresses canoniques des pages, et le lastmod
#     de chacune n'est pas plus ancien que le dernier commit de la page (git) ;
#   - robots.txt désigne ce sitemap et ne ferme aucun robot (`Disallow: /`) ;
#   - llms.txt commence par un titre, et chacun de ses liens vers coprofirst.fr
#     mène à un fichier du site.
#
# Verdicts (standards/04 §1) : 0 = conforme, 1 = écart, 2 = INCONNU (aucune page
# trouvée). Ce qu'il ne couvre pas : ce que le serveur sert réellement (en-têtes,
# codes de retour) — deploiement/deployer.sh --verifier compare le contenu servi.
#
# Usage : python3 scripts/verifier-referencement.py [--site DOSSIER]
#         python3 scripts/verifier-referencement.py --selftest
import argparse
import json
import re
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import dates_pages
import pages_du_site
from dates_pages import dates_des_pages
from pages_du_site import LANGUE_SOURCE, ORIGINE, adresse, fichier_du_site, langue, page_d_erreur, versions

IMAGE_PARTAGE = (1200, 630)


class Tete(HTMLParser):
    """Relève ce qu'un robot lit d'une page : langue, titres, balises meta et link,
    blocs JSON-LD."""

    def __init__(self):
        super().__init__()
        self.lang = None
        self.titres = 0
        self.h1 = 0
        self.meta = {}  # name ou property → [contenus]
        self.liens = {}  # rel → [href]
        self.versions = {}  # hreflang → href
        self.ld = []
        self._dans_ld = False

    def handle_starttag(self, balise, attrs):
        a = dict(attrs)
        if balise == "html":
            self.lang = a.get("lang")
        elif balise == "title":
            self.titres += 1
        elif balise == "h1":
            self.h1 += 1
        elif balise == "meta":
            cle = a.get("name") or a.get("property")
            if cle:
                self.meta.setdefault(cle.lower(), []).append(a.get("content") or "")
        elif balise == "link" and a.get("rel"):
            for rel in a["rel"].lower().split():
                self.liens.setdefault(rel, []).append(a.get("href") or "")
            if a.get("hreflang"):
                self.versions[a["hreflang"]] = a.get("href") or ""
        elif balise == "script" and (a.get("type") or "").lower() == "application/ld+json":
            self._dans_ld = True
            self.ld.append("")

    def handle_endtag(self, balise):
        if balise == "script":
            self._dans_ld = False

    def handle_data(self, donnees):
        if self._dans_ld:
            self.ld[-1] += donnees


def dimensions_png(chemin: Path):
    entete = chemin.read_bytes()[:24]
    if len(entete) < 24 or entete[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    return struct.unpack(">II", entete[16:24])


# Servis par le site sans être dans le dépôt : deploiement/deployer.sh les envoie.
# avis.json : l'export des avis, jamais versionné.
HORS_DEPOT = {"avis.json"}


def juger_page(site: Path, page: Path) -> list[str]:
    t = Tete()
    t.feed(page.read_text(encoding="utf-8"))
    nom = pages_du_site.nom(site, page)
    ecarts = []
    un = lambda cle: (t.meta.get(cle) or [""])[0].strip()  # noqa: E731
    if t.lang != langue(nom):
        ecarts.append(f"LANGUE   {nom} (<html lang> : {t.lang!r}, attendu {langue(nom)!r})")
    if t.titres != 1:
        ecarts.append(f"TITRE    {nom} ({t.titres} <title>, attendu 1)")
    if t.h1 != 1:
        ecarts.append(f"H1       {nom} ({t.h1} <h1>, attendu 1)")
    if not un("description"):
        ecarts.append(f"DESCR    {nom} (meta description absente ou vide)")
    ferme = any("noindex" in c.lower() for c in t.meta.get("robots", []) + t.meta.get("googlebot", []))
    if page_d_erreur(nom):
        if not ferme:
            ecarts.append(f"OUVERTE  {nom} (page d'erreur sans noindex : les moteurs l'indexeraient)")
        if t.liens.get("canonical"):
            ecarts.append(f"CANON    {nom} (une page d'erreur n'a pas d'adresse canonique)")
        return ecarts
    attendue = adresse(nom)
    canon = t.liens.get("canonical", [])
    if canon != [attendue]:
        ecarts.append(f"CANON    {nom} (canonique {canon}, attendu ['{attendue}'])")
    # Les versions qui existent, et elles seules : une page sans traduction n'annonce rien.
    autres = {code: adresse(v) for code, v in versions(nom).items() if (site / v).is_file()}
    if len(autres) > 1:
        autres["x-default"] = autres[LANGUE_SOURCE]
    else:
        autres = {}
    if t.versions != autres:
        ecarts.append(f"HREFLANG {nom} (versions annoncées {t.versions}, attendu {autres})")
    if un("og:url") != attendue:
        ecarts.append(f"OG       {nom} (og:url {un('og:url')!r}, attendu {attendue!r})")
    for cle in ("og:title", "og:description", "og:image", "twitter:card"):
        if not un(cle):
            ecarts.append(f"OG       {nom} ({cle} absent)")
    image = un("og:image")
    if image:
        f = fichier_du_site(site, image)
        if f is None or not f.is_file():
            ecarts.append(f"IMAGE    {nom} (og:image {image!r} ne mène à aucun fichier du site)")
        elif dimensions_png(f) != IMAGE_PARTAGE:
            ecarts.append(f"IMAGE    {nom} ({f.name} : {dimensions_png(f)}, attendu PNG {IMAGE_PARTAGE})")
    if ferme:
        ecarts.append(f"NOINDEX  {nom} (la page se ferme aux moteurs)")
    for i, bloc in enumerate(t.ld, 1):
        try:
            donnees = json.loads(bloc)
        except json.JSONDecodeError as e:
            ecarts.append(f"JSON-LD  {nom} (bloc {i} illisible : {e})")
            continue
        if not isinstance(donnees, dict) or "schema.org" not in str(donnees.get("@context", "")):
            ecarts.append(f"JSON-LD  {nom} (bloc {i} sans @context schema.org)")
        for noeud in pages_du_site.sans_toutes_les_langues(donnees):
            ecarts.append(f"LANGUES  {nom} ({noeud} : attendu {sorted(pages_du_site.LANGUES_DU_SITE)}, les langues de l'application)")
    return ecarts


def juger_site(site: Path):
    pages = pages_du_site.pages(site)
    if not pages:
        return None
    noms = [pages_du_site.nom(site, p) for p in pages]
    ecarts = []
    for page in pages:
        ecarts += juger_page(site, page)

    sitemap = site / "sitemap.xml"
    if not sitemap.is_file():
        ecarts.append("SITEMAP  sitemap.xml absent")
    else:
        try:
            ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
            listees = {e.text.strip() for e in ET.parse(sitemap).getroot().findall("s:url/s:loc", ns)}
            attendues = {adresse(n) for n in noms if not page_d_erreur(n)}
            for u in sorted(attendues - listees):
                ecarts.append(f"SITEMAP  {u} manque à sitemap.xml")
            for u in sorted(listees - attendues):
                ecarts.append(f"SITEMAP  {u} listée dans sitemap.xml sans être une page du site")
        except ET.ParseError as e:
            ecarts.append(f"SITEMAP  sitemap.xml illisible : {e}")

    robots = site / "robots.txt"
    if not robots.is_file():
        ecarts.append("ROBOTS   robots.txt absent")
    else:
        texte = robots.read_text(encoding="utf-8")
        if f"Sitemap: {ORIGINE}sitemap.xml" not in texte.splitlines():
            ecarts.append(f"ROBOTS   robots.txt ne désigne pas {ORIGINE}sitemap.xml")
        if re.search(r"^\s*Disallow:\s*/\s*$", texte, re.M | re.I):
            ecarts.append("ROBOTS   robots.txt ferme le site à un robot (Disallow: /)")

    llms = site / "llms.txt"
    if not llms.is_file():
        ecarts.append("LLMS     llms.txt absent")
    else:
        texte = llms.read_text(encoding="utf-8")
        if not texte.startswith("# "):
            ecarts.append("LLMS     llms.txt ne commence pas par un titre « # »")
        for url in re.findall(r"\((https://coprofirst\.fr/[^)\s]*)\)", texte):
            f = fichier_du_site(site, url)
            if f.relative_to(site).as_posix() in HORS_DEPOT:
                continue
            if not f.is_file():
                ecarts.append(f"LLMS     {url} : aucun fichier du site")
    return ecarts


def lastmod_du_sitemap(site: Path) -> dict:
    """{adresse: lastmod} de sitemap.xml ({} s'il est absent ou illisible : juger_site le dit)."""
    try:
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        return {u.findtext("s:loc", "", ns).strip(): u.findtext("s:lastmod", "", ns).strip()
                for u in ET.parse(site / "sitemap.xml").getroot().findall("s:url", ns)}
    except (OSError, ET.ParseError):
        return {}


def juger_lastmod(lastmods: dict, derniers_commits: dict) -> list[str]:
    """Fonction PURE : un lastmod plus ancien que le dernier commit de sa page ment aux
    moteurs, qui cessent alors de s'y fier pour tout le sitemap. Dates AAAA-MM-JJ."""
    return [f"LASTMOD  {u} : lastmod {lastmods.get(u) or 'absent'}, page modifiée le {d}"
            for u, d in sorted(derniers_commits.items()) if not lastmods.get(u) or lastmods[u] < d]


def derniers_commits(site: Path, lastmods: dict):
    """({adresse canonique: date que son lastmod doit atteindre}, [INCONNU…]), ou None
    si git ne répond pas. Les règles (page modifiée, hook, squash) : dates_pages.py."""
    pages = [p for p in pages_du_site.pages(site) if not page_d_erreur(pages_du_site.nom(site, p))]
    adresses = {n: adresse(n) for n in (pages_du_site.nom(site, p) for p in pages)}
    lus = dates_des_pages(pages, {n: lastmods.get(u) for n, u in adresses.items()}, site)
    if lus is None:
        return None
    dates, inconnus = lus
    return {adresses[n]: d for n, d in dates.items()}, inconnus


MAJ = re.compile(r'<span class="maj">[^<]*</span>')
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
        "octobre", "novembre", "décembre")


def jour_visible(span: str):
    """« Mise à jour le 1er mai 2026 » → « 2026-05-01 » ; None si la date ne se lit pas."""
    lu = re.search(r"(1er|\d{1,2})(?:\s|&nbsp;)+(\w+)(?:\s|&nbsp;)+(\d{4})", span)
    if not lu or lu.group(2) not in MOIS:
        return None
    return f"{lu.group(3)}-{MOIS.index(lu.group(2)) + 1:02d}-{int(lu.group(1).replace('er', '')):02d}"


def texte_du_main(html: str):
    """Le <main> d'une page, sans sa date visible ni ce qu'elle cache (data-traduction : montré
    dans la seule page traduite), espaces ramenés à un ; None sans <main>."""
    bloc = re.search(r"<main\b.*?</main>", html, re.S)
    cache = re.compile(r"<(\w+)\b(?=[^>]*\sdata-traduction\b)(?=[^>]*\shidden\b)[^>]*>.*?</\1>", re.S)
    return re.sub(r"\s+", " ", cache.sub("", MAJ.sub("", bloc.group(0)))) if bloc else None


def ecart_de_date_visible(nom: str, avant: str, apres: str, jour: str | None = None):
    """Un changement du <main> d'une page qui affiche « Mise à jour le … » change aussi
    cette date (coprofirst-site#130 : un mois de retard aux mentions légales). Un
    changement hors du <main> — une empreinte de CSS — ne la demande pas. Une date qui
    dit déjà `jour`, celui du changement (dates_pages.py : aujourd'hui, ou la date du
    commit, squash résolu), est juste : un second changement du même jour ne peut pas
    l'avancer (coprofirst-site#189, 30/11/2026)."""
    date_apres = MAJ.search(apres)
    if not date_apres or texte_du_main(avant) == texte_du_main(apres):
        return None
    date_avant = MAJ.search(avant)
    if date_avant and date_avant.group(0) == date_apres.group(0) \
            and not (jour and jour_visible(date_apres.group(0)) == jour):
        return f"MAJ      {nom} : le texte de la page a changé, pas sa date visible ({date_apres.group(0)})"
    return None


def dates_visibles(site: Path, jours: dict):
    """Les écarts de date visible : la page du disque contre son dernier commit si elle
    est modifiée, sinon son dernier commit contre la version d'avant. None si git ne
    répond pas. jours : {adresse canonique: date du dernier changement} (derniers_commits)."""
    env = dates_pages.env_git()
    if env is None:
        return None
    ecarts = []
    for page in pages_du_site.pages(site):
        nom = pages_du_site.nom(site, page)

        def git(*a):
            return subprocess.run(["git", *a], cwd=page.parent, env=env, capture_output=True, text=True)
        actuel = page.read_text(encoding="utf-8")
        if not MAJ.search(actuel) or pages_du_site.page_source(nom) != nom:  # traduite : la date est celle du français
            continue
        if git("status", "--porcelain", "--", page.name).stdout.strip():
            avant = git("show", f"HEAD:./{page.name}").stdout
        else:
            shas = git("log", "-2", "--format=%H", "--", page.name).stdout.split()
            if len(shas) < 2:
                continue
            avant = git("show", f"{shas[1]}:./{page.name}").stdout
        ecart = ecart_de_date_visible(nom, avant, actuel, jours.get(adresse(nom)))
        if ecart:
            ecarts.append(ecart)
    return ecarts


def selftest() -> int:
    echecs = 0
    # La date visible suit le texte du <main> (coprofirst-site#130).
    page = '<head><link href="a.css?v={v}"></head><main><span class="maj">Mise à jour le {d}</span><p>{t}</p></main>'
    for libelle, avant, apres, attendu in [
        ("texte changé, date avancée", page.format(v=1, d="1er mai", t="a"), page.format(v=1, d="2 mai", t="b"), False),
        ("texte changé, date oubliée", page.format(v=1, d="1er mai", t="a"), page.format(v=1, d="1er mai", t="b"), True),
        ("empreinte seule, date intacte", page.format(v=1, d="1er mai", t="a"), page.format(v=2, d="1er mai", t="a"), False),
        ("avis caché ajouté, date intacte", page.format(v=1, d="1er mai", t="a"), page.format(v=1, d="1er mai", t='a</p><p class="x" data-traduction hidden>b'), False),
        ("page sans date visible", "<main><p>a</p></main>", "<main><p>b</p></main>", False),
    ]:
        obtenu = ecart_de_date_visible("p.html", avant, apres) is not None
        print(f"  {'ok    ' if obtenu == attendu else 'ÉCHEC '}  {libelle} → écart {obtenu}")
        echecs += obtenu != attendu
    # Un second changement le jour même : la date dit déjà ce jour (coprofirst-site#189).
    for libelle, d, jour, attendu in [
        ("même jour, date déjà à jour", "1er mai 2026", "2026-05-01", False),
        ("même jour, date d'hier", "30 avril 2026", "2026-05-01", True),
        ("date illisible", "bientôt", "2026-05-01", True),
        ("jour inconnu", "1er mai 2026", None, True),
    ]:
        obtenu = ecart_de_date_visible("p.html", page.format(v=1, d=d, t="a"), page.format(v=1, d=d, t="b"),
                                       jour) is not None
        print(f"  {'ok    ' if obtenu == attendu else 'ÉCHEC '}  {libelle} → écart {obtenu}")
        echecs += obtenu != attendu
    for libelle, lastmods, commits, attendu in [
        ("lastmod à jour", {"a": "2026-10-15"}, {"a": "2026-10-15"}, 0),
        ("lastmod plus récent que le commit", {"a": "2026-10-16"}, {"a": "2026-10-15"}, 0),
        ("lastmod en retard", {"a": "2026-10-14"}, {"a": "2026-10-15"}, 1),
        ("lastmod absent", {}, {"a": "2026-10-15"}, 1),
    ]:
        obtenu = len(juger_lastmod(lastmods, commits))
        print(f"  {'ok    ' if obtenu == attendu else 'ÉCHEC '}  {libelle} → {obtenu} écart(s)")
        echecs += obtenu != attendu
    with tempfile.TemporaryDirectory() as d:
        site = Path(d)
        # Une image de partage au bon format : en-tête PNG minimal
        (site / "partage.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", *IMAGE_PARTAGE))
        tete = lambda canon, extra="": (  # noqa: E731
            f'<html lang="fr"><head><title>T</title><meta name="description" content="D">'
            f'<link rel="canonical" href="{canon}"><meta property="og:url" content="{canon}">'
            f'<meta property="og:title" content="T"><meta property="og:description" content="D">'
            f'<meta property="og:image" content="{ORIGINE}partage.png"><meta name="twitter:card" content="summary_large_image">'
            f"{extra}</head><body><h1>T</h1></body></html>")
        (site / "index.html").write_text(tete(ORIGINE, '<script type="application/ld+json">{"@context":"https://schema.org"}</script>'), encoding="utf-8")
        (site / "sitemap.xml").write_text(
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{ORIGINE}</loc></url></urlset>', encoding="utf-8")
        (site / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {ORIGINE}sitemap.xml\n", encoding="utf-8")
        (site / "llms.txt").write_text(f"# CoproFirst\n\n- [Accueil]({ORIGINE})\n", encoding="utf-8")

        def cas(libelle, attendu):
            nonlocal echecs
            obtenu = sorted({e.split()[0] for e in juger_site(site)})
            if obtenu == attendu:
                print(f"  ok      {libelle} → {attendu}")
            else:
                print(f"  ÉCHEC   {libelle} → {obtenu}, attendu {attendu}")
                echecs += 1

        cas("site conforme", [])
        # Une page traduite : sa langue, son adresse, et des versions annoncées dans les
        # deux sens (coprofirst-site#198).
        en, carte = site / "en" / "index.html", (site / "sitemap.xml").read_text(encoding="utf-8")
        annonce = "".join(f'<link rel="alternate" hreflang="{c}" href="{u}">' for c, u in
                          (("fr", ORIGINE), ("en", ORIGINE + "en/"), ("x-default", ORIGINE)))
        ld = '<script type="application/ld+json">{"@context":"https://schema.org"}</script>'
        en.parent.mkdir()
        en.write_text(tete(ORIGINE + "en/").replace('<html lang="fr">', '<html lang="en">'), encoding="utf-8")
        cas("page traduite ni annoncée ni listée", ["HREFLANG", "SITEMAP"])
        (site / "sitemap.xml").write_text(carte.replace("</urlset>", f"<url><loc>{ORIGINE}en/</loc></url></urlset>"), encoding="utf-8")
        en.write_text(tete(ORIGINE + "en/", annonce).replace('<html lang="fr">', '<html lang="en">'), encoding="utf-8")
        cas("versions annoncées d'un seul côté", ["HREFLANG"])
        (site / "index.html").write_text(tete(ORIGINE, ld + annonce), encoding="utf-8")
        cas("page traduite conforme", [])
        en.write_text(tete(ORIGINE + "en/", annonce), encoding="utf-8")
        cas("page traduite restée en lang=fr", ["LANGUE"])
        en.unlink()
        cas("version annoncée sans sa page", ["HREFLANG", "SITEMAP"])
        en.parent.rmdir()
        (site / "sitemap.xml").write_text(carte, encoding="utf-8")
        (site / "index.html").write_text(tete(ORIGINE, ld), encoding="utf-8")
        cas("retour au site d'une langue", [])
        (site / "autre.html").write_text(tete(ORIGINE + "autre.html"), encoding="utf-8")
        cas("page absente du sitemap", ["SITEMAP"])
        (site / "autre.html").write_text(tete(ORIGINE, '<meta name="robots" content="noindex">'), encoding="utf-8")
        cas("canonique fausse et noindex", ["CANON", "NOINDEX", "OG", "SITEMAP"])
        (site / "autre.html").unlink()
        erreur = lambda extra: (  # noqa: E731
            f'<html lang="fr"><head><title>Introuvable</title><meta name="description" content="D">{extra}'
            f'</head><body><h1>Introuvable</h1></body></html>')
        (site / "404.html").write_text(erreur('<meta name="robots" content="noindex">'), encoding="utf-8")
        cas("page d'erreur fermée, hors sitemap", [])
        (site / "404.html").write_text(erreur(""), encoding="utf-8")
        cas("page d'erreur sans noindex", ["OUVERTE"])
        (site / "404.html").write_text(erreur(f'<meta name="robots" content="noindex"><link rel="canonical" href="{ORIGINE}404.html">'), encoding="utf-8")
        cas("page d'erreur avec canonique", ["CANON"])
        (site / "sitemap.xml").write_text(
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{ORIGINE}</loc></url><url><loc>{ORIGINE}404.html</loc></url></urlset>', encoding="utf-8")
        (site / "404.html").write_text(erreur('<meta name="robots" content="noindex">'), encoding="utf-8")
        cas("page d'erreur listée au sitemap", ["SITEMAP"])
        (site / "sitemap.xml").write_text(
            f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{ORIGINE}</loc></url></urlset>', encoding="utf-8")
        (site / "404.html").unlink()
        (site / "index.html").write_text(tete(ORIGINE, '<script type="application/ld+json">{"@context":</script>'), encoding="utf-8")
        cas("JSON-LD illisible", ["JSON-LD"])
        for type_, langues, attendu in (('"SoftwareApplication"', '"fr"', ["LANGUES"]), ('"WebSite"', '["fr","en"]', []),
                                        ('["SoftwareApplication","WebApplication"]', '"fr"', ["LANGUES"]),
                                        ('"SoftwareApplication"', '["fr-FR",{"@type":"Language"},"en"]', [])):
            bloc = '{"@context":"https://schema.org","@graph":[{"@type":%s,"inLanguage":%s}]}' % (type_, langues)
            (site / "index.html").write_text(tete(ORIGINE, f'<script type="application/ld+json">{bloc}</script>'), encoding="utf-8")
            cas(f"application déclarée en {langues}", attendu)
        (site / "index.html").write_text(tete(ORIGINE), encoding="utf-8")
        (site / "robots.txt").write_text("User-agent: GPTBot\nDisallow: /\n", encoding="utf-8")
        cas("robots fermé et sans sitemap", ["ROBOTS"])
        (site / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {ORIGINE}sitemap.xml\n", encoding="utf-8")
        (site / "llms.txt").write_text(f"CoproFirst\n- [x]({ORIGINE}absente.html)\n", encoding="utf-8")
        cas("llms.txt sans titre, lien mort", ["LLMS"])
    # Les dates lues dans git (page modifiée, hook, squash) : dates_pages.py.
    echecs += dates_pages.selftest()
    # Page, langue, adresse : pages_du_site.py.
    echecs += pages_du_site.selftest()
    # De bout en bout : un lastmod vraiment en retard sur la PR squashée reste un écart.
    cas_juge = juger_lastmod({"a": "2026-01-01"}, {"a": "2026-01-02"})
    print(f"  {'ok    ' if len(cas_juge) == 1 else 'ÉCHEC '}  lastmod en retard sur la date de la PR → {len(cas_juge)} écart(s)")
    echecs += len(cas_juge) != 1
    with tempfile.TemporaryDirectory() as d:
        if juger_site(Path(d)) is not None:
            print("  ÉCHEC   dossier sans page → attendu INCONNU")
            echecs += 1
        else:
            print("  ok      dossier sans page → INCONNU")
    print("selftest : OK" if echecs == 0 else f"selftest : {echecs} ÉCHEC(S)")
    return 0 if echecs == 0 else 1


def main() -> int:
    # La console Windows n'est pas en UTF-8 : les accents et les flèches y casseraient l'affichage
    sys.stdout.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--site", default=str(Path(__file__).resolve().parent.parent / "site"))
    p.add_argument("--selftest", action="store_true")
    args = p.parse_args()
    if args.selftest:
        return selftest()
    site = Path(args.site)
    ecarts = juger_site(site)
    if ecarts is None:
        print(f"INCONNU : aucune page .html dans {args.site} — rien n'a été vérifié")
        return 2
    lastmods = lastmod_du_sitemap(site)
    lus = derniers_commits(site, lastmods)
    if lus is None:
        print("INCONNU : git ne répond pas — les lastmod du sitemap n'ont pas été vérifiés")
        return 2
    commits, inconnus = lus
    ecarts += juger_lastmod(lastmods, commits)
    visibles = dates_visibles(site, commits)
    if visibles is None:
        print("INCONNU : git ne répond pas — les dates visibles n'ont pas été vérifiées")
        return 2
    ecarts += visibles
    if ecarts or inconnus:
        print("\n".join(ecarts + inconnus))
    if ecarts:
        print(f"verifier-referencement : {len(ecarts)} écart(s)")
        return 1
    if inconnus:
        print(f"verifier-referencement : INCONNU — {len(inconnus)} lastmod non jugé(s)")
        return 2
    print(f"verifier-referencement : OK ({len(pages_du_site.pages(site))} pages)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
