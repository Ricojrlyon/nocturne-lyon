"""Les garde-fous d'aggregate.main(), rejoués en entier sur de fausses
collectes : reprise d'une salle ou d'un agrégateur tombé (BUG-1), contrôle
du volume total (BUG-2), échec complet. Tout s'écrit dans un dossier
temporaire, à une date figée."""
import copy
import json
import os
import re
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import aggregate
from tests.outils import RACINE, atelier, evenement

J = date(2026, 10, 1)
SALLES = ["Le Sucre", "HEAT", "La Commune", "TNG", "Célestins"]


def programme(salle, n=30, debut=1):
    return [evenement(salle, "Soirée %s n°%d" % (salle, i), J + timedelta(days=debut + i % 50),
                      url="https://%s.exemple.org/e/%d" % (salle.lower().replace(" ", ""), i))
            for i in range(n)]


DIRECT = {s: programme(s) for s in SALLES}
# SUIVI-2 : une petite salle, sous le plancher du garde-fou (10 événements),
# et un collecteur qui joue dans deux gymnases.
PETITE = "Le Petit Salon"
PROG_PETITE = programme(PETITE, n=5)
HAND = "Handball national lyonnais"
GYMNASES = ["Gymnase Matthias Favier", "Salle des Gratte-Ciel"]
PROG_HAND = [evenement(GYMNASES[i % 2], "Match HNL n°%d" % i, J + timedelta(days=3 + 7 * i),
                       url="https://handball.exemple.org/m/%d" % i) for i in range(5)]
PB = [evenement("Salle PB %d" % (i % 12), "Spectacle PB %d" % i, J + timedelta(days=1 + i % 50),
                url="https://www.petit-bulletin.fr/agenda-%d" % i) for i in range(60)]
VM = [evenement("Lieu VM %d" % (i % 6), "Concert VM %d" % i, J + timedelta(days=1 + i % 50),
                url="https://agenda.villemorte.fr/event/%d" % i) for i in range(30)]
VEILLE = [e for s in SALLES for e in DIRECT[s]] + PB + VM


def copies(evs):
    return lambda: [copy.copy(e) for e in evs]


def panne():
    raise RuntimeError("502 Proxy Error")


def normales(**remplace):
    return [(s, remplace.get(s, copies(DIRECT[s]))) for s in SALLES]


def agregateurs(pb=None, vm=None):
    return [("Petit Bulletin", pb or copies(PB), 60), ("Ville Morte", vm or copies(VM), 50)]


def compte(fil, hote):
    return sum(1 for e in fil["events"] if hote in e["url"])


