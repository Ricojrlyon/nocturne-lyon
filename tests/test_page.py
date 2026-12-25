"""La page, jouée dans un vrai navigateur sur des données et une date FIGÉES.

Le fil est celui de la collecte de référence (chaine_reference.json.gz),
la date le 1er octobre 2026 à 10 h. Neuf scénarios de visiteur - tout,
ce weekend, semaine pro, une recherche, une famille éteinte, un lieu, un
tag, un arrondissement, un groupe déplié - et après chacun, chaque
journée et chaque carte affichées, comparées à page_reference.json.gz.

C'est le filet de toute retouche d'index.html qui ne doit RIEN changer à
ce que voit le visiteur - l'affichage par morceaux de PERF-1 au premier
chef. Si un changement d'affichage est voulu : python -m tests.regenerer

Sans navigateur de la famille Chrome, le test est sauté, et le dit.
"""
import math
import os
import re
import unittest
from datetime import datetime, timedelta
from unittest import mock

from tests import navigateur
from tests.outils import RACINE, lire_gz

GENERE_LE = "2026-10-01T09:00:00+00:00"


def load_tests(chargeur, tests, motif):
    """M5.3 : ces tests prennent cinq minutes. Le passage de nuit et
    tests.yml les laissent à tests_page.yml, qui les lance quand la page
    change ; sur un poste, « discover » les joue toujours."""
    return unittest.TestSuite() if os.environ.get("NOCTURNE_SANS_PAGE") == "1" else tests


def donnees_figees():
    ref = lire_gz("chaine_reference.json.gz")
    evenements = {"generated_at": GENERE_LE, "count": len(ref["publie"]),
                  "events": ref["publie"]}
    return evenements, lire_gz("page_lieux.json.gz")


def premier_ecart(attendu, obtenu):
    """Le premier écart, en clair : scénario, journée, carte."""
    for nom in attendu["scenarios"]:
        a, o = attendu["scenarios"][nom], obtenu["scenarios"].get(nom)
        if o is None:
            return "scénario « %s » absent" % nom
        if a["vide"] != o["vide"]:
            return "« %s » : état vide %r → %r" % (nom, a["vide"], o["vide"])
        if len(a["jours"]) != len(o["jours"]):
            return "« %s » : %d journées → %d" % (nom, len(a["jours"]), len(o["jours"]))
        for ja, jo in zip(a["jours"], o["jours"]):
            if ja[:2] != jo[:2]:
                return "« %s », %s : barre %r → %r" % (nom, ja[0], ja[1], jo[1])
            if ja[2] != jo[2]:
                for i, (ca, co) in enumerate(zip(ja[2], jo[2])):
                    if ca != co:
                        return "« %s », %s, carte %d :\n    %r\n →  %r" % (nom, ja[0], i + 1, ca, co)
                return "« %s », %s : %d cartes → %d" % (nom, ja[0], len(ja[2]), len(jo[2]))
    for cle in ("evenements", "pied", "index", "pastilles"):
        if attendu[cle] != obtenu[cle]:
            return "%s : %r → %r" % (cle, attendu[cle], obtenu[cle])
    return "écart non localisé"


class PageFigee(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True)

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)

    def test_le_pilote_a_joue_jusqu_au_bout(self):
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))

    def test_aucune_erreur_dans_la_page(self):
        self.assertEqual(self.releve.get("erreurs_fin", self.releve.get("erreurs")), [])

    def test_meme_affichage_qu_a_la_reference(self):
        # Hors comparaison : les erreurs (vérifiées à part) et le fuseau du
        # navigateur, qui dit la machine et non l'affichage.
        hors = ("erreurs", "fuseau")
        attendu = lire_gz("page_reference.json.gz")
        obtenu = {k: v for k, v in self.releve.items() if k not in hors}
        attendu = {k: v for k, v in attendu.items() if k not in hors}
        if obtenu != attendu:
            self.fail("l'affichage a changé - " + premier_ecart(attendu, obtenu))


class PageAvecFondus(unittest.TestCase):
    """Le chemin de la plupart des visiteurs : la page avec ses fondus.

    Le test de référence tourne en « moins d'animations », pour que ses
    relevés ne dépendent pas du chronométrage d'un fondu. Celui-ci joue les
    fondus, et enchaîne les filtres plus vite qu'ils ne s'achèvent : la
    page doit rester sans erreur (BUG-6), et revenir exactement à son
    affichage de départ.
    """

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True,
            scenarios="rafale", animations=True)

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)

    def test_filtres_en_rafale_sans_erreur(self):
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))
        self.assertEqual(self.releve["erreurs_fin"], [])

    def test_retour_exact_a_l_affichage_de_depart(self):
        s = self.releve["scenarios"]
        self.assertEqual(s["apres_rafale"], s["tout"])
        self.assertGreater(len(s["tout"]["jours"]), 0)


