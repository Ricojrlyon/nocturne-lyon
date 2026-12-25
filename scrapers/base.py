"""Common types and helpers for venue scrapers."""
from dataclasses import dataclass, asdict
from datetime import date, timedelta
from typing import Optional
from urllib.parse import urlsplit
import hashlib
import os
import re
import sys
import time
import unicodedata

import requests


@dataclass
class Event:
    """A unified cultural event."""
    venue: str                  # Display name of the venue
    venue_slug: str             # Lowercase slug, e.g. "le-sucre"
    title: str
    subtitle: Optional[str]     # Artist names, sub-info, etc.
    category: Optional[str]     # "concert", "theatre", "club", "expo", etc.
    date_start: str             # ISO date "YYYY-MM-DD"
    date_end: Optional[str]     # ISO date for multi-day events
    time: Optional[str]         # "20:30" if known
    url: str                    # Link back to source page
    image: Optional[str]        # URL of cover image
    # Salle réelle quand l'événement se joue AILLEURS que chez le `venue`
    # qui le programme. `venue` reste celui qui programme - c'est lui qui
    # groupe les cartes, tient le filtre et donne le logo -, et ce champ
    # dit où l'on va. None quand l'événement se joue dans les murs, ce qui
    # est le cas de l'écrasante majorité et de tous les scrapers qui
    # n'alimentent pas ce champ.
    #
    # Le champ est en DERNIÈRE position et porte une valeur par défaut :
    # les onze scrapers qui construisent des Event par mot-clé n'ont rien
    # à changer.
    offsite_venue: Optional[str] = None

    @property
    def id(self) -> str:
        """Id for intra-scraper deduplication.

        NOT stable across runs: it hashes `time`, which the dedup passes
        can enrich from another source (a run where the aggregator was
        down yields a different id for the same event). Don't use it as
        a durable external identifier.
        """
        key = f"{self.venue_slug}|{self.title}|{self.date_start}|{self.time or ''}"
        return hashlib.md5(key.encode("utf-8")).hexdigest()[:12]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["id"] = self.id
        return d


# Valeur d'offsite_venue quand la production tourne dans PLUSIEURS salles
# et que la source ne dit pas laquelle accueille quelle date. « L'opéra
# par l'Orchestre » se joue Salle Molière et au Théâtre Théo Argence : y
# élire une salle serait faux un soir sur deux. Le point médian en tête la
# distingue d'un vrai nom de salle.
OFFSITE_PLUSIEURS = "·ailleurs"

# L'horizon du fil : un collecteur ne publie que ce qui commence dans ces
# 180 jours. Une seule valeur pour tous ; la page a la sienne, HORIZON_JOURS
# d'index.html, et tests/test_coherence.py vérifie qu'elles restent égales,
# comme OFFSITE_PLUSIEURS et sa copie dans la page.
HORIZON_JOURS = 180

# L'identité du robot auprès des sites : elle nomme le projet et son
# adresse. Elle était recopiée dans 31 collecteurs (audit A-43). Gardent
# la leur : le Sonic (son collecteur reste tel quel), la FFR et Ville
# Morte (une forme courte, audit A-37) et le géocodage (geo.py).
UA = ("Mozilla/5.0 (compatible; nocturne-lyon-events/1.0; "
      "+https://github.com/Ricojrlyon/nocturne-lyon)")


def sans_accents(texte: Optional[str]) -> str:
    """Le texte en minuscules et sans accents (« Été » → « ete ») ; une
    valeur absente donne une chaîne vide. La base des comparaisons de
    texte des collecteurs, qui la recopiaient vingt fois (audit A-43) ;
    chacun y ajoute ce qui lui est propre (espaces, ponctuation)."""
    return "".join(c for c in unicodedata.normalize("NFD", (texte or "").lower())
                   if unicodedata.category(c) != "Mn")


# Les noms des mois tels que sans_accents les rend (« fevrier »,
# « aout »), pour les collecteurs qui comparent un texte normalisé. La
# table était recopiée dans neuf d'entre eux (audit A-43). FR_MONTHS,
# plus bas, lit aussi les formes accentuées et abrégées.
MOIS_CANON = ("janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet",
              "aout", "septembre", "octobre", "novembre", "decembre")
MOIS = {m: i for i, m in enumerate(MOIS_CANON, 1)}


