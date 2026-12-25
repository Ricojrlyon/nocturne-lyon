"""L'heure des concerts du Périscope, en tête de chaque fiche (M2.3)."""
import unittest
from unittest import mock

import requests

from scrapers import periscope
from tests.outils import FauxSite

FICHE = """<div class="cctime"><span class="cctd">mardi 09 mars 2027</span>
<span class="ccth">%s</span></div><div class="openconcert">OUVERTURE DES PORTES À 18H
<br>DÉBUT DU PREMIER CONCERT : 20H30</div>"""


class Heure(unittest.TestCase):

    def lire(self, contenu):
        site = FauxSite({"https://exemple.org/c/": contenu})
        with mock.patch("requests.request", site.request):
            return periscope._lire_heure("https://exemple.org/c/")

    def test_l_heure_annoncee_en_tete(self):
        self.assertEqual(self.lire(FICHE % "20h00"), "20:00")
        self.assertEqual(self.lire(FICHE % " 9h "), "09:00")

    def test_sans_heure_lisible_rien(self):
        for texte in ("", "à venir", "27h00"):
            self.assertIsNone(self.lire(FICHE % texte), texte)
        self.assertIsNone(self.lire("<p>Concert à 20h</p>"))

    def test_une_fiche_en_panne_leve(self):
        # Le cache ne note alors rien, et relit la fiche au passage suivant.
        site = FauxSite({})
        with mock.patch("requests.request", site.request):
            with self.assertRaises(requests.HTTPError):
                periscope._lire_heure("https://exemple.org/absente/")


if __name__ == "__main__":
    unittest.main()
