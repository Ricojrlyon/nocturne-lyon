"""La Bourse du Travail : plus de catégorie « humour » d'office (audit
A-20). Elle rangeait en humour 98 événements sur 105, Gauvain Sers et
Medine compris. Le collecteur ne dit plus rien quand le titre ne dit rien ;
la fusion avec le Petit Bulletin, puis la déduction par le titre,
décident, et « humour » ne vient qu'en dernier recours, comme défaut du
lieu. Depuis décembre 2026, l'heure et le genre viennent de la fiche de
chaque spectacle (M2.1, M2.2). Pages synthétiques, qui reprennent la carte
et les données JSON-LD du vrai site."""
import contextlib
import io
import json
import unittest
from datetime import date
from unittest import mock

from scrapers import bourse_du_travail as bourse, detail_cache
from scrapers.categorie import deduire
from tests.outils import FauxSite, date_figee


def adresse(i):
    return "%s/spectacle-%d.html" % (bourse.HOST, 1000 + i)


def carte(i, titre, quand="12/12/2026"):
    return ('<article class="event-card"><div class="event-card__body"><time>%s</time>'
            '<h3><a href="%s">%s</a></h3></div></article>' % (quand, adresse(i), titre))


def fiche(debut, genre=None):
    donnees = {"@type": "Event", "startDate": debut, "genre": genre}
    return ('<script type="application/ld+json">{"@type": "WebSite"}</script>'
            '<script type="application/ld+json">illisible</script>'
            '<script type="application/ld+json">%s</script>' % json.dumps(donnees))


class Collecte(unittest.TestCase):

    def collecter(self, cartes, fiches=None):
        """`fiches` : {numéro: page} ; les autres répondent 404."""
        page = "<html><body>%s</body></html>" % "".join(cartes)
        self.site = FauxSite({bourse.URL: page,
                              **{adresse(i): f for i, f in (fiches or {}).items()}})
        with mock.patch("requests.request", self.site.request), \
                mock.patch.object(detail_cache, "_cache", {}), \
                mock.patch.object(detail_cache, "_throttle", lambda: None), \
                mock.patch.object(bourse, "Date", date_figee(date(2026, 11, 14))), \
                contextlib.redirect_stderr(io.StringIO()):
            return bourse.fetch()


class Fiches(Collecte):

    def test_l_heure_et_le_genre_viennent_de_la_fiche(self):
        (e,) = self.collecter([carte(1, "Sellig")],
                              {1: fiche("2026-12-12T20:30:00+01:00", "Humour")})
        self.assertEqual((e.time, e.category), ("20:30", "Humour"))

    def test_une_date_sans_heure_ou_une_autre_date_ne_donne_pas_d_heure(self):
        for debut in ("2026-12-12", "2026-12-19T20:30:00+01:00"):
            (e,) = self.collecter([carte(1, "Ali Amran")], {1: fiche(debut, "Concert")})
            self.assertEqual((e.time, e.category), (None, "Concert"), debut)

    def test_une_fiche_en_panne_n_emporte_pas_le_spectacle(self):
        (e,) = self.collecter([carte(1, "Le Lac des cygnes")])
        self.assertEqual((e.title, e.time, e.category), ("Le Lac des cygnes", None, "danse"))

    def test_festival_n_est_pas_un_genre(self):
        (e,) = self.collecter([carte(1, "Festival Drôlement Bien")],
                              {1: fiche("2026-12-12", "Festival")})
        self.assertIsNone(e.category)

    def test_une_autre_date_de_la_tournee_prete_son_genre(self):
        lus = self.collecter([carte(1, "La Reine des neiges"), carte(2, "La Reine des neiges")],
                             {1: fiche("2026-12-12"), 2: fiche("2026-12-12", "Concert")})
        self.assertEqual([e.category for e in lus], ["Concert", "Concert"])

    def test_au_dela_de_l_horizon_la_fiche_n_est_pas_demandee(self):
        self.collecter([carte(1, "Un jour", "12/12/2027")], {1: fiche("2027-12-12")})
        self.assertNotIn(adresse(1), self.site.appels)


class Categorie(Collecte):

    def lire(self, titres):
        return {e.title: e.category for e in
                self.collecter([carte(i, t) for i, t in enumerate(titres)])}

    def test_le_collecteur_ne_met_plus_humour_d_office(self):
        self.assertEqual(self.lire(["Gauvain Sers", "Le Lac des cygnes - Ballet"]),
                         {"Gauvain Sers": None, "Le Lac des cygnes - Ballet": "danse"})

    def test_humour_reste_le_dernier_recours_du_lieu(self):
        self.assertEqual(deduire("Fabrice Eboué", "Bourse du Travail"), "humour")
        # Le titre passe avant le lieu ; un indice contraire, aussi.
        self.assertEqual(deduire("Concert de Noël", "Bourse du Travail"), "musique")
        self.assertIsNone(deduire("Yoga du rire", "Bourse du Travail"))
        # Ailleurs, rien.
        self.assertIsNone(deduire("Fabrice Eboué", "Radiant-Bellevue"))


if __name__ == "__main__":
    unittest.main()
