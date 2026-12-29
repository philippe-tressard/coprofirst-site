#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# verifier-faits-produit.py — les chiffres et les libellés d'écran que les pages du
# site recopient du code de CoproFirst et de ses apps sont-ils encore ceux du code ?
#
# Une page statique recopie : « sous 30 jours au plus », « après 60 jours », le
# libellé d'un bouton. Le jour où le code change, la page ment sans que rien ne le
# dise — et ces pages sont celles que citent les magasins (Google Play exige l'adresse
# de supprimer-compte.html, coprofirst-site#104 ; les notifications de
# confidentialite.html, coprofirst-site#108).
#
# FAITS (faits_du_produit.py) est la table : pour chaque fait, le fichier source (dépôt public, branche
# main ou étiquette publiée d'une app, lu sans jeton), le motif qui en extrait la valeur — il doit trouver UNE
# valeur, ni zéro ni deux —, la page, le lieu et la phrase qui doit y figurer, valeur
# comprise. Le lieu est une section (son aria-labelledby), un élément de l'accueil
# (« contenu:<id> », son data-contenu), l'avis d'une page traduite (AVIS) ou, vide, la page
# entière (llms.txt, le JSON-LD de l'accueil). Une phrase réduite à « {} » exige l'égalité :
# le lieu dit la valeur, et rien d'autre. Une traduction facultative passe de la valeur du
# code à celle du texte (un niveau d'API Android à son numéro de version). La valeur se lit
# dans le code, elle n'est jamais recopiée ici : seule la phrase autour l'est. L'accueil et
# llms.txt y sont depuis le 23/11/2026 (coprofirst-site#126, coprofirst-site#122).
#
# Un libellé du front passé par le catalogue de traduction, `{$t('Libellé')}`, se lit par
# sa clé, qui est le libellé français : cle_traduite, pour tous les faits, sans motif
# retouché (coprofirst-site#228). Une constante de texte iOS passée par le catalogue de
# l'app, `Langue.texte("…")`, se lit de même par constante_swift (coprofirst-site#230), et
# le cas d'une énumération dans une propriété calculée par cas_de_swift (coprofirst-site#281) ;
# une chaîne Python coupée en plusieurs littéraux, par chaine_python, morceaux recollés ;
# SwiftUI traduit Text, Label et Button sans changer leur écriture. Android lit
# res/values, le français, que values-en ne touche pas.
#
# Les listes de ce qu'efface et de ce que garde une suppression de compte (#t-efface,
# CONTENUS_PERSONNELS ; #t-garde, CONTENUS_GARDES) se comparent paire par paire, dans
# les deux sens : contenus_compte.py, appelé d'ici.
#
# Ce qu'il ne couvre pas (standards/04 §12) : le sens des phrases. Le résumé montré
# avant la confirmation (CONSEQUENCES de CoproFirst), et ce qui sonne sur un
# téléphone (porte.TYPE_POUSSE, l'alerte d'une actualité ⚡), se relisent à la main
# quand ces sources changent : le commentaire de tête de supprimer-compte.html les
# nomme. Les apps ont leur propre contrôle (verifier-app-ios.py, verifier-app-android.py).
#
# En CI seulement, à chaque poussée et chaque jour (.github/workflows/comptes-demo.yml) :
# la dérive naît dans l'autre dépôt, comme pour verifier-comptes-demo.py.
#
# Verdicts (standards/04 §1) : 0 = conforme, 1 = écart, 2 = INCONNU — source
# injoignable, motif introuvable ou ambigu, section absente. Jamais un vert faute
# d'avoir pu lire. Chaque INCONNU de motif et chaque écart disent en plus quel côté a
# bougé — le code, la page, ou les deux — d'après ce que la page dit encore (une piste,
# avec les lignes de la source : cote_du_motif, cote_de_l_ecart).
#
# Usage : python3 scripts/verifier-faits-produit.py
#         python3 scripts/verifier-faits-produit.py --racine DOSSIER   (sources locales)
#         python3 scripts/verifier-faits-produit.py --selftest
import argparse
import re
import sys
import tempfile
from pathlib import Path

import contenus_compte
import copie_depots
from faits_du_produit import FAITS, Fait, cas_de_swift, chaine_python, constante_swift
from lieux_pages import AVIS, normaliser, section
from lecture_distante import Illisible, lire, noter_ci, une_fois