# ---------------------------------------------------------------------------
# Une requête qui réessaie quand la connexion se coupe
# ---------------------------------------------------------------------------
#
# Certains serveurs réinitialisent la connexion au hasard. Le Périscope le
# fait une fois sur deux depuis certaines adresses, et il l'a fait le
# 2026-09-19 depuis le runner GitHub : son scraper a rendu zéro, et le
# garde-fou d'aggregate.py a bloqué la publication de TOUT le fil pour une
# seule salle.
#
# On ne réessaie QUE sur une rupture de transport - connexion coupée,
# délai dépassé. Une réponse HTTP, elle, est une réponse : répéter une
# requête qui rend 403 ou 404 ne la changera pas, et ne ferait que
# tripler le temps du run pour rien.
#
# Les appels réseau des scrapers passent par ici. Rattraper une salle
# à la fois ne menait nulle part : deux runs consécutifs du workflow ont
# été bloqués par deux salles DIFFÉRENTES - le Périscope (connexion
# réinitialisée), puis le Transbordeur (délai dépassé). Le runner GitHub
# a un réseau capricieux vers ces sites, et chaque salle y passera.
#
# Y COMPRIS les appels faits dans une session : `session=` garde au
# scraper la sienne, cookies et connexions avec. Ces 17 appels-là, dans
# 13 fichiers, étaient restés en direct jusqu'au 2026-10-01 avec l'export
# POST du volley, et le Musée des Confluences l'a payé cinq fois en deux
# semaines : un délai de lecture dépassé, et ses expositions - quatre à
# six - perdues pour le passage. Le garde-fou ne l'a vu qu'une fois, le
# jour où le reste de son programme manquait aussi.
#
# Restent en direct, et pour des raisons précises :
#   geo.py           une panne Nominatim n'est pas mise en cache : elle
#                    est donc déjà retentée au run suivant ;
#   sonic.py         est sur la liste de ce qu'on ne touche pas ;
#   asvel_releve.py  et le POST de asvel._lnb(), qu'il est seul à
#                    appeler : c'est le relevé MANUEL, lancé à la main ;
#   ici même, c'est l'appel que l'on enveloppe.
TENTATIVES = 3
ATTENTE = 2.0

# Les codes qu'on réessaie, et EUX SEULS. Ce sont des pannes de
# l'intermédiaire, pas des réponses du site : Ville Morte a rendu 502
# Proxy Error depuis le runner le 2026-09-19, ses 262 événements ont
# disparu du fil pour ce run, et une seconde tentative aurait suffi.
# Un 403 ou un 404, au contraire, est une réponse : la répéter ne la
# changera pas et ne ferait que tripler la durée du run.
CODES_A_REESSAYER = (502, 503, 504)

# Les sites qui demandent un délai entre deux requêtes (Crawl-delay de leur
# robots.txt). Un nouvel essai les attend aussi (audit A-37) : la Maison de
# la Danse était redemandée deux puis quatre secondes après un échec, pour
# dix demandées. Les collecteurs respectent déjà ce délai entre leurs pages.
ATTENTE_MIN_PAR_HOTE = {
    "maisondeladanse.com": 10.0,
    "larayonne.org": 10.0,
}

# Un hôte qui vient d'épuiser ses essais sur une rupture de transport n'en
# reçoit plus qu'UN par appel, jusqu'à ce qu'il réponde de nouveau. Sans
# cela, un site tombé au milieu d'une boucle de pages coûterait trois
# délais par page au lieu d'un - pour 74 pages, plus d'une heure de
# plus. Avec, une panne ne coûte que deux essais de plus qu'au temps où
# l'on ne réessayait pas.
_INJOIGNABLES: set = set()