class PageNavigation(unittest.TestCase):
    """Ce que l'affichage par morceaux (PERF-1) ne doit pas changer.

    La page ne construit d'abord que les premières journées. La barre des
    14 jours doit pourtant amener chacune en haut de l'écran, même pas
    encore construite ; et la recherche du navigateur, Ctrl+F, doit
    trouver tout le fil.
    """

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True,
            scenarios="navigation")

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))

    def test_la_barre_des_jours_amene_au_bon_jour(self):
        # Le 2, le 7 et le 14 octobre ; 8 px : la marge de la journée.
        self.assertEqual(self.releve["pastilles_suivies"],
                         [["day-2026-10-02", 8], ["day-2026-10-07", 8],
                          ["day-2026-10-14", 8]])

    def test_ctrl_f_construit_tout_le_fil(self):
        total = len(self.releve["scenarios"]["tout"]["jours"])
        self.assertLess(self.releve["journees_avant_ctrl_f"], total)
        self.assertEqual(self.releve["journees_apres_ctrl_f"], total)
        self.assertEqual(self.releve["erreurs_fin"], [])

    def test_une_famille_eteinte_au_milieu_garde_sa_journee(self):
        verifier_famille_au_milieu(self, self.releve["familles_suivies"])

    def test_aujourd_hui_signale_echap_et_boutons_de_24_px(self):
        # Audit n° 18, à la date figée du 1er octobre 2026 : la case du
        # calendrier et la première pastille portent aria-current="date" ;
        # Échap ferme le calendrier et rend la main au bouton « date » ;
        # les boutons de famille font 24 px de haut.
        self.assertEqual(self.releve["aujourd_hui"], ["2026-10-01", "pastille 0"])
        self.assertEqual(self.releve["apres_echap"], [False, "dateBtn"])
        self.assertEqual(self.releve["boutons_de_famille"], [24])

    def test_le_bouton_date_dit_la_periode_et_le_filtre_vide_en_sort(self):
        # Audit n° 20 : la période choisie, en court à l'écran et en toutes
        # lettres pour un lecteur d'écran, puis « date → » une fois
        # effacée ; un filtre sans résultat le dit, et son bouton « tout
        # effacer » ramène tout le fil.
        self.assertEqual(self.releve["bouton_date"], [
            ["12 → 18 oct.", "dates choisies : du 12 octobre au 18 octobre"],
            ["28 oct. → 1 nov.", "dates choisies : du 28 octobre au 1er novembre"],
            ["15 oct.", "date choisie : le 15 octobre"],
            ["date →", None]])
        self.assertEqual(self.releve["filtre_vide"], ["aucun événement pour ces filtres", "tout effacer"])
        self.assertEqual(self.releve["apres_tout_effacer"], [True, ""])

    def test_le_service_hors_ligne_s_installe(self):
        # L'application installable : sw.js s'active, et couvre tout le site.
        self.assertEqual(self.releve["service_hors_ligne"], ["activated", "/"])

    def test_l_adresse_suit_les_filtres_et_partager_la_copie(self):
        self.assertEqual(self.releve["adresses"],
                         ["", "?quand=weekend", "?quand=weekend&arr=7e", ""])
        self.assertEqual(self.releve["partage"], [True, True, True])

    def test_plus_agenda_donne_le_fichier_de_la_soiree(self):
        # Nouveauté n° 2, à la date figée du 1er octobre 2026.
        a = self.releve["agenda"]
        self.assertRegex(a["nom"], r"^nocturne-[a-z0-9-]+[.]ics$")
        self.assertEqual(a["type"], "text/calendar;charset=utf-8")
        self.assertEqual((a["premiere"], a["derniere"]), ("BEGIN:VCALENDAR", "END:VCALENDAR"))
        self.assertRegex(a["debut"], r"^DTSTART(;TZID=Europe/Paris:20261001T[0-9]{6}|;VALUE=DATE:20261001)$")
        self.assertEqual([a["titre_juste"], a["lien_juste"], a["lignes_courtes"], a["echappement"]],
                         [True, True, True, True])
        self.assertIs(a["lien_ouvert"], False)

    def test_le_menu_de_l_agenda(self):
        # Trois choix ; le premier prend la main ; « .ics » ferme le menu.
        # Échap le ferme et rend la main à l'icône ; un clic ailleurs aussi.
        self.assertEqual(self.releve["menu_agenda"],
                         [True, "true", ["google", "outlook", "ics"], True, True, "false",
                          True, True, True])

    def test_google_agenda_et_outlook_s_ouvrent_la_soiree_remplie(self):
        a = self.releve["agenda_en_ligne"]
        jour = a["date"].replace("-", "")
        if a["heure"]:
            debut = datetime.strptime(a["date"] + " " + a["heure"], "%Y-%m-%d %H:%M")
            fin = debut + timedelta(hours=2)
            dates = debut.strftime("%Y%m%dT%H%M%S") + "/" + fin.strftime("%Y%m%dT%H%M%S")
            ctz = "Europe/Paris"
            debut_o = debut.strftime("%Y-%m-%dT%H:%M:%S") + "+02:00"
            fin_o = fin.strftime("%Y-%m-%dT%H:%M:%S") + "+02:00"
        else:
            dates, ctz = jour + "/" + jour[:6] + "02", None
            debut_o, fin_o = a["date"], "2026-10-02"
        self.assertEqual(a["google"], ["https://calendar.google.com/calendar/render", "TEMPLATE", True,
                                       dates, ctz, True, True, "_blank"])
        self.assertEqual(a["outlook"], ["https://outlook.live.com/calendar/0/action/compose", True,
                                        debut_o, fin_o, True, True, "_blank"])

    def test_l_heure_d_ete_de_paris(self):
        # Dernier dimanche de mars (29) et d'octobre (25), en 2026.
        self.assertEqual(self.releve["decalages"],
                         ["+01:00", "+02:00", "+02:00", "+02:00", "+01:00", "+01:00"])

    def test_ecouter_ouvre_youtube_pour_la_musique(self):
        # Nouveauté n° 5.
        self.assertEqual(self.releve["ecouter"],
                         {"juste": True, "carte_ouverte": False, "seulement_musique": True})

    def test_le_bouton_des_filtres_d_une_journee(self):
        f = list(self.releve["filtres_epingles"])
        # La ligne de la journée passe d'un ou deux pixels SOUS les filtres
        # épinglés (selon l'arrondi de leur hauteur) : jamais d'écart.
        self.assertIn(f.pop(3), (-2, -1))
        # La journée choisie se pose 8 px sous les filtres épinglés, à
        # l'arrondi près : leur hauteur peut tomber sur un demi-pixel
        # (273,5 px en style « signal », arrondie à 274 par la page).
        self.assertIn(f.pop(4), (8, 9))
        self.assertEqual(f, [True, "true", 0, True, "false", False, "0px", True, "static"])

    def test_la_ligne_de_la_date_colle_sans_laisser_de_fil(self):
        self.assertEqual(self.releve["ligne_collee"], -2)

    def test_les_boutons_de_carte_sont_des_icones_a_droite_de_l_heure(self):
        self.assertEqual(self.releve["boutons_de_carte"],
                         ["", "", True, True, "ajouter à mon agenda", "écouter sur YouTube",
                          True, True, True])

    def test_favoris_et_mes_salles(self):
        # Nouveauté n° 3 : l'étoile garde l'événement sans ouvrir la carte ;
        # « ★ favoris » ne montre plus que lui, puis aussi la salle suivie,
        # remontée en tête de liste ; « tout effacer » éteint le bouton.
        f = self.releve["favoris"]
        self.assertEqual((f["presse"], f["lien_ouvert"], f["memoire"]), ("true", False, 1))
        self.assertTrue(f["seul"])
        self.assertEqual(f["apres_une_periode"], "true")
        self.assertEqual(f["salles"], ["Le Sucre"])
        self.assertIs(f["case_cochee"], False)
        self.assertEqual(f["en_tete"], "Le Sucre")
        self.assertEqual(f["ligne"], "★ mes salles : 1 · gardées sur ce téléphone")
        self.assertTrue(f["avec_la_salle"])
        self.assertEqual(f["apres_effacer"], ["false", True])

    def test_l_impro_est_du_theatre(self):
        # « Impro », catégorie du Petit Bulletin pour le théâtre
        # d'improvisation, était rangée en jazz, donc en musique.
        self.assertEqual(self.releve["rangement"],
                         [["Impro", "theatre", "scene"], ["Jazz", "jazz", "musique"],
                          ["Théâtre", "theatre", "scene"]])

    def test_chaque_police_prechargee_n_est_telechargee_qu_une_fois(self):
        # Audit n° 17 : une fois, et par le préchargement. Un « crossorigin »
        # oublié la ferait télécharger une seconde fois, par polices.css.
        page = (RACINE / "index.html").read_text(encoding="utf-8")
        prechargees = re.findall(r'<link rel="preload" href="fonts/([^"]+)"', page)
        self.assertGreater(len(prechargees), 0)
        for police in prechargees:
            self.assertEqual([qui for nom, qui in self.releve["polices_chargees"] if nom == police],
                             ["link"], police)