class GardeFous(unittest.TestCase):

    def test_jour_normal(self):
        with atelier(J) as a:
            a.veille(VEILLE)
            self.assertEqual(a.lancer(normales(), agregateurs()), 0)
            fil = a.publie()
        self.assertEqual(len(fil["events"]), len(VEILLE))
        self.assertNotIn("reprises", fil)

    def sources(self, salles, agendas, **veille):
        with atelier(J) as a:
            a.veille(VEILLE, **veille)
            self.assertEqual(a.lancer(salles, agendas), 0)
            return a.publie()["sources"]

    def test_le_fil_dit_combien_de_sources_ont_repondu(self):
        # Le pied de page affiche ce nombre (BUG-9). Il disait « 37 sources »
        # après sept jours sans le Petit Bulletin : une source tombée, ou
        # reprise de la veille, ne compte plus - 5 salles et 2 agendas ici.
        toutes = len(SALLES) + 2
        self.assertEqual(self.sources(normales(), agregateurs()), toutes)
        for salles in (normales(HEAT=panne), normales(HEAT=lambda: []),
                       normales(HEAT=copies(DIRECT["HEAT"][:2]))):
            self.assertEqual(self.sources(salles, agregateurs()), toutes - 1)
        for pb in (panne, lambda: [], copies(PB[:3])):
            self.assertEqual(self.sources(normales(), agregateurs(pb=pb)), toutes - 1)

    def test_une_salle_sans_rien_a_annoncer_a_repondu(self):
        # HEAT en pause : son agenda est vide, et la veille ne l'attendait
        # plus. Ce n'est pas une panne.
        salles = normales() + [("Le Repos", lambda: [])]
        self.assertEqual(self.sources(salles, agregateurs(), lieux={"Le Repos": []}),
                         len(SALLES) + 3)

    def test_un_agenda_qui_ne_rend_rien_est_en_echec(self):
        # M1.3 : le Petit Bulletin a rendu zéro sept jours durant, « ok ».
        with atelier(J) as a:
            a.veille(VEILLE)
            self.assertEqual(a.lancer(normales(), agregateurs(pb=lambda: [])), 0)
            fil, journal = a.publie(), a.journal.getvalue()
        self.assertEqual(compte(fil, "petit-bulletin"), len(PB))
        self.assertIn("[source en échec] Petit Bulletin - RuntimeError: aucun événement lu",
                      journal)

    def pieces(self, *seances, titre="Coup fatal", url="https://www.petit-bulletin.fr/agenda-9"):
        return [evenement("Célestins", titre, J + timedelta(days=j), heure=h, url=url)
                for j, h in seances]

    def test_les_dates_de_la_salle_font_foi(self):
        # Le Petit Bulletin annonçait « Coup fatal » à 16 h et à 20 h tous
        # les jours, le 25 décembre compris ; le théâtre, à 20 h du 26 au 31.
        salle = self.pieces((2, "20:00"), (3, "20:00"), titre="COUP FATAL",
                            url="https://celestins.exemple.org/coup-fatal")
        pb = self.pieces(*[(j, h) for j in (1, 2, 3) for h in ("16:00", "20:00")])
        autres = [
            # La salle ne dit pas l'heure : celle de l'agenda la complète.
            *self.pieces((4, "15:00"), titre="Sellig", url="https://www.petit-bulletin.fr/agenda-10"),
            # Un écart d'heure sur la même séance : la salle gagne, une carte.
            *self.pieces((5, "20:30"), titre="Antichambre", url="https://www.petit-bulletin.fr/agenda-11"),
            # La salle ne publie pas ce spectacle : il reste.
            *self.pieces((6, "10:30"), titre="Riquiquis", url="https://www.petit-bulletin.fr/agenda-12")]
        directs = [
            *self.pieces((4, None), titre="Sellig", url="https://celestins.exemple.org/sellig"),
            *self.pieces((5, "20:00"), titre="Antichambre", url="https://celestins.exemple.org/anti")]

        def lues(celestins, veille):
            with atelier(J) as a:
                a.veille(veille)
                self.assertEqual(a.lancer(normales(**{"Célestins": celestins}),
                                          agregateurs(pb=copies(PB + pb + autres))), 0)
                return sorted((e["title"], e["date_start"][-2:], e.get("time"))
                              for e in a.publie()["events"]
                              if e["venue"].startswith("Célestins") and "n°" not in e["title"])
        programme_ = DIRECT["Célestins"] + salle + directs
        attendu = [("Antichambre", "06", "20:00"), ("COUP FATAL", "03", "20:00"),
                   ("COUP FATAL", "04", "20:00"), ("Riquiquis", "07", "10:30"),
                   ("Sellig", "05", "15:00")]
        self.assertEqual(lues(copies(programme_), VEILLE), attendu)
        # De même quand la salle est en panne, et reprise de la veille.
        self.assertEqual(lues(panne, VEILLE + salle + directs), attendu)

    def test_salle_tombee_reprise_de_la_veille(self):
        with atelier(J) as a:
            a.veille(VEILLE)
            self.assertEqual(a.lancer(normales(HEAT=lambda: []), agregateurs()), 0)
            fil = a.publie()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == "HEAT"), 30)
        self.assertEqual(fil["reprises"], {"HEAT": J.isoformat()})

    def test_salle_reprise_sans_les_plages_de_l_agregateur(self):
        # BUG-21. HEAT ne répond pas : ses événements de la veille sont
        # repris, et la plage que le Petit Bulletin publie sur HEAT ne doit
        # pas s'afficher chaque soir à côté d'eux, ni leur céder son affiche.
        # La plage d'un lieu que nul collecteur ne lit, elle, reste.
        seance = evenement("HEAT", "Un grand cri d'amour", J + timedelta(days=5),
                           url="https://heat.exemple.org/e/cri")
        plage = evenement("HEAT", "Un grand cri d'amour", J + timedelta(days=1),
                          fin=J + timedelta(days=88), image="https://pb.exemple.org/affiche.jpg",
                          url="https://www.petit-bulletin.fr/agenda-302802")
        ailleurs = evenement("Salle PB 3", "Festival au long cours", J + timedelta(days=1),
                             fin=J + timedelta(days=40),
                             url="https://www.petit-bulletin.fr/agenda-302803")
        with atelier(J) as a:
            a.veille(VEILLE + [seance])
            self.assertEqual(a.lancer(normales(HEAT=lambda: []),
                                      agregateurs(pb=copies(PB + [plage, ailleurs]))), 0)
            fil = a.publie()
            journal = a.journal.getvalue()
        par_url = {e["url"]: e for e in fil["events"]}
        self.assertNotIn(plage.url, par_url)
        self.assertIn(ailleurs.url, par_url)
        self.assertIsNone(par_url[seance.url].get("image"))
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == "HEAT"), 31)
        self.assertIn("1 plage(s) d'agrégateur écartée(s) sur une salle reprise", journal)

    def test_salle_non_reprise_garde_la_plage_de_l_agregateur(self):
        # Publication forcée : la perte est réelle, rien n'est repris, et la
        # plage de l'agrégateur est tout ce qui reste de la salle.
        plage = evenement("HEAT", "Un grand cri d'amour", J + timedelta(days=1),
                          fin=J + timedelta(days=88),
                          url="https://www.petit-bulletin.fr/agenda-302802")
        with atelier(J) as a:
            a.veille(VEILLE)
            self.assertEqual(a.lancer(normales(HEAT=lambda: []),
                                      agregateurs(pb=copies(PB + [plage])), forcer=True), 0)
            fil = a.publie()
        self.assertEqual([e["url"] for e in fil["events"] if e["venue"] == "HEAT"], [plage.url])

    def test_salle_tombee_depuis_sept_jours_n_est_plus_reprise(self):
        with atelier(J) as a:
            a.veille(VEILLE, reprises={"HEAT": (J - timedelta(days=7)).isoformat()})
            a.lancer(normales(HEAT=lambda: []), agregateurs())
            fil = a.publie()
            journal = a.journal.getvalue()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == "HEAT"), 0)
        self.assertIn("PLUS reprise", journal)

    def test_agregateur_tombe_repris_de_la_veille(self):
        with atelier(J) as a:
            a.veille(VEILLE)
            self.assertEqual(a.lancer(normales(), agregateurs(vm=panne)), 0)
            fil = a.publie()
        self.assertEqual(compte(fil, "villemorte"), 30)
        self.assertEqual(fil["reprises"], {"agrégateur:Ville Morte": J.isoformat()})

    def test_salle_et_agregateur_tombes_le_meme_jour(self):
        # Les deux garde-fous dans leur ordre : la salle d'abord (6b), puis
        # l'agrégateur, sur le fil qu'elle rend (6c). Chacun reprend les
        # siens ; le journal et les alertes suivent cet ordre.
        with atelier(J) as a:
            a.veille(VEILLE)
            self.assertEqual(a.lancer(normales(HEAT=lambda: []), agregateurs(vm=panne)), 0)
            fil = a.publie()
            journal = a.journal.getvalue()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == "HEAT"), 30)
        self.assertEqual(compte(fil, "villemorte"), 30)
        self.assertEqual(list(fil["reprises"].items()),
                         [("HEAT", J.isoformat()), ("agrégateur:Ville Morte", J.isoformat())])
        self.assertLess(journal.index("EFFONDREMENT : HEAT"),
                        journal.index("EFFONDREMENT d'agrégateur : Ville Morte"))

    def test_chaque_source_en_echec_est_signalee_en_tete_du_passage(self):
        # SUIVI-2 : une annotation GitHub par source qui lève, salle ou
        # agrégateur. Une grande salle reste reprise par l'effondrement.
        with atelier(J) as a:
            a.veille(VEILLE)
            a.lancer(normales(HEAT=panne), agregateurs(vm=panne), github=True)
            journal = a.journal.getvalue()
        for nom in ("HEAT", "Ville Morte"):
            self.assertIn("::warning title=source en échec::[source en échec] %s - "
                          "RuntimeError: 502 Proxy Error" % nom, journal)
        self.assertIn("EFFONDREMENT : HEAT", journal)
        self.assertNotIn("PANNE", journal)

    def test_petite_salle_dont_le_collecteur_leve_reprise_de_la_veille(self):
        # Au premier passage, sans trace des lieux des collecteurs, le lieu
        # d'un collecteur est son nom.
        with atelier(J) as a:
            a.veille(VEILLE + PROG_PETITE)
            self.assertEqual(a.lancer(normales() + [(PETITE, panne)], agregateurs()), 0)
            fil = a.publie()
            journal = a.journal.getvalue()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == PETITE), 5)
        self.assertEqual(fil["reprises"], {PETITE: J.isoformat()})
        self.assertIn("PANNE : Le Petit Salon 5→0, 5 repris", journal)
        self.assertNotIn("EFFONDREMENT", journal)

    def test_petite_salle_qui_rend_moins_de_dates_n_est_pas_reprise(self):
        with atelier(J) as a:
            a.veille(VEILLE + PROG_PETITE)
            a.lancer(normales() + [(PETITE, copies(PROG_PETITE[:1]))], agregateurs())
            fil = a.publie()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == PETITE), 1)
        self.assertNotIn("reprises", fil)

    def test_petite_salle_qui_ne_rend_plus_rien_reprise_de_la_veille(self):
        # BUG-25 : la page du Petit Salon s'affichait vide, sans erreur, et
        # ses soirées quittaient le site sans alerte. Rien n'est pas
        # « moins » : ses dates d'hier étaient encore à venir.
        with atelier(J) as a:
            a.veille(VEILLE + PROG_PETITE, lieux={PETITE: [PETITE]})
            a.lancer(normales() + [(PETITE, copies([]))], agregateurs(), github=True)
            fil = a.publie()
            journal = a.journal.getvalue()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == PETITE), 5)
        self.assertEqual(fil["reprises"], {PETITE: J.isoformat()})
        self.assertIn("::warning title=petite salle reprise du fil précédent::"
                      "[garde-fou] PANNE : Le Petit Salon 5→0, 5 repris", journal)
        # La trace d'hier est gardée, pour le lendemain.
        self.assertEqual(fil["lieux_des_collecteurs"][PETITE], [PETITE])

    def test_une_plage_a_l_envers_est_redressee_et_publiee(self):
        # Le 25 octobre 2026, une plage de La Rayonne lue le lendemain de
        # son premier jour avait son début en 2027 et sa fin en 2026 : le
        # contrôle du fil refusait de publier, et le site restait à la
        # veille. Elle est redressée avant ; une coquille de quelques jours
        # garde son début, comme une date unique. Les deux sont signalées.
        envers = [evenement("Le Sucre", "Day club", date(2027, 9, 30), fin=J),
                  evenement("Le Sucre", "Coquille", J + timedelta(days=4),
                            fin=J + timedelta(days=2))]
        with atelier(J) as a:
            a.veille(VEILLE)
            a.lancer(normales(**{"Le Sucre": copies(DIRECT["Le Sucre"] + envers)}),
                     agregateurs(), github=True)
            fil = a.publie()
            journal = a.journal.getvalue()
        dates = {e["title"]: (e["date_start"], e.get("date_end"))
                 for e in fil["events"] if e["venue"] == "Le Sucre"}
        self.assertEqual(dates["Day club"], ("2026-09-30", "2026-10-01"))
        self.assertEqual(dates["Coquille"], ("2026-10-05", None))
        self.assertIn("::warning title=plage à l'envers redressée::[plage à l'envers] "
                      "2 redressée(s) avant publication", journal)

    def test_la_soiree_du_jour_meme_est_encore_a_venir(self):
        # C'est elle que BUG-25 faisait disparaître : la soirée du soir.
        with atelier(J) as a:
            a.veille(VEILLE + programme(PETITE, n=1, debut=0), lieux={PETITE: [PETITE]})
            a.lancer(normales() + [(PETITE, copies([]))], agregateurs())
            fil = a.publie()
        self.assertEqual([e["date_start"] for e in fil["events"] if e["venue"] == PETITE],
                         [J.isoformat()])

    def test_petite_salle_sans_date_a_venir_qui_ne_rend_rien_n_est_pas_reprise(self):
        # Hier, il ne lui restait qu'une date, passée depuis : le silence du
        # collecteur est une vraie fin de programme.
        with atelier(J) as a:
            a.veille(VEILLE + programme(PETITE, n=1, debut=-1), lieux={PETITE: [PETITE]})
            a.lancer(normales() + [(PETITE, copies([]))], agregateurs())
            fil = a.publie()
            journal = a.journal.getvalue()
        self.assertNotIn("reprises", fil)
        self.assertNotIn("PANNE", journal)
        self.assertEqual(fil["lieux_des_collecteurs"][PETITE], [])

    def test_une_maintenance_annoncee_prolonge_la_reprise(self):
        # Décembre 2026 : la fédération de volley, fermée du 25 décembre à
        # « début 2027 ». Reprise au-delà de sept jours, jusqu'à la date
        # dite, comprise ; les autres salles gardent la règle des sept jours.
        depuis = (J - timedelta(days=20)).isoformat()
        for fin, reprise in ((J, True), (J - timedelta(days=1), False)):
            with atelier(J) as a, mock.patch.dict(
                    aggregate.REPRISES_PROLONGEES, {"HEAT": fin.isoformat()}, clear=True):
                a.veille(VEILLE, reprises={"HEAT": depuis, "TNG": depuis})
                a.lancer(normales(HEAT=panne, TNG=lambda: []), agregateurs())
                fil = a.publie()
            lieux = {e["venue"] for e in fil["events"]}
            self.assertEqual("HEAT" in lieux, reprise, fin)
            self.assertEqual(fil.get("reprises") or {}, {"HEAT": depuis} if reprise else {})
            self.assertNotIn("TNG", lieux)

    def test_les_reprises_prolongees_nomment_de_vraies_salles(self):
        # Un nom mal écrit ne prolongerait rien, en silence.
        lieux = json.loads((RACINE / "lieux.json").read_text(encoding="utf-8"))["lieux"]
        noms = {l["nom"] for l in lieux}
        for lieu, fin in aggregate.REPRISES_PROLONGEES.items():
            self.assertIn(lieu, noms)
            self.assertEqual(aggregate.canonical_venue_name(lieu), lieu)
            date.fromisoformat(fin)

    def test_petite_salle_en_panne_depuis_sept_jours_n_est_plus_reprise(self):
        with atelier(J) as a:
            a.veille(VEILLE + PROG_PETITE, reprises={PETITE: (J - timedelta(days=7)).isoformat()})
            a.lancer(normales() + [(PETITE, panne)], agregateurs())
            fil = a.publie()
            journal = a.journal.getvalue()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == PETITE), 0)
        self.assertIn("PLUS reprise", journal)

    def test_collecteur_a_deux_lieux_tombe_le_lendemain(self):
        # Le handball joue dans deux gymnases : c'est la trace de la veille,
        # « lieux_des_collecteurs », qui dit lesquels reprendre. Le
        # collecteur en échec la garde pour le surlendemain.
        with atelier(J) as a:
            a.veille(VEILLE)
            a.lancer(normales() + [(HAND, copies(PROG_HAND))], agregateurs())
            self.assertEqual(a.publie()["lieux_des_collecteurs"][HAND], GYMNASES)
            a.jour = J + timedelta(days=1)
            a.lancer(normales() + [(HAND, panne)], agregateurs())
            fil = a.publie()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] in GYMNASES), 5)
        self.assertEqual(fil["reprises"], {g: (J + timedelta(days=1)).isoformat()
                                           for g in GYMNASES})
        self.assertEqual(fil["lieux_des_collecteurs"][HAND], GYMNASES)

    def test_collecteur_qui_ne_rendait_rien_hier_ne_fait_rien_reprendre(self):
        # La trace dit qu'hier ce collecteur n'a rien rendu : les dates de
        # la salle venaient d'une autre source, et ne sont pas reprises.
        with atelier(J) as a:
            a.veille(VEILLE + PROG_PETITE, lieux={PETITE: []})
            a.lancer(normales() + [(PETITE, panne)], agregateurs())
            fil = a.publie()
        self.assertNotIn("reprises", fil)
        self.assertEqual(fil["lieux_des_collecteurs"][PETITE], [])

    def test_forcage_ne_reprend_pas_non_plus_la_petite_salle(self):
        with atelier(J) as a:
            a.veille(VEILLE + PROG_PETITE)
            self.assertEqual(a.lancer(normales() + [(PETITE, panne)], agregateurs(),
                                      forcer=True), 0)
            fil = a.publie()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == PETITE), 0)
        self.assertNotIn("reprises", fil)

    def test_repris_de_l_agregateur_et_publie_par_la_salle_une_seule_carte(self):
        soir = J + timedelta(days=7)
        vu_par_pb = evenement("Le Sucre", "Nuit Kompakt avec Superpitcher", soir,
                              heure="23:00", url="https://www.petit-bulletin.fr/agenda-9999")
        vu_par_la_salle = evenement("Le Sucre", "Nuit Kompakt avec Superpitcher", soir,
                                    heure="23:00", url="https://lesucre.exemple.org/kompakt")
        with atelier(J) as a:
            a.veille(VEILLE + [vu_par_pb])
            a.lancer(normales(**{"Le Sucre": copies(DIRECT["Le Sucre"] + [vu_par_la_salle])}),
                     agregateurs(pb=lambda: []))
            fil = a.publie()
        ce_soir = [e for e in fil["events"] if e["venue"] == "Le Sucre"
                   and e["date_start"] == soir.isoformat() and e.get("time") == "23:00"]
        self.assertEqual([e["url"] for e in ce_soir], [vu_par_la_salle.url])

    # BUG-36 : une exposition déjà ouverte commence, pour sa source,
    # aujourd'hui. La veille, elle commençait hier.
    @staticmethod
    def exposition(lieu, url, debut):
        return evenement(lieu, "Une exposition au long cours", debut, heure=None,
                         fin=J + timedelta(days=60), categorie="exposition", url=url)

    def test_salle_effondree_qui_rend_encore_son_exposition_une_seule_carte(self):
        # Le 5 octobre 2026, les Confluences n'ont rendu que leurs
        # expositions : la veille reprise, chacune s'est affichée deux fois.
        url = "https://heat.exemple.org/expo"
        hier = self.exposition("HEAT", url, J - timedelta(days=1))
        with atelier(J) as a:
            a.veille(VEILLE + [hier])
            a.lancer(normales(HEAT=copies([self.exposition("HEAT", url, J)])), agregateurs())
            fil = a.publie()
            journal = a.journal.getvalue()
        self.assertEqual([(e["date_start"], e.get("date_end")) for e in fil["events"]
                          if e["url"] == url], [(J.isoformat(), hier.date_end)])
        # Le reste de la salle est bien repris, sans la copie de la veille.
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == "HEAT"), 31)
        self.assertIn("HEAT 31→1, 30 repris", journal)

    def test_agregateur_effondre_qui_rend_encore_son_exposition_une_seule_carte(self):
        url = "https://www.petit-bulletin.fr/agenda-9998"
        hier = self.exposition("Galerie PB", url, J - timedelta(days=1))
        with atelier(J) as a:
            a.veille(VEILLE + [hier])
            a.lancer(normales(), agregateurs(
                pb=copies(PB[:9] + [self.exposition("Galerie PB", url, J)])))
            fil = a.publie()
        self.assertEqual([e["date_start"] for e in fil["events"] if e["url"] == url],
                         [J.isoformat()])
        self.assertEqual(compte(fil, "petit-bulletin"), 61)

    def test_seul_ce_que_la_salle_publie_encore_n_est_pas_repris(self):
        # Une page commune à plusieurs rendez-vous : une autre exposition au
        # même lien et à la même fin, une autre séance le même soir. Ni
        # l'une ni l'autre n'est rendue aujourd'hui : toutes deux reviennent.
        url, soir = "https://heat.exemple.org/agenda", J + timedelta(days=4)
        expo_a = self.exposition("HEAT", url, J - timedelta(days=1))
        expo_b = copy.copy(expo_a)
        expo_b.title = "Une autre exposition"
        seance_20h = evenement("HEAT", "Lecture", soir, heure="20:00", url=url)
        seance_15h = evenement("HEAT", "Lecture", soir, heure="15:00", url=url)
        with atelier(J) as a:
            a.veille(VEILLE + [expo_a, expo_b, seance_20h, seance_15h])
            a.lancer(normales(HEAT=copies([self.exposition("HEAT", url, J), seance_20h])),
                     agregateurs())
            fil = a.publie()
        self.assertEqual(sorted((e["title"], e["date_start"], e.get("time")) for e in fil["events"]
                                if e["url"] == url),
                         [("Lecture", soir.isoformat(), "15:00"),
                          ("Lecture", soir.isoformat(), "20:00"),
                          ("Une autre exposition", (J - timedelta(days=1)).isoformat(), None),
                          ("Une exposition au long cours", J.isoformat(), None)])

    def test_la_copie_d_un_agregateur_ne_remplace_pas_la_salle_reprise(self):
        # Le même spectacle, au même lieu, le même soir, mais publié par le
        # Petit Bulletin : ce n'est pas la SOURCE qui le publie encore. La
        # copie de la salle est reprise, et c'est elle qui l'emporte.
        soir = J + timedelta(days=7)
        de_la_salle = evenement("HEAT", "Nuit Kompakt", soir, heure="23:00",
                                url="https://heat.exemple.org/kompakt")
        vu_par_pb = evenement("HEAT", "Nuit Kompakt", soir, heure="23:00",
                              url="https://www.petit-bulletin.fr/agenda-9997")
        with atelier(J) as a:
            a.veille(VEILLE + [de_la_salle])
            a.lancer(normales(HEAT=lambda: []), agregateurs(pb=copies(PB + [vu_par_pb])))
            fil = a.publie()
        self.assertEqual([e["url"] for e in fil["events"] if e["title"] == "Nuit Kompakt"],
                         [de_la_salle.url])

    def test_salle_tombee_a_zero_garde_son_exposition(self):
        url = "https://heat.exemple.org/expo"
        hier = self.exposition("HEAT", url, J - timedelta(days=1))
        with atelier(J) as a:
            a.veille(VEILLE + [hier])
            a.lancer(normales(HEAT=lambda: []), agregateurs())
            fil = a.publie()
        self.assertEqual([e.get("date_end") for e in fil["events"] if e["url"] == url],
                         [hier.date_end])

    def test_baisse_generale_non_publiee(self):
        moitie = {s: copies(DIRECT[s][:18]) for s in SALLES}       # -40 % partout
        with atelier(J) as a:
            a.veille(VEILLE)
            avant = a.fichier.read_bytes()
            code = a.lancer(normales(**moitie), agregateurs(pb=copies(PB[:36]),
                                                             vm=copies(VM[:18])))
            self.assertEqual(code, 1)
            self.assertEqual(a.fichier.read_bytes(), avant)         # fichier intact

    def test_baisse_generale_publiee_quand_le_site_est_fige(self):
        moitie = {s: copies(DIRECT[s][:18]) for s in SALLES}
        with atelier(J) as a:
            a.veille(VEILLE, age_jours=5)
            code = a.lancer(normales(**moitie), agregateurs(pb=copies(PB[:36]),
                                                             vm=copies(VM[:18])))
            self.assertEqual(code, 0)
            self.assertEqual(len(a.publie()["events"]), 18 * 5 + 36 + 18)

    def test_forcage_publie_ce_qui_a_ete_scrappe(self):
        with atelier(J) as a:
            a.veille(VEILLE)
            code = a.lancer(normales(HEAT=lambda: []), agregateurs(vm=panne), forcer=True)
            fil = a.publie()
        self.assertEqual(code, 0)
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == "HEAT"), 0)
        self.assertNotIn("reprises", fil)

    def test_la_case_forcer_du_lancement_a_la_main_est_branchee(self):
        # OPT-1 : la case « Forcer la publication » de update.yml doit
        # allumer le réglage que lit aggregate.py, et lui seul.
        wf = (RACINE / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8")
        entree = wf.split("workflow_dispatch:", 1)[1].split("permissions:", 1)[0]
        self.assertIn("forcer:", entree)
        self.assertIn('description: "Forcer la publication', entree)
        self.assertIn("type: boolean", entree)
        self.assertIn("default: false", entree)
        self.assertEqual(wf.count("NOCTURNE_FORCER_ECRITURE: ${{ inputs.forcer && '1' || '' }}"), 1)

    def test_trois_passages_programmes_le_premier_arrive_travaille(self):
        # Audit A-25 : deux passages la nuit, 00:17 et 01:17 UTC (2 h 17 à
        # Paris l'été, l'hiver), et un rattrapage à 09:17 UTC. Le job
        # « creneau » laisse travailler le premier arrivé (passage.py,
        # essayé dans tests/test_passage.py) ; avant, un seul des deux de
        # la nuit en avait le droit, sans rattrapage.
        wf = (RACINE / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8")
        horaires = wf.split("schedule:", 1)[1].split("workflow_dispatch:", 1)[0]
        self.assertEqual(re.findall(r"cron: '([^']+)'", horaires),
                         ["17 0 * * *", "17 1 * * *", "17 9 * * *"])
        creneau = wf.split("\n  creneau:\n", 1)[1].split("\n  update:\n", 1)[0]
        self.assertIn("      lancer: ${{ steps.creneau.outputs.lancer }}\n", creneau)
        self.assertIn("      - id: creneau\n        env:\n"
                      "          EVENEMENT: ${{ github.event_name }}\n"
                      "        run: python3 passage.py creneau\n", creneau)
        self.assertNotIn(" date ", creneau)
        collecte = wf.split("\n  update:\n", 1)[1]
        self.assertIn("    needs: creneau\n    if: needs.creneau.outputs.lancer == 'oui'\n", collecte)

    def test_deux_passages_ne_se_chevauchent_pas(self):
        # Le second passage attend la fin du premier, puis repart de la
        # branche telle qu'elle est alors, fil du premier compris : le
        # créneau le lit pour décider, la collecte en repart.
        wf = (RACINE / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8")
        self.assertIn("\nconcurrency:\n  group: maj-du-fil\n  cancel-in-progress: false\n",
                      wf.split("jobs:", 1)[0])
        self.assertEqual(len(re.findall(r"- uses: actions/checkout@[0-9a-f]{40} # v[\d.]+\n"
                                        r"        with:\n          ref: \$\{\{ github\.ref \}\}\n",
                                        wf)), 2)

    def test_la_publication_reessaie_et_le_robot_l_emporte(self):
        # Audit A-27 : « git pull --rebase » puis « git push », sans nouvel
        # essai ; un envoi pendant le passage le faisait tomber au rouge.
        wf = (RACINE / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8")
        etape = wf.split("- name: Commit updated events.json\n", 1)[1].split("\n      - name:", 1)[0]
        self.assertIn("        env:\n          # Le droit d'écrire, pour cette étape seule "
                      "(voir le checkout).\n          JETON: ${{ github.token }}\n", etape)
        self.assertIn("            python passage.py publier\n", etape)
        self.assertNotIn("git push", etape)
        self.assertNotIn("git pull", etape)

    def test_le_droit_d_ecrire_ne_va_qu_a_la_publication(self):
        # Audit A-42 : le droit d'écrire était donné à tout le workflow, job
        # « creneau » compris, et le jeton restait rangé dans le dépôt, où
        # les tests et les paquets installés pouvaient le lire.
        wf = (RACINE / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8")
        self.assertIn("\npermissions:\n  contents: read\n", wf.split("jobs:", 1)[0])
        creneau = wf.split("\n  creneau:\n", 1)[1].split("\n  update:\n", 1)[0]
        self.assertNotIn("permissions:", creneau)
        self.assertNotIn("write", creneau)
        self.assertEqual(wf.count("contents: write"), 1)
        for nom in ("update.yml", "tests.yml", "tests_page.yml"):
            texte = (RACINE / ".github" / "workflows" / nom).read_text(encoding="utf-8")
            checkouts = re.findall(r"- uses: actions/checkout@.*\n(?:        .*\n)*", texte)
            self.assertTrue(checkouts, nom)
            for c in checkouts:
                self.assertIn("          persist-credentials: false\n", c, nom)
        # Le jeton n'arrive qu'à deux étapes : la publication et l'alerte.
        self.assertEqual(wf.count("${{ github.token }}"), 2)

    def test_le_systeme_et_les_paquets_sont_figes(self):
        # Audit A-42 : « ubuntu-latest » a changé de système le 4 novembre
        # 2026 sans prévenir, et six paquets sur huit n'étaient pas figés.
        for nom in ("update.yml", "tests.yml", "tests_page.yml"):
            texte = (RACINE / ".github" / "workflows" / nom).read_text(encoding="utf-8")
            systemes = re.findall(r"runs-on: (\S+)", texte)
            self.assertTrue(systemes, nom)
            self.assertEqual(set(systemes), {"ubuntu-26.04"}, nom)
            self.assertIn("run: pip install --require-hashes -r requirements.txt\n", texte)
        lignes = (RACINE / "requirements.txt").read_text(encoding="utf-8")
        paquets = re.findall(r"^([A-Za-z0-9_.-]+)==([\w.]+) \\\n((?:    --hash=sha256:[0-9a-f]{64}"
                             r"(?: \\)?\n)+)", lignes, re.M)
        self.assertEqual({p[0] for p in paquets},
                         {"requests", "beautifulsoup4", "soupsieve", "urllib3", "certifi",
                          "charset-normalizer", "idna", "typing-extensions"})
        sans_commentaires = [l for l in lignes.splitlines() if l and not l.startswith("#")]
        self.assertEqual(len(sans_commentaires),
                         len(paquets) + sum(p[2].count("--hash") for p in paquets))

    def test_les_briques_github_sont_designees_par_leur_empreinte(self):
        # Audit n° 16 : une étiquette comme « v7 » peut être déplacée vers
        # un autre code, une empreinte non. Chaque « uses: » porte donc les
        # 40 signes de l'empreinte, et sa version en commentaire, pour qui
        # la relit ou la met à jour.
        briques = []
        for wf in sorted((RACINE / ".github" / "workflows").glob("*.y*ml")):
            briques += re.findall(r"^\s*(?:- )?uses:\s*(\S+)(.*)$",
                                  wf.read_text(encoding="utf-8"), re.M)
        self.assertGreaterEqual(len(briques), 2)
        for brique, reste in briques:
            self.assertRegex(brique, r"^[\w.-]+/[\w.-]+@[0-9a-f]{40}$")
            self.assertRegex(reste, r"^ # v\d+\.\d+\.\d+$", brique)

    def test_une_date_illisible_est_ecartee_sans_bloquer_le_passage(self):
        # Audit A-11 : « 2026-10-5 » faisait planter tout le passage à
        # l'étape 2.6. L'événement est écarté avec une alerte ; une heure
        # fausse est seulement effacée.
        illisibles = [evenement("Le Sucre", "Mal datée", J + timedelta(days=4)),
                      evenement("Le Sucre", "Heure fausse", J + timedelta(days=5), heure="24:00")]
        illisibles[0].date_start, illisibles[0].date_end = "2026-10-5", "2026-10-12"
        with atelier(J) as a:
            a.veille(VEILLE)
            code = a.lancer(normales(**{"Le Sucre": copies(DIRECT["Le Sucre"] + illisibles)}),
                            agregateurs(), github=True)
            fil = a.publie()
            journal = a.journal.getvalue()
        self.assertEqual(code, 0)
        titres = {e["title"]: e for e in fil["events"]}
        self.assertNotIn("Mal datée", titres)
        self.assertIsNone(titres["Heure fausse"].get("time"))
        self.assertIn("::warning title=date illisible écartée::[date illisible] 1 événement(s) "
                      "écarté(s) :%0ALe Sucre - Mal datée : '2026-10-5' → '2026-10-12'", journal)

    def test_l_horizon_de_180_jours_vaut_pour_toutes_les_sources(self):
        # Audit A-04 : la Halle, la Bourse et les agrégateurs publiaient
        # jusqu'en 2028 ; une date d'hier poussée d'un an passait au travers.
        loin = [evenement("Le Sucre", "Dans 180 jours", J + timedelta(days=180)),
                evenement("Le Sucre", "Dans 181 jours", J + timedelta(days=181)),
                evenement("Le Sucre", "Hier, un an plus tard", J + timedelta(days=364))]
        pb_loin = [evenement("Salle PB 1", "Agrégateur lointain", J + timedelta(days=200),
                             url="https://www.petit-bulletin.fr/agenda-loin")]
        with atelier(J) as a:
            a.veille(VEILLE)
            a.lancer(normales(**{"Le Sucre": copies(DIRECT["Le Sucre"] + loin)}),
                     agregateurs(pb=copies(PB + pb_loin)))
            titres = {e["title"] for e in a.publie()["events"]}
        self.assertIn("Dans 180 jours", titres)
        for titre in ("Dans 181 jours", "Hier, un an plus tard", "Agrégateur lointain"):
            self.assertNotIn(titre, titres)

    def test_l_etat_des_sources_pour_l_alerte(self):
        # Audit A-02 : chaque passage écrit, là où NOCTURNE_ETAT l'indique,
        # l'état de ses sources ; alertes.py en tire les issues des salles
        # en panne. Sources en échec et leurs lieux, reprises et abandons.
        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / "etat.json"
            with mock.patch.dict(os.environ, {"NOCTURNE_ETAT": str(chemin)}):
                with atelier(J) as a:
                    a.veille(VEILLE, reprises={"TNG": (J - timedelta(days=7)).isoformat()})
                    a.lancer(normales(HEAT=panne, TNG=lambda: []), agregateurs())
            e = json.loads(chemin.read_text(encoding="utf-8"))
        self.assertEqual(e["date"], J.isoformat())
        self.assertEqual(e["en_echec"]["HEAT"], {"raison": "RuntimeError: 502 Proxy Error",
                                                 "lieux": ["HEAT"]})
        self.assertEqual(e["reprises"], {"HEAT": J.isoformat()})
        self.assertEqual(e["abandons"], [["TNG", (J - timedelta(days=7)).isoformat(), 7]])
        self.assertIn(["Le Sucre", 30, None], e["rapport"])

    def test_sans_nocturne_etat_rien_n_est_ecrit(self):
        with atelier(J) as a:
            a.veille(VEILLE)
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop("NOCTURNE_ETAT", None)
                a.lancer(normales(HEAT=panne), agregateurs())
            self.assertEqual(sorted(p.name for p in a.dossier.iterdir()), ["events.json"])

    def test_l_alerte_et_les_tests_sont_branches_dans_les_workflows(self):
        # A-02 : l'alerte tourne après la collecte, même si le contrôle a
        # échoué, avec le droit de tenir les issues. A-03 : les deux suites
        # tournent à chaque envoi de code, pas à chaque envoi du robot.
        wf = (RACINE / ".github" / "workflows" / "update.yml").read_text(encoding="utf-8")
        collecte = wf.split("\n  update:\n", 1)[1]
        self.assertIn("    permissions:\n      contents: write\n      issues: write\n", collecte)
        self.assertIn("        id: collecte\n        run: python aggregate.py\n", collecte)
        alerte = collecte.split("- name: Alerte des salles en panne\n", 1)[1]
        self.assertIn("if: always() && steps.collecte.outcome != 'skipped'", alerte)
        self.assertIn("run: python alertes.py", alerte)
        self.assertEqual(wf.count("NOCTURNE_ETAT: ${{ runner.temp }}/etat_des_sources.json"), 2)
        tests = (RACINE / ".github" / "workflows" / "tests.yml").read_text(encoding="utf-8")
        declencheurs = tests.split("on:", 1)[1].split("permissions:", 1)[0]
        self.assertIn("push:\n    branches: [main]", declencheurs)
        for fichier in ("events.json", "venue_arrondissements.json", "detail_times.json"):
            self.assertIn("      - %s\n" % fichier, declencheurs)
        self.assertIn("python -m unittest discover -s tests -t . -v", tests)
        self.assertIn("python -m unittest tests.verif_fil tests.verif_page -v", tests)
        self.assertIn("permissions:\n  contents: read\n", tests)

    def test_les_tests_de_la_page_tournent_quand_elle_change(self):
        # M5.3 : cinq minutes chaque nuit pour une page qui n'avait pas
        # changé. Un fichier inconnu de la liste les lance ; la dernière
        # ligne qui correspond l'emporte, comme sur GitHub.
        dossier = RACINE / ".github" / "workflows"
        page = (dossier / "tests_page.yml").read_text(encoding="utf-8")
        chemins = re.findall(r"^      - '(!?)([^']+)'$",
                             page.split("paths:", 1)[1].split("workflow_dispatch:", 1)[0], re.M)
        self.assertEqual(chemins[0], ("", "**"))

        def lance(fichier):
            verdict = False
            for non, motif in chemins:
                regle = re.escape(motif).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
                if re.fullmatch(regle, fichier):
                    verdict = not non
            return verdict
        for f in ("index.html", "sw.js", "lieux.json", "manifest.webmanifest", "mentions-legales.html",
                  "fonts/polices.css", "logos/le-sucre.png", "tests/test_page.py", "tests/navigateur.py",
                  "tests/page_essais.js", "tests/outils.py", "tests/donnees/page_reference.json.gz",
                  ".github/workflows/tests_page.yml", "fichier_nouveau.js"):
            self.assertTrue(lance(f), f)
        for f in ("events.json", "venue_arrondissements.json", "detail_times.json", "README.md",
                  "aggregate.py", "scrapers/tnp.py", "scrapers/aggregators/petit_bulletin.py",
                  "tests/test_tnp.py", "tests/pages/tnp.json.xz", ".github/workflows/update.yml"):
            self.assertFalse(lance(f), f)
        self.assertIn("run: python -m unittest tests.test_page -v\n", page)
        self.assertNotIn("NOCTURNE_SANS_PAGE", page)
        for nom in ("update.yml", "tests.yml"):
            texte = (dossier / nom).read_text(encoding="utf-8")
            self.assertRegex(texte, r"run: python -m unittest discover -s tests -t \. -v\n"
                                    r"        env:\n          NOCTURNE_SANS_PAGE: '1'")
            self.assertIn("python -m unittest tests.verif_fil tests.verif_page -v", texte)
        # Laissés de côté sur demande seulement : un poste les joue toujours.
        from tests import test_page
        for reglage, attendu in (("1", 0), ("", None)):
            with mock.patch.dict(os.environ, {"NOCTURNE_SANS_PAGE": reglage}):
                n = unittest.defaultTestLoader.loadTestsFromModule(test_page).countTestCases()
            self.assertEqual(n, attendu) if attendu == 0 else self.assertGreater(n, 50)

    def test_les_alertes_disent_comment_forcer(self):
        # Les trois alertes qui conseillent de forcer nomment la case.
        moitie = {s: copies(DIRECT[s][:18]) for s in SALLES}
        cas = [(normales(HEAT=lambda: []), agregateurs()),                 # salle
               (normales(), agregateurs(vm=panne)),                         # agrégateur
               (normales(**moitie), agregateurs(pb=copies(PB[:36]),         # volume
                                                vm=copies(VM[:18])))]
        for salles, agr in cas:
            with atelier(J) as a:
                a.veille(VEILLE)
                a.lancer(salles, agr)
                self.assertIn("en cochant « Forcer la publication »", a.journal.getvalue())

    def test_toutes_les_sources_en_echec(self):
        with atelier(J) as a:
            a.veille(VEILLE)
            avant = a.fichier.read_bytes()
            code = a.lancer([(s, panne) for s in SALLES], agregateurs(pb=panne, vm=panne))
            self.assertEqual(code, 1)
            self.assertEqual(a.fichier.read_bytes(), avant)

    # Audit A-34 : la veille illisible, les soirées passées, l'ordre du journal.

    def test_une_veille_illisible_le_dit(self):
        # Tous les garde-fous se taisaient, sans un mot : une salle en panne
        # ce jour-là serait partie du site sans reprise ni alerte.
        with atelier(J) as a:
            a.fichier.write_text('{"events": [tronqué', encoding="utf-8")
            self.assertEqual(a.lancer(normales(), agregateurs(), github=True), 0)
            self.assertIn("::warning title=garde-fous à l'arrêt::", a.journal.getvalue())
        # Le premier passage, sans fil précédent, n'a rien à dire.
        with atelier(J) as a:
            a.lancer(normales(), agregateurs(), github=True)
            self.assertNotIn("garde-fous à l'arrêt", a.journal.getvalue())

    def test_les_soirees_passees_de_la_veille_ne_comptent_pas(self):
        # HEAT jouait trente soirées hier, et annonce aujourd'hui dix de
        # ses douze dates à venir. Hier compté en entier (42), c'était un
        # effondrement, et les deux dates retirées revenaient sur le site.
        hier = [evenement("HEAT", "Hier n°%d" % i, J - timedelta(days=1),
                          url="https://heat.exemple.org/h/%d" % i) for i in range(30)]
        a_venir = programme("HEAT", n=12)
        autres = [e for s in SALLES if s != "HEAT" for e in DIRECT[s]]
        with atelier(J) as a:
            a.veille(autres + hier + a_venir + PB + VM)
            self.assertEqual(a.lancer(normales(HEAT=copies(a_venir[:10])), agregateurs()), 0)
            fil = a.publie()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == "HEAT"), 10)
        self.assertNotIn("reprises", fil)

    def test_une_salle_passee_sous_le_plancher_reste_reprise_quand_elle_leve(self):
        # Douze hier, dont quatre passés : huit à venir, une petite salle.
        # Les deux règles comptent pareil, sans quoi elle tombait entre les
        # deux : trop grande pour l'une, trop petite pour l'autre.
        hier = [evenement("HEAT", "Hier n°%d" % i, J - timedelta(days=1),
                          url="https://heat.exemple.org/h/%d" % i) for i in range(4)]
        a_venir = programme("HEAT", n=8)
        autres = [e for s in SALLES if s != "HEAT" for e in DIRECT[s]]
        with atelier(J) as a:
            a.veille(autres + hier + a_venir + PB + VM)
            self.assertEqual(a.lancer(normales(HEAT=panne), agregateurs()), 0)
            fil = a.publie()
        self.assertEqual(sum(1 for e in fil["events"] if e["venue"] == "HEAT"), 8)
        self.assertEqual(fil["reprises"], {"HEAT": J.isoformat()})

    def test_le_journal_des_reprises_est_dans_l_ordre_alphabetique(self):
        # Il suivait l'ordre d'un ensemble, qui change d'un passage à
        # l'autre : le fichier bougeait sans que rien n'ait changé.
        with atelier(J) as a:
            a.veille(VEILLE)
            a.lancer([(s, panne) for s in SALLES], agregateurs())
            reprises = list(a.publie()["reprises"])
        self.assertEqual(len(reprises), len(SALLES))
        self.assertEqual(reprises, sorted(reprises))


if __name__ == "__main__":
    unittest.main()