def get(url: str, *, headers: Optional[dict] = None, timeout: int = 30,
        tentatives: int = TENTATIVES, etiquette: str = "",
        session: Optional[requests.Session] = None,
        params: Optional[dict] = None, data: Optional[dict] = None,
        methode: str = "GET") -> requests.Response:
    """requests.get, mais qui redonne sa chance aux pannes passagères.

    `session` : celle du scraper quand il en tient une. `params` et `data`
    vont à requests tels quels.
    """
    derniere = None
    prefixe = etiquette + " " if etiquette else ""
    client = requests if session is None else session
    hote = urlsplit(url).netloc
    if hote in _INJOIGNABLES:
        tentatives = 1
    for essai in range(1, tentatives + 1):
        try:
            r = client.request(methode, url, params=params, data=data,
                               headers=headers, timeout=timeout)
            _INJOIGNABLES.discard(hote)
            if r.status_code not in CODES_A_REESSAYER or essai == tentatives:
                return r
            raison = "%d" % r.status_code
        # Une connexion coupée PENDANT la lecture de la réponse lève
        # ChunkedEncodingError, qui n'est ni l'une ni l'autre des deux
        # premières : c'est pourtant la même coupure (audit A-23).
        except (requests.ConnectionError, requests.Timeout,
                requests.exceptions.ChunkedEncodingError) as exc:
            derniere = exc
            if essai == tentatives:
                if tentatives > 1:
                    print("%s%s : injoignable après %d essais - un seul par "
                          "appel désormais, jusqu'à ce qu'il réponde"
                          % (prefixe, hote, tentatives), file=sys.stderr)
                _INJOIGNABLES.add(hote)
                raise
            raison = "connexion coupée"
        print("%s%s : %s (essai %d/%d), on réessaie"
              % (prefixe, url, raison, essai, tentatives), file=sys.stderr)
        time.sleep(max(ATTENTE * essai,
                       ATTENTE_MIN_PAR_HOTE.get(hote.removeprefix("www."), 0.0)))
    raise derniere


# UNE PAGE QUI MANQUE N'EST PAS UNE PANNE (audit A-09). Un collecteur qui
# lit plusieurs pages, ou plusieurs sources, rendait ce qu'il avait déjà lu
# quand l'une d'elles tombait : le Petit Bulletin coupé à la page 3
# publiait 160 cartes sur 277, La Commune 8 sur 28, sur un passage vert,
# et aucun garde-fou ne pouvait le voir. Une erreur réseau ou serveur sur
# une page suivante ou une sous-source fait donc LEVER le collecteur : le
# garde-fou reprend la veille entière, et l'alerte le dit. Seule exception,
# la page qui n'existe pas (404, 410) : la fin d'un agenda, un spectacle
# retiré. La fin d'un agenda paginé se lit d'ordinaire à une page qui
# n'apporte rien de neuf : le Petit Bulletin, le Périscope et les
# Beaux-Arts répondent 200 au-delà de leur dernière page (relevé du
# 13/11/2026).
CODES_INTROUVABLE = (404, 410)


def introuvable(reponse_ou_erreur) -> bool:
    """Vrai pour une page qui n'existe pas (404, 410), qu'on tienne la
    réponse ou l'erreur levée par raise_for_status ; faux pour toute autre
    panne, une coupure comprise."""
    r = getattr(reponse_ou_erreur, "response", reponse_ou_erreur)
    return getattr(r, "status_code", None) in CODES_INTROUVABLE


def post(url: str, **options) -> requests.Response:
    """get(), en POST. RÉSERVÉ aux requêtes qui ne font que LIRE - un
    export, une recherche : rejouer un POST qui écrit le doublerait."""
    return get(url, methode="POST", **options)


# French month abbreviations -> month number (1-12).
FR_MONTHS = {
    "janv": 1, "janvier": 1,
    "fevr": 2, "févr": 2, "fevrier": 2, "février": 2,
    "mars": 3,
    "avr": 4, "avril": 4,
    "mai": 5,
    "juin": 6,
    "juil": 7, "juill": 7, "juillet": 7,
    "aout": 8, "août": 8,
    "sept": 9, "septembre": 9,
    "oct": 10, "octobre": 10,
    "nov": 11, "novembre": 11,
    "dec": 12, "déc": 12, "decembre": 12, "décembre": 12,
}

# Abréviations courtes qu'emploient certaines salles (« sam. 16 jan. 17h »
# au TNG). Trop courtes pour être cherchées n'importe où dans un texte -
# « Jan » est aussi un prénom -, elles ne sont reconnues que collées à un
# quantième, ou lues seules comme mot entier (audit A-38).
FR_MOIS_COURTS = {"jan": 1, "fev": 2, "fév": 2, "sep": 9}

# Une date passée de moins de GRACE_JOURS est encore de cette année : un
# listing pas encore purgé, que l'étape 3 d'aggregate.py écarte comme passé.
def saisons_a_lire(today: Optional[date] = None) -> list:
    """Les saisons d'une salle à lire ce jour-là, par leur année de début.

    Une saison court de septembre à juin. De mai à août, la suivante est
    déjà annoncée et en vente : on lit les deux (audit A-24). Sans cela, en
    juillet et en août, la Croix-Rousse et la Maison de la Danse relisaient
    la saison finie, et les spectacles de la rentrée manquaient jusqu'au
    1er septembre.
    """
    today = today or date.today()
    debut = today.year if today.month >= 9 else today.year - 1
    return [debut, debut + 1] if 5 <= today.month <= 8 else [debut]