class PageDepuisUnLien(unittest.TestCase):
    """Un lien partagé rouvre la même vue : la page ouverte avec
    « ?quand=weekend » montre exactement les cartes qu'on obtient en
    touchant « ce weekend », et ainsi de suite."""
    # Une date impossible dans l'adresse est ignorée (audit A-40) : la page
    # montre alors tout, et non « NaN undefined ».
    CAS = {"ce_weekend": "?quand=weekend", "recherche_comedy": "?q=comedy",
           "lieu_le_sucre": "?lieu=Le+Sucre", "tag_theatre": "?tag=theatre",
           "tout": "?du=2026-13-45&au=2026-13-50"}

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releves = {nom: navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True, scenarios="tout", requete=requete)
            for nom, requete in cls.CAS.items()}

    def test_chaque_lien_rouvre_la_meme_vue(self):
        attendu = lire_gz("page_reference.json.gz")
        for nom, (releve, probleme) in self.releves.items():
            navigateur.sauter_si_indisponible(self, probleme)
            self.assertNotIn("echec", releve, nom)
            self.assertEqual(releve["erreurs_fin"], [], nom)
            self.assertEqual(releve["scenarios"]["tout"], attendu["scenarios"][nom], nom)


class PageLot6(unittest.TestCase):
    """Audit, lot 6 : la logique et la conformité de la page, jouées dans
    le vrai navigateur, à la date figée."""

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True, scenarios="lot6")

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))
        self.assertEqual(self.releve["erreurs_fin"], [])

    def test_l_agenda_de_chaque_seance_a_son_heure(self):
        # A-17 : deux séances du même titre le même soir partageaient la
        # clé de leur bouton, et l'agenda de l'une recevait l'heure de
        # l'autre (« COMEDY CLUB », à 20:00 et à 22:00).
        a = self.releve["agenda_par_seance"]
        self.assertGreater(a["soirs_a_deux_seances"], 0)
        self.assertEqual(a["heures_fausses"], 0)

    def test_contraste_et_zones_de_toucher(self):
        # A-18 : #8c97a1, 4,5:1 au moins sur les quatre fonds ; 24 px au
        # moins pour toucher l'étoile, l'agenda et YouTube.
        self.assertEqual(self.releve["encre_discrete"], "#8c97a1")
        self.assertGreaterEqual(self.releve["zones_de_toucher"], 24)

    def test_un_evenement_abime_n_emporte_pas_la_page(self):
        # A-11 : une date qui n'existe pas écarte l'événement ; un champ
        # non texte devient du texte ; une heure illisible est oubliée.
        self.assertEqual(self.releve["evenements_lisibles"],
                         [["42", "7", None], ["Juste", "Le Sucre", None]])

    def test_le_fichier_d_agenda(self):
        # A-39 : 75 octets par ligne sans couper un caractère ; « 24:00 »
        # n'est pas une heure ; un lien sans saut de ligne ; le décalage de
        # Paris à l'instant même, la nuit d'un changement d'heure comprise.
        self.assertEqual(self.releve["pliage"], [True, True, True])
        self.assertEqual(self.releve["heures_agenda"], [True, True, True, False, False, False])
        self.assertEqual(self.releve["lien_propre"], [False, True, ""])
        self.assertEqual(self.releve["decalages_a_l_instant"],
                         ["+01:00", "+02:00", "+02:00", "+01:00", "+02:00", "+01:00"])

    def test_les_dates_d_adresse_et_les_vieux_favoris(self):
        # A-40 : une date impossible n'est pas une date ; un favori dont
        # l'événement n'est plus au programme et a commencé il y a plus de
        # trente jours quitte la mémoire.
        self.assertEqual(self.releve["dates_valides"],
                         [True, False, True, False, False, False, False])
        self.assertEqual(self.releve["favoris_elagues"],
                         ["Ancienne salle|Hier encore|2026-09-20", "présent"])
        # Et au chargement de la page, sans rien toucher.
        self.assertEqual(self.releve["favori_ancien_au_chargement"], [])

    def test_la_place_du_programme_est_reservee(self):
        # A-14 : la page sautait au chargement, le pied de page repoussé
        # par le programme.
        self.assertIs(self.releve["place_reservee"], True)


