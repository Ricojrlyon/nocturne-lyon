"""Au Rikiki, Le Complexe café-théâtre et Improvidence ne sont plus montrés
sur le site, par choix de son éditeur (lot 7, 25/12/2026) : ni par un
collecteur, ni par un agrégateur, ni dans la page. Ces tests échouent si
l'une des trois revient."""
import re
import unittest
from datetime import date

import aggregate
from scrapers.base import Event
from tests.outils import RACINE, atelier, lire_gz

JOUR = date(2026, 12, 25)


def ev(titre, lieu, url="https://exemple.org/", ailleurs=None):
    return Event(venue=lieu, venue_slug="x", title=titre, subtitle=None, category="humour",
                 date_start="2027-01-08", date_end=None, time="20:30", url=url, image=None,
                 offsite_venue=ailleurs)


class NomsReconnus(unittest.TestCase):

    def test_toutes_leurs_graphies(self):
        for lieu in ("Au Rikiki", "Rikiki", "Théâtre Le Rikiki", "RIKIKI (Lyon 1)",
                     "Improvidence", "L'Improvidence", "Improvidence Café-Théâtre",
                     "Improvidence - Lyon", "Le Complexe café-théâtre", "Le Complexe",
                     "Complexe", "LE COMPLEXE Café Théâtre", "Café-théâtre Le Complexe",
                     "Le Complexe Lyon", "Complexe du Rire"):
            self.assertTrue(aggregate._salle_ecartee(lieu), lieu)

    def test_les_autres_lieux_restent(self):
        for lieu in (None, "", "Complexe sportif de Gerland", "Complexe aquatique",
                     "Espace Gerson", "Café-théâtre de l'Accessoire", "Théâtre de l'Élysée"):
            self.assertFalse(aggregate._salle_ecartee(lieu), lieu)
        geo = lire_gz("page_lieux.json.gz")
        self.assertEqual({l for l in geo if aggregate._salle_ecartee(l)}
                         - {"Au Rikiki", "Improvidence", "Le Complexe café-théâtre"}, set())


class RienNePasse(unittest.TestCase):

    def test_ni_une_salle_ni_un_agregateur_ne_les_ramene(self):
        pb, vm = "https://www.petit-bulletin.fr/a", "https://agenda.villemorte.fr/event/a"
        with atelier(JOUR) as a:
            a.veille([ev("Hier", "HEAT")])
            code = a.lancer(
                [("HEAT", lambda: [ev("Concert", "HEAT"), ev("Match", "HEAT", ailleurs="Improvidence")]),
                 ("Un nouveau collecteur", lambda: [ev("Comedy club", "Le Complexe")])],
                [("Petit Bulletin", lambda: [ev("Rumba", "Au Rikiki", pb), ev("Quiz", "Un bar", pb)], 60),
                 ("Ville Morte", lambda: [ev("Impro", "L'Improvidence", vm),
                                          ev("Tournoi", "Complexe sportif", vm)], 50)])
            self.assertEqual(code, 0)
            self.assertEqual(sorted(e["title"] for e in a.publie()["events"]),
                             ["Concert", "Quiz", "Tournoi"])
            self.assertIn("[salles écartées] 4 événement(s)", a.journal.getvalue())

    def test_la_collecte_de_reference_en_a_et_le_fil_n_en_dit_rien(self):
        ref = lire_gz("chaine_reference.json.gz")
        dits = lambda evs: sum(aggregate._salle_ecartee(e["venue"]) for e in evs)  # noqa: E731
        self.assertGreater(sum(dits(c.get("evenements", ())) for c in ref["collecteurs"]), 500)
        self.assertEqual(dits(ref["publie"]), 0)

    def test_plus_de_collecteur_ni_de_trace_dans_la_page(self):
        self.assertEqual([n for n, _ in aggregate.SCRAPERS if aggregate._salle_ecartee(n)], [])
        for f in ("index.html", "lieux.json", "scrapers/dedup.py"):
            texte = (RACINE / f).read_text(encoding="utf-8")
            self.assertEqual(re.findall(r"(?i)rikiki|improvidence|le complexe", texte), [], f)


if __name__ == "__main__":
    unittest.main()
