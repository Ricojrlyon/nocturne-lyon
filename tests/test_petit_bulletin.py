"""Le Petit Bulletin, lu dans les données de sa page (décembre 2026) : les
séances, les genres écartés, les pages qui complètent la première, et la
panne dite quand la page n'a plus ce qu'on y lit. Aucun réseau : de fausses
pages passent par le vrai collecteur.
"""
import contextlib
import io
import json
import re
import unittest
from datetime import date, timedelta
from unittest import mock

import requests

from scrapers.aggregators import petit_bulletin
from tests.outils import RACINE, date_figee

J = date(2026, 12, 25)
GARDES = ["Théâtre", "Impro", "Pop & rock", "Humour", "Jeux", "Projection",
          "Classique & lyrique", "Danse", "Cirque", "Salon, foire & marché"]
ECARTES = ["Expositions", "Art contemporain", "Arts graphiques", "Arts pluriels",
           "Design & architecture", "Expositions nature", "Expositions scientifiques",
           "Histoire & patrimoine", "Peinture", "Photographie", "Sculpture", "Street art",
           "Visite guidée", "Rencontre & dédicace", "Conférence & débat",
           "Animation littéraire", "Connaître", "Conte", "CONFERENCE  & DEBAT"]


def fiche(i, genre="Théâtre", debuts="2027-01-20T20:00:00", **autres):
    """Une fiche comme la page les porte, réduite à ce qu'on lit."""
    return {"eveid": "%d_7" % (1000 + i), "ideve": 1000 + i, "evenom": "Événement %d" % i,
            "ldvgensubname": genre, "lienom": "Salle %d " % i,
            "liststarttime": debuts, "listendtime": debuts[:10], **autres}


def page_de(fiches, total=None, villes=()):
    init = {"genres": {}, "ville": None,
            "premiere": {"sig": [""], "results": fiches,
                         "total": len(fiches) if total is None else total}}
    return ("<html><body>%s%s<script>window.AGENDA_BASE = \"\\/agenda\\/\";"
            "window.AGENDA_INIT = %s;</script></body></html>" % (
                "".join('<h3><a href="/agenda/evenement-%s-titre-%s.html">x</a></h3>'
                        % (f.get("ideve"), f.get("ideve")) for f in fiches),
                "".join('<a href="/agenda/%s/">x</a>' % v for v in villes),
                json.dumps(init)))


def page(genres, **options):
    return page_de([fiche(i, g) for i, g in enumerate(genres)], **options)


def collecter(pages):
    """(événements, journal, adresses lues) pour {adresse: page} ; une page
    seule est la première. Une adresse inconnue répond 404."""
    if isinstance(pages, str):
        pages = {petit_bulletin.URL: pages}
    lues = []

    def faux_get(url, **options):
        lues.append(url[len(petit_bulletin.URL):])
        r = requests.Response()
        r.url = url
        r.status_code, r._content = ((200, pages[url].encode("utf-8")) if url in pages
                                     else (404, b"fin"))
        return r
    journal = io.StringIO()
    with mock.patch.object(petit_bulletin, "base_get", faux_get), \
            mock.patch.object(petit_bulletin, "date", date_figee(J)), \
            mock.patch.object(petit_bulletin.time, "sleep", lambda s: None), \
            contextlib.redirect_stdout(journal):
        evenements = petit_bulletin.fetch()
    return evenements, journal.getvalue(), lues


def seances(debuts):
    return [(e.date_start, e.time, e.date_end)
            for e in collecter(page_de([fiche(1, debuts=debuts)]))[0]]