class PageLot7(unittest.TestCase):
    """Audit, lot 7 : la performance profonde (A-15) et l'accessibilité des
    cartes (A-19), jouées dans le vrai navigateur, à la date figée."""

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True, scenarios="lot7")

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))
        self.assertEqual(self.releve["erreurs_fin"], [])

    def test_le_premier_morceau_couvre_deux_ecrans(self):
        # Il reconstruisait au moins 400 événements à chaque rendu (264
        # cartes à l'écran du PC le 14/11/2026) : on s'arrête à la journée
        # qui dépasse deux hauteurs d'écran.
        m = self.releve["premier_morceau"]
        self.assertTrue(m["derniere_commence_avant_deux_ecrans"], m)
        self.assertTrue(m["couvre_deux_ecrans"], m)
        self.assertLess(m["cartes"], 150, m)

    def test_les_enseignes_sont_declarees_une_fois(self):
        e = self.releve["enseignes"]
        self.assertGreater(e["cartes"], 0)
        self.assertEqual(e["textes_dans_les_cartes"], 0)
        self.assertTrue(e["toutes_citent"])
        self.assertTrue(e["dessinee"])
        self.assertLess(e["symboles"], e["cartes"])

    def test_la_recherche_ne_normalise_plus_a_chaque_frappe(self):
        self.assertEqual(self.releve["recherche"],
                         {"trouves_plus_de_cent": True, "normalisations": 0, "jours": 1})

    def test_les_boutons_ne_sont_plus_dans_le_lien(self):
        c = self.releve["cartes_accessibles"]
        self.assertEqual(c["dans_un_lien"], 0)
        self.assertEqual(c["boutons"], ["BUTTON"])
        self.assertTrue(c["lieu_ouvre_le_lien"])
        self.assertTrue(c["coin_ouvre_le_lien"])
        self.assertTrue(c["agenda_est_un_bouton"])
        self.assertEqual(self.releve["calques"], ["-1", "isolate"])

    def test_les_resultats_sont_annonces(self):
        a = self.releve["annonces"]
        self.assertEqual(a["role"], "status")
        self.assertEqual(a["vide"], "aucun événement pour ces filtres")
        self.assertRegex(a["plein"], r"^[0-9]+ événements$")

    def test_une_famille_se_choisit(self):
        # 25/11/2026 : toucher une famille la MONTRE seule (elle se masquait) ;
        # une seconde s'ajoute ; les retirer rend toute la journée. Sans
        # choix, aucune pastille n'est pressée ni pâlie.
        f = self.releve["familles_choisies"]
        autres = f["familles"] - 1
        self.assertEqual((f["avant"]["choisies"], f["avant"]["masquees"]), ([], 0))
        self.assertEqual(f["un"], {"evenements": f["n1"], "choisies": [f["f1"]], "masquees": autres})
        self.assertEqual(f["deux"]["evenements"], f["n1"] + f["n2"])
        self.assertEqual(sorted(f["deux"]["choisies"]), sorted([f["f1"], f["f2"]]))
        self.assertEqual(f["deux"]["masquees"], autres - 1)
        self.assertEqual(f["fin"], f["avant"])


class PageServiceHorsLigne(unittest.TestCase):
    """Le service hors ligne (sw.js) : il ne vide que ses propres réserves
    (A-12), il n'attend pas un réseau lent plus de trois secondes, et une
    autre page du site n'est pas remplacée par l'accueil sans réseau
    (A-40)."""

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True, scenarios="service",
            delai=180)

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))

    def test_seules_nos_vieilles_reserves_partent(self):
        reserves = self.releve["service"]["reserves"]
        self.assertIn("autre-projet-1", reserves)
        self.assertNotIn("nocturne-1", reserves)

    def test_un_reseau_lent_ne_fait_pas_attendre(self):
        self.assertIs(self.releve["service"]["controlee"], True)
        self.assertIs(self.releve["service"]["page_en_moins_de_5_s"], True)

    def test_les_mentions_legales_sans_reseau(self):
        self.assertEqual(self.releve["service"]["mentions_sans_reseau"],
                         "Mentions légales · *nocturne")


