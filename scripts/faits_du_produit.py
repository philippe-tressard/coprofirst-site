# SPDX-FileCopyrightText: 2026 Philippe TRESSARD
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# faits_du_produit.py — FAITS, la table des chiffres et des libellés que les pages du
# site recopient du code de CoproFirst et de ses apps : une phrase qui en recopie un
# s'ajoute ici. Des données seulement ; ce qu'est un fait, comment il se lit et se juge :
# l'en-tête de verifier-faits-produit.py, seul appelant.
from dataclasses import dataclass

from lieux_pages import AVIS


@dataclass(frozen=True)
class Fait:
    nom: str
    depot: str  # dépôt public de philippe-tressard
    source: str  # chemin dans ce dépôt
    motif: str  # une expression régulière à UN groupe : la valeur
    page: str  # sous site/
    section: str  # aria-labelledby de la <section>, « contenu:<id> », AVIS, ou « » : la page
    phrase: str  # ce que le lieu doit dire, « {} » étant la valeur ; « {} » seul : le lieu est la valeur
    traduction: tuple = ()  # paires (valeur du code, valeur écrite), facultatives
    version: str = "main"  # ou l'étiquette publiée que la page décrit (PUBLIEE)


SERVEUR, IOS, ANDROID = "coprofirst", "coprofirst-ios", "coprofirst-android"
# La version des apps que servent les magasins, pour un libellé que `main` a déjà changé : la
# page parle à qui a cette version-là. Une étiquette plus récente rend un écart (perimees) :
# relire la page, puis monter l'étiquette ici, ou revenir à `main`. La suppression du compte
# sera immédiate depuis les apps à leur prochaine version (coprofirst-android#704).
PUBLIEE = {IOS: "v1.5.0", ANDROID: "v0.8.400"}
SUPPR, CONFID = "supprimer-compte.html", "confidentialite.html"
FRONT_SUPPR = "front/src/lib/components/SuppressionCompte.svelte"
IOS_SUPPR = "CoproFirst/Fonctions/Profil/SuppressionCompte/SectionSuppressionCompte.swift"
ANDROID_CHAINES = "app/src/main/res/values/strings_profil.xml"
REGLES = "api/app/utils/purge_comptes/regles.py"
ACCUEIL, LLMS, ACCUEIL_EN = "index.html", "llms.txt", "en/index.html"
CONSERVATION = "api/app/utils/conservation_affaires.py"
APPAIRAGE_TV = "api/app/auth/appairage_ecran.py"
IOS_TV = "CoproFirst/Fonctions/Profil/Televisions/TextesTelevisions.swift"
# Les trois durées de conservation d'un dossier clos, dites partout ensemble.
DUREES_DOSSIERS = (("brèves", "BREVES", "{}, 5 ou 10 exercices"),
                   ("pannes et entretien", "ENTRETIEN", "2, {} ou 10 exercices"),
                   ("travaux et sinistres", "TRAVAUX", "2, 5 ou {} exercices"))
LIEUX_CONSERVATION = ((ACCUEIL, "contenu:conservation"), (LLMS, ""), ("supprimer-compte.html", "t-garde"))
# Niveau d'API Android → numéro de version que lit un utilisateur.
API_ANDROID = (("26", "8"), ("27", "8.1"), ("28", "9"), ("29", "10"), ("R", "11"), ("30", "11"),
               ("S", "12"), ("31", "12"), ("TIRAMISU", "13"), ("33", "13"))


def constante_swift(nom: str) -> str:
    """Le motif d'une constante de texte Swift, dont il rend la clé française : en clair,
    `static let NOM = "…"`, ou passée par le catalogue de l'app, `static var NOM: String {
    Langue.texte("…") }` (coprofirst-ios#543, coprofirst-site#230). Toute autre écriture ne
    rend aucune valeur : INCONNU."""
    return rf'static (?:let {nom}\s*=\s*|var {nom}\s*:\s*String\s*\{{\s*Langue\.texte\(\s*)"([^"\\]+)"'


def cas_de_swift(propriete: str, cas: str) -> str:
    """Le motif d'un cas d'énumération Swift dans UNE propriété calculée, passé par le
    catalogue : `var PROPRIETE: String { switch self { … case .CAS: Langue.texte("…") } }`
    (GesteDeSortie de coprofirst-ios, 16/12/2026). Le même cas dans une autre propriété ne
    compte pas ; un cas après une accolade, ou calculé autrement, ne rend rien : INCONNU."""
    return (rf'var {propriete}\s*:\s*String\s*\{{\s*switch self\s*\{{[^}}]*?'
            rf'case \.{cas}\s*:\s*Langue\.texte\(\s*"([^"\\]+)"\s*\)')