class Fiches(unittest.TestCase):

    def test_une_fiche_devient_un_evenement(self):
        (e,), _, _ = collecter(page_de([fiche(1, evenom="Rumba ", lienom="Au Rikiki ")]))
        self.assertEqual((e.title, e.venue, e.venue_slug, e.category), (
            "Rumba", "Au Rikiki", "au-rikiki", "Théâtre"))
        self.assertEqual((e.date_start, e.time, e.date_end), ("2027-01-20", "20:00", None))
        self.assertEqual(e.url, "https://www.petit-bulletin.fr/agenda/evenement-1001-titre-1001.html")

    def test_une_fiche_sans_lien_garde_une_adresse(self):
        html = page_de([fiche(1, evenom="Tu vœux ou tu vœux pas")])
        (e,), _, _ = collecter(re.sub(r"<h3>.*?</h3>", "", html))
        self.assertEqual(e.url, "https://www.petit-bulletin.fr/agenda/"
                                "evenement-1001-tu-voeux-ou-tu-voeux-pas.html")

    def test_une_fiche_abimee_n_emporte_pas_les_autres(self):
        abimees = [fiche(1, evenom=None), fiche(2, lienom=""), fiche(3, liststarttime=None),
                   fiche(4, liststarttime="bientôt"), None]
        html = page_de([f for f in abimees if f] + [fiche(5)]).replace(
            '"results": [', '"results": [null, ')
        self.assertEqual([e.title for e in collecter(html)[0]], ["Événement 5"])


class Seances(unittest.TestCase):

    def test_chaque_seance_a_son_jour_et_son_heure(self):
        # « Du 6 au 27 janvier », dit la page : ce sont quatre mercredis.
        self.assertEqual(seances("2027-01-06T10:30:00,2027-01-13T10:30:00,2027-01-20T10:30:00"),
                         [("2027-01-06", "10:30", None), ("2027-01-13", "10:30", None),
                          ("2027-01-20", "10:30", None)])

    def test_plusieurs_seances_le_meme_jour(self):
        self.assertEqual(seances("2026-12-31T22:00:00,2026-12-31T18:00:00"),
                         [("2026-12-31", "18:00", None), ("2026-12-31", "22:00", None)])

    def test_minuit_pile_veut_dire_sans_heure(self):
        self.assertEqual(seances("2027-01-06T00:00:00"), [("2027-01-06", None, None)])
        # ... et ne double pas une séance dont l'heure est connue.
        self.assertEqual(seances("2027-01-06T00:00:00,2027-01-06T15:00:00"),
                         [("2027-01-06", "15:00", None)])
        self.assertEqual(seances("2027-01-01T00:30:00"), [("2027-01-01", "00:30", None)])

    def test_les_seances_passees_sont_ecartees(self):
        self.assertEqual(seances("2026-12-24T20:00:00,2026-12-25T20:00:00"),
                         [("2026-12-25", "20:00", None)])

    def test_une_longue_suite_sans_heure_devient_une_plage(self):
        def suite(n):
            return ",".join((J + timedelta(days=i)).isoformat() + "T00:00:00" for i in range(n))
        self.assertEqual(seances(suite(26)), [("2026-12-25", None, "2027-01-19")])
        self.assertEqual(len(seances(suite(7))), 7)
        # Une suite avec une heure reste une séance par jour.
        self.assertEqual(len(seances(suite(26).replace("T00:00", "T19:00"))), 26)

    def test_un_jour_de_fermeture_coupe_la_suite(self):
        jours = [J + timedelta(days=i) for i in range(20) if i != 9]
        self.assertEqual(seances(",".join(j.isoformat() + "T00:00:00" for j in jours)),
                         [("2026-12-25", None, "2027-01-02"), ("2027-01-04", None, "2027-01-13")])