class PageDonneesAbimees(unittest.TestCase):
    """A-11, en entier : un fil où un événement porte une heure en nombre
    et un autre une date mal écrite s'affiche quand même, sans erreur ;
    celui à la date mal écrite est seul écarté."""

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        abime = dict(evenements, events=evenements["events"] + [
            dict(evenements["events"][0], title="Heure en nombre", time=2030),
            dict(evenements["events"][0], title="Date mal écrite", date_start="2026-10-5")])
        cls.n = len(evenements["events"])
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=abime, lieux=lieux, date_figee=True, scenarios="tout")

    def test_la_page_s_affiche(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))
        self.assertEqual(self.releve["erreurs"], [])
        self.assertEqual(self.releve["evenements"], self.n + 1)
        self.assertTrue(self.releve["scenarios"]["tout"]["jours"])


class PageMouvement(unittest.TestCase):
    """M5.1, décembre 2026 : les rubans et le bandeau bougeaient sans fin,
    page immobile ou lue plus bas, et occupaient le processeur."""

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True,
            scenarios="mouvement", animations=True)

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))
        self.assertEqual(self.releve["erreurs_fin"], [])

    def test_rien_ne_bouge_hors_de_l_ecran(self):
        self.assertEqual(self.releve["plus_bas"], 0)

    def test_le_haut_bouge_huit_secondes_puis_se_pose(self):
        self.assertGreater(self.releve["retour_en_haut"], 5)
        self.assertEqual(self.releve["apres_huit_secondes"], 0)
        self.assertEqual(self.releve["apres_un_filtre"], 0)
        # Le glitch ne reste pas figé au milieu de son effet.
        self.assertEqual(self.releve["glitch_cache"], "inset(100% 0px 0px)")


class PageRecherche(unittest.TestCase):
    """Lot 4, décembre 2026 : chaque mot cherché compte pour lui-même, dans
    n'importe quel ordre (M4.1) ; le genre se cherche aussi (M4.2) ; et la
    page compte partout des événements (M4.3)."""

    @classmethod
    def setUpClass(cls):
        def ev(titre, lieu, debut, genre, fin=None, heure="20:00", sous=None):
            return {"id": titre + debut, "title": titre, "subtitle": sous, "venue": lieu,
                    "venue_slug": "x", "date_start": debut, "date_end": fin, "time": heure,
                    "category": genre, "url": "https://exemple.org/", "source": "Essai"}
        # Le 1er octobre 2026 est un jeudi ; l'exposition dure tout le mois.
        fil = [ev("Camille Chamoux - Ça va ça va", "Radiant-Bellevue", "2026-10-02", "Humour"),
               ev("Plateau", "Espace Gerson", "2026-10-01", "café-théâtre"),
               ev("Plateau tardif", "Espace Gerson", "2026-10-01", "café-théâtre", heure="22:00"),
               ev("Equinox Trio", "Le Périscope", "2026-10-01", "Jazz"),
               ev("Warzabart", "Le Périscope", "2026-10-02", "musique"),
               ev("L’été d’un Cœur", "Le Sonic", "2026-10-03", "Pop rock"),
               ev("Sans genre", "Un bar", "2026-10-01", None),
               ev("Peintures", "Une galerie", "2026-10-01", "exposition", "2026-10-31", None)]
        cls.n = len(fil)
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements={"generated_at": GENERE_LE, "count": len(fil), "events": fil},
            lieux={}, date_figee=True, scenarios="recherche")

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))
        self.assertEqual(self.releve["erreurs_fin"], [])

    def test_les_mots_dans_n_importe_quel_ordre(self):
        t = self.releve["trouves"]
        camille = ["Camille Chamoux - Ça va ça va"]
        self.assertEqual((t["camille chamoux"], t["chamoux  Camille"]), (camille, camille))
        self.assertEqual(t["jazz periscope"], ["Equinox Trio"])
        self.assertEqual(t["chamoux jazz"], [])
        # Apostrophe droite, sans accent ni œ : ce que tape un clavier.
        self.assertEqual(t["l'ete coeur"], ["L’été d’un Cœur"])

    def test_le_genre_se_cherche(self):
        t = self.releve["trouves"]
        # Le nom de la page (« humour ») comme celui de la source.
        self.assertEqual(t["humour"], ["Camille Chamoux - Ça va ça va", "Plateau", "Plateau tardif"])
        self.assertEqual(t["café-théâtre"], ["Plateau", "Plateau tardif"])
        # La famille : le jazz et le rock sont de la musique.
        self.assertEqual(t["musique"], ["Equinox Trio", "L’été d’un Cœur", "Warzabart"])
        self.assertEqual(self.releve["bandeau_recherche"][1:], ["3", "3 événements"])
        # « autre » est un rangement, pas un genre.
        self.assertEqual(t["autre"], [])

    def test_un_seul_compte(self):
        r, n = self.releve, self.n
        self.assertEqual((r["ruban"], r["pied"], r["tout"]["annonce"]),
                         ("%d événements" % n, str(n), "%d événements" % n))
        # Le jour, la somme de ses familles et celle de ses sections : les
        # deux séances de l'Espace Gerson, sur une seule carte, comptent deux.
        self.assertEqual(r["tout"]["jours"][0][:2], [5, 5])
        for jour, familles, sections in r["tout"]["jours"]:
            self.assertEqual(jour, familles)
            self.assertIn(sections, (0, jour))
        self.assertIn("scène - 2 événements", r["titres_de_puce"])

    def test_une_exposition_de_trente_et_un_jours_est_un_evenement(self):
        self.assertEqual(self.releve["une_expo"], ["1 résultat", "1", "1 événement"])
        # Ce weekend : l'exposition, Camille Chamoux, Warzabart et le Sonic.
        self.assertEqual(self.releve["weekend"], ["4", "4 événements"])

    def test_la_carte_annonce_sa_journee(self):
        annonce, compte = self.releve["carte"]
        self.assertEqual(annonce, "ce soir · jeudi 1 octobre : 5 événements")
        self.assertTrue(compte.startswith("5 événements · "), compte)


