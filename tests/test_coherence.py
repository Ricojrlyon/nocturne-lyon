"""Ce que la page et les collecteurs doivent avoir en commun (audit n° 10).

Deux valeurs vivent des deux côtés, en Python et dans index.html, sans
que rien ne les relie : le marqueur « ailleurs » d'un spectacle joué dans
plusieurs salles, et l'horizon de 180 jours. Modifiée d'un seul côté,
l'une d'elles décalerait le site en silence. Ici, elle bloque la
publication. La table des lieux, elle, n'existe plus qu'en un endroit,
lieux.json, que la page et le robot lisent tous deux (audit n° 21) : on
vérifie qu'ils le lisent bien, et qu'il est bien formé.
"""
import hashlib
import importlib
import json
import pkgutil
import re
import unittest
from datetime import date

import aggregate
import scrapers
from scrapers import base
from tests.outils import RACINE

PAGE = (RACINE / "index.html").read_text(encoding="utf-8")

# L'empreinte du service hors ligne sous chaque nom de réserve (CACHE de
# sw.js), du plus ancien au plus récent (audit, lot 8). sw.js garde dès
# l'installation les fichiers d'AU_DEPART, puis les sert du téléphone :
# l'un d'eux changé sans changer CACHE n'arrive chez le visiteur qu'une
# visite plus tard, et une logique changée laisse l'ancienne réserve en
# place. Après un changement voulu : passer CACHE au nom suivant, puis
# ajouter ici la ligne que le test donne.
EMPREINTES_DU_SERVICE = {
    "nocturne-3": "6cf657e26e2ca481",
    "nocturne-4": "591b4467f3923caf",     # icônes « signal », 25/11/2026
    "nocturne-5": "075d4b6625818b3f",     # réserve renouvelée, 25/11/2026
    "nocturne-6": "cf982e92d6e680bd",     # polices réduites au latin, 25/12/2026
}


def empreinte_du_service() -> tuple:
    """(le nom CACHE de sw.js, l'empreinte de sw.js et des fichiers qu'il
    garde dès l'installation, ces fichiers). La page elle-même (« ./ ») et
    le programme, servis du réseau d'abord, n'en sont pas. Les fins de
    ligne sont ramenées à celles de Linux, pour la même empreinte sur un
    poste Windows et sur GitHub."""
    sw = (RACINE / "sw.js").read_text(encoding="utf-8")
    cache = re.search(r"^const CACHE = '([^']+)';$", sw, re.M).group(1)
    liste = sw.split("const AU_DEPART = [", 1)[1].split("];", 1)[0]
    fichiers = [f for f in re.findall(r"'([^']+)'", liste) if f != "./"]
    h = hashlib.sha256()
    for nom in ["sw.js"] + fichiers:
        contenu = (RACINE / nom).read_bytes()
        if not nom.endswith((".png", ".woff2")):
            contenu = contenu.replace(b"\r\n", b"\n")
        h.update(nom.encode("utf-8") + b"\0" + contenu + b"\0")
    return cache, h.hexdigest()[:16], fichiers


def constante_de_la_page(nom: str) -> str:
    m = re.search(r"^const %s = (.+?);" % nom, PAGE, re.M)
    if not m:
        raise AssertionError("%s introuvable dans index.html" % nom)
    return m.group(1).strip()