class Genres(unittest.TestCase):

    def test_les_expos_et_les_rendez_vous_de_parole_sont_ecartes(self):
        rendus, journal, _ = collecter(page(GARDES + ECARTES + [None]))
        self.assertEqual([e.category for e in rendus], GARDES + [None])
        self.assertIn("%d écartée(s) par genre" % len(ECARTES), journal)

    def test_chaque_genre_ecarte_l_est_seul(self):
        for genre in ECARTES:
            self.assertEqual([e.category for e in collecter(page(["Théâtre", genre]))[0]],
                             ["Théâtre"], genre)

    def test_les_genres_vont_dans_la_bonne_famille_de_la_page(self):
        # TYPE_BUCKETS (index.html) range un genre sur ses mots.
        source = (RACINE / "index.html").read_text(encoding="utf-8")
        tables = re.findall(r"\{ key: '(\w+)',\s+label: '[^']+',\s+match: /(.+)/i \}", source)
        self.assertGreater(len(tables), 15)

        def famille(genre):
            (e,), _, _ = collecter(page([genre]))
            return next((cle for cle, motif in tables if re.search(motif, e.category, re.I)), "autre")
        for genre, attendue in {
                "Scènes": "spectacle", "Jeune public": "spectacle", "Théâtre": "theatre",
                "Théâtre musical": "theatre", "Impro": "theatre", "Humour": "humour",
                "Danse": "danse", "Cirque": "spectacle", "Musiques électroniques": "club",
                "Chant choral": "musique", "Classique & lyrique": "classique",
                "Jazz & blues": "jazz", "Pop & rock": "rock", "Chanson": "chanson",
                "Rap, hip-hop, R'n'B & slam": "rap", "Soul & funk": "musique",
                "Projection": "cine", "Jeux": "jeux"}.items():
            self.assertEqual(famille(genre), attendue, genre)


class PagesSuivantes(unittest.TestCase):
    """La première page ne donne que cent fiches : les autres complètent."""

    def test_les_rubriques_puis_les_arrondissements_completent(self):
        U = petit_bulletin.URL
        rendus, journal, lues = collecter({
            U: page_de([fiche(1)], total=4, villes=["a-lyon-7e", "a-lyon-1er", "a-vienne"]),
            U + "scenes/": page_de([fiche(1), fiche(2)], total=2),
            U + "musique/": page_de([fiche(3)], total=1),
            U + "connaitre/": "<html>sans données</html>",
            U + "a-lyon-1er/": page_de([fiche(4)]),
            U + "a-lyon-7e/": page_de([fiche(5)])})
        # Quatre fiches annoncées, quatre lues : le 7e n'est pas demandé.
        self.assertEqual(lues, ["", "scenes/", "musique/", "connaitre/", "a-lyon-1er/"])
        self.assertEqual([e.title for e in rendus], ["Événement %d" % i for i in (1, 2, 3, 4)])
        self.assertIn("4 fiche(s) lue(s) sur 4 annoncée(s)", journal)
        self.assertIn("page(s) sans données : connaitre", journal)

    def test_des_rubriques_sans_donnees_n_en_demandent_pas_plus(self):
        rendus, journal, lues = collecter(page_de([fiche(1)], total=4, villes=["a-lyon-1er"]))
        self.assertEqual(lues, ["", "scenes/", "musique/", "connaitre/"])
        self.assertEqual(len(rendus), 1)
        self.assertIn("1 fiche(s) lue(s) sur 4 annoncée(s)", journal)

    def test_une_premiere_page_complete_suffit(self):
        self.assertEqual(collecter(page(["Théâtre"]))[2], [""])


class PageChangee(unittest.TestCase):
    """Le 18 décembre 2026, la page a changé et le collecteur a rendu zéro
    sans rien dire, sept jours durant : il lève désormais, et dit pourquoi."""

    def leve(self, html, motif):
        with self.assertRaisesRegex(RuntimeError, motif):
            collecter(html)

    def test_une_page_sans_ses_donnees_fait_lever(self):
        self.leve("<html><body>Agenda</body></html>", "a changé")
        self.leve("<script>window.AGENDA_INIT = chargement();</script>", "a changé")
        self.leve('<script>window.AGENDA_INIT = {"liste": []};</script>', "a changé")

    def test_une_page_vide_fait_lever(self):
        self.leve(page([]), "est vide")

    def test_des_seances_illisibles_font_lever(self):
        self.leve(page_de([fiche(1, debuts="le 6 janvier"), fiche(2, debuts="")]),
                  "aucune séance lisible dans 2 fiches")


if __name__ == "__main__":
    unittest.main()