class PageExpositions(unittest.TestCase):
    """Lot 2, décembre 2026 : une exposition n'est pas montrée les jours où
    son musée est fermé (M2.4), n'est pas comptée dans « ce soir » (M2.5),
    et garde son étoile d'une nuit à l'autre (M2.6). Le 1er octobre 2026
    est un jeudi."""

    @classmethod
    def setUpClass(cls):
        def ev(titre, lieu, debut, fin=None, heure=None, categorie="exposition"):
            return {"id": titre, "title": titre, "venue": lieu, "venue_slug": "x",
                    "date_start": debut, "date_end": fin, "time": heure,
                    "category": categorie, "url": "https://exemple.org/", "source": "Essai"}
        fil = [ev("Peintures", "Musée des Beaux-Arts", "2026-10-01", "2026-10-06"),
               ev("Fêtes", "Musée des Confluences", "2026-12-20", "2027-01-05"),
               ev("Quatre jours par semaine", "IAC Villeurbanne", "2026-10-02", "2026-10-08"),
               ev("Ailleurs", "Une galerie", "2026-10-05", "2026-10-06"),
               ev("Une soirée", "Le Sucre", "2026-10-01", None, "20:00", "musique"),
               ev("Vernissage", "IAC Villeurbanne", "2026-10-06", None, "18:30", "vernissage")]
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements={"generated_at": GENERE_LE, "count": len(fil), "events": fil},
            lieux={}, date_figee=True, scenarios="expositions")

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))
        self.assertEqual(self.releve["erreurs_fin"], [])

    def test_pas_d_exposition_un_jour_de_fermeture(self):
        jours = self.releve["jours"]
        # Fermé le mardi 6 : le dernier jour est le lundi 5.
        self.assertEqual(jours["Peintures"], ["2026-10-01", "2026-10-02", "2026-10-03",
                                              "2026-10-04", "2026-10-05 fin"])
        # Fermé lundi et mardi.
        self.assertEqual(jours["Quatre jours par semaine"],
                         ["2026-10-02", "2026-10-03", "2026-10-04", "2026-10-07", "2026-10-08 fin"])
        # Un lieu sans jours relevés garde tous ses jours.
        self.assertEqual(jours["Ailleurs"], ["2026-10-05", "2026-10-06 fin"])

    def test_les_lundis_des_vacances_et_les_jours_feries(self):
        jours = {j[:10] for j in self.releve["jours"]["Fêtes"]}
        self.assertLessEqual({"2026-12-21", "2026-12-28"}, jours)       # lundis de vacances
        self.assertEqual(jours & {"2026-12-25", "2027-01-01", "2027-01-04"}, set())
        self.assertEqual(len(jours), 17 - 3)

    def test_ce_soir_ne_compte_pas_les_expositions(self):
        self.assertEqual(self.releve["bandeau"],
                         ["1", "ce soir · jeudi 1 octobre + 1 expo", "1"])
        self.assertEqual(self.releve["rubans"],
                         [["1 ce soir", "1 expo aujourd’hui"], "ce soir ▸ Une soirée"])

    def test_l_etoile_d_une_exposition_passe_la_nuit(self):
        self.assertTrue(self.releve["cle_demain"])
        self.assertEqual(self.releve["favoris"],
                         ["Le Sucre|Une soirée|2026-10-01", "Musée des Beaux-Arts|Peintures|2026-10-06"])


class PageAilleurs(unittest.TestCase):
    """A-16 : « aujourd'hui » est le jour de Paris, où que soit le
    téléphone. À Honolulu, à 10 h à Paris le 1er octobre, il est 22 h le 30
    septembre : la page doit montrer le même programme qu'à Paris."""

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True, scenarios="tout",
            fuseau="Pacific/Honolulu")

    def test_le_programme_est_celui_de_paris(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))
        if self.releve.get("fuseau") != "Pacific/Honolulu":
            self.skipTest("le navigateur garde le fuseau du système (%s)" % self.releve.get("fuseau"))
        attendu = lire_gz("page_reference.json.gz")
        self.assertEqual(self.releve["pastilles"], attendu["pastilles"])
        self.assertEqual(self.releve["scenarios"]["tout"], attendu["scenarios"]["tout"])


class PageSansNouveau(unittest.TestCase):
    """Le repère « nouveau » (nouveauté n° 4) est retiré, en novembre 2026 :
    plus aucune carte ne le porte, et ce qu'il gardait sur le téléphone est
    effacé à l'ouverture."""

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True, scenarios="nouveau")

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))

    def test_plus_de_repere_et_la_memoire_est_effacee(self):
        self.assertEqual(self.releve["nouveau"], [True, 0, None, None])
        self.assertEqual(self.releve["erreurs_fin"], [])