RACINE = Path(__file__).resolve().parent.parent
BRUT = "https://raw.githubusercontent.com/philippe-tressard/{depot}/{version}/"
OK, ECART, INCONNU = 0, 1, 2


# Un appel au catalogue de traduction du front, `{$t('Libellé')}` ou `$t("Libellé", {…})` :
# la clé est le libellé français (coprofirst#3291, coprofirst-site#228).
APPEL_T = re.compile(r"""\{?\s*\$t\(\s*(['"])((?:\\.|(?!\1).)*)\1\s*(?:,(?:[^()]|\([^()]*\))*)?\)\s*\}?""", re.S)


def cle_traduite(v: str, fait: Fait) -> str:
    """La clé française d'un libellé lu dans le code, s'il passe par `$t(…)`. Tout ce qui
    n'est pas UN appel à une clé écrite en clair (variable, deux appels, texte autour)
    est illisible : INCONNU, jamais un écart qui accuserait la page."""
    if not re.search(r"\$t\s*\(", v):
        return v
    appel = APPEL_T.fullmatch(v)
    if not appel or len(re.findall(r"\$t\s*\(", v)) != 1:
        raise Illisible(f"{fait.depot}/{fait.source} : « {v} » n'est pas un seul appel $t('…') "
                        f"à une clé écrite en clair, pour « {fait.nom} »")
    cle = appel.group(2)
    if re.search(r"\\[^'\"\\]", cle):  # \n, \u2019… : une séquence que JS lirait autrement
        raise Illisible(f"{fait.depot}/{fait.source} : « {cle} » porte une séquence d'échappement non lue, pour « {fait.nom} »")
    return re.sub(r"\\(.)", r"\1", cle)


def recoller(v: str) -> str:
    """Les littéraux accolés que rend chaine_python, joints comme Python les joint ; toute
    autre valeur reste telle quelle."""
    return "".join(re.findall(r'"([^"]*)"', v)) if re.fullmatch(r'"[^"]*"(?:\s*"[^"]*")*', v) else v


def valeur(fait: Fait, source: str) -> str:
    trouvees = re.findall(fait.motif, source, re.M)
    if len(trouvees) != 1:
        raise Illisible(f"{fait.depot}/{fait.source} : {len(trouvees)} valeur(s) pour « {fait.nom} » (une attendue)")
    v = cle_traduite(normaliser(recoller(trouvees[0])).strip(), fait)
    if not fait.traduction:
        return v
    table = dict(fait.traduction)
    if v not in table:
        raise Illisible(f"{fait.depot}/{fait.source} : « {v} » sans traduction pour « {fait.nom} »")
    return table[v]


# Quel côté a bougé ? (coprofirst-site#147, 24/11/2026 : deux motifs muets le même jour,
# la politique réécrite d'un côté, l'écran iOS refait de l'autre, et le message ne
# disait que « la forme du code a changé ».) La page se relit avec sa phrase, la valeur
# laissée libre : ce qu'elle dit encore, et si le code l'écrit encore quelque part. Une
# PISTE, jamais un verdict : 0 ou 2 valeurs restent INCONNU, et une phrase « « {} » »
# attrape tous les libellés cités du lieu.
def valeurs_lues(fait: Fait, texte: str) -> list[str]:
    """Les valeurs que le lieu donne au fait, sans doublon, dans l'ordre de la page."""
    if fait.phrase == "{}":
        return [texte.strip()]
    avant, apres = (re.escape(morceau) for morceau in fait.phrase.split("{}"))
    return list(dict.fromkeys(re.findall(avant + r"([^«»]{1,60}?)" + apres, texte)))


def lignes(source: str, lue: str, fait: Fait) -> list[int]:
    """Les lignes de la source qui écrivent la valeur de la page (traduite en retour)."""
    ecritures = [code for code, ecrit in fait.traduction if ecrit == lue] or [lue]
    motifs = [re.compile(rf"(?<!\w){re.escape(e)}(?!\w)") for e in ecritures]
    return [n for n, ligne in enumerate(source.splitlines(), 1)
            if any(m.search(normaliser(ligne)) for m in motifs)]