GRACE_JOURS = 15


def annee_probable(mois: int, jour: int, ref: Optional[date] = None,
                   grace: int = GRACE_JOURS) -> int:
    """L'année d'une date écrite SANS année : la plus proche qui ne soit pas
    passée de plus de `grace` jours.

    Audit A-04. La règle d'avant mettait toute date passée à l'année
    suivante : « The Pineapple Thief », concert de La Rayonne du 8 septembre
    2026 encore affiché par le site, a été publié au 8 septembre 2027
    pendant 24 jours. Et ses six copies, qui avaient bien la grâce, se
    trompaient en janvier : « 30 déc. » lu le 2 janvier est celui d'il y a
    trois jours, pas celui de dans un an.
    """
    ref = ref or date.today()
    seuil = ref - timedelta(days=grace)
    for annee in range(ref.year - 1, ref.year + 5):
        try:
            if date(annee, mois, jour) >= seuil:
                return annee
        except ValueError:          # un 29 février d'une année ordinaire
            continue
    return ref.year + 1


def parse_french_date(text: str, default_year: Optional[int] = None) -> Optional[date]:
    """Parse messy French date strings like 'jeu. 30 avr.' or '5 mai 2026'.

    Returns None if no parse is possible.
    """
    if not text:
        return None
    txt = text.lower()
    # Find day number. "(?:er)?" handles the French ordinal "1er mai":
    # \b(\d{1,2})\b alone cannot match it (no word boundary between "1"
    # and "er"), so events on the 1st were silently dropped.
    m_day = re.search(r"\b(\d{1,2})(?:er)?\b", txt)
    if not m_day:
        return None
    day = int(m_day.group(1))
    # Find month token
    month = None
    for token, num in FR_MONTHS.items():
        # match the token as a whole word (with optional period)
        if re.search(rf"\b{token}\b", txt):
            month = num
            break
    if not month:
        # « 12 fév. », « 16 jan. » : l'abréviation courte, collée au jour.
        m_court = re.search(r"\b(\d{1,2})(?:er)?\s+(jan|f[ée]v|sep)\b", txt)
        if not m_court:
            return None
        day, month = int(m_court.group(1)), FR_MOIS_COURTS[m_court.group(2)]
    # Find year, fall back to default
    m_year = re.search(r"\b(20\d{2})\b", txt)
    if m_year:
        year = int(m_year.group(1))
    elif default_year is not None:
        year = default_year
    else:
        year = annee_probable(month, day, date.today())
    try:
        return date(year, month, day)
    except ValueError:
        return None


def debut_de_plage(debut: date, fin: Optional[date]) -> date:
    """Le début d'une plage dont les deux dates sont écrites SANS année.

    parse_french_date met une date déjà passée à l'année suivante. Le
    lendemain du premier jour d'une plage encore en cours (« sam. 24 oct.
    au dim. 25 oct. », lu le 25), le début part donc un an trop tard et
    tombe après la fin. Il revient alors un an en arrière.
    """
    if fin is not None and debut > fin:
        try:
            return debut.replace(year=debut.year - 1)
        except ValueError:          # un 29 février
            return debut.replace(year=debut.year - 1, day=28)
    return debut


def iso(d: Optional[date]) -> Optional[str]:
    return d.isoformat() if d else None


def img_src(img_tag, host: Optional[str] = None) -> Optional[str]:
    """Best usable URL of an <img> tag, lazy-load aware.

    Lazy-loading themes put a placeholder (base64 / svg spacer) in `src`
    and the real file in data-src / data-lazy-src / data-original /
    (data-)srcset - which is why several scrapers extracted 0 images.
    Returns an absolute http(s) URL (relative paths resolved against
    `host` when given), or None.
    """
    if img_tag is None:
        return None

    def _clean(val: str) -> Optional[str]:
        val = (val or "").strip()
        if not val or val.startswith("data:") or val.endswith(".svg"):
            return None
        if val.startswith("http"):
            return val
        if host and val.startswith("/") and not val.startswith("//"):
            return host.rstrip("/") + val
        return None

    # "nitro-lazy-src" : NitroCDN (utilisé par La Commune) met un pixel
    # base64 dans src et la vraie URL dans cet attribut propriétaire.
    for attr in ("data-src", "data-lazy-src", "nitro-lazy-src",
                 "data-original", "src"):
        url = _clean(img_tag.get(attr) or "")
        if url:
            return url
    srcset = (img_tag.get("data-srcset") or img_tag.get("nitro-lazy-srcset")
              or img_tag.get("srcset") or "").strip()
    if srcset:
        first = srcset.split(",")[0].strip().split(" ")[0]
        return _clean(first)
    return None