def chaine_python(avant: str) -> str:
    """Le motif d'une chaîne Python écrite après AVANT, en un ou plusieurs littéraux
    accolés, entre parenthèses ou non : le groupe les prend tous, et `recoller`
    (verifier-faits-produit.py) les joint, où que la ligne soit coupée. Un morceau calculé
    (f"…", variable, « + »), échappé ou commenté ne rend aucune valeur : INCONNU."""
    return avant + r'\s*\(?\s*("[^"\\\n]*"(?:\s*"[^"\\\n]*")*)(?=\s*[,)}])'


FAITS = (
    # Supprimer votre compte (coprofirst-site#104)
    Fait("délai de traitement d'une demande", SERVEUR, "api/app/utils/delais_rgpd.py",
         r"^DELAI_TRAITEMENT_DEMANDE_JOURS = (\d+)$", SUPPR, "t-ensuite", "sous {} jours au plus"),
    Fait("inactivité avant l'avertissement", SERVEUR, REGLES,
         r"^INACTIVITE_ANS = (\d+)$", SUPPR, "t-inactif", "{} ans sans connexion"),
    Fait("délai entre l'avertissement et la suppression", SERVEUR, REGLES,
         r"^DELAI_AVANT_SUPPRESSION_JOURS = (\d+)$", SUPPR, "t-inactif", "{} jours plus tard"),
    # La constante que la purge applique, et dont la politique compose sa phrase depuis
    # coprofirst#3029 (24/11/2026) : la phrase n'écrit plus le nombre.
    Fait("conservation de l'historique des courriels", SERVEUR, "api/app/utils/maintenance.py",
         r"^CONSERVATION_COURRIELS_JOURS = (\d+)$", SUPPR, "t-garde", "gardé {} jours"),
    Fait("bug remonté : durée chez l'éditeur", SERVEUR, "api/app/utils/remontees_bug/contrat.py",
         r"^CONSERVATION_JOURS = (\d+)$", SUPPR, "t-garde", "chez l'éditeur {} mois après", (("365", "12"),)),
    # Les clés et le matériel (coprofirst#4362) : l'historique d'un détenteur, puis le dernier de l'objet.
    Fait("clés et matériel : historique gardé", SERVEUR, "api/app/utils/materiel/conservation.py",
         r"^CONSERVATION_DETENTIONS_JOURS = (\d+)$", SUPPR, "t-garde", "puis gardé {} mois", (("365", "12"),)),
    Fait("clés et matériel : dernier détenteur", SERVEUR, "api/app/utils/materiel/conservation.py",
         r"^CONSERVATION_DERNIERE_DETENTION_JOURS = (\d+) \* 365$", SUPPR, "t-garde",
         "et {} ans si vous êtes la dernière personne à l'avoir eu"),
    # Les demandes de badge (coprofirst#4370) : le nom tapé à la main du remettant, puis les textes libres.
    Fait("demandes de badge : nom du remettant", SERVEUR, "api/app/utils/demandes_acces/conservation.py",
         r"^CONSERVATION_TEXTES_JOURS = (\d+)$", SUPPR, "t-garde", "il est effacé {} mois après la remise", (("365", "12"),)),
    Fait("demandes de badge : commentaire et motif", SERVEUR, "api/app/utils/demandes_acces/conservation.py",
         r"^CONSERVATION_TEXTES_JOURS = (\d+)$", SUPPR, "t-garde", "sont effacés de la demande {} mois après sa fin",
         (("365", "12"),)),
    # Une notification reçue par un autre peut citer le nom : la purge des notifications lues.
    Fait("notifications lues : durée", SERVEUR, "api/app/utils/purge_notifications.py",
         r"^CONSERVATION_JOURS = (\d+)$", SUPPR, "t-garde", "est supprimée {} mois après son envoi", (("365", "12"),)),
    Fait("site : titre du bloc", SERVEUR, FRONT_SUPPR,
         r'<h3 class="titre-suppression">([^<]+)</h3>', SUPPR, "t-demander", "« {} »"),
    Fait("site : bouton qui ouvre la demande", SERVEUR, FRONT_SUPPR,
         r"\(formulaire = true\)\}>\s*([^<]+?)\s*</button>", SUPPR, "t-demander", "« {} »"),
    Fait("site : bouton qui confirme", SERVEUR, FRONT_SUPPR,
         r'type="submit"[^>]*>\s*([^<]+?)\s*</button>', SUPPR, "t-demander", "« {} »"),
    Fait("site : bouton qui retire la demande", SERVEUR, FRONT_SUPPR,
         r"on:click=\{retirer\}>\s*([^<]+?)\s*</button>", SUPPR, "t-ensuite", "« {} »"),
    # L'en-tête de la rubrique du Profil, que la page nomme (la feuille qu'elle ouvre porte
    # le même titre, en FeuilleDeSaisie depuis coprofirst-ios#382).
    Fait("iOS : titre de la rubrique", IOS, IOS_SUPPR,
         r'\} header: \{\s*Text\("([^"]+)"\)', SUPPR, "t-demander", "« {} »", version=PUBLIEE[IOS]),
    Fait("iOS : bouton qui ouvre la demande", IOS, IOS_SUPPR,
         r'Label\("([^"]+)", systemImage: "person\.crop\.circle\.badge\.xmark"\)', SUPPR, "t-demander", "« {} »",
         version=PUBLIEE[IOS]),
    Fait("Android : titre de la rubrique", ANDROID, ANDROID_CHAINES,
         r'name="profil_supprimer_compte">([^<]+)<', SUPPR, "t-demander", "« {} »", version=PUBLIEE[ANDROID]),
    Fait("Android : bouton qui ouvre la demande", ANDROID, ANDROID_CHAINES,
         r'name="profil_demander_suppression">([^<]+)<', SUPPR, "t-demander", "« {} »", version=PUBLIEE[ANDROID]),
    # Les notifications sur le téléphone (coprofirst-site#108)
    Fait("texte fixe de la notification", SERVEUR, "api/app/utils/push/envoi.py",
         r'^CORPS = "([^"]+)"$', CONFID, "t-notifications", "« {} »"),
    Fait("abandon de l'identifiant d'un appareil", SERVEUR, "api/app/utils/push/appareils.py",
         r"^ABANDON_JOURS = (\d+)$", CONFID, "t-notifications", "après {} jours"),
    # L'accès de lecture d'une alerte détaillée (coprofirst-site#329) : sa durée est celle
    # de l'appareil, dont le fait précédent tient le nombre ; et la page dit tout ce que la
    # table garde, donc une colonne ajoutée après `expire_le` ne rend plus rien : INCONNU.
    Fait("accès à la dernière alerte : durée", SERVEUR, "api/app/auth/jetons_appareil.py",
         r'"avertissement": Portee\((?:(?!Portee\()[\s\S])*?duree=timedelta\(days=(\w+)\)', CONFID,
         "t-notifications", "au plus tard {} jours après sa création", (("ABANDON_JOURS", "60"),)),
    Fait("accès à la dernière alerte : dates gardées", SERVEUR, "api/app/models/jetons.py",
         r"^class JetonAvertissement\((?:(?!^class )[\s\S])*?^    cree_le: NaiveDatetime\n"
         r"    (expire_le): NaiveDatetime\n(?=\s*(?:\Z|^\S))", CONFID, "t-notifications",
         "et {}. Cet accès est effacé", (("expire_le", "les dates de sa création et de sa fin"),)),
    # Les applications (coprofirst-site#110) : la section est commune, une durée d'Android
    # qui s'écarterait de celle de l'iPhone (verifier-app-ios.py) devrait y être dite.
    Fait("Android : durée de la lecture gardée hors ligne", ANDROID,
         "partage-android/src/main/kotlin/fr/coprofirst/app/session/LecturesGardees.kt",
         r"^\s*const val JOURS_MAX = (\d+)L$", CONFID, "t-application", "au bout de {} jours"),
    # Ancré sur le bloc « montre » : la portée « tv » suit avec la même écriture.
    Fait("jeton de montre : durée", SERVEUR, "api/app/auth/jetons_appareil.py",
         r'"montre": Portee\((?:(?!Portee\()[\s\S])*?duree=timedelta\(days=(\d+)\)', CONFID,
         "t-application", "expire au bout de {} jours"),
    Fait("jeton de montre : muet sans renouvellement", SERVEUR, "api/app/auth/jetons_appareil.py",
         r'"montre": Portee\((?:(?!Portee\()[\s\S])*?duree=timedelta\(days=(\d+)\)', CONFID,
         "t-application", "celui-ci cesse de servir au bout de {} jours"),
    # L'Apple TV, la TV d'un compte (coprofirst-site#189) : l'appairage et ses libellés.
    Fait("TV : longueur du code d'appairage", SERVEUR, APPAIRAGE_TV, r"^LONGUEUR_CODE = (\d+)$", CONFID,
         "t-application", "un code de {} lettres", (("8", "huit"),)),
    Fait("TV : validité du code d'appairage", SERVEUR, APPAIRAGE_TV,
         r"^VALIDITE = timedelta\(minutes=(\d+)\)$", CONFID, "t-application", "valable {} minutes",
         (("10", "dix"),)),
    # Durée glissante : chaque lecture la prolonge, d'où « sans rien lire ».
    Fait("jeton de TV : durée sans lecture", SERVEUR, "api/app/auth/jetons_appareil.py",
         r'"tv": Portee\((?:(?!Portee\()[\s\S])*?duree=timedelta\(days=(\d+)\),\s*glissante=True', CONFID,
         "t-application", "restée {} jours sans rien lire"),
    Fait("jeton de TV : muet sans lecture", SERVEUR, "api/app/auth/jetons_appareil.py",
         r'"tv": Portee\((?:(?!Portee\()[\s\S])*?duree=timedelta\(days=(\d+)\),\s*glissante=True', CONFID,
         "t-application", "Sans lecture pendant {} jours"),
    # La page a dit « sans rien envoyer d'autre » alors que la montre comptait ses pages
    # vues depuis l'app 1.3 (coprofirst-site#330).
    Fait("Apple Watch : pages vues comptées", IOS, "CoproFirstWatch/Audience/MesureDeLaMontre.swift",
         r"MesureAudience\(service: service, appareil: \.(\w+)\)", CONFID, "t-application",
         "montre se compte aux statistiques de la résidence comme un écran de l'iPhone, sous la classe « {} »",
         (("appleWatch", "Apple Watch"),)),
    Fait("iOS : rubrique des TV du profil", IOS, IOS_TV, constante_swift("titre"), CONFID,
         "t-application", "rubrique « {} »"),
    Fait("iOS : retirer une TV", IOS, IOS_TV, constante_swift("retirer"), CONFID,
         "t-application", "« {} », dans Mes TV"),
    Fait("TV : désappairer", IOS, "CoproFirstTV/EcranDeHall/EcranDeHall.swift",
         constante_swift("desappairer"), CONFID, "t-application", "« {} », sur la TV"),
    # Un compte créé par Google ou Apple naît sans mot de passe (coprofirst-site#335).
    Fait("sans mot de passe : recevoir le lien", SERVEUR, "front/src/lib/components/MotDePasseActuel.svelte",
         r"\$t\('(Recevoir le lien)'\)", SUPPR, "t-demander", "propose « {} » à la place du mot de passe"),
    Fait("mot de passe oublié : durée du lien", SERVEUR, "api/app/utils/mots_de_passe.py",
         r"^VALIDITE_LIEN_MOT_DE_PASSE = timedelta\(hours=(\d+)\)$", SUPPR, "t-demander",
         "reste valable {} heure", (("1", "une"),)),
    Fait("mot de passe oublié : libellé", SERVEUR, "front/src/routes/auth/connexion/+page.svelte",
         r"\$t\('(Mot de passe oublié \?)'\)", SUPPR, "t-demander", "passer par « {} », sur la page de connexion"),
    # La vitrine et llms.txt (coprofirst-site#122, coprofirst-site#126)
    Fait("mode limité : plafond de comptes actifs", SERVEUR, "api/app/inscription/regime.py",
         r"^PLAFOND_COMPTES_ACTIFS = (\d+)$", ACCUEIL, "contenu:installation", "{} comptes actifs au plus"),
    Fait("mode limité : plafond (prix)", SERVEUR, "api/app/inscription/regime.py",
         r"^PLAFOND_COMPTES_ACTIFS = (\d+)$", ACCUEIL, "contenu:cout", "à {} comptes actifs"),
    Fait("mode limité : plafond (llms.txt)", SERVEUR, "api/app/inscription/regime.py",
         r"^PLAFOND_COMPTES_ACTIFS = (\d+)$", LLMS, "", "{} comptes actifs au plus"),
    Fait("Docker Compose minimal (question)", SERVEUR, "deploiement/standard/LISEZMOI.md",
         r"Docker Compose \*\*(\d+\.\d+) ou plus récent", ACCUEIL, "contenu:installation",
         "Docker Compose ({} ou plus récent)"),
    Fait("Docker Compose minimal (données structurées)", SERVEUR, "deploiement/standard/LISEZMOI.md",
         r"Docker Compose \*\*(\d+\.\d+) ou plus récent", ACCUEIL, "", "Docker Compose {} ou plus récent"),
    Fait("Docker Compose minimal (llms.txt)", SERVEUR, "deploiement/standard/LISEZMOI.md",
         r"Docker Compose \*\*(\d+\.\d+) ou plus récent", LLMS, "", "Docker Compose {} ou plus récent"),
    *(Fait(f"conservation des dossiers : {nom}", SERVEUR, CONSERVATION,
           rf'^{const} = TypeConservation\(\s*"[^"]+",\s*"[^"]+",\s*(\d+),', page, lieu, phrase)
      for nom, const, phrase in DUREES_DOSSIERS for page, lieu in LIEUX_CONSERVATION),
    # Les nombres que l'accueil, llms.txt et l'accueil anglais écrivent en lettres
    # (coprofirst-site#258). Les comptes publics de la démo : verifier-comptes-demo.py.
    *(Fait(f"inactivité avant l'avertissement ({page})", SERVEUR, REGLES, r"^INACTIVITE_ANS = (\d+)$",
           page, lieu, phrase, (("2", mot),)) for page, lieu, phrase, mot in (
        (ACCUEIL, "contenu:conservation", "Un compte inactif depuis {} ans", "deux"),
        (LLMS, "", "un compte inactif depuis {} ans", "deux"),
        (ACCUEIL_EN, "contenu:conservation", "inactive for {} years", "two"))),
    # Sans constante nommée dans CoproFirst : la phrase du guide d'installation.
    *(Fait(f"mode limité : comptes techniques ({page})", SERVEUR, "deploiement/standard/LISEZMOI.md",
           r"les (\w+) comptes techniques créés au démarrage", page, lieu, phrase, trad)
      for page, lieu, phrase, trad in (
        (ACCUEIL, "contenu:installation", "sans compter ses {} comptes techniques", ()),
        (LLMS, "", "sans compter ses {} comptes techniques", ()),
        (ACCUEIL_EN, "contenu:installation", "{} technical accounts", (("deux", "two"),)))),
    # Libellés et versions des pages légales
    Fait("auteur d'un compte supprimé", SERVEUR, "api/app/utils/noms.py",
         r'^ANCIEN_RESIDENT = "([^"]+)"$', SUPPR, "t-garde", "« {} »"),
    # Le profil et la confirmation lisent GesteDeSortie.oublierTout.bouton : non vérifié ici.
    Fait("iOS : oublier toutes les résidences", IOS, "CoproFirst/Commun/Compte/Deconnexion.swift",
         cas_de_swift("bouton", "oublierTout"), CONFID, "t-application", "« {} »"),
    Fait("Android : oublier toutes les résidences", ANDROID, "app/src/main/res/values/strings.xml",
         r'name="sortie_oublier_bouton">([^<]+)<', CONFID, "t-application", "« {} »"),
    Fait("Android : session gardée sous biométrie", ANDROID,
         "app/src/main/java/fr/coprofirst/app/session/SessionsGardeesKeystore.kt",
         r"^@RequiresApi\(Build\.VERSION_CODES\.(\w+)\)", CONFID, "t-application",
         "Sur Android {} et suivants", API_ANDROID),
    Fait("Android : version minimale", ANDROID, "build.gradle.kts",
         r"^\s*defaultConfig\.minSdk = (\d+)$", CONFID, "t-application", "Sur Android {} à 10", API_ANDROID),
    # L'avis en tête des pages juridiques traduites est celui de l'app, au mot près (pages_du_site.AVIS_DE_TRADUCTION).
    Fait("avis de foi", SERVEUR, "api/app/utils/textes_legaux/publication.py",
         chaine_python(r'_AVIS_TRADUCTION: \{\s*"en":'), "en/confidentialite.html", AVIS, "{}"),
)