def cote_du_motif(fait: Fait, source: str, lues: list[str]) -> str:
    """Le motif ne rend pas une valeur : le code a-t-il changé de forme, ou la valeur
    a-t-elle quitté le fichier ?"""
    gabarit = fait.phrase.replace("{}", "…")
    if not lues:
        return f"et la page ne dit plus « {gabarit} » non plus : les deux côtés ont bougé"
    encore = [(lue, n) for lue in lues if (n := lignes(source, lue, fait))][:3]
    if encore:
        dits = " ; ".join(f"« {lue} » ligne(s) {', '.join(map(str, n[:4]))}" for lue, n in encore)
        return (f"piste : la page dit encore « {gabarit} », et la source écrit encore {dits} — "
                "le code a changé de FORME : si c'est bien la valeur, adapter le motif")
    cites = ", ".join(f"« {lue} »" for lue in lues[:3])
    return (f"piste : la page dit encore « {gabarit} » ({cites}), que la source n'écrit plus — "
            "la valeur a quitté ce fichier ou changé : chercher où le code la tient désormais")


def cote_de_l_ecart(fait: Fait, v: str, lues: list[str]) -> str:
    """La valeur se lit des deux côtés mais diffère, ou la page a perdu sa phrase."""
    if not lues:
        return (f"la page ne dit plus « {fait.phrase.replace('{}', '…')} » sous aucune valeur : "
                f"c'est la phrase de la page qui a changé (le code dit « {v} »)")
    cites = ", ".join(f"« {lue} »" for lue in lues[:4]) + (" …" if len(lues) > 4 else "")
    return f"le code dit « {v} », la page {cites} : la valeur a bougé — l'historique des deux dépôts dit où"


def verifier(faits, lire_source, lire_page) -> tuple[int, list[str], list[str]]:
    """(verdict, inconnus, écarts). lire_source(depot, chemin) et lire_page(nom) rendent
    du texte ou lèvent Illisible."""
    ecarts, inconnus = [], []
    for fait in faits:
        try:
            # Une source en CRLF (maintenance.py, 24/11/2026) ferait taire tout motif en « $ ».
            source = lire_source(fait.depot, fait.source, fait.version).replace("\r\n", "\n")
            texte = section(lire_page(fait.page), fait.section, fait.page)
        except Illisible as e:
            inconnus.append(str(e))
            continue
        lues = valeurs_lues(fait, texte)
        try:
            v = valeur(fait, source)
        except Illisible as e:
            inconnus.append(f"{e} ; {cote_du_motif(fait, source, lues)}")
            continue
        attendu = fait.phrase.format(v)
        dit = attendu == texte.strip() if fait.phrase == "{}" else attendu in texte
        if not dit:
            ecarts.append(f"{fait.page}#{fait.section or 'page'} ne dit pas « {attendu} » ({fait.nom}, "
                          f"lu dans {fait.depot}/{fait.source}) ; {cote_de_l_ecart(fait, v, lues)}")
    verdict = INCONNU if inconnus else ECART if ecarts else OK
    return verdict, inconnus, ecarts


def perimees(faits, etiquettes) -> tuple[list[str], list[str]]:
    """(inconnus, écarts) : un fait lu dans une version publiée ne vaut que tant qu'elle est la
    dernière étiquetée. etiquettes(depot) rend des noms, ou lève Illisible."""
    inconnus, ecarts = [], []
    for depot, version in sorted({(f.depot, f.version) for f in faits if f.version != "main"}):
        try:
            numeros = [tuple(map(int, e[1:].split("."))) for e in etiquettes(depot) if re.fullmatch(r"v\d+(\.\d+)+", e)]
        except Illisible as e:
            inconnus.append(str(e))
            continue
        ici = tuple(map(int, version[1:].split(".")))
        if ici not in numeros:
            inconnus.append(f"{depot} : l'étiquette {version} n'y est pas")
        elif (derniere := max(numeros)) != ici:
            ecarts.append(f"{depot} : v{'.'.join(map(str, derniere))} est étiquetée, et des faits se lisent encore dans "
                          f"{version} — relire leurs pages, puis monter PUBLIEE (faits_du_produit.py)")
    return inconnus, ecarts


def etiquettes_publiees(depot: str) -> list[str]:
    try:
        return copie_depots.etiquettes(f"philippe-tressard/{depot}")
    except copie_depots.Echec as e:
        if e.passager:
            noter_ci("panne")
        raise Illisible(f"{depot} : étiquettes illisibles ({e})")


