/* Le pilote des tests de page, injecté à la fin de la page servie.

   Il attend le premier rendu, puis joue des SCÉNARIOS comme le ferait un
   visiteur - clics sur les puces, frappe dans la recherche, cases cochées -
   et relève, après chacun, chaque journée affichée et chaque carte : sa
   balise, son lien, et son texte hors visuel (l'affiche ou le motif, qui
   dépendent du réseau, sont exclus). Le relevé part au serveur de test.

   Il défile jusqu'au bout avant chaque relevé : un affichage qui ne
   construirait les journées qu'au fil du défilement serait relevé en entier,
   et comparable à l'affichage d'un seul tenant. */
(async () => {
  const pause = ms => new Promise(r => setTimeout(r, ms));
  const norme = s => (s || '').replace(/\s+/g, ' ').trim();
  const envoyer = corps => fetch('/__resultats', { method: 'POST', body: JSON.stringify(corps) });
  // Le service hors ligne prêt, ou null au bout de dix secondes : sans
  // limite, un service qui ne s'installe jamais ferait attendre le pilote
  // jusqu'à ce que le test se croie sans navigateur, et soit sauté.
  const servicePret = () => Promise.race([navigator.serviceWorker.ready, pause(10000).then(() => null)]);
  const SCENARIOS = window.__SCENARIOS || 'tous';

  // « laCarte » et non « carte » : ce nom-là est celui du plan de la page.
  const laCarte = el => {
    const c = el.cloneNode(true);
    // Hors relevé : l'image de fond et les boutons de carte (« + agenda »…),
    // qui ne disent rien de l'événement.
    c.querySelectorAll('.visual-bg, .carte-bouton').forEach(x => x.remove());
    // Une carte simple est un <article> dont le titre porte le lien (audit
    // A-19) : relevée comme avant, « a » et son lien quand elle en a un,
    // « div » sinon. La référence dit ce que voit et suit le visiteur.
    const lien = el.querySelector('.event-lien');
    const balise = el.tagName === 'ARTICLE' ? (lien ? 'a' : 'div') : el.tagName.toLowerCase();
    return [balise, lien ? lien.getAttribute('href') : (el.getAttribute('href') || ''),
            norme(c.textContent)];
  };
  // Les cartes simples qui portent un lien, et ce lien.
  const CARTE_A_LIEN = '#feed article.event:has(.event-lien)';
  const lienDe = carte => carte.querySelector('.event-lien').getAttribute('href');

  // On ne conclut que sur trois relevés de suite sans journée nouvelle, et
  // quand la page n'en a plus à construire (suiteDuFil) : une image de retard
  // du navigateur - 370 ms mesurées - ne doit pas passer pour la fin du fil.
  const toutAfficher = async () => {
    let avant = -1, stable = 0;
    for (let i = 0; i < 1000 && stable < 3; i++) {
      const n = document.querySelectorAll('#feed section.day').length;
      stable = n === avant && !suiteDuFil ? stable + 1 : 0;
      avant = n;
      window.scrollTo(0, document.documentElement.scrollHeight);
      await pause(80);
    }
    window.scrollTo(0, 0);
    await pause(80);
  };

  const releve = async () => {
    await toutAfficher();
    const vide = document.querySelector('#feed .empty-state');
    return {
      vide: vide ? norme(vide.textContent) : null,
      jours: [...document.querySelectorAll('#feed section.day')].map(s => [
        s.id,
        norme((s.querySelector('.day-bar') || {}).textContent),
        [...s.querySelectorAll('.event')].map(laCarte),
      ]),
    };
  };

  // Le menu volant : l'icône d'une page, celles qui sont allumées, et le
  // calendrier qui mène à un jour, d'un seul geste (sans pause : la page
  // vient parfois d'être redessinée).
  const icone = page => document.querySelector('#menuVolant [data-page="' + page + '"]');
  const allumees = () => [...document.querySelectorAll('#menuVolant .mv.ici')].map(b => b.dataset.page);
  const allerAu = iso => {
    const jour = () => document.querySelector('#calendrier [data-jour="' + iso + '"]:not([disabled])');
    icone('calendrier').click();
    for (let i = 0; i < 7 && !jour(); i++) {
      const suivant = document.querySelector('.cal-nav[data-sens="1"]:not([disabled])');
      if (suivant) suivant.click();
    }
    if (!jour()) throw new Error('jour introuvable dans le calendrier : ' + iso);
    jour().click();
  };
  // Le calendrier ouvert, puis refermé : chaque jour et son compte.
  const joursDuCalendrier = async () => {
    icone('calendrier').click();
    const jours = [...document.querySelectorAll('#calendrier [data-jour]')].map(b => [
      b.dataset.jour, Number(norme((b.querySelector('i') || {}).textContent)), b.disabled]);
    icone('calendrier').click();
    await pause(200);
    return jours;
  };
  // Plus aucun bouton ne choisit une période ; les anciens liens la gardent.
  const periode = async (quand, dates = null) => {
    state.when = quand;
    state.customRange = dates;
    render();
    await pause(400);
  };

  const effacer = async () => {
    document.getElementById('clearFilters').click();
    await pause(400);
  };

  // Une famille éteinte ou rallumée dans la barre du 10 octobre, au milieu
  // de la page. On relève le haut de cette journée, avant et après, dans
  // trois positions : sa barre à sa place en haut de l'écran ; sa barre
  // collée en haut, le visiteur au milieu de la journée ; la journée plus
  // bas, la veille à l'écran au-dessus d'elle.
  const familleAuMilieu = async () => {
    const jour = () => document.getElementById('day-2026-10-10');
    const haut = () => Math.round(jour().getBoundingClientRect().top);
    window.scrollTo(0, 0);
    await effacer();
    await pause(400);
    allerAu('2026-10-10');
    await pause(800);
    const f = jour().querySelector('.fam-chip:not([disabled])').dataset.famille;
    const toucher = async () => {
      const avant = haut();
      jour().querySelector('.fam-chip[data-famille="' + f + '"]').click();
      await pause(800);
      return [avant, haut()];
    };
    const suivi = [await toucher()];
    window.scrollBy(0, 600);
    await pause(300);
    suivi.push(await toucher());
    window.scrollBy(0, -350);
    await pause(300);
    window.scrollBy(0, haut() - 350);     // la veille, affichée, a pu grandir
    await pause(300);
    suivi.push(await toucher());
    return suivi;
  };

  try {
    for (let i = 0; i < 600; i++) {
      if (document.querySelector('#feed .event, #feed .empty-state')) break;
      await pause(100);
    }
    if (document.fonts && document.fonts.ready) await document.fonts.ready;
    await pause(800);

    const res = {
      erreurs: window.__erreurs,
      // Le fuseau que le navigateur a réellement pris (voir navigateur.jouer).
      fuseau: Intl.DateTimeFormat().resolvedOptions().timeZone,
      // « state » est déclaré en const par la page : il n'est pas attaché à
      // window, mais reste lisible par son nom depuis un autre script.
      evenements: (typeof state !== 'undefined' && state.events) ? state.events.length : null,
      pied: norme((document.getElementById('lastUpdated') || {}).textContent),
      index: norme((document.getElementById('footerIndex') || {}).textContent),
      calendrier: await joursDuCalendrier(),
      scenarios: {},
    };
    // Le nombre de sources du pied de page : seul le contrôle du fil du jour
    // (verif_page) le vérifie, la référence figée ne le relève pas.
    if (SCENARIOS === 'tout') res.sources = norme((document.getElementById('footerSources') || {}).textContent);
    res.scenarios.tout = await releve();

    if (SCENARIOS === 'tous') {
      const cliquer = async sel => {
        const el = typeof sel === 'string' ? document.querySelector(sel) : sel;
        if (!el) throw new Error('commande introuvable : ' + sel);
        el.click();
        await pause(400);
      };
      const cocher = async (conteneur, nom) => {
        const lab = [...document.querySelectorAll(conteneur + ' label')]
          .find(l => norme((l.querySelector('.fl-nom') || {}).textContent) === nom);
        if (!lab) throw new Error('case introuvable : ' + nom);
        lab.querySelector('input').click();
        await pause(400);
      };

      await periode('weekend');
      res.scenarios.ce_weekend = await releve();
      await periode('nextweek');
      res.scenarios.semaine_pro = await releve();
      await effacer();

      const champ = document.getElementById('filterSearch');
      champ.value = 'comedy';
      champ.dispatchEvent(new Event('input', { bubbles: true }));
      await pause(700);
      res.scenarios.recherche_comedy = await releve();
      await effacer();

      // « Sans sport » : depuis le 25/11/2026, une famille se CHOISIT ;
      // la même vue s'obtient en choisissant les quatre autres, chacune à
      // sa première pastille active.
      for (const f of ['musique', 'scene', 'expos', 'autres']) {
        await cliquer(document.querySelector('.fam-chip[data-famille="' + f + '"]:not([disabled])'));
      }
      res.scenarios.sans_sport = await releve();
      await effacer();

      await cocher('#filterLieux', 'Le Sucre');
      res.scenarios.lieu_le_sucre = await releve();
      await effacer();

      await cocher('#filterTags', 'théâtre');
      res.scenarios.tag_theatre = await releve();
      await effacer();

      await cliquer('#filterArr .chip[data-arr="7e"]');
      res.scenarios.septieme = await releve();
      await effacer();

      await cliquer('#feed button.event[data-venue-day]');
      const deplie = await releve();
      res.scenarios.premier_groupe_deplie = { vide: deplie.vide, jours: deplie.jours.slice(0, 1) };
    } else if (SCENARIOS === 'rafale') {
      // Un visiteur pressé, AVEC les fondus : cinq filtres en rafale, sans
      // attendre qu'un fondu s'achève, puis le retour à « tout ».
      for (const arr of ['7e', '1er', '7e', '1er', '7e']) {
        document.querySelector('#filterArr .chip[data-arr="' + arr + '"]').click();
        await pause(30);
      }
      document.getElementById('clearFilters').click();
      await pause(2500);
      res.scenarios.apres_rafale = await releve();
    } else if (SCENARIOS === 'hors_ligne') {
      // L'application sans réseau. Premier passage : le service hors ligne
      // s'installe, le réseau est coupé, la page est rechargée. Second
      // passage : elle vient du téléphone, et son relevé « tout » part au
      // serveur, qui reçoit encore les envois.
      if (sessionStorage.getItem('hors_ligne') !== 'coupe') {
        if (!(await servicePret())) throw new Error("le service hors ligne ne s'est pas installé");
        sessionStorage.setItem('hors_ligne', 'coupe');
        await fetch('/__couper', { method: 'POST' });
        location.reload();
        return;
      }
      res.hors_ligne = { servie_par_le_telephone: !!navigator.serviceWorker.controller };
    } else if (SCENARIOS === 'navigation') {
      // Les polices téléchargées depuis l'ouverture, et par quoi : le
      // préchargement (« link ») ou la feuille de style (« css »).
      res.polices_chargees = performance.getEntriesByType('resource')
        .filter(r => r.name.endsWith('.woff2'))
        .map(r => [r.name.split('/').pop(), r.initiatorType]);
      // Le rangement de quelques catégories : rubrique et famille.
      res.rangement = ['Impro', 'Jazz', 'Théâtre']
        .map(c => [c, bucketOf(c), FAMILLE_DE_BUCKET.get(bucketOf(c))]);
      // L'application installable : son service hors ligne s'est installé.
      const service = await servicePret();
      res.service_hors_ligne = service && [service.active && service.active.state,
                                           new URL(service.scope).pathname];
      // Le calendrier, touché juste après un rendu : la journée
      // n'est pas encore construite (affichage par morceaux), et doit
      // pourtant arriver en haut de l'écran. On relève celle qui y est.
      res.jours_suivis = [];
      for (const iso of ['2026-10-02', '2026-10-07', '2026-10-14']) {
        window.scrollTo(0, 0);
        document.getElementById('clearFilters').click();
        allerAu(iso);
        await pause(600);
        const s = [...document.querySelectorAll('#feed section.day')]
          .find(s => s.getBoundingClientRect().bottom > 12);
        res.jours_suivis.push(s ? [s.id, Math.round(s.getBoundingClientRect().top)] : null);
      }
      // La recherche du navigateur (Ctrl+F) porte sur tout le fil : il se
      // construit d'un coup avant qu'elle ne s'ouvre.
      window.scrollTo(0, 0);
      await effacer();
      res.journees_avant_ctrl_f = document.querySelectorAll('#feed section.day').length;
      document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'f', ctrlKey: true, bubbles: true }));
      res.journees_apres_ctrl_f = document.querySelectorAll('#feed section.day').length;
      res.familles_suivies = await familleAuMilieu();
      // Audit n° 18 : le jour courant signalé aux lecteurs d'écran ; Échap
      // qui ferme le calendrier et rend la main à son icône ; la hauteur des
      // boutons de famille.
      await effacer();
      window.scrollTo(0, 0);
      icone('calendrier').click();
      await pause(200);
      res.aujourd_hui = [...document.querySelectorAll('[aria-current="date"]')].map(b => b.dataset.jour);
      res.calendrier_ouvert = [calendrierOuvert(), allumees(), icone('calendrier').getAttribute('aria-expanded'),
                               (document.activeElement.dataset || {}).jour];
      document.activeElement.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      await pause(200);
      res.apres_echap = [calendrierOuvert(), document.activeElement === icone('calendrier'), allumees()];
      // Toucher à côté, puis « retour », le referment sans quitter la page.
      res.autres_fermetures = [];
      for (const fermer of [() => document.getElementById('calFond').click(), () => history.back()]) {
        icone('calendrier').click();
        await pause(150);
        fermer();
        await pause(300);
        res.autres_fermetures.push(calendrierOuvert());
      }
      // Sous chaque jour, le nombre d'événements de sa journée ; les
      // filtres du moment comptent.
      document.querySelector('.fam-chip[data-famille="musique"]:not([disabled])').click();
      await pause(400);
      const comptes = (await joursDuCalendrier()).filter(j => j[1]);
      construireTout();
      res.comptes_du_calendrier = [comptes.length, comptes.filter(([iso, n]) => n !== parseInt(
        document.querySelector('#day-' + iso + ' .db-count').textContent, 10)).length];
      await effacer();
      // Les familles absentes d'une journée n'ont pas de bouton.
      res.familles_a_zero = [...document.querySelectorAll('.fam-n')].filter(n => norme(n.textContent) === '0').length;
      res.boutons_de_famille = [...new Set([...document.querySelectorAll('.fam-chip')]
        .map(c => Math.round(c.getBoundingClientRect().height)))];
      // Le lien suit les filtres, et « partager » le copie (sans écran
      // tactile, pas de menu de partage).
      await effacer();
      res.adresses = [location.search];
      await periode('weekend');
      res.adresses.push(location.search);
      document.querySelector('#filterArr .chip[data-arr="7e"]').click();
      await pause(300);
      res.adresses.push(location.search);
      Object.defineProperty(navigator, 'clipboard', { configurable: true,
        value: { writeText: async t => { window.__copie = t; } } });
      document.getElementById('partager').click();
      await pause(200);
      const message = document.getElementById('toast');
      res.partage = [window.__copie === location.href, !message.hidden,
                     norme(message.textContent).startsWith('lien copié · 127.0.0.1')];
      // Tiroir fermé, les filtres restent écrits ; toucher l'un d'eux le retire.
      const actifs = () => [...document.querySelectorAll('#filtresActifs .chip')].map(b => norme(b.textContent));
      res.filtres_actifs = [actifs(), document.getElementById('mvN').textContent];
      for (const type of ['quand', 'arr']) {
        document.querySelector('#filtresActifs [data-type="' + type + '"]').click();
        await pause(300);
        res.adresses.push(location.search);
      }
      res.filtres_actifs.push(actifs(), document.getElementById('filtresActifs').hidden);
      // L'agenda : un menu de trois choix ; « iPhone et autres » donne le
      // fichier de la première carte simple, sans ouvrir son lien. Le
      // téléchargement est intercepté.
      window.scrollTo(0, 0);
      const carteSimple = document.querySelector(CARTE_A_LIEN);
      const capture = {};
      const vraiCreer = URL.createObjectURL, vraiClic = HTMLAnchorElement.prototype.click;
      URL.createObjectURL = b => { capture.blob = b; return 'blob:essai'; };
      HTMLAnchorElement.prototype.click = function () {
        if (this.download) capture.nom = this.download; else vraiClic.call(this);
      };
      let lienOuvert = null;
      document.addEventListener('click', e => { lienOuvert = !e.defaultPrevented; }, { once: true });
      const boutonAgenda = carteSimple.querySelector('.carte-bouton[data-action="agenda"]');
      const menu = document.getElementById('menuAgenda');
      boutonAgenda.click();
      await pause(200);
      res.menu_agenda = [!menu.hidden, boutonAgenda.getAttribute('aria-expanded'),
                         [...menu.querySelectorAll('[data-agenda]')].map(b => b.dataset.agenda),
                         document.activeElement === menu.querySelector('[data-agenda="google"]')];
      menu.querySelector('[data-agenda="ics"]').click();
      await pause(200);
      res.menu_agenda.push(menu.hidden, boutonAgenda.getAttribute('aria-expanded'));
      URL.createObjectURL = vraiCreer;
      HTMLAnchorElement.prototype.click = vraiClic;
      // Google Agenda et Outlook.com : une adresse, ouverte dans un autre
      // onglet, la soirée remplie.
      const evAgenda = CARTES.get(boutonAgenda.dataset.cle);
      const ouvertesAgenda = [];
      const vraiOpenAgenda = window.open;
      window.open = (url, cible) => { ouvertesAgenda.push([url, cible]); return null; };
      for (const service of ['google', 'outlook']) {
        boutonAgenda.click();
        await pause(150);
        menu.querySelector('[data-agenda="' + service + '"]').click();
        await pause(150);
      }
      window.open = vraiOpenAgenda;
      const g = new URL(ouvertesAgenda[0][0]), o = new URL(ouvertesAgenda[1][0]);
      const titreAgenda = (evAgenda.title || '').trim(), lieuAgenda = adresseAgenda(evAgenda);
      const lienCarte = new URL(lienDe(carteSimple)).href;   // nettoyé (audit A-39)
      res.agenda_en_ligne = {
        date: evAgenda._date, heure: evAgenda.time || '',
        google: [g.origin + g.pathname, g.searchParams.get('action'), g.searchParams.get('text') === titreAgenda,
                 g.searchParams.get('dates'), g.searchParams.get('ctz'),
                 g.searchParams.get('location') === lieuAgenda && lieuAgenda.startsWith(evAgenda.venue),
                 g.searchParams.get('details') === lienCarte, ouvertesAgenda[0][1]],
        outlook: [o.origin + o.pathname, o.searchParams.get('subject') === titreAgenda,
                  o.searchParams.get('startdt'), o.searchParams.get('enddt'),
                  o.searchParams.get('location') === lieuAgenda, o.searchParams.get('body') === lienCarte,
                  ouvertesAgenda[1][1]],
      };
      res.decalages = ['2026-03-28', '2026-03-29', '2026-07-01', '2026-10-24', '2026-10-25', '2026-12-01']
        .map(decalageDeParis);
      // Échap ferme le menu et rend la main à l'icône ; un clic ailleurs le ferme.
      boutonAgenda.click();
      await pause(150);
      menu.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
      await pause(100);
      res.menu_agenda.push(menu.hidden, document.activeElement === boutonAgenda);
      boutonAgenda.click();
      await pause(150);
      document.querySelector('.masthead').click();
      await pause(100);
      res.menu_agenda.push(menu.hidden);
      const SAUT = String.fromCharCode(13, 10);
      const texte = capture.blob ? await capture.blob.text() : '';
      const lignes = texte.split(SAUT + ' ').join('').split(SAUT).filter(Boolean);
      const titre = norme(carteSimple.querySelector('.event-title').textContent);
      const BARRE = String.fromCharCode(92);
      res.agenda = {
        nom: capture.nom, type: capture.blob && capture.blob.type, lien_ouvert: lienOuvert,
        premiere: lignes[0], derniere: lignes[lignes.length - 1],
        debut: lignes.find(l => l.startsWith('DTSTART;')),
        titre_juste: lignes.includes('SUMMARY:' + texteAgenda(titre)),
        lien_juste: lignes.includes('URL:' + new URL(lienDe(carteSimple)).href),
        // 75 octets par ligne au plus, la limite de la norme (audit A-39).
        lignes_courtes: texte.split(SAUT).every(l => new TextEncoder().encode(l).length <= 75),
        echappement: texteAgenda('Rock, pop; jazz') === 'Rock' + BARRE + ', pop' + BARRE + '; jazz',
      };
      // « ▶ écouter » (nouveauté n° 5) : sur les cartes de musique, et
      // elles seules ; une recherche YouTube sur le titre, la carte fermée.
      const ouvertes = [];
      const vraiOpen = window.open;
      window.open = (url, cible, options) => { ouvertes.push([url, cible, options]); return null; };
      const cartesSimples = [...document.querySelectorAll(CARTE_A_LIEN)];
      const musicale = cartesSimples.find(c => c.querySelector('[data-action="ecouter"]'));
      let carteOuverte = null;
      document.addEventListener('click', e => { carteOuverte = !e.defaultPrevented; }, { once: true });
      musicale.querySelector('[data-action="ecouter"]').click();
      await pause(100);
      window.open = vraiOpen;
      const titreMusical = norme(musicale.querySelector('.event-title').textContent);
      res.ecouter = {
        juste: ouvertes.length === 1
          && ouvertes[0][0] === 'https://www.youtube.com/results?search_query=' + encodeURIComponent(titreMusical)
          && ouvertes[0][1] === '_blank',
        carte_ouverte: carteOuverte,
        seulement_musique: cartesSimples.length > 10 && cartesSimples.every(c =>
          !!c.querySelector('[data-action="ecouter"]')
          === (familleOf(c.querySelector('.event-cat').textContent) === 'musique')),
      };
      // Les boutons d'une carte de musique : deux icônes sans texte, nommées
      // pour les lecteurs d'écran, à droite de l'heure, l'agenda au bord.
      const avecHeure = cartesSimples.find(c => c.querySelector('[data-action="ecouter"]')
                                              && c.querySelector('.event-time'));
      const droite = avecHeure.querySelector('.event-foot-right');
      const ag = droite.querySelector('[data-action="agenda"]'), yt = droite.querySelector('[data-action="ecouter"]');
      const avant = (a, b) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
      res.boutons_de_carte = [norme(ag.textContent), norme(yt.textContent), !!ag.querySelector('svg'),
                              !!yt.querySelector('svg'), ag.getAttribute('aria-label'), yt.getAttribute('aria-label'),
                              avant(droite.querySelector('.event-time'), yt), avant(yt, ag),
                              droite.lastElementChild === ag];
      // ★ favoris et mes salles (nouveauté n° 3).
      await effacer();
      window.scrollTo(0, 0);
      const garde = document.querySelector(CARTE_A_LIEN);
      const etoile = garde.querySelector('.carte-etoile');
      let ouvert = null;
      document.addEventListener('click', e => { ouvert = !e.defaultPrevented; }, { once: true });
      etoile.click();
      await pause(200);
      const memoire = cle => JSON.parse(localStorage.getItem(cle) || '[]');
      const cleGardee = etoile.dataset.evenement;
      res.favoris = { presse: etoile.getAttribute('aria-pressed'), lien_ouvert: ouvert,
                      memoire: memoire('nocturne:favoris').length };
      icone('favoris').click();
      await pause(500);
      const visibles = () => [...document.querySelectorAll('#feed .event')];
      res.favoris.seul = visibles().length > 0
        && visibles().every(c => (c.querySelector('.carte-etoile') || {}).dataset?.evenement === cleGardee);
      // Le calendrier n'y propose que les jours des favoris, et n'en sort pas.
      construireTout();
      const joursGardes = [...document.querySelectorAll('#feed section.day')].map(j => j.id.slice(4));
      const proposes = (await joursDuCalendrier()).filter(j => !j[2]).map(j => j[0]);
      allerAu(joursGardes[0]);
      await pause(300);
      res.favoris.calendrier = [proposes.length > 0 && proposes.every(j => joursGardes.includes(j)), allumees()];
      if (document.getElementById('filterDrawer').hidden) document.getElementById('drawerToggle').click();
      const sucre = [...document.querySelectorAll('#filterLieux label')]
        .find(l => norme(l.querySelector('.fl-nom').textContent) === 'Le Sucre');
      sucre.querySelector('.salle-etoile').click();
      await pause(500);
      res.favoris.salles = memoire('nocturne:salles');
      res.favoris.case_cochee = [...document.querySelectorAll('#filterLieux label')]
        .find(l => norme(l.querySelector('.fl-nom').textContent) === 'Le Sucre').querySelector('input').checked
        || state.lieux.size > 0;
      res.favoris.en_tete = norme(document.querySelector('#filterLieux label .fl-nom').textContent);
      res.favoris.ligne = norme(document.getElementById('mesSalles').textContent);
      res.favoris.avec_la_salle = visibles().length > 1 && visibles().every(c =>
        norme((c.querySelector('.event-venue') || {}).textContent) === 'Le Sucre'
        || (c.querySelector('.carte-etoile') || {}).dataset?.evenement === cleGardee);
      document.querySelector('#filterLieux .salle-etoile').click();
      await pause(300);
      etoile.isConnected || (await pause(100));
      await effacer();
      res.favoris.apres_effacer = [allumees(),
                                   visibles().length > 1];
      document.getElementById('drawerToggle').click();
      // Un ancien lien vers une période : elle reste écrite, et se retire. Un
      // filtre sans résultat le dit, et son « tout effacer » ramène tout le fil.
      res.periodes = [];
      for (const [start, end] of [['2026-10-12', '2026-10-18'], ['2026-10-28', '2026-11-01'],
                                  ['2026-10-15', '2026-10-15']]) {
        await periode('custom', { start, end });
        res.periodes.push(norme(document.getElementById('filtresActifs').textContent));
      }
      await effacer();
      res.periodes.push(norme(document.getElementById('filtresActifs').textContent));
      const champ = document.getElementById('filterSearch');
      champ.value = 'aucun événement ne porte ce titre';
      champ.dispatchEvent(new Event('input', { bubbles: true }));
      await pause(700);
      const vide = document.querySelector('#feed .empty-state');
      res.filtre_vide = vide ? [norme((vide.querySelector('p') || {}).textContent),
                                norme((vide.querySelector('button') || {}).textContent)] : null;
      if (vide) vide.querySelector('.vide-effacer').click();
      await pause(700);
      res.apres_tout_effacer = [document.querySelectorAll('#feed .event').length > 0, champ.value];
      // L'icône « chercher », au milieu de la page : elle épingle la recherche
      // en haut de l'écran sans rien faire bouger, et lui donne la main ; la
      // barre de la journée se cale dessous. Une recherche tapée de là montre
      // son premier résultat ; un second toucher rend la recherche à sa place.
      window.scrollTo(0, 0);
      await pause(200);
      const jourLoin = document.querySelectorAll('#feed section.day')[2];
      // Au milieu d'une journée, sa ligne colle deux pixels au-dessus du
      // bord de l'écran : pas de fil de cartes au-dessus d'elle.
      jourLoin.scrollIntoView();
      await pause(200);
      window.scrollBy(0, 120);
      await pause(200);
      res.ligne_collee = Math.round(jourLoin.querySelector('.day-bar').getBoundingClientRect().top * 10) / 10;
      jourLoin.scrollIntoView();
      await pause(300);
      const hautF = document.getElementById('hautFiltres');
      const chercher = icone('chercher');
      const cache = hautF.getBoundingClientRect().bottom <= 0;
      const yAvant = window.scrollY;
      chercher.click();
      await pause(300);
      const barreF = jourLoin.querySelector('.day-bar');
      const epingle = [cache, chercher.getAttribute('aria-expanded'), Math.round(hautF.getBoundingClientRect().top),
                       Math.round(barreF.getBoundingClientRect().top - hautF.getBoundingClientRect().bottom),
                       window.scrollY === yAvant, document.activeElement === champ, allumees()];
      chercher.click();
      await pause(300);
      epingle.push(chercher.getAttribute('aria-expanded'), document.body.classList.contains('filtres-epingles'),
                   getComputedStyle(document.documentElement).getPropertyValue('--haut-filtres').trim(),
                   window.scrollY === yAvant, getComputedStyle(hautF).position, allumees());
      chercher.click();
      champ.value = 'comedy';
      champ.dispatchEvent(new Event('input', { bubbles: true }));
      await pause(700);
      const premiere = document.querySelector('#feed section.day').getBoundingClientRect().top
        - hautF.getBoundingClientRect().bottom;
      res.premier_resultat = premiere >= -2 && premiere < 60;
      chercher.click();
      await effacer();
      res.filtres_epingles = epingle;
      window.scrollTo(0, 0);
    } else if (SCENARIOS === 'service') {
      // Le service hors ligne (audit A-12, A-40), en trois temps.
      const actif = async () => {
        const reg = await servicePret();
        for (let i = 0; reg && reg.active && reg.active.state !== 'activated' && i < 100; i++) await pause(100);
        return reg;
      };
      // Les mentions légales sont VISITÉES (un cadre serait bloqué par la
      // règle de sécurité de la page) ; leur copie de test porte un relais
      // (RELAIS_MENTIONS, tests/navigateur.py) qui ramène ici, ou rapporte.
      const etape = sessionStorage.getItem('service') || '0';
      if (etape === '0') {
        // En ligne : le service s'installe ; une réserve d'un AUTRE projet
        // du même site, et une vieille réserve de nocturne ; puis les
        // mentions légales sont visitées, et le relais revient ici.
        if (!(await actif())) throw new Error("le service hors ligne ne s'est pas installé");
        await (await caches.open('autre-projet-1')).put('/autre', new Response('autre'));
        await (await caches.open('nocturne-1')).put('/vieux', new Response('vieux'));
        sessionStorage.setItem('service', '0b');
        location.href = 'mentions-legales.html';
        return;
      }
      if (etape === 'u') {
        // Le service est désinstallé : il se réinstallera au chargement.
        for (const r of await navigator.serviceWorker.getRegistrations()) await r.unregister();
        sessionStorage.setItem('service', '1');
        location.reload();
        return;
      }
      if (etape === '3') {
        // Les mentions légales demandées sans réseau, et c'est l'accueil
        // qui est venu : le relevé le dit.
        const r = JSON.parse(sessionStorage.getItem('releve') || '{}');
        r.service.mentions_sans_reseau = document.title;
        await envoyer(r);
        return;
      }
      if (etape === '1') {
        // Le service se réinstalle, et fait son ménage en s'activant.
        if (!(await actif())) throw new Error("le service hors ligne ne s'est pas réinstallé");
        await pause(300);
        sessionStorage.setItem('reserves', JSON.stringify((await caches.keys()).sort()));
        await fetch('/__lent', { method: 'POST' });
        sessionStorage.setItem('service', '2');
        location.reload();
        return;
      }
      // Le site met six secondes à répondre : la page vient du téléphone
      // au bout de trois. Puis le réseau coupé : les mentions légales
      // s'ouvrent, et non l'accueil.
      const navigation = performance.getEntriesByType('navigation')[0];
      res.service = {
        reserves: JSON.parse(sessionStorage.getItem('reserves') || '[]'),
        page_en_moins_de_5_s: !!navigation && navigation.responseEnd < 5000,
        controlee: !!navigator.serviceWorker.controller,
      };
      res.erreurs_fin = window.__erreurs;
      sessionStorage.setItem('releve', JSON.stringify(res));
      await fetch('/__couper', { method: 'POST' });
      sessionStorage.setItem('service', '3');
      location.href = 'mentions-legales.html';
      return;
    } else if (SCENARIOS === 'lot7') {
      // Audit, lot 7 : la performance profonde et l'accessibilité.
      await effacer();
      window.scrollTo(0, 0);
      await pause(300);
      // A-15 : le premier morceau couvre deux écrans, pas 400 événements.
      // Mesuré juste après le rendu, avant que la page ne construise la
      // suite pendant ses moments libres.
      renderFeed();
      const journees = [...document.querySelectorAll('#feed section.day')];
      const derniere = journees[journees.length - 1];
      res.premier_morceau = {
        journees: journees.length,
        cartes: document.querySelectorAll('#feed .event').length,
        derniere_commence_avant_deux_ecrans: derniere.getBoundingClientRect().top < 2 * window.innerHeight,
        couvre_deux_ecrans: derniere.getBoundingClientRect().bottom >= 2 * window.innerHeight,
      };
      await pause(800);
      // A-15 : les enseignes, déclarées une fois, citées par les cartes.
      const enseignes = [...document.querySelectorAll('#feed svg.enseigne')];
      const symboles = document.querySelectorAll('.planche-enseignes symbol');
      const premiere = enseignes[0] && enseignes[0].querySelector('use');
      res.enseignes = {
        cartes: enseignes.length,
        textes_dans_les_cartes: document.querySelectorAll('#feed svg.enseigne text').length,
        toutes_citent: enseignes.every(s => {
          const u = s.querySelector('use');
          return u && document.getElementById(u.getAttribute('href').slice(1)) !== null;
        }),
        symboles: symboles.length,
        dessinee: !!premiere && premiere.getBBox().width > 0,
      };
      // A-15 : la recherche ne normalise plus rien à chaque frappe, et le
      // jour de Paris n'est demandé qu'une fois par filtrage.
      const vraiNorm = window.normSearch, vraiJour = window.aujourdhui;
      let normalisations = 0, jours = 0;
      window.normSearch = s => { normalisations++; return vraiNorm(s); };
      window.aujourdhui = () => { jours++; return vraiJour(); };
      state.search = 'le';
      const trouves = filtered().length;
      state.search = '';
      window.normSearch = vraiNorm;
      window.aujourdhui = vraiJour;
      res.recherche = { trouves_plus_de_cent: trouves > 100, normalisations, jours };
      // A-19 : plus rien de cliquable DANS un lien ; de vrais boutons ; le
      // lien du titre couvre la carte, les boutons passent dessus.
      // (l'ancienne carte, un lien entier, si la page n'a pas encore la nouvelle)
      const carte = document.querySelector('#feed article.event:has(.event-lien)')
        || document.querySelector('#feed a.event');
      const r = carte.getBoundingClientRect();
      const lieu = carte.querySelector('.event-venue').getBoundingClientRect();
      const agenda = carte.querySelector('[data-action="agenda"]').getBoundingClientRect();
      const sous = (x, y) => document.elementFromPoint(x, y);
      carte.scrollIntoView({ block: 'center' });
      await pause(200);
      const r2 = carte.getBoundingClientRect();
      const dy = r2.top - r.top;
      // La couche visuelle passe sous le texte (z-index -1) dans une carte
      // isolée : sans cela, le titre, qui n'est plus positionné, passerait
      // dessous, ou la couche sous le fond de la carte.
      const fond = carte.querySelector('.visual-bg');
      res.calques = [fond ? getComputedStyle(fond).zIndex : null, getComputedStyle(carte).isolation];
      res.cartes_accessibles = {
        dans_un_lien: document.querySelectorAll('#feed a button, #feed a [role="button"], #feed a [tabindex], #feed a a').length,
        boutons: [...new Set([...document.querySelectorAll('#feed .carte-bouton')].map(b => b.tagName))],
        lieu_ouvre_le_lien: !!(sous(lieu.left + 2, lieu.top + dy + lieu.height / 2) || { closest: () => null }).closest('.event-lien'),
        agenda_est_un_bouton: (sous(agenda.left + agenda.width / 2, agenda.top + dy + agenda.height / 2) || {}).dataset?.action === 'agenda',
        coin_ouvre_le_lien: !!(sous(r2.left + 6, r2.top + r2.height / 2) || { closest: () => null }).closest('.event-lien'),
      };
      // A-19 : le nombre de résultats et « aucun événement » sont annoncés.
      const annonce = document.getElementById('annonce')
        || { getAttribute: () => null, textContent: '' };   // page sans annonce
      const champ = document.getElementById('filterSearch');
      champ.value = 'aucun événement ne porte ce titre';
      champ.dispatchEvent(new Event('input', { bubbles: true }));
      await pause(700);
      const vide = norme(annonce.textContent);
      await effacer();
      champ.value = '';
      champ.dispatchEvent(new Event('input', { bubbles: true }));
      await pause(700);
      res.annonces = { role: annonce.getAttribute('role'), vide, plein: norme(annonce.textContent) };

      // Les familles se CHOISISSENT (25/11/2026) : toucher une famille
      // dans la barre d'une journée ne montre plus qu'elle ; en toucher une
      // seconde l'ajoute ; les retirer toutes les deux rend toute la
      // journée. Les deux premières familles actives de la première journée.
      await effacer();
      await pause(500);
      const jourF = () => document.querySelector('#feed section.day');
      const puceF = k => jourF().querySelector('.fam-chip[data-famille="' + k + '"]');
      const etatF = () => ({
        evenements: parseInt(jourF().querySelector('.db-count').textContent, 10),
        choisies: [...jourF().querySelectorAll('.fam-chip[aria-pressed="true"]')].map(c => c.dataset.famille),
        masquees: jourF().querySelectorAll('.fam-chip.masquee').length,
      });
      const actives = [...jourF().querySelectorAll('.fam-chip:not([disabled])')]
        .map(c => [c.dataset.famille, Number(c.querySelector('.fam-n').textContent)]);
      const [[f1, n1], [f2, n2]] = actives;
      const avantF = etatF();
      puceF(f1).click(); await pause(800);
      const unF = etatF();
      puceF(f2).click(); await pause(800);
      const deuxF = etatF();
      puceF(f1).click(); await pause(800);
      puceF(f2).click(); await pause(800);
      res.familles_choisies = { f1, n1, f2, n2, avant: avantF, un: unF, deux: deuxF, fin: etatF(),
                                familles: document.querySelectorAll('#feed section.day:first-of-type .fam-chip').length };
      await effacer();
    } else if (SCENARIOS === 'lot6') {
      // Audit, lot 6 : la page, sa logique et sa conformité.
      if (!sessionStorage.getItem('lot6')) {
        // A-40 : un vieux favori gardé AVANT l'ouverture quitte la mémoire
        // au chargement suivant.
        localStorage.setItem('nocturne:favoris', JSON.stringify(['Ancienne salle|Spectacle fini|2026-07-01']));
        sessionStorage.setItem('lot6', '1');
        location.reload();
        return;
      }
      res.favori_ancien_au_chargement = JSON.parse(localStorage.getItem('nocturne:favoris') || '[]');
      await effacer();
      window.scrollTo(0, 0);
      await pause(300);
      // A-17 : le bouton agenda d'une carte retrouve SA séance, heure
      // comprise, même quand le même titre se joue deux fois le même soir.
      // Le 3 octobre, « Le banquet d'Astérix » se donne deux fois au musée
      // des Confluences : la journée est amenée à l'écran, son groupe déplié.
      allerAu('2026-10-03');
      await pause(700);
      const groupe = [...document.querySelectorAll('#feed button.event[data-venue-day]')]
        .find(b => b.dataset.venueDay.includes('2026-10-03') && b.dataset.venueDay.includes('Confluences'));
      if (groupe) {
        groupe.click();
        await pause(500);
      }
      const cartes = [...document.querySelectorAll('#feed .event')];
      const vues = cartes.map(c => {
        const b = c.querySelector('[data-action="agenda"]');
        const e = b && CARTES.get(b.dataset.cle);
        return { e, heure: norme((c.querySelector('.event-time:not(.empty)') || {}).textContent) };
      }).filter(v => v.e);
      const soirs = new Map();
      for (const v of vues) {
        const k = cleEvenement(v.e) + '|' + v.e._date;
        soirs.set(k, (soirs.get(k) || new Set()).add(v.heure));
      }
      res.agenda_par_seance = {
        soirs_a_deux_seances: [...soirs.values()].filter(h => h.size > 1).length,
        heures_fausses: vues.filter(v => (v.e.time || '') !== v.heure).length,
      };
      // A-18 : la zone de toucher de l'étoile, de l'agenda et de YouTube.
      const zone = b => {
        const s = getComputedStyle(b, '::before');
        return Math.min(parseFloat(s.width), parseFloat(s.height));
      };
      res.zones_de_toucher = Math.min(...[...document.querySelectorAll('#feed .carte-bouton')]
        .slice(0, 60).map(zone));
      res.encre_discrete = getComputedStyle(document.documentElement).getPropertyValue('--ink-mute').trim();
      // A-11 : des événements abîmés ne font pas tomber la page.
      const lus = evenementsLisibles([
        { date_start: '2026-10-5', title: 'date mal écrite' },
        { date_start: '2026-02-30', title: 'date impossible' },
        { date_start: '2026-10-05', date_end: 'demain', title: 'fin illisible' },
        { date_start: '2026-10-05', title: 42, venue: 7, time: 2030 },
        { date_start: '2026-10-05', title: 'Juste', venue: 'Le Sucre', time: '24:00' },
        null, 'texte']);
      res.evenements_lisibles = lus.map(e => [e.title, e.venue, e.time]);
      // A-39 : le fichier d'agenda.
      const SAUT = String.fromCharCode(13, 10);
      const longue = 'SUMMARY:' + 'Soirée électro 🎛️ à la Croix-Rousse, ébène & été '.repeat(5);
      const pliee = ligneAgenda(longue);
      res.pliage = [pliee.split(SAUT + ' ').join('') === longue,
                    pliee.split(SAUT).every(l => new TextEncoder().encode(l).length <= 75),
                    pliee.split(SAUT).length > 1];
      res.heures_agenda = ['00:00', '9:30', '23:59', '24:00', '25:10', '20:60'].map(h => HEURE_AGENDA.test(h));
      const lienAbime = lienPropre({ venue: 'Salle inconnue', url: 'https://exemple.org/soir' + String.fromCharCode(10) + 'ee' });
      res.lien_propre = [lienAbime.includes(String.fromCharCode(10)), lienAbime.startsWith('https://exemple.org/'),
                         lienPropre({ venue: 'Salle inconnue', url: 'javascript:alert(1)' })];
      res.decalages_a_l_instant = [['2026-03-29', '01:30'], ['2026-03-29', '03:30'], ['2026-10-25', '01:30'],
                                   ['2026-10-25', '04:00'], ['2026-07-01', '21:00'], ['2026-12-01', '21:00']]
        .map(([j, h]) => decalageDeParis(j, h));
      // A-40 : une date d'adresse impossible ; les favoris d'événements passés.
      res.dates_valides = ['2026-10-01', '2026-02-29', '2028-02-29', '2026-13-45', '2026-10-5', '', null]
        .map(dateValide);
      const present = state.events[0];
      const avant = new Set(state.favoris);
      state.favoris = new Set(['Ancienne salle|Spectacle fini|2026-07-01',
                               'Ancienne salle|Hier encore|2026-09-20',
                               cleEvenement(present)]);
      elaguerLesFavoris();
      res.favoris_elagues = [...state.favoris].map(c => c === cleEvenement(present) ? 'présent' : c);
      state.favoris = avant;
      ecrireMemoire('nocturne:favoris', [...avant]);
      // A-14 : la place du programme est réservée tant qu'il est vide.
      const feed = document.getElementById('feed');
      const garde = [...feed.childNodes];
      feed.replaceChildren();
      res.place_reservee = Math.round(feed.getBoundingClientRect().height) >= window.innerHeight;
      feed.replaceChildren(...garde);
    } else if (SCENARIOS === 'recherche') {
      // Lot 4 (décembre 2026) : la recherche, puis les comptes, sur un fil
      // à eux.
      const taper = async texte => {
        const champ = document.getElementById('filterSearch');
        champ.value = texte;
        champ.dispatchEvent(new Event('input', { bubbles: true }));
        await pause(500);
      };
      const lis = id => norme(document.getElementById(id).textContent);
      const nombre = e => parseInt(norme(e.textContent), 10);
      const comptes = () => ({
        annonce: lis('annonce'),
        jours: [...document.querySelectorAll('#feed section.day')].slice(0, 3).map(j => [
          nombre(j.querySelector('.db-count')),
          [...j.querySelectorAll('.fam-n')].reduce((n, e) => n + nombre(e), 0),
          [...j.querySelectorAll('.ft-n')].reduce((n, e) => n + nombre(e), 0)]),
      });
      res.ruban = lis('sgRubanChiffres').split(' ✦ ')[0];
      res.pied = lis('footerIndex');
      res.tout = comptes();
      res.titres_de_puce = [...document.querySelectorAll('#feed section.day:first-of-type .fam-chip:not([disabled])')]
        .map(b => b.title);
      res.trouves = {};
      for (const q of ['camille chamoux', 'chamoux  Camille', 'humour', 'café-théâtre',
                       'jazz periscope', 'musique', "l'ete coeur", 'chamoux jazz', 'autre']) {
        await taper(q);
        res.trouves[q] = [...new Set(filtered().map(o => o.title))].sort();
        if (q === 'musique') res.bandeau_recherche = [lis('sgSous'), lis('sgAutoN'), lis('annonce')];
      }
      await taper('peintures');
      res.une_expo = [lis('sgSous').split(' · ')[0], lis('sgAutoN'), lis('annonce')];
      await taper('');
      await periode('weekend');
      res.weekend = [lis('sgGros'), lis('annonce')];
      await periode('all');
      icone('carte').click();
      await pause(700);
      res.carte = [lis('annonce'), norme(document.querySelector('.ct-compte').textContent)];
    } else if (SCENARIOS === 'mouvement') {
      // Le haut de la page bouge tant qu'il se voit, sans limite de durée,
      // et s'arrête hors de l'écran (M5.1).
      const sansFin = () => document.getAnimations().filter(a => a.playState === 'running'
        && a.effect.getComputedTiming().iterations === Infinity).length;
      const aller = async y => { scrollTo({ top: y, behavior: 'instant' }); await pause(700); };
      await aller(3000);
      res.plus_bas = sansFin();
      await aller(0);
      res.retour_en_haut = sansFin();
      // Le grand nombre saute environ toutes les 2,6 secondes, et plus du
      // tout une fois sorti de l'écran.
      let sauts = 0;
      const nombre = document.getElementById('sgGros');
      nombre.addEventListener('animationstart', () => { sauts++; });
      await pause(12000);
      res.sauts = [sauts];
      res.apres_douze_secondes = sansFin();
      await periode('weekend');
      await pause(500);
      res.apres_un_filtre = sansFin();
      await aller(3000);
      res.encore_plus_bas = sansFin();
      sauts = 0;
      await pause(3000);
      res.sauts.push(sauts);
    } else if (SCENARIOS === 'expositions') {
      // Lot 2 (décembre 2026) : les expositions, sur un fil à elles.
      res.jours = {};
      for (const o of state.occurrences.filter(estExposition)) {
        (res.jours[o.title] = res.jours[o.title] || []).push(o._date + (o._isLast ? ' fin' : ''));
      }
      const lis = id => norme(document.getElementById(id).textContent);
      res.bandeau = [lis('sgGros'), lis('sgSous'), lis('sgAutoN')];
      res.rubans = [lis('sgRubanChiffres').split(' ✦ ').slice(3, 5), lis('sgRubanSoir').split(' ✦ ')[0]];
      const expo = state.events.find(e => e.title === 'Peintures');
      const avant = new Set(state.favoris);
      // Gardée hier et avant-hier, la clé d'alors portait le premier jour.
      state.favoris = new Set([expo.venue + '|Peintures|2026-09-29', 'Le Sucre|Une soirée|2026-10-01']);
      elaguerLesFavoris();
      res.favoris = [...state.favoris];
      res.cle_demain = cleEvenement({ ...expo, date_start: '2026-10-02' }) === cleEvenement(expo);
      state.favoris = avant;
      ecrireMemoire('nocturne:favoris', [...avant]);
    } else if (SCENARIOS === 'carte') {
      // La vue carte (nouveauté n° 6). Premier passage : l'icône du menu, le
      // plan du 1er octobre, sa fiche, ses gestes, le calendrier, le retour
      // au programme. Second passage : la page rouverte par un lien.
      const etape = sessionStorage.getItem('essai-carte');
      if (etape) {
        const avant = JSON.parse(etape);
        res.carte = avant.carte;
        res.erreurs_premier_passage = avant.erreurs;
        res.carte_par_lien = {
          adresse: location.search,
          titre: norme((document.querySelector('.carte-vue .ct-jour') || {}).textContent),
          journees: document.querySelectorAll('#feed section.day').length,
          allumees: allumees(),
        };
      } else {
        const c = {};
        const jourDeListe = document.getElementById('day-2026-10-01');
        c.compte_de_la_liste = parseInt(jourDeListe.querySelector('.db-count').textContent, 10);
        icone('carte').click();
        await pause(800);
        c.adresse = location.search;
        c.menu = [allumees(), icone('carte').getAttribute('aria-current')];
        c.titre = norme(document.querySelector('.carte-vue .ct-jour').textContent);
        c.compte = norme(document.querySelector('.carte-vue .ct-compte').textContent);
        c.journees = document.querySelectorAll('#feed section.day').length;
        const cadre = document.querySelector('.carte-cadre');
        const fiche = document.querySelector('.carte-fiche');
        const pins = () => [...document.querySelectorAll('.carte-pin')];
        const nombre = b => Number(b.textContent.split(' · ').pop());
        const total = () => pins().reduce((s, p) => s + Number(p.textContent), 0)
          + [...document.querySelectorAll('[data-ailleurs]')].reduce((s, b) => s + nombre(b), 0);
        c.total = total();
        c.pastilles = pins().length;
        const rc = cadre.getBoundingClientRect();
        c.dans_le_cadre = pins().every(p => {
          const r = p.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
          return x >= rc.left && x <= rc.right && y >= rc.top && y <= rc.bottom;
        });
        const noms = [...document.querySelectorAll('.carte-nom:not([hidden])')].map(n => n.getBoundingClientRect());
        const boites = noms.concat(pins().map(p => p.getBoundingClientRect()));
        const couvre = (a, b) => a.left < b.right - 0.5 && b.left < a.right - 0.5
                              && a.top < b.bottom - 0.5 && b.top < a.bottom - 0.5;
        c.noms = noms.length;
        c.sans_chevauchement = boites.every((a, i) => boites.every((b, j) =>
          i === j || (i >= noms.length && j >= noms.length) || !couvre(a, b)));
        // Les tuiles : leurs adresses, et le cadre couvert jusqu'aux coins.
        const tuiles = [...document.querySelectorAll('.carte-tuiles img')];
        const rt = tuiles.map(i => i.getBoundingClientRect());
        const point = (x, y) => rt.some(r => x >= r.left && x <= r.right && y >= r.top && y <= r.bottom);
        c.tuiles = [tuiles.length > 0,
                    tuiles.every(i => /^https:[/][/]tile[.]openstreetmap[.]org[/]1[1-7][/][0-9]+[/][0-9]+[.]png$/.test(i.src)),
                    [[rc.left + 1, rc.top + 1], [rc.right - 1, rc.top + 1], [rc.left + 1, rc.bottom - 1],
                     [rc.right - 1, rc.bottom - 1]].every(([x, y]) => point(x, y))];
        c.projection = versLePlan(45.7578, 4.832, 12).map(Math.floor);
        // La fiche d'un lieu : ses soirées, des liens ; Échap la ferme et
        // rend la main à la pastille.
        const seul = pins().find(p => !p.classList.contains('groupe'));
        seul.click();
        await pause(300);
        const nomDuLieu = seul.getAttribute('aria-label').split(' : ')[0];
        // Les vraies cartes, sous le plan, avec leurs boutons.
        c.fiche = [!fiche.hidden,
                   fiche.querySelectorAll('.event').length === Number(seul.textContent),
                   norme(fiche.querySelector('.fl-nom').textContent).startsWith(nomDuLieu),
                   seul.classList.contains('choisi'),
                   document.activeElement === fiche.querySelector('.fiche-lieu'),
                   [...fiche.querySelectorAll('.event-lien')].every(a => a.target === '_blank' && /^https?:/.test(a.href)),
                   !!fiche.querySelector('.event .carte-etoile'),
                   fiche.getBoundingClientRect().top >= document.querySelector('.carte-boite').getBoundingClientRect().bottom];
        fiche.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        await pause(200);
        c.apres_echap = [fiche.hidden, document.activeElement === seul, seul.classList.contains('choisi')];
        // Les boutons + et −.
        const z0 = carte.z;
        document.querySelector('.carte-zoom [data-zoom="1"]').click();
        await pause(200);
        const z1 = carte.z;
        document.querySelector('.carte-zoom [data-zoom="-1"]').click();
        await pause(200);
        c.boutons_de_zoom = [z1 - z0, carte.z - z0];
        // Ctrl + molette zoome autour du pointeur : le lieu qui y était y
        // reste ; la molette seule ne zoome pas.
        const p0 = carte.places[0];
        const ecran = () => {
          const [x, y] = versLePlan(p0.pos[0], p0.pos[1], carte.z), r = cadre.getBoundingClientRect();
          return [r.left + cadre.clientWidth / 2 + x - carte.cx, r.top + cadre.clientHeight / 2 + y - carte.cy];
        };
        const [ax, ay] = ecran();
        const molette = ctrlKey => cadre.dispatchEvent(new WheelEvent('wheel',
          { deltaY: -100, ctrlKey, clientX: ax, clientY: ay, bubbles: true, cancelable: true }));
        const zm = carte.z;
        molette(false);
        await pause(100);
        const sansCtrl = carte.z - zm;
        molette(true);
        const pendantMolette = [carte.z === zm, cadre.classList.contains('zoom-en-cours')];
        await pause(500);
        const [bx, by] = ecran();
        c.molette = [sansCtrl, carte.z - zm, Math.round(Math.hypot(bx - ax, by - ay))];
        c.molette_en_continu = [pendantMolette, cadre.classList.contains('zoom-en-cours')];
        document.querySelector('.carte-zoom [data-zoom="-1"]').click();
        await pause(200);
        // Deux doigts écartés du simple au double : le plan suit sans être
        // reconstruit (zoom inchangé, agrandi tel quel) ; au lever, il est
        // reconstruit un cran plus près, et le point qui était sous le
        // milieu des doigts au début est sous leur milieu à la fin.
        const rp = cadre.getBoundingClientRect();
        const Wp = cadre.clientWidth, Hp = cadre.clientHeight, zp = carte.z;
        const monde = [carte.cx + 350 - Wp / 2, carte.cy + 200 - Hp / 2];
        const touche = (type, id, x, y) => cadre.dispatchEvent(new PointerEvent(type,
          { pointerId: id, pointerType: 'touch', isPrimary: id === 21, clientX: rp.left + x, clientY: rp.top + y, bubbles: true }));
        const unePastille = document.querySelector('.carte-pin'), unNom = document.querySelector('.carte-nom:not([hidden])');
        const largeur0 = unePastille.getBoundingClientRect().width;
        touche('pointerdown', 21, 300, 200);
        touche('pointerdown', 22, 400, 200);
        touche('pointermove', 22, 500, 200);
        const pendantPince = [carte.z === zp, cadre.classList.contains('zoom-en-cours'),
                              /scale[(](1[.]99|2)/.test(carte.calque.style.transform),
                              Math.abs(unePastille.getBoundingClientRect().width - largeur0) <= 1,
                              getComputedStyle(unNom).opacity === '0'];
        touche('pointerup', 22, 500, 200);
        touche('pointerup', 21, 300, 200);
        await pause(100);
        c.pince = [pendantPince, [Math.round(carte.z - zp), Math.round(Wp / 2 + monde[0] * 2 - carte.cx),
                                  Math.round(Hp / 2 + monde[1] * 2 - carte.cy), cadre.classList.contains('zoom-en-cours')]];
        // Au zoom, l'ancien fond reste dessous le temps que les nouvelles
        // tuiles arrivent (ici, bloquées par le banc : très vite).
        document.querySelector('.carte-zoom [data-zoom="-1"]').click();
        const fondsJusteApres = document.querySelectorAll('.carte-tuiles').length;
        await pause(600);
        c.ancien_fond = [fondsJusteApres, document.querySelectorAll('.carte-tuiles').length];
        // Le fondu d'un bouton, pour qui ne demande pas moins d'animations :
        // le plan s'agrandit d'abord tel quel, puis est reconstruit.
        const vraiMatchMedia = window.matchMedia;
        window.matchMedia = q => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} });
        const zf = carte.z;
        document.querySelector('.carte-zoom [data-zoom="1"]').click();
        await pause(80);
        const pendantFondu = [carte.z === zf, cadre.classList.contains('zoom-en-cours')];
        await pause(500);
        window.matchMedia = vraiMatchMedia;
        c.fondu = [pendantFondu, carte.z - zf, cadre.classList.contains('zoom-en-cours')];
        document.querySelector('.carte-zoom [data-zoom="-1"]').click();
        await pause(200);
        // Le doigt (ou la souris) fait glisser le plan ; un tremblé de moins
        // de 5 px n'est pas un glissé.
        const [cx0, cy0] = [carte.cx, carte.cy];
        const doigt = (type, x, y) => cadre.dispatchEvent(new PointerEvent(type,
          { pointerId: 7, pointerType: 'touch', isPrimary: true, clientX: x, clientY: y, bubbles: true }));
        doigt('pointerdown', 400, 300);
        doigt('pointermove', 403, 301);
        const tremble = [carte.cx - cx0, carte.cy - cy0];
        doigt('pointermove', 340, 270);
        doigt('pointerup', 340, 270);
        await pause(100);
        c.glisse = [tremble, [Math.round(carte.cx - cx0), Math.round(carte.cy - cy0)]];
        // Une pastille touchée au clavier après un glissé ouvre sa fiche.
        const encore = pins().find(p => !p.classList.contains('groupe'));
        encore.click();
        await pause(200);
        c.clavier_apres_glisse = !fiche.hidden;
        document.querySelector('.fiche-fermer').click();
        await pause(200);
        // Les flèches du clavier déplacent le plan.
        cadre.focus();
        const cx1 = carte.cx;
        cadre.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true, cancelable: true }));
        c.fleche = Math.round(carte.cx - cx1);
        // Une pastille de plusieurs lieux proches zoome sur eux.
        const groupe = pins().find(p => p.classList.contains('groupe'));
        const zg = carte.z;
        if (groupe) groupe.click();
        await pause(300);
        c.groupe = groupe ? [carte.z - zg, fiche.hidden] : null;
        // Une famille choisie dans l'en-tête du plan : les lieux des autres
        // s'en vont (depuis le 25/11/2026, une famille se choisit).
        const fam = document.querySelector('.carte-vue .fam-chip:not([disabled])');
        const cle = fam.dataset.famille, avantFamille = total();
        fam.click();
        await pause(500);
        c.famille = [document.querySelector('.carte-vue .fam-chip[data-famille="' + cle + '"]').getAttribute('aria-pressed'),
                     total() < avantFamille];
        document.querySelector('.carte-vue .fam-chip[data-famille="' + cle + '"]').click();
        await pause(500);
        c.famille.push(total() === avantFamille);
        // Le calendrier choisit la journée du plan ; les flèches de l'en-tête
        // passent à la suivante et reviennent.
        allerAu('2026-10-03');
        await pause(500);
        c.jour_choisi = [norme(document.querySelector('.ct-jour').textContent), location.search];
        // Rouvert, il montre ce jour en plein ; aujourd'hui, cerclé.
        icone('calendrier').click();
        await pause(200);
        const plein = document.querySelector('.cal-jour.ici'), auj = document.querySelector('.cal-jour.auj');
        c.jours_du_calendrier = [plein.dataset.jour, getComputedStyle(plein).backgroundColor,
                                 auj.dataset.jour, getComputedStyle(auj).borderTopColor];
        icone('calendrier').click();
        await pause(300);
        document.querySelector('.carte-saut[data-saut="1"]').click();
        await pause(500);
        c.suivant = norme(document.querySelector('.ct-jour').textContent);
        document.querySelector('.carte-saut[data-saut="-1"]').click();
        await pause(500);
        c.precedent = norme(document.querySelector('.ct-jour').textContent);
        // « tout effacer » garde la carte ; « programme » ramène les journées.
        await effacer();
        c.apres_effacer = !!document.querySelector('.carte-vue');
        icone('programme').click();
        await pause(800);
        c.retour = [location.search, document.querySelectorAll('#feed section.day').length > 0,
                    allumees(), !!document.querySelector('.carte-vue')];
        sessionStorage.setItem('essai-carte', JSON.stringify({ carte: c, erreurs: window.__erreurs }));
        location.href = location.pathname + '?vue=carte&jour=2026-10-03';
        return;
      }
    } else if (SCENARIOS === 'jours_fondus') {
      // Avec les fondus : le calendrier mène au jour touché, par-dessus des
      // journées qui, juste après un rendu, n'ont encore jamais été
      // affichées. On attend que la page s'arrête, puis on relève la
      // journée arrivée en haut de l'écran.
      res.jours_suivis = [];
      for (const iso of ['2026-10-01', '2026-10-07', '2026-10-14']) {
        window.scrollTo(0, 0);
        await effacer();
        await pause(400);
        allerAu(iso);
        for (let k = 0; k < 30 && window.scrollY === 0; k++) await pause(100);
        let y = -1, stable = 0;
        for (let k = 0; k < 100 && stable < 3; k++) {
          stable = window.scrollY === y ? stable + 1 : 0;
          y = window.scrollY;
          await pause(100);
        }
        const s = [...document.querySelectorAll('#feed section.day')]
          .find(s => s.getBoundingClientRect().bottom > 12);
        res.jours_suivis.push(s ? [s.id, Math.round(s.getBoundingClientRect().top)] : null);
      }
      res.familles_suivies = await familleAuMilieu();
    }
    res.erreurs_fin = window.__erreurs;
    await envoyer(res);
  } catch (e) {
    await envoyer({ echec: String(e && e.stack || e), erreurs: window.__erreurs });
  }
})();
