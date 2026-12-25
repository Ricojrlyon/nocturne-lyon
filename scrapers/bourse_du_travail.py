"""Scraper for La Bourse du Travail (bourse-du-travail.com).

Page structure (verified):
- Page lists events grouped by month (<h2>"Mai 2026", "Juin 2026", etc.)
- Each event card: DD/MM/YYYY date, <h3> title, image.

L'heure et le genre sont sur la fiche de chaque spectacle, dans ses données
JSON-LD : "startDate": "2027-01-06T20:30:00+01:00", "genre": "Humour". Lues
une fois, puis gardées en cache (detail_cache). Une salle qui n'a pas encore
fixé l'heure écrit la date seule.
"""
from typing import List, Optional
from datetime import date as Date, timedelta
import json
import re
import sys
import requests
from bs4 import BeautifulSoup, Tag

from . import detail_cache
from .base import Event, HORIZON_JOURS, img_src, iso, absolutize_url, get as base_get
from .base import UA

VENUE = "Bourse du Travail"
SLUG  = "bourse-du-travail"
HOST  = "https://www.bourse-du-travail.com"
URL   = HOST + "/programmation.html"

HEADERS = {
    "User-Agent": UA,
    "Accept-Language": "fr-FR,fr;q=0.9",
}

DATE_RE = re.compile(r"\b(\d{2})/(\d{2})/(\d{4})\b")


def _slug_from_href(href: str) -> str:
    if not href:
        return ""
    return href.split("?")[0].split("#")[0].rstrip("/").lower()


def _is_event_link(href: str) -> bool:
    if not href:
        return False
    path = href.replace(HOST, "")
    return bool(re.search(r"-\d{4,}\.html$", path))


def _find_card(h3: Tag, max_levels: int = 6) -> Optional[Tag]:
    el: Optional[Tag] = h3
    for _ in range(max_levels):
        parent = el.parent if el else None
        if parent is None or parent.name in ("html", "body"):
            return None
        el = parent
        if DATE_RE.search(el.get_text(" ", strip=True)):
            return el
    return None


def _lire_fiche(url: str, jour: str) -> Optional[dict]:
    """L'heure et le genre d'une fiche, ou None si elle ne se lit pas.

    `jour` : la date de la liste. L'heure n'est gardée que si la fiche
    parle bien de ce jour-là.
    """
    try:
        r = base_get(url, timeout=20, headers=HEADERS)
        r.raise_for_status()
    except requests.RequestException as exc:
        print(f"[Bourse du Travail] {url}: {exc}", file=sys.stderr)
        return None
    for script in BeautifulSoup(r.text, "html.parser").find_all(
            "script", type="application/ld+json"):
        try:
            d = json.loads(script.get_text())
        except ValueError:
            continue
        if not (isinstance(d, dict) and d.get("startDate")):
            continue
        m = re.match(r"(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})", str(d["startDate"]))
        genre = d.get("genre")
        return {"time": m.group(2) if m and m.group(1) == jour else None,
                "genre": genre if isinstance(genre, str) and genre.strip() else None}
    return {"time": None, "genre": None}


def fetch() -> List[Event]:
    try:
        resp = base_get(URL, timeout=20, headers=HEADERS)
    except requests.RequestException:
        return []
    if resp.status_code != 200:
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    events: List[Event] = []
    seen_slugs: set = set()
    today = Date.today()

    for h3 in soup.find_all("h3"):
        link = h3.find("a", href=True)
        if not link:
            continue
        href = absolutize_url(link.get("href", ""), HOST)
        if not _is_event_link(href):
            continue
        slug = _slug_from_href(href)
        if slug in seen_slugs:
            continue

        title = link.get_text(" ", strip=True)
        if not title or len(title) < 2 or len(title) > 250:
            continue

        card = _find_card(h3)
        if card is None:
            continue
        text = card.get_text(" ", strip=True)
        m = DATE_RE.search(text)
        if not m:
            continue
        try:
            day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
            d = Date(year, month, day)
        except ValueError:
            continue
        if d < today:
            continue

        # L'image vit dans un sous-arbre FRÈRE du bloc date/titre :
        # <article class="event-card">
        #   <div class="event-card__image"> <img ...> </div>
        #   <div class="event-card__body">  <time> + <h3> </div>
        # _find_card(h3) s'arrête à event-card__body (premier ancêtre
        # contenant la date), qui ne contient pas l'<img> - d'où 0 image.
        # On cherche sur l'<article> englobant quand il existe.
        img_scope = h3.find_parent("article") or card
        image = img_src(img_scope.find("img"), host=HOST)

        # Au-delà de l'horizon du site, l'événement ne sera pas publié : on
        # ne demande pas sa fiche.
        fiche = {} if d > today + timedelta(days=HORIZON_JOURS) else detail_cache.get_details(
            href, lambda u, jour=iso(d): _lire_fiche(u, jour), fields=("time", "genre"))

        title_lower = title.lower()
        # Le genre que dit la salle fait foi, sauf « Festival », qui n'en est
        # pas un. Le titre ne sert qu'à défaut.
        category: Optional[str] = fiche.get("genre")
        if category == "Festival":
            category = None
        if category:
            pass
        elif any(kw in title_lower for kw in ("hommage", "tribute", "covertramp")):
            category = "concert"
        elif any(kw in title_lower for kw in ("ballet", "lac des cygnes", "casse-noisette")):
            category = "danse"
        elif any(kw in title_lower for kw in ("symphonique","symphony","orchestre",
                                               "concert dessiné","harmonie")):
            category = "musique classique"
        elif any(kw in title_lower for kw in ("musical","comédie musicale","le tribute")):
            category = "spectacle musical"
        # Sinon, rien (audit A-20) : « humour » par défaut rangeait 98
        # événements sur 105 en humour, Gauvain Sers et Medine compris. La
        # fusion avec le Petit Bulletin, puis la déduction par le titre
        # (scrapers/categorie.py), décident ; ce qui reste va en « autres ».

        seen_slugs.add(slug)
        events.append(Event(
            venue=VENUE,
            venue_slug=SLUG,
            title=title,
            subtitle=None,
            category=category,
            date_start=iso(d),
            date_end=None,
            time=fiche.get("time"),
            url=href,
            image=image,
        ))

    # Une tournée a une fiche par date, et l'une d'elles peut taire son genre.
    genres = {e.title: e.category for e in events if e.category}
    for e in events:
        e.category = e.category or genres.get(e.title)

    if not events:
        print("=" * 60, file=sys.stderr)
        print("DIAGNOSTIC: Bourse du Travail - 0 events", file=sys.stderr)
        try:
            resp2 = base_get(URL, timeout=15, headers=HEADERS)
            print(f"  {URL} -> {resp2.status_code} ({len(resp2.text)} bytes)",
                  file=sys.stderr)
            soup2 = BeautifulSoup(resp2.text, "html.parser")
            h3s = soup2.find_all("h3")
            print(f"  h3 count: {len(h3s)}", file=sys.stderr)
            for h in h3s[:5]:
                link2 = h.find("a", href=True)
                href2 = link2.get("href") if link2 else "no link"
                print(f"    - {h.get_text(strip=True)[:60]!r} | {href2!r}",
                      file=sys.stderr)
        except requests.RequestException as e:
            print(f"  failed: {e}", file=sys.stderr)
        print("=" * 60, file=sys.stderr)

    events.sort(key=lambda e: (e.date_start, e.time or "00:00"))
    return events


if __name__ == "__main__":
    for e in fetch():
        print(e.date_start, "  -  ", "·", e.title, "·", e.url)
