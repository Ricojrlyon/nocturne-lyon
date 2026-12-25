"""L'agenda du Petit Bulletin.

Depuis le 18 décembre 2026, https://www.petit-bulletin.fr/agenda/ porte
dans son HTML les données de ses fiches, en JSON (`window.AGENDA_INIT`) :
le titre, le genre, le lieu et CHAQUE séance, avec son jour et son heure.
C'est ce JSON qu'on lit. Le texte affiché, lui, ne dit plus que « Du 6 au
27 janvier » : en tirer des dates ferait jouer tous les soirs un spectacle
qui ne se donne que le mercredi.

Une page ne donne que ses 100 premières fiches, par date, et annonce le
total. On complète donc par les rubriques (scènes, musique, connaître),
puis par les pages des arrondissements qu'elle cite, jusqu'à avoir tout lu.

Séances :
  * une séance            → un Event, à son jour et à son heure
  * 00:00                 → pas d'heure connue
  * plus de 7 jours de suite sans heure (un cycle, un festival)
                          → UN Event à plage (date_start..date_end)

UN SEUL filtre éditorial, sur le genre : voir GENRES_ECARTES. Tout le
reste remonte, et c'est la déduplication (scrapers/dedup.py) qui écarte ce
qu'une salle publie aussi elle-même.
"""
from __future__ import annotations
import json
import re
import time
import unicodedata
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple

from ..base import Event, UA, introuvable, get as base_get, sans_accents

BASE = "https://www.petit-bulletin.fr"
URL = BASE + "/agenda/"

# Les rubriques qui complètent la première page. Les expositions n'y sont
# pas : aucune n'est gardée.
RUBRIQUES = ("scenes", "musique", "connaitre")

# Entre deux pages : on ne martèle pas le serveur.
PAUSE = 1.0

# Au-delà de ce nombre de jours de suite, une série SANS HEURE devient un
# événement à plage plutôt qu'un événement par jour.
LONG_RUN_DAYS = 7


def _normalize(s: str) -> str:
    """Sans casse, ni accents, ni ponctuation."""
    s = re.sub(r"[^\w\s]", " ", sans_accents((s or "").strip()))
    return re.sub(r"\s+", " ", s).strip()


# Genres écartés. Les EXPOSITIONS et les visites : ouvertes tous les jours
# pendant des mois, elles pèsent leur durée entière dans le programme
# (septembre 2026, étendu le 14 octobre). Et les RENDEZ-VOUS DE PAROLE, en
# librairie pour la plupart : rencontres, conférences, lectures et contes
# (14 octobre 2026, à la demande). Les salles que le robot lit directement
# gardent leurs expositions et leurs rencontres : seul le Petit Bulletin
# est filtré.
#
# Les noms sont ceux du nouvel agenda, comparés normalisés. « Connaître »
# et « Expositions » sont aussi le genre des fiches sans sous-genre.
GENRES_ECARTES = frozenset(_normalize(g) for g in (
    "Expositions", "Art contemporain", "Arts graphiques", "Arts pluriels",
    "Design & architecture", "Expositions nature", "Expositions scientifiques",
    "Histoire & patrimoine", "Peinture", "Photographie", "Sculpture",
    "Street art", "Visite guidée",
    "Rencontre & dédicace", "Conférence & débat", "Animation littéraire",
    "Connaître", "Conte",
))

# Les genres que la page ne sait pas ranger (TYPE_BUCKETS, index.html),
# traduits dans les mots qu'elle connaît : « Scènes » irait dans « autre »,
# et « électroniques », accentué, dans « musique » au lieu de « club ».
GENRES_TRADUITS = {
    "scenes": "Spectacle",
    "jeune public": "Spectacle jeune public",
    "musiques electroniques": "Musique Electronique",
    "chant choral": "Musique chorale",
}


def _slugify(s: str) -> str:
    s = (s or "").lower().replace("œ", "oe").replace("æ", "ae")
    s = "".join(c for c in unicodedata.normalize("NFD", s)
                if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def _donnees(html: str) -> Optional[Tuple[List[dict], int]]:
    """Les fiches d'une page et le total qu'elle annonce ; None quand elle
    ne porte pas les données attendues."""
    m = re.search(r"window\.AGENDA_INIT\s*=\s*", html)
    if not m:
        return None
    try:
        init, _ = json.JSONDecoder().raw_decode(html, m.end())
        premiere = init["premiere"]
        fiches = premiere["results"]
        total = int(premiere.get("total") or 0)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return (fiches, total) if isinstance(fiches, list) else None


def _seances(debuts: str, aujourd_hui: str
             ) -> List[Tuple[str, Optional[str], Optional[str]]]:
    """« 2027-01-06T19:30:00,2027-01-07T00:00:00 » → les séances à venir :
    (jour, heure ou None, dernier jour ou None)."""
    par_jour: Dict[str, set] = {}
    for jour, heure in re.findall(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})", debuts or ""):
        if jour >= aujourd_hui:
            par_jour.setdefault(jour, set()).add(heure)
    seances: List[Tuple[str, Optional[str], Optional[str]]] = []
    suites: List[List[date]] = []           # les jours sans heure, par suites
    for jour in sorted(par_jour):
        heures = sorted(par_jour[jour] - {"00:00"})
        seances += [(jour, h, None) for h in heures]
        if heures:
            continue
        try:
            d = date.fromisoformat(jour)
        except ValueError:
            continue
        if suites and d - suites[-1][-1] == timedelta(days=1):
            suites[-1].append(d)
        else:
            suites.append([d])
    for suite in suites:
        if len(suite) > LONG_RUN_DAYS:
            seances.append((suite[0].isoformat(), None, suite[-1].isoformat()))
        else:
            seances += [(d.isoformat(), None, None) for d in suite]
    return sorted(seances, key=lambda s: (s[0], s[1] or ""))