class PageCarte(unittest.TestCase):
    """La vue carte (nouveauté n° 6) : les lieux d'une journée sur un plan,
    chacun avec son nombre d'événements, et exactement ceux de la liste ;
    sa fiche, ses gestes, la barre des jours, et le lien qui la rouvre."""

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True, scenarios="carte")

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))
        self.c = self.releve["carte"]

    def test_sans_erreur(self):
        self.assertEqual(self.releve["erreurs_premier_passage"], [])
        self.assertEqual(self.releve["erreurs_fin"], [])

    def test_l_interrupteur_et_l_adresse(self):
        self.assertEqual(self.c["adresse"], "?vue=carte")
        self.assertEqual(self.c["interrupteur"], ["false", "true"])
        self.assertEqual(self.c["journees"], 0)
        self.assertTrue(self.c["apres_effacer"])
        self.assertEqual(self.c["retour"], ["", True, 0, False])

    def test_les_evenements_du_soir_sont_ceux_de_la_liste(self):
        # Pastilles et « pas sur la carte » comptent, à eux tous, les
        # événements de la journée affichée par la liste.
        n = self.c["compte_de_la_liste"]
        self.assertGreater(n, 10)
        self.assertEqual(self.c["total"], n)
        self.assertEqual(self.c["titre"], "ce soir · jeudi 1 octobre")
        self.assertRegex(self.c["compte"], r"^%d événements · [0-9]+ lieux$" % n)
        self.assertGreater(self.c["pastilles"], 5)

    def test_le_plan_cadre_les_lieux_et_les_noms_ne_se_chevauchent_pas(self):
        self.assertTrue(self.c["dans_le_cadre"])
        self.assertGreater(self.c["noms"], 3)
        self.assertTrue(self.c["sans_chevauchement"])

    def test_les_tuiles_d_openstreetmap_couvrent_le_cadre(self):
        self.assertEqual(self.c["tuiles"], [True, True, True])
        # La projection de Mercator, refaite ici : la place Bellecour au
        # zoom 12 tombe dans la tuile 2102 / 1461.
        lat, lon, n = 45.7578, 4.832, 256 * 2 ** 12
        s = math.sin(math.radians(lat))
        attendu = [math.floor((lon + 180) / 360 * n),
                   math.floor((0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n)]
        self.assertEqual(self.c["projection"], attendu)
        self.assertEqual([attendu[0] // 256, attendu[1] // 256], [2102, 1461])

    def test_la_fiche_d_un_lieu(self):
        self.assertEqual(self.c["fiche"], [True] * 8)
        self.assertEqual(self.c["apres_echap"], [True, True, False])

    def test_les_gestes(self):
        self.assertEqual(self.c["boutons_de_zoom"], [1, 0])
        sans_ctrl, avec_ctrl, ecart = self.c["molette"]
        self.assertEqual((sans_ctrl, avec_ctrl), (0, 1))
        self.assertLessEqual(ecart, 1)
        self.assertEqual(self.c["glisse"], [[0, 0], [60, 30]])
        self.assertTrue(self.c["clavier_apres_glisse"])
        self.assertEqual(self.c["fleche"], 80)
        self.assertIsNotNone(self.c["groupe"])
        self.assertEqual(self.c["groupe"], [2, True])

    def test_le_zoom_est_fluide(self):
        # Ctrl + molette et deux doigts : le plan suit le geste, agrandi tel
        # quel, puis est reconstruit ; le fondu d'un bouton aussi.
        self.assertEqual(self.c["molette_en_continu"], [[True, True], False])
        pendant, apres = self.c["pince"]
        self.assertEqual(pendant, [True] * 5)
        self.assertEqual(apres, [1, 400, 200, False])
        self.assertEqual(self.c["fondu"], [[True, True], 1, False])
        self.assertEqual(self.c["ancien_fond"], [2, 1])

    def test_une_famille_choisie_sur_le_plan(self):
        # Depuis le 25/11/2026, toucher une famille la CHOISIT (pastille
        # pressée) : les lieux des autres s'en vont, et reviennent quand on
        # la retire.
        self.assertEqual(self.c["famille"], ["true", True, True])

    def test_la_barre_des_jours_et_les_fleches(self):
        self.assertEqual(self.c["pastille"], ["samedi 3 octobre", "?vue=carte&jour=2026-10-03",
                                              ["2026-10-03"]])
        self.assertEqual(self.c["suivant"], "dimanche 4 octobre")
        # Le jour choisi en vert acide plein, aujourd'hui en vert à 9 % :
        # style « signal » (25/11/2026 ; avant, le crème et le hâle).
        self.assertEqual(self.c["couleurs_des_jours"], ["rgb(200, 255, 58)", "rgba(200, 255, 58, 0.09)"])
        self.assertEqual(self.c["precedent"], "samedi 3 octobre")

    def test_un_lien_rouvre_la_carte_du_jour(self):
        self.assertEqual(self.releve["carte_par_lien"],
                         {"adresse": "?vue=carte&jour=2026-10-03", "titre": "samedi 3 octobre",
                          "journees": 0, "interrupteur": ["false", "true"]})


class PageHorsLigne(unittest.TestCase):
    """L'application installée s'ouvre sans réseau : la page, ses polices
    et le dernier programme viennent du téléphone, et l'affichage est le
    même qu'en ligne, carte pour carte."""

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True, scenarios="hors_ligne",
            delai=120)

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))

    def test_le_programme_s_affiche_sans_reseau(self):
        self.assertEqual(self.releve["hors_ligne"], {"servie_par_le_telephone": True})
        self.assertEqual(self.releve["erreurs_fin"], [])
        attendu = lire_gz("page_reference.json.gz")
        self.assertEqual(self.releve["evenements"], attendu["evenements"])
        self.assertEqual(self.releve["scenarios"]["tout"], attendu["scenarios"]["tout"])