class Coherence(unittest.TestCase):

    def test_le_marqueur_ailleurs_est_le_meme_dans_la_page(self):
        self.assertEqual(constante_de_la_page("OFFSITE_PLUSIEURS"),
                         "'%s'" % base.OFFSITE_PLUSIEURS)

    def test_l_horizon_de_la_page_est_celui_des_collecteurs(self):
        self.assertEqual(constante_de_la_page("HORIZON_JOURS"), str(base.HORIZON_JOURS))

    def test_chaque_collecteur_prend_l_horizon_commun(self):
        # La valeur se lit dans base.HORIZON_JOURS, jamais en dur : le jour
        # où l'horizon change, il change partout.
        dossier = RACINE / "scrapers"
        en_dur = [f.relative_to(RACINE).as_posix() for f in sorted(dossier.rglob("*.py"))
                  if re.search(r"days\s*=\s*180\b|HORIZON_DAYS\s*=\s*\d",
                               f.read_text(encoding="utf-8"))]
        self.assertEqual(en_dur, [])
        for info in pkgutil.walk_packages(scrapers.__path__, "scrapers."):
            module = importlib.import_module(info.name)
            if hasattr(module, "HORIZON_DAYS"):
                self.assertEqual(module.HORIZON_DAYS, base.HORIZON_JOURS, info.name)

    def test_les_polices_prechargees_sont_celles_de_polices_css(self):
        # Audit n° 17. Une police préchargée qui n'existerait plus, ou que
        # polices.css n'emploierait plus, serait une requête perdue à
        # chaque visite.
        css = (RACINE / "fonts" / "polices.css").read_text(encoding="utf-8")
        balises = re.findall(r'<link rel="preload"[^>]*>', PAGE)
        self.assertGreater(len(balises), 0)
        for b in balises:
            police = re.search(r'href="fonts/([^"]+)"', b).group(1)
            self.assertTrue((RACINE / "fonts" / police).exists(), police)
            self.assertIn("url(%s)" % police, css)
            self.assertIn(' as="font" type="font/woff2" crossorigin>', b)

    def test_l_adresse_officielle_et_l_icone_de_l_iphone(self):
        # Audit n° 19. L'adresse officielle est celle de l'aperçu au
        # partage ; l'icône de l'écran d'accueil existe, en PNG carré de
        # 180 px, le format qu'attend l'iPhone.
        canonique = re.search(r'<link rel="canonical" href="([^"]+)">', PAGE).group(1)
        partage = re.search(r'<meta property="og:url" content="([^"]+)">', PAGE).group(1)
        self.assertEqual(canonique, partage)
        icone = re.search(r'<link rel="apple-touch-icon" href="([^"]+)">', PAGE).group(1)
        # « ?v=2 » : la version qui fait reprendre l'image aux téléphones
        png = (RACINE / icone.split("?")[0]).read_bytes()
        self.assertEqual(png[1:4] + png[12:16], b"PNGIHDR")
        self.assertEqual((int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")),
                         (180, 180))

    def test_l_application_installable(self):
        # Sa description est lue par la page, ses icônes existent à leur
        # taille, et tout ce que le service hors ligne garde au départ
        # existe dans le dépôt : un seul fichier manquant, et il ne
        # s'installerait pas.
        self.assertIn('<link rel="manifest" href="manifest.webmanifest">', PAGE)
        m = json.loads((RACINE / "manifest.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual((m["start_url"], m["scope"], m["display"]), ("./", "./", "standalone"))
        self.assertTrue(m["name"] and m["short_name"])
        tailles = set()
        for icone in m["icons"]:
            png = (RACINE / icone["src"].split("?")[0]).read_bytes()
            self.assertEqual(png[1:4] + png[12:16], b"PNGIHDR", icone["src"])
            cote = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
            self.assertEqual("%dx%d" % cote, icone["sizes"], icone["src"])
            tailles.add((icone["sizes"], icone["purpose"]))
        self.assertLessEqual({("192x192", "any"), ("512x512", "any"), ("512x512", "maskable")},
                             tailles)
        sw = (RACINE / "sw.js").read_text(encoding="utf-8")
        au_depart = re.findall(r"'([^']+)'", sw.split("const AU_DEPART = [", 1)[1].split("];", 1)[0])
        self.assertIn("./", au_depart)
        for f in au_depart:
            self.assertTrue((RACINE / ("index.html" if f == "./" else f)).exists(), f)
        self.assertIn("navigator.serviceWorker.register('sw.js')", PAGE)

    def test_un_service_hors_ligne_modifie_change_de_nom_de_reserve(self):
        cache, empreinte, fichiers = empreinte_du_service()
        noms = list(EMPREINTES_DU_SERVICE)
        self.assertEqual(
            cache, noms[-1],
            "CACHE vaut %r dans sw.js : ajouter à EMPREINTES_DU_SERVICE "
            "(tests/test_coherence.py) la ligne  \"%s\": \"%s\"," % (cache, cache, empreinte))
        self.assertEqual(
            EMPREINTES_DU_SERVICE[cache], empreinte,
            "sw.js ou un fichier qu'il garde dès l'installation (%s) a changé, et CACHE "
            "vaut toujours %r : passer CACHE au nom suivant dans sw.js, pour que les "
            "téléphones reprennent tout de suite les nouveaux fichiers et vident "
            "l'ancienne réserve." % (", ".join(fichiers), cache))
        numeros = [int(n.rsplit("-", 1)[1]) for n in noms]
        self.assertEqual(numeros, sorted(set(numeros)))

    def test_les_fins_de_ligne_sont_celles_de_linux_partout(self):
        # .gitattributes (audit, lot 8) : un fichier texte est rangé et
        # rendu avec des fins de ligne Linux sur toutes les machines, un
        # poste Windows compris ; les fichiers binaires ne sont pas touchés.
        regles = (RACINE / ".gitattributes").read_text(encoding="utf-8").splitlines()
        self.assertIn("* text=auto eol=lf", regles)
        for motif in ("*.png", "*.woff2", "*.gz", "*.xz"):
            self.assertIn("%s binary" % motif, regles)

    def test_au_doigt_seul_le_bouton_touche_reagit(self):
        # Sur un téléphone, toucher l'étoile allumait toute la carte : le
        # voile gris du toucher, et le « survol » qui restait sur la carte.
        # La carte ne s'allume plus qu'à la souris ; l'étoile, elle,
        # s'allume au survol et grossit au toucher.
        carte = re.search(r"\n  \.event \{(.*?)\n  \}", PAGE, re.S).group(1)
        self.assertIn("-webkit-tap-highlight-color: transparent;", carte)
        self.assertRegex(PAGE, r"@media \(hover: hover\) \{\s+\.event:hover \{")
        self.assertNotRegex(PAGE, r"\n  \.event:hover \{")
        self.assertRegex(PAGE, r"\.carte-etoile:hover \{ color: var\(--warm\); transform: scale")
        self.assertIn(".event:active:not(:has(.carte-bouton:active))", PAGE)

    def test_un_message_pour_qui_n_a_pas_javascript(self):
        # Audit n° 19 : sans JavaScript, la page le dit au lieu de rester
        # vide.
        bloc = re.search(r"<noscript>(.*?)</noscript>", PAGE, re.S)
        self.assertIsNotNone(bloc)
        self.assertIn("le programme a besoin de JavaScript", bloc.group(1))

    def test_la_page_et_le_robot_lisent_le_meme_fichier_de_lieux(self):
        # La page ne garde plus de table de lieux : elle lit lieux.json au
        # chargement. Le robot lit le même fichier ; les autres tests
        # remplacent sa lecture par un ensemble vide, ici elle lit le vrai.
        self.assertIn("const VENUE_ARRONDISSEMENT = {};", PAGE)
        self.assertIn("const VENUE_COMMUNE = {};", PAGE)
        self.assertIn("fetch('lieux.json'", PAGE)
        lieux = json.loads((RACINE / "lieux.json").read_text(encoding="utf-8"))["lieux"]
        self.assertEqual(aggregate.frontend_hardcoded_venues(),
                         {l["nom"] for l in lieux if "arr" in l})

    def test_le_fichier_des_lieux_est_bien_forme(self):
        # Une ligne par lieu : un nom, unique ; un arrondissement de la liste
        # de la page, une commune écrite en entier, ou les deux ; une note
        # libre. Une faute ici ferait échouer le chargement de la page.
        ordre = json.loads(constante_de_la_page("ARRONDISSEMENT_ORDER").replace("'", '"'))
        lieux = json.loads((RACINE / "lieux.json").read_text(encoding="utf-8"))["lieux"]
        self.assertGreater(len(lieux), 100)
        noms = [l["nom"] for l in lieux]
        self.assertEqual(len(noms), len(set(noms)))
        for l in lieux:
            self.assertLessEqual(set(l), {"nom", "arr", "commune", "pos", "ferme", "note"}, l)
            self.assertTrue(l["nom"].strip(), l)
            self.assertTrue("arr" in l or "commune" in l, l)
            if "arr" in l:
                self.assertIn(l["arr"], ordre, l)
            if "commune" in l:
                self.assertNotIn("…", l["commune"], l)
            if "pos" in l:
                # La vue carte (nouveauté n° 6) : [latitude, longitude], dans
                # la grande région lyonnaise. Inversées, elles tomberaient
                # dans l'océan Indien : le test le verrait.
                lat, lon = l["pos"]
                self.assertTrue(45.4 < lat < 46.0 and 4.4 < lon < 5.2, l)

    def test_le_pied_de_page_mene_aux_mentions_legales(self):
        # Le pied de page mène à la page
        # des mentions légales, et à sa partie « données » ; la page existe,
        # porte sa règle de sécurité, et le bouton « haut de page » est branché.
        pied = re.search(r"<footer>(.*?)</footer>", PAGE, re.S).group(1)
        self.assertIn('href="mentions-legales.html"', pied)
        self.assertIn('href="mentions-legales.html#donnees"', pied)
        self.assertIn('id="hautDePage"', pied)
        self.assertIn("getElementById('hautDePage').addEventListener", PAGE)
        # Les chiffres et la date du programme restent au pied de page
        self.assertNotIn("mmxxvi", PAGE)
        for ident in ("footerIndex", "footerVenues", "footerSources", "lastUpdated"):
            self.assertIn('id="%s"' % ident, pied)
        mentions = (RACINE / "mentions-legales.html").read_text(encoding="utf-8")
        self.assertIn('id="donnees"', mentions)
        self.assertIn("Content-Security-Policy", mentions)
        self.assertNotIn("<script", mentions)
        # Audit A-13 : les droits s'exercent auprès de l'éditeur ; la CNIL
        # ne reçoit que les réclamations (RGPD, art. 12 à 14 et 77).
        self.assertIn("s'exercent auprès de l'éditeur du site", mentions)
        self.assertIn('href="https://www.cnil.fr/fr/plaintes"', mentions)
        self.assertNotIn("Pour une question ou une demande (accès, rectification, opposition)", mentions)

    def test_le_bouton_retour_suit_ce_qui_s_ouvre(self):
        # « Retour » referme ce qui s'est ouvert par-dessus la page : chaque
        # ouverture ajoute son étape, chaque fermeture la retire, et
        # « retour » sait refermer chacun. Les filtres réécrivent l'adresse
        # en gardant l'étape en cours (sinon « retour » perdrait le compte).
        def corps(nom):
            m = re.search(r"\nfunction %s\(.*?\n\}" % nom, PAGE, re.S)
            self.assertIsNotNone(m, nom)
            return m.group(0)
        self.assertIn("coucheOuverte('calendrier')", corps("ouvrirCalendrier"))
        self.assertIn("coucheFermee('calendrier')", corps("fermerCalendrier"))
        recherche = corps("epinglerLesFiltres")
        self.assertIn("coucheOuverte('recherche')", recherche)
        self.assertIn("coucheFermee('recherche')", recherche)
        self.assertIn("coucheOuverte('fiche')", corps("ouvrirFiche"))
        self.assertIn("coucheFermee('fiche')", corps("fermerFiche"))
        self.assertIn("coucheOuverte('menu')", corps("ouvrirMenuAgenda"))
        self.assertIn("coucheFermee('menu')", corps("fermerMenuAgenda"))
        self.assertIn("coucheOuverte('carte')", PAGE)
        retour = corps("fermerCouche")
        for nom in ("calendrier", "menu", "fiche", "carte", "recherche"):
            self.assertIn("'%s'" % nom, retour)
        self.assertIn("addEventListener('popstate'", PAGE)
        self.assertIn("history.replaceState(history.state, '', a)", corps("ecrireLAdresse"))

    def test_les_jours_de_fermeture_des_musees(self):
        # M2.4 : une faute de frappe (« Mardi », « 5-1 ») n'arrêterait pas la
        # page, elle rouvrirait le musée en silence.
        lieux = json.loads((RACINE / "lieux.json").read_text(encoding="utf-8"))["lieux"]
        fermes = {l["nom"]: l["ferme"] for l in lieux if "ferme" in l}
        self.assertEqual(set(fermes), {"Musée des Beaux-Arts", "Musée des Confluences",
                                       "Musée d'Art Contemporain", "IAC Villeurbanne"})
        semaine = {"lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"}
        for nom, f in fermes.items():
            self.assertLessEqual(set(f), {"jours", "dates", "sauf"}, nom)
            self.assertTrue(f["jours"], nom)
            self.assertLessEqual(set(f["jours"]), semaine, nom)
            for d in f["dates"]:
                date.fromisoformat(d if len(d) == 10 else "2028-" + d)
            for du, au in f.get("sauf", []):
                self.assertLessEqual(date.fromisoformat(du), date.fromisoformat(au), nom)

    def test_presque_tous_les_lieux_ont_une_position(self):
        # Sans position, un lieu va dans la liste « non placés » de la carte.
        lieux = json.loads((RACINE / "lieux.json").read_text(encoding="utf-8"))["lieux"]
        places = [l for l in lieux if "pos" in l]
        self.assertGreater(len(places), 0.8 * len(lieux))


if __name__ == "__main__":
    unittest.main()
