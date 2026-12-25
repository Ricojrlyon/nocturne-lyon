"""La lecture des dates en français : la source la plus fréquente de
séances mal datées. La date du jour est FIGÉE au 1er octobre 2026, pour
que ces tests rendent le même verdict dans un an."""
import unittest
from datetime import date
from unittest import mock

from scrapers import base
from tests.outils import date_figee

AUJOURDHUI = date(2026, 10, 1)


class DateFrancaise(unittest.TestCase):
    """base.parse_french_date, partagée par plusieurs collecteurs."""

    def lire(self, texte, annee=None):
        with mock.patch.object(base, "date", date_figee(AUJOURDHUI)):
            return base.parse_french_date(texte, default_year=annee)

    def test_jour_abrege_avec_annee_par_defaut(self):
        self.assertEqual(self.lire("jeu. 30 avr.", 2026), date(2026, 4, 30))

    def test_premier_du_mois(self):
        # « 1er » échappait à la lecture : les séances du 1er disparaissaient.
        self.assertEqual(self.lire("1er mai 2026"), date(2026, 5, 1))

    def test_juillet_abrege_a_deux_l(self):
        self.assertEqual(self.lire("sam. 12 juill.", 2026), date(2026, 7, 12))

    def test_mois_accentue(self):
        self.assertEqual(self.lire("15 déc. 2026"), date(2026, 12, 15))

    def test_date_impossible(self):
        self.assertIsNone(self.lire("31 février 2026"))

    def test_sans_date(self):
        self.assertIsNone(self.lire("date à venir"))

    def test_annee_deduite_mois_passe_annee_suivante(self):
        self.assertEqual(self.lire("15 sept."), date(2027, 9, 15))

    def test_annee_deduite_mois_a_venir_annee_en_cours(self):
        self.assertEqual(self.lire("15 oct."), date(2026, 10, 15))

    def test_aujourdhui_reste_dans_l_annee(self):
        self.assertEqual(self.lire("1er oct."), date(2026, 10, 1))

    def test_une_date_passee_de_quelques_jours_reste_dans_l_annee(self):
        # Audit A-04 : « The Pineapple Thief » (La Rayonne, 8 septembre),
        # encore affiché après le concert, partait au 8 septembre 2027. Une
        # date passée de 15 jours au plus reste dans l'année, et l'étape 3
        # du robot l'écarte comme passée.
        self.assertEqual(self.lire("mer. 30 sept."), date(2026, 9, 30))
        self.assertEqual(self.lire("mer. 16 sept."), date(2026, 9, 16))

    def test_en_janvier_decembre_est_celui_d_il_y_a_quelques_jours(self):
        with mock.patch.object(base, "date", date_figee(date(2027, 1, 2))):
            self.assertEqual(base.parse_french_date("mer. 30 déc."), date(2026, 12, 30))
        with mock.patch.object(base, "date", date_figee(date(2026, 12, 28))):
            self.assertEqual(base.parse_french_date("mar. 5 janv."), date(2027, 1, 5))

    def test_les_abreviations_courtes_collees_au_jour(self):
        # Audit A-38 : le TNG écrit « sam. 16 jan. ». « Jan » seul, prénom
        # d'un titre, ne passe pas pour un mois.
        self.assertEqual(self.lire("sam. 16 jan. 17h"), date(2027, 1, 16))
        self.assertEqual(self.lire("jeu. 12 fév."), date(2027, 2, 12))
        self.assertEqual(self.lire("sam. 5 sep."), date(2027, 9, 5))
        self.assertEqual(self.lire("Jan Garbarek, 12 mars"), date(2027, 3, 12))

    def test_plage_ouverte_depuis_plus_de_quinze_jours(self):
        # Au-delà de la grâce, le début d'une plage encore en cours part en
        # l'an prochain, après sa fin : il revient d'un an.
        debut, fin = self.lire("mer. 9 sept."), self.lire("jeu. 1er oct.")
        self.assertEqual((debut, fin), (date(2027, 9, 9), date(2026, 10, 1)))
        self.assertEqual(base.debut_de_plage(debut, fin), date(2026, 9, 9))

    def test_plage_a_l_endroit_inchangee(self):
        self.assertEqual(base.debut_de_plage(date(2026, 10, 3), date(2026, 10, 4)), date(2026, 10, 3))
        self.assertEqual(base.debut_de_plage(date(2026, 10, 3), None), date(2026, 10, 3))


if __name__ == "__main__":
    unittest.main()