def verifier_famille_au_milieu(cas, suivi):
    """BUG-8 : une famille éteinte ou rallumée dans la barre d'une journée,
    au milieu de la page, laisse le visiteur sur CETTE journée. Le haut de
    la journée, avant → après, dans les trois positions du pilote."""
    # À un pixel près : une journée peut commencer entre deux pixels, et le
    # défilement, lui, avance de pixel en pixel.
    (a1, p1), (a2, p2), (a3, p3) = suivi
    cas.assertAlmostEqual(a1, 8, delta=1)   # barre à sa place…
    cas.assertAlmostEqual(p1, a1, delta=1)  # … rien ne bouge
    cas.assertLess(a2, 0)                   # barre collée, visiteur dans la journée :
    cas.assertAlmostEqual(p2, 8, delta=1)   # la journée revient à son début
    cas.assertGreater(a3, 8)                # la veille à l'écran au-dessus :
    cas.assertAlmostEqual(p3, a3, delta=1)  # la journée ne bouge pas


class PastillesAvecFondus(unittest.TestCase):
    """BUG-7 : avec les fondus, la pastille d'un jour proche fait défiler la
    page en douceur, celle d'un jour lointain la fait sauter, par-dessus des
    journées jamais affichées. Dans les deux cas, la page doit s'arrêter sur
    SA journée - le défilement en douceur s'arrêtait quelques jours plus
    tôt."""

    @classmethod
    def setUpClass(cls):
        evenements, lieux = donnees_figees()
        cls.releve, cls.probleme = navigateur.releve_ou_probleme(
            evenements=evenements, lieux=lieux, date_figee=True,
            scenarios="pastilles_fondues", animations=True)

    def setUp(self):
        navigateur.sauter_si_indisponible(self, self.probleme)
        self.assertNotIn("echec", self.releve, self.releve.get("echec"))

    def test_la_pastille_amene_au_bon_jour_meme_en_douceur(self):
        # Le 1er octobre, proche : en douceur ; le 7 et le 14, lointains :
        # d'un saut. 8 px : la marge de la journée.
        self.assertEqual(self.releve["pastilles_suivies"],
                         [["day-2026-10-01", 8], ["day-2026-10-07", 8],
                          ["day-2026-10-14", 8]])
        self.assertEqual(self.releve["erreurs_fin"], [])

    def test_une_famille_eteinte_au_milieu_garde_sa_journee(self):
        verifier_famille_au_milieu(self, self.releve["familles_suivies"])


class BancDEssai(unittest.TestCase):
    """Audit A-26 : quand le navigateur ne rend rien, qui est en cause ?

    Avant, les tests de page étaient alors sautés, sur GitHub aussi, avec
    un simple avertissement : la publication partait sans contrôle de la
    page. Désormais la page a un nouvel essai, puis le navigateur joue une
    page témoin : s'il la rend, c'est la page du site qui ne rend rien, et
    c'est un échec ; s'il ne la rend pas, c'est la machine, et sur GitHub
    c'est un échec aussi."""

    def test_le_navigateur_rend_la_page_temoin(self):
        navigateur.sauter_si_indisponible(self, None)
        self.assertTrue(navigateur.temoin())

    def releve(self, rendus, temoin):
        """releve_ou_probleme quand jouer() rend, l'un après l'autre,
        `rendus` (une exception : rien de rendu)."""
        def jouer(**_options):
            r = rendus.pop(0)
            if isinstance(r, Exception):
                raise r
            return r
        with mock.patch.object(navigateur, "trouver", return_value="chrome"), \
                mock.patch.object(navigateur, "jouer", side_effect=jouer) as joue, \
                mock.patch.object(navigateur, "temoin", return_value=temoin) as temoigne:
            resultat = navigateur.releve_ou_probleme(scenarios="tous")
        return resultat, joue.call_count, temoigne.call_count

    def test_la_page_a_droit_a_un_nouvel_essai(self):
        (releve, probleme), joues, temoins = self.releve(
            [RuntimeError("le navigateur a calé"), {"evenements": 3}], temoin=True)
        self.assertEqual((releve, probleme, joues, temoins), ({"evenements": 3}, None, 2, 0))

    def test_une_page_muette_quand_le_temoin_passe_est_un_echec(self):
        (releve, probleme), joues, temoins = self.releve(
            [RuntimeError("aucun relevé"), RuntimeError("aucun relevé")], temoin=True)
        self.assertIsNone(probleme)
        self.assertIn("la page n'a rien rendu en deux essais", releve["echec"])
        self.assertEqual((joues, temoins), (2, 1))

    def test_sans_temoin_c_est_la_machine(self):
        (releve, probleme), _, temoins = self.releve(
            [OSError("navigateur introuvable"), OSError("navigateur introuvable")],
            temoin=False)
        self.assertIsNone(releve)
        self.assertIn("pas même la page témoin", probleme)
        self.assertEqual(temoins, 1)

    def verdict(self, sur_github: bool, probleme, navigateur_trouve="chrome") -> str:
        """« échec », « saut » ou « rien » : ce que fait sauter_si_indisponible."""
        cas = unittest.TestCase()
        with mock.patch.object(navigateur, "trouver", return_value=navigateur_trouve), \
                mock.patch.dict(os.environ, {"GITHUB_ACTIONS": "true" if sur_github else ""}):
            try:
                navigateur.sauter_si_indisponible(cas, probleme)
            except unittest.SkipTest:
                return "saut"
            except cas.failureException as e:
                self.assertIn("navigateur indisponible sur GitHub", str(e))
                return "échec"
        return "rien"

    def test_sur_github_la_machine_en_defaut_fait_echouer(self):
        self.assertEqual(self.verdict(True, "pas même la page témoin"), "échec")
        self.assertEqual(self.verdict(True, None, navigateur_trouve=None), "échec")
        self.assertEqual(self.verdict(False, "pas même la page témoin"), "saut")
        self.assertEqual(self.verdict(False, None, navigateur_trouve=None), "saut")
        self.assertEqual(self.verdict(True, None), "rien")


if __name__ == "__main__":
    unittest.main()