def selftest() -> int:
    exemple = (Fait("délai", "d", "s.py", r"^DELAI = (\d+)$", "p.html", "t-a", "sous {} jours au plus"),
               Fait("bouton", "d", "b.svelte", r"\(ouvrir\)\}>\s*([^<]+?)\s*</button>", "p.html", "t-a", "« {} »"))
    sources = {"s.py": "DELAI = 30\n", "b.svelte": "<button on:click={(ouvrir)}>\n  Demander ceci\n</button>"}
    page = ('<section aria-labelledby="t-a"><p>Traitée sous 30&nbsp;jours\n au plus.</p>'
            '<li>Touchez «&nbsp;Demander <b>ceci</b>&nbsp;».</li></section>')
    cas = [
        ("conforme (insécables, balises et retours à la ligne)", sources, page, OK),
        ("délai changé dans le code", {**sources, "s.py": "DELAI = 45\n"}, page, ECART),
        ("libellé changé dans le code", {**sources, "b.svelte": "{(ouvrir)}>Supprimer</button>"}, page, ECART),
        ("page qui ne dit plus le délai", sources, page.replace("30&nbsp;jours", "un mois"), ECART),
        ("« 130 jours » ne dit pas « 30 jours »", sources, page.replace("sous 30", "sous 130"), ECART),
        ("valeur introuvable", {**sources, "s.py": "DELAI_JOURS = 30\n"}, page, INCONNU),
        ("valeur écrite deux fois", {**sources, "s.py": "DELAI = 30\nDELAI = 30\n"}, page, INCONNU),
        ("section absente", sources, page.replace('"t-a"', '"t-b"'), INCONNU),
        ("source illisible", {"b.svelte": sources["b.svelte"]}, page, INCONNU),
        ("source en CRLF", {**sources, "s.py": "DELAI = 30\r\n"}, page, OK),
    ]
    # Le message dit quel côté a bougé (coprofirst-site#147) : son texte est jugé.
    seul = sources["s.py"]
    diagnostics = [
        ("forme du code changée, valeur encore écrite", "DELAI_JOURS = 30\n", page, "écrit encore « 30 » ligne(s) 1"),
        ("valeur partie du fichier", "AUTRE = 7\n", page, "que la source n'écrit plus"),
        ("forme changée des deux côtés", "DELAI_JOURS = 30\n", page.replace("sous 30&nbsp;jours", "dans le"),
         "les deux côtés ont bougé"),
        ("phrase de la page changée", seul, page.replace("sous 30&nbsp;jours", "dans le"),
         "c'est la phrase de la page qui a changé (le code dit « 30 »)"),
        ("valeur différente", "DELAI = 45\n", page, "le code dit « 45 », la page « 30 »"),
    ]
    # Les autres lieux, et la traduction : un élément data-contenu, la page entière.
    lieux = (Fait("plafond", "d", "r.py", r"^PLAFOND = (\d+)$", "p.html", "contenu:q", "{} comptes actifs"),
             Fait("compose", "d", "r.py", r"^COMPOSE = ([\d.]+)$", "p.html", "", "Compose {} ou plus"),
             Fait("android", "d", "r.py", r"^API = (\w+)$", "p.html", "t-a", "Android {} et suivants",
                  (("R", "11"),)))
    srcs_l = {"r.py": "PLAFOND = 5\nCOMPOSE = 2.24\nAPI = R\n"}
    page_l = ('<script>{"x": "Compose 2.24 ou plus"}</script><article data-contenu="q"><p>5 comptes '
              'actifs</p></article><p>6 comptes actifs</p><section aria-labelledby="t-a">Android 11 '
              'et suivants</section>')
    cas_lieux = [
        ("lieux conformes", srcs_l, page_l, OK),
        ("plafond changé dans le code", {"r.py": srcs_l["r.py"].replace("= 5", "= 6")}, page_l, ECART),
        ("plafond dit hors de l'élément seulement", srcs_l, page_l.replace("<p>5 comptes", "<p>cinq comptes"), ECART),
        ("élément absent", srcs_l, page_l.replace('data-contenu="q"', 'data-contenu="r"'), INCONNU),
        ("niveau d'API sans traduction", {"r.py": srcs_l["r.py"].replace("API = R", "API = S")}, page_l, INCONNU),
        ("Compose changé", {"r.py": srcs_l["r.py"].replace("2.24", "2.30")}, page_l, ECART),
    ]
    # Un libellé du front passé par le catalogue (coprofirst-site#228) : la clé française
    # est le libellé ; une clé qui ne se lit pas seule rend INCONNU, jamais un écart.
    traduit = (Fait("titre", "d", "t.svelte", r"<h3>([^<]+)</h3>", "p.html", "t-a", "« {} »"),)
    page_t = """<section aria-labelledby="t-a"><li>Touchez «&nbsp;L'avis du jour&nbsp;».</li></section>"""
    cas_traduits = [
        ("libellé brut", "<h3>L'avis du jour</h3>", OK),
        ("clé entre apostrophes, apostrophe échappée", r"<h3>{$t('L\'avis du jour')}</h3>", OK),
        ("clé entre guillemets", """<h3>{$t("L'avis du jour")}</h3>""", OK),
        ("clé sur sa propre ligne", "<h3>\n\t{$t(\n\t\t'L\\'avis du jour'\n\t)}\n</h3>", OK),
        ("clé et paramètres", r"<h3>{$t('L\'avis du jour', { n: 2 })}</h3>", OK),
        ("clé changée dans le code", r"<h3>{$t('L\'avis de la veille')}</h3>", ECART),
        ("clé dans une variable", "<h3>{$t(cle)}</h3>", INCONNU),
        ("deux appels", r"<h3>{$t('L\'avis')} {$t('du jour')}</h3>", INCONNU),
        ("appel suivi de texte", r"<h3>{$t('L\'avis du jour')} !</h3>", INCONNU),
        ("appel à paramètres suivi d'une expression", r"<h3>{$t('L\'avis du jour', { n })} {f(x)}</h3>", INCONNU),
        ("séquence d'échappement non lue", r"<h3>{$t('L\u2019avis du jour')}</h3>", INCONNU),
    ]
    # Une constante de texte iOS, en clair ou passée par le catalogue (coprofirst-site#230).
    swift = (Fait("rubrique", "d", "T.swift", constante_swift("titre"), "p.html", "t-a", "« {} »"),)
    page_s = '<section aria-labelledby="t-a"><li>Ouvrez «&nbsp;Mes TV&nbsp;».</li></section>'
    cas_swift = [
        ("constante en clair", 'enum T {\n    static let titre = "Mes TV"\n}\n', OK),
        ("constante passée par le catalogue", 'enum T {\n    static var titre: String { Langue.texte("Mes TV") }\n}\n', OK),
        ("clé changée dans le catalogue", '    static var titre: String { Langue.texte("Mes téléviseurs") }\n', ECART),
        ("constante calculée autrement", '    static var titre: String { "Mes " + nom }\n', INCONNU),
        ("interpolation dans la clé", '    static var titre: String { Langue.texte("Mes \\(n) TV") }\n', INCONNU),
        ("homonyme plus long ignoré", '    static let titreCourt = "TV"\n    static let titre = "Mes TV"\n', OK),
    ]
    # Le cas d'une énumération, dans UNE propriété calculée (GesteDeSortie, coprofirst-ios).
    swift_cas = (Fait("oublier", "d", "T.swift", cas_de_swift("bouton", "oublierTout"), "p.html", "t-a", "« {} »"),)
    page_c = '<section aria-labelledby="t-a"><li>«&nbsp;Oublier toutes les résidences&nbsp;»</li></section>'
    enum = ('    var titre: String {{\n        switch self {{\n        case .deconnecter: Langue.texte("Partir ?")\n'
            '        case .oublierTout: Langue.texte("Oublier toutes les résidences ?")\n        }}\n    }}\n'
            '    var bouton: String {{\n        switch self {{\n        case .deconnecter: Langue.texte("Partir")\n'
            '        case .oublierTout: {}\n        }}\n    }}\n')
    cas_enum = [
        ("cas de la propriété, pas son homonyme", enum.format('Langue.texte("Oublier toutes les résidences")'), OK),
        ("clé changée dans le catalogue", enum.format('Langue.texte("Tout oublier")'), ECART),
        ("cas calculé autrement", enum.format('"Oublier " + quoi'), INCONNU),
        ("cas absent de la propriété", enum.replace("case .oublierTout: {}\n", "").format(), INCONNU),
    ]
    # Une phrase Python coupée n'importe où, comparée entière à l'avis d'une page traduite
    # (4.57.0 de CoproFirst : la coupure déplacée rendait le contrôle INCONNU, et la fin
    # seule de la phrase était comparée).
    python = (Fait("avis", "d", "p.py", chaine_python(r'_AVIS: \{\s*"en":'), "p.html", AVIS, "{}"),)
    dite = "This courtesy text is for information only: the French version is the authoritative one."
    page_a = '<p>Before.</p><p class="foi" data-traduction><span>{}</span> <a href="x">Read it</a></p>'
    dico = '_AVIS = (\n    "Avis."\n)\nC = {{\n    _AVIS: {{\n        "en": {}\n    }},\n    _AUTRE: {{"en": "Other."}},\n}}\n'
    avant_is = dite.replace("version is", 'version "\n        "is')
    apres_is = dite.replace("is the", 'is "\n        "the')
    cas_python = [
        ("coupure avant « is »", dico.format(f'"{avant_is}"'), dite, OK),
        ("coupure après « is »", dico.format(f'"{apres_is}"'), dite, OK),
        ("une seule ligne", dico.format(f'"{dite}"'), dite, OK),
        ("trois morceaux entre parenthèses", dico.format('(\n"' + avant_is.replace("only: ", 'only: "\n"') + '"\n),'), dite, OK),
        ("seconde langue après la phrase", dico.format(f'"{avant_is}",\n        "de": "Hinweis."'), dite, OK),
        ("mot retiré dans le code", dico.format(f'"{avant_is}"').replace("courtesy ", ""), dite, ECART),
        ("mot retiré de la page", dico.format(f'"{avant_is}"'), dite.replace("courtesy ", ""), ECART),
        ("mot ajouté à la page", dico.format(f'"{avant_is}"'), "Note. " + dite, ECART),
        ("début retiré dans le code", dico.format(f'"{avant_is}"').replace("This courtesy ", ""), dite, ECART),
        ("espace perdue à la coupure", dico.format(f'"{avant_is}"').replace('version "', 'version"'), dite, ECART),
        ("morceau calculé", dico.format(f'"{avant_is}"').replace('"is the', 'f"is the'), dite, INCONNU),
        ("chaîne remplacée par une variable", dico.format("AVIS_EN"), dite, INCONNU),
        ("source vide", "", dite, INCONNU),
    ]

    def lecteur(srcs):
        def lire_source(_depot, chemin, _version="main"):
            if chemin not in srcs:
                raise Illisible(f"{chemin} : introuvable")
            return srcs[chemin]
        return lire_source

    echecs = 0
    cas_t = [(nom, {"t.svelte": src}, page_t, attendu) for nom, src, attendu in cas_traduits]
    cas_s = [(nom, {"T.swift": src}, page_s, attendu) for nom, src, attendu in cas_swift]
    cas_e = [(nom, {"T.swift": src}, page_c, attendu) for nom, src, attendu in cas_enum]
    cas_p = [(nom, {"p.py": src}, page_a.format(avis), attendu) for nom, src, avis, attendu in cas_python]
    cas_p += [("source illisible", {}, page_a.format(dite), INCONNU),
              ("page sans avis", cas_p[0][1], "<p>Before.</p>", INCONNU)]
    for table, (nom, srcs, pg, attendu) in ([(exemple, c) for c in cas] + [(lieux, c) for c in cas_lieux]
                                            + [(traduit, c) for c in cas_t] + [(swift, c) for c in cas_s]
                                            + [(swift_cas, c) for c in cas_e] + [(python, c) for c in cas_p]):
        obtenu, _, _ = verifier(table, lecteur(srcs), lambda _nom, pg=pg: pg)
        if obtenu != attendu:
            echecs += 1
            print(f"selftest ÉCHEC : {nom} — attendu {attendu}, obtenu {obtenu}")
    for nom, src, pg, extrait in diagnostics:
        _, inconnus, ecarts = verifier(exemple[:1], lecteur({"s.py": src}), lambda _nom, pg=pg: pg)
        if extrait not in " ".join(inconnus + ecarts):
            echecs += 1
            print(f"selftest ÉCHEC : {nom} — « {extrait} » absent de {inconnus + ecarts}")
    # Une version publiée : lue à son étiquette, et périmée dès qu'une plus récente existe.
    publie = (Fait("bouton", "d", "t.txt", r"^B = (.+)$", "p.html", "t-a", "« {} »", version="v1.5.0"),)
    lue = verifier(publie, lambda _d, _c, version: "B = " + {"v1.5.0": "Ancien", "main": "Neuf"}[version],
                   lambda _nom: '<section aria-labelledby="t-a">« Ancien »</section>')[0]

    def sans_reseau(_depot):
        raise Illisible("GitHub muet")
    cas_versions = [
        ("libellé lu dans la version publiée, pas dans main", lue, OK),
        ("dernière étiquetée", perimees(publie, lambda _d: ["v1.4.0", "v1.5.0", "archive/v9"]), ([], [])),
        ("aucun fait hors de main : rien à lister", perimees(exemple, sans_reseau), ([], [])),
    ]
    for nom, inc, ec, liste in (("plus récente, et 1.10 dépasse 1.5", 0, 1, lambda _d: ["v1.5.0", "v1.10.0"]),
                                ("étiquette absente", 1, 0, lambda _d: ["v1.4.0"]), ("GitHub muet", 1, 0, sans_reseau)):
        cas_versions.append((nom, tuple(map(len, perimees(publie, liste))), (inc, ec)))
    for nom, obtenu, attendu in cas_versions:
        if obtenu != attendu:
            echecs += 1
            print(f"selftest ÉCHEC : {nom} — attendu {attendu}, obtenu {obtenu}")
    # La table réelle : chaque motif a un groupe, chaque phrase une place pour la valeur,
    # chaque page et chaque section existent dans le dépôt (sans réseau).
    for fait in FAITS:
        if re.compile(fait.motif).groups != 1 or fait.phrase.count("{}") != 1:
            echecs += 1
            print(f"selftest ÉCHEC : FAITS « {fait.nom} » — un groupe et un « {{}} » exigés")
        try:
            section((RACINE / "site" / fait.page).read_text(encoding="utf-8"), fait.section, fait.page)
        except (OSError, Illisible) as e:
            echecs += 1
            print(f"selftest ÉCHEC : FAITS « {fait.nom} » — {e}")
    # Les listes du compte supprimé : leur propre selftest, et chaque phrase de NOMMES et
    # d'ETAPES dans la vraie page (sans réseau).
    n_listes, e_listes = contenus_compte.selftest()
    echecs += e_listes
    page_compte = (RACINE / "site" / contenus_compte.PAGE).read_text(encoding="utf-8")
    for liste in contenus_compte.LISTES:
        texte = section(page_compte, liste.lieu, contenus_compte.PAGE)
        for phrase in sorted({p for p in (*liste.nommes.values(), *liste.etapes) if p not in texte}):
            echecs += 1
            print(f"selftest ÉCHEC : {liste.dictionnaire} « {phrase} » absent de "
                  f"{contenus_compte.PAGE}#{liste.lieu}")
    total = len(cas) + len(cas_lieux) + len(cas_t) + len(cas_s) + len(cas_e) + len(cas_p) + len(cas_versions) + len(diagnostics) + len(FAITS) + n_listes
    print(f"verifier-faits-produit --selftest : {total - echecs}/{total} cas")
    return 1 if echecs else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--racine", help="dossier local qui contient les dépôts (au lieu de GitHub)")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if args.selftest:
        return selftest()

    @une_fois  # plusieurs faits, et les listes du compte, partagent une source
    def lire_source(depot: str, chemin: str, version: str = "main") -> str:
        if args.racine and version == "main":  # une version publiée ne change plus : GitHub la sert
            return lire(str(Path(args.racine) / depot / chemin))
        return lire(BRUT.format(depot=depot, version=version) + chemin)

    def lire_page(nom: str) -> str:
        return lire(str(RACINE / "site" / nom))

    verdict, inconnus, ecarts = verifier(FAITS, lire_source, lire_page)
    inc_listes, ec_listes = contenus_compte.verifier(
        lire_source, lambda page, lieu: section(lire_page(page), lieu, page))
    inc_versions, ec_versions = perimees(FAITS, etiquettes_publiees)
    inconnus, ecarts = inconnus + inc_listes + inc_versions, ecarts + ec_listes + ec_versions
    verdict = INCONNU if inconnus else ECART if ecarts else OK
    for m in inconnus:
        print("INCONNU : " + m)
    for m in ecarts:
        print("ÉCART : " + m)
    if ecarts:
        noter_ci("ecart")
    print("verifier-faits-produit : " + {OK: f"conforme ({len(FAITS)} faits, et les listes du compte supprimé)",
                                         ECART: f"{len(ecarts)} écart(s)", INCONNU: "INCONNU"}[verdict])
    return verdict


if __name__ == "__main__":
    sys.exit(main())