def absolutize_url(url: str, host: str) -> str:
    """Make sure a URL is absolute. Handles common forms:
    - "https://..." → returned as-is
    - "//foo.com/..." → prefixed with "https:"
    - "/path" → prefixed with host
    - "path" (relative, no slash) → prefixed with host + "/"
    - "" or None → returned as empty string

    `host` should be a full origin like "https://www.example.com" (no trailing slash).
    """
    if not url:
        return ""
    url = url.strip()
    if not url:
        return ""
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("/"):
        return host.rstrip("/") + url
    # Pure relative URL - assume it sits at host root
    return host.rstrip("/") + "/" + url


def plat(el) -> str:
    """Le texte d'un élément, sur une ligne ; vide s'il n'y en a pas."""
    return re.sub(r"\s+", " ", el.get_text(" ", strip=True)) if el else ""


# Largeur visée pour une affiche : les cartes font 400 px de large au plus,
# 800 couvre donc les écrans denses.
LARGEUR_AFFICHE = 800


def tailles_proposees(img, hote: str) -> list:
    """[(largeur, adresse)] : les tailles que la page propose pour une image
    (srcset : « url 465w, url 800w, … »)."""
    tailles = []
    for morceau in re.split(r",\s+", (img.get("srcset") or "").strip()):
        m = re.fullmatch(r"(\S+)\s+(\d+)w", morceau.strip())
        if not m:
            continue
        url = m.group(1)
        if url.startswith("/") and not url.startswith("//"):
            url = hote + url
        if url.startswith("http"):
            tailles.append((int(m.group(2)), url))
    return tailles


def taille_proche(img, hote: str) -> Optional[str]:
    """La taille proposée la plus proche de LARGEUR_AFFICHE, None sans srcset.
    Le src est souvent l'original, jusqu'à 8,7 Mo pour une carte de 400 px."""
    choix = [(abs(largeur - LARGEUR_AFFICHE), url) for largeur, url in tailles_proposees(img, hote)]
    return min(choix)[1] if choix else None


_PARTICULES = frozenset("de du des la le les et en sur aux au d l".split())
_LETTRES = re.compile(r"[A-Za-zÀ-ÿ]+")


def joli_nom(nom: str, sigles, developpements: Optional[dict] = None) -> str:
    """« AS CALUIRE ET CUIRE » → « AS Caluire et Cuire ».

    Les fédérations écrivent les clubs en capitales. On rabaisse, en gardant
    les sigles du sport debout et les particules en minuscules, sauf en tête
    (« Le Mans »). `developpements` écrit en entier une abréviation.
    """
    out = []
    for i, mot in enumerate((nom or "").split()):
        nu = mot.strip(".").upper()
        if developpements and nu in developpements:
            out.append(developpements[nu])
        elif nu in sigles or "." in mot:        # AS, U.S., V.B.
            out.append(mot.upper())
        elif mot.lower() in _PARTICULES and i > 0:
            out.append(mot.lower())
        elif mot.isupper():
            # Chaque suite de lettres reprend sa capitale : Croix-Rousse, (Le).
            out.append(_LETTRES.sub(lambda m: m.group(0).capitalize(), mot))
        else:
            out.append(mot)
    return " ".join(out)


def alerte(titre: str, message: str, prefixe: str = "") -> None:
    """Un avertissement qui se voit.

    Sur GitHub Actions, l'annotation remonte en tête de la page du run -
    sans quoi un run VERT porterait la panne enfouie dans mille lignes de
    journal, et personne ne la verrait jamais. Ailleurs, stderr suffit.
    """
    print(prefixe + message, file=sys.stderr)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print("::warning title=%s::%s" % (titre, message.replace("\n", "%0A")))