def _evenements(fiche: dict, liens: Dict[str, str]) -> List[Event]:
    """Les événements d'une fiche ; aucun s'il lui manque le titre, le lieu
    ou une séance à venir."""
    titre = (fiche.get("evenom") or "").strip()
    lieu = (fiche.get("lienom") or "").strip()
    if not titre or not lieu:
        return []
    genre = (fiche.get("ldvgensubname") or "").strip()
    ident = str(fiche.get("ideve") or "")
    url = liens.get(ident) or "%s/agenda/evenement-%s-%s.html" % (BASE, ident, _slugify(titre))
    return [Event(venue=lieu, venue_slug=_slugify(lieu), title=titre, subtitle=None,
                  category=GENRES_TRADUITS.get(_normalize(genre), genre) or None,
                  date_start=jour, date_end=fin, time=heure, url=url, image=None)
            for jour, heure, fin in _seances(fiche.get("liststarttime"),
                                             date.today().isoformat())]


def _liens(html: str) -> Dict[str, str]:
    """L'adresse de chaque fiche affichée, par numéro."""
    return {ident: BASE + chemin for chemin, ident in
            re.findall(r"(/agenda/evenement-(\d+)-[^\"'#?\s]+\.html)", html)}


def _pages_suivantes(html: str) -> List[str]:
    """Les rubriques, puis les arrondissements et Villeurbanne, s'ils sont
    cités par la première page."""
    villes = sorted(set(re.findall(r"/agenda/(a-(?:lyon-\d+er?|villeurbanne))/", html)))
    return ["%s%s/" % (URL, nom) for nom in RUBRIQUES + tuple(villes)]


def fetch() -> List[Event]:
    """Lit la première page de l'agenda, puis celles qui la complètent.

    UNE PAGE SANS FICHES EST UNE PANNE, pas un agenda vide : le 18 décembre
    2026, la page a changé et le collecteur a rendu zéro sans rien dire,
    sept jours durant. Il lève désormais, et l'alerte dit pourquoi.

    Une page suivante qui tombe (réseau, 429, 500) le fait lever aussi
    (audit A-09) : le garde-fou reprend alors la veille entière. Une page
    qui n'existe pas, ou sans données, est laissée de côté et dite.
    """
    fiches: Dict[str, dict] = {}
    liens: Dict[str, str] = {}

    def lire(url: str) -> Tuple[str, Optional[int]]:
        r = base_get(url, headers={"User-Agent": UA}, timeout=30)
        if url != URL and introuvable(r):
            return "", None
        r.raise_for_status()
        r.encoding = "utf-8"
        donnees = _donnees(r.text)
        if donnees is None:
            return r.text, None
        for f in donnees[0]:
            if isinstance(f, dict):
                fiches.setdefault(str(f.get("eveid") or f.get("ideve")), f)
        liens.update(_liens(r.text))
        return r.text, donnees[1]

    accueil, total = lire(URL)
    if total is None:
        raise RuntimeError("la page de l'agenda a changé : ses données "
                           "(window.AGENDA_INIT) sont introuvables")
    if not fiches:
        raise RuntimeError("la page de l'agenda est vide : aucune fiche")

    sans_donnees = []
    for url in _pages_suivantes(accueil):
        # Tout est lu, ou aucune rubrique n'a de données : on n'insiste pas.
        if len(fiches) >= total or len(sans_donnees) == len(RUBRIQUES):
            break
        time.sleep(PAUSE)
        if lire(url)[1] is None:
            sans_donnees.append(url[len(URL):].strip("/"))

    gardees = [f for f in fiches.values()
               if _normalize(f.get("ldvgensubname")) not in GENRES_ECARTES]
    events = [e for f in gardees for e in _evenements(f, liens)]
    if gardees and not events:
        raise RuntimeError("la page de l'agenda a changé : aucune séance "
                           "lisible dans %d fiches" % len(gardees))
    print("[Petit Bulletin] %d fiche(s) lue(s) sur %d annoncée(s), %d écartée(s) "
          "par genre" % (len(fiches), total, len(fiches) - len(gardees)))
    if sans_donnees:
        print("[Petit Bulletin] page(s) sans données : " + ", ".join(sans_donnees))
    return events
