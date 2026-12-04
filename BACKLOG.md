# Carnet d'amélioration continue

Chaque passage de l'agent d'amélioration prend le **premier élément non coché**, le réalise, vérifie avec `python3 scripts/smoke_test.py`, coche la case avec la date et ajoute une ligne au CHANGELOG. Un changement à la fois, petit et sûr. Jamais de donnée personnelle, de nouveau compte ou de service payant.

## À faire (ordre de priorité)
- [ ] Planificateur : vérifier en direct (SerpApi, dans le relevé toutes les 2 h) les billets aller-retour du cache `tp_latest` les plus utilisés par le planificateur (Montréal ⇄ grands hubs long-courriers), et afficher « introuvable sur Google Flights » ou le prix Google quand il diffère. Constat du 3 déc. : YUL ⇄ BKK 22 mars–14 avr. à 1 396 $ dans le cache, bien réel sur Aviasales mais via San Francisco et Manille (31 h à l'aller, plus de 2 jours au retour, arrivée le 16 avril) ; 1 667 $ au plus bas sur Google Flights.
- [ ] Planificateur : garder les durées (`duration_to`, `duration_back` de l'API Travelpayouts) dans `tp_latest.json` (scripts/fetch_signals.py) et appliquer aux billets aller-retour le filtre « Durée max. d'un vol » et l'heure d'arrivée réelle ; aujourd'hui, un aller-retour du cache n'a ni durée ni horaire.
- [x] 2026-12-03 Accueil (revue marketing) : bandeau statique « Gratuit · sans compte · sans pub · mis à jour toutes les 2 h » ; sous-titre « Où partir de Montréal pour ton budget ? Le vrai prix, avec la fiabilité de chaque prix. » ; garder le H1 actuel (référencement). Dans `head()`, quand aucune disponibilité n'est saisie, remplacer « 0 compatibles » par le lien « Ajoute tes congés : on te montre ce qui tient dedans → » (ouvre l'onglet des disponibilités). Tout chiffre affiché vient des données, jamais écrit en dur.
- [x] 2026-12-03 Onglets : libellés « Aubaines » · « Planifier » · « Vols » · « Tout-inclus et croisières » · « Mes congés » · « Ma liste » · « Outils » (garder les identifiants actuels pour ne casser aucun lien).
- [ ] Carte : une ligne de confiance sous le prix, toujours au même endroit, calculée depuis `verified_at` et le niveau de confiance : « ✔ Vérifié chez la compagnie · il y a X h », « ◐ Vu sur Google Flights · il y a X h », « ⚠ Prix du marché à confirmer · vu il y a X j » ; « âge inconnu » si la date manque.
- [ ] Pied de page et onglet Outils (#plus) : section « Comment on se finance » : « Départs Montréal est gratuit et le restera. Aucun lien partenaire ni publicité pour l'instant. Si un lien rapporte un jour une commission, il sera marqué « partenaire », n'influencera jamais le classement, et on t'enverra vers la compagnie quand c'est moins cher, même si on n'y gagne rien. » Puis 6 règles : toutes les aubaines gratuites, pour tous, au même moment ; le classement ne lit jamais l'argent ; le lien le moins cher passe d'abord ; tout ce qui rapporte est étiqueté ; aucune donnée personnelle vendue ni partagée ; bilan public des revenus et des coûts chaque trimestre. (Ne pas écrire que le code est public : il ne le sera plus.)
- [ ] « Deal Score » devient « Note d'aubaine », avec l'infobulle « Note = économie réelle × fiabilité du prix. Un prix non vérifié ne peut jamais être noté « exceptionnel ». » Vérifier dans le calcul que c'est vrai ; sinon, l'imposer (plafond pour les prix non vérifiés).
- [ ] Formulaire de l'accueil : 3 champs dans l'ordre « Mon budget max. », « Quand », « Vers » ; bouton « Voir où je peux aller » ; « De » et « Durée » sous « Plus d'options » ; tri par prix quand un budget est saisi ; supprimer `#q` (doublon de `#sq`) ; sous 760 px, bande de filtres repliée dans un bouton « Filtres (n) ». Vérifier à 360 px.
- [ ] Forfaits : filtre « Repas » dans Explorer (tout-inclus, petit-déjeuner, sans repas) et étiquette visible sur les cartes de forfaits non tout-inclus (`data/packages.json`, tag `sans-tout-inclus`).
- [ ] Forfaits : ajouter d'autres voyagistes à `scripts/fetch_packages.py` (Vacances Air Canada, itravel2000, Red Tag, Vacances WestJet) si leurs pages publiques exposent des données lisibles sans contourner de protection anti-robot ; sinon le noter ici.
- [ ] Forfaits : bouton « Voir tous les forfaits chez le voyagiste » (moteur de recherche Sunwing ou Transat avec la destination et les dates déjà remplies) dans le tiroir de détail et sous les résultats d'Explorer.
- [ ] Formulaire public « Signaler une aubaine » (le lien GitHub ne marchera plus quand le dépôt sera privé) : formulaire gratuit sans compte pour le visiteur.
- [x] 2026-12-03 Planificateur multi-destination (#circuit) : calendriers aller simple relevés toutes les 2 h sur ~1 170 tronçons (`scripts/fetch_legs.py`), optimisation par programmation dynamique (dates, hubs, étapes facultatives, entrée et sortie par des villes différentes, ordre libre), liens de vérification par vol et en billet unique.
- [ ] Planificateur : vérifier après 24 h de relevés la couverture réelle (`data/legs_log.json`) ; si des corridors restent vides, ajuster le graphe ou la méthode d'appel.
- [x] 2026-12-03 Revue du co-superviseur : vols décodés (changement d'aéroport, attente, date où le prix a été vu), filtre de durée par vol, sonde de marché (ca/us/fr), historique dédoublonné, anomalies après 3 jours de relevés, état protégé, filtre de confidentialité sans mot-clé personnel.
- [x] 2026-12-03 Planificateur : quatre façons de voyager et jauge de risque des correspondances (demande de l'utilisateur : pas de nuit imposée, au moins 1 h 30).
- [x] 2026-12-03 Stratégie aller-retour Montréal ⇄ hub + allers simples ; positionnement Toronto/New York/Boston ; couverture affichée.
- [ ] PRIORITÉ — Remplir les tronçons Montréal (suite) (goulot : 3,4 jours avec prix sur 150) : combiner les billets aller-retour Montréal ⇄ hub en cache (tp_latest.json) avec des allers simples depuis le hub (recherche imbriquée dans plan()), puis essayer un relevé aller simple « Montréal vers partout » par mois. Afficher la couverture (« Montréal → Lisbonne : 7 jours connus sur 150 »).
- [ ] Test de régression de plan() dans smoke_test.py : petit jeu fixe comparé à une recherche exhaustive, et un cas « vol avec escale » pour le décodeur.
- [ ] Vérifications en direct sur les tronçons Montréal des plans affichés (là où le cache est le plus mince), pas seulement sur les offres automatiques.
- [ ] Planificateur : plusieurs vols par jour et par tronçon (aujourd'hui seulement le moins cher), pour trouver des correspondances plus confortables ; garder le plus tôt et le plus tard de chaque jour.
- [ ] Planificateur : « le prix de chaque contrainte » (ex. : partir 2 jours plus tôt = −120 $, une nuit de plus à Lisbonne = −80 $), calculé à partir des mêmes calendriers.
- [ ] Planificateur : structures imbriquées (aller-retour Montréal–hub autour d'un aller-retour hub–Asie) à partir des prix aller-retour en cache.
- [ ] Taux de tenue public : chaque semaine, la veille revérifie un échantillon de prix en cache chez le vendeur et publie le pourcentage qui tient.
- [ ] Planificateur : lien de partage (étapes et fenêtre encodées dans l'adresse) et bouton « Suivre cet itinéraire ».
- [ ] Planificateur : départ depuis Ottawa, Québec, Burlington ou Plattsburgh (le trajet jusqu'à l'aéroport n'est jamais ajouté au prix : décision du 3 déc.).
- [ ] Planificateur : alléger legs.json (index des compagnies, découpage par région chargé à la demande) si le fichier dépasse 3 Mo.
- [x] 2026-12-03 Pied de page : liens visibles « S'abonner » (flux RSS `data/feed.xml`, agenda `data/calendar.ics`) et « Signaler une aubaine » (formulaire GitHub `issues/new?template=signaler-une-aubaine.yml`).
- [x] 2026-12-03 Cartes « prix du marché » : afficher « −X % · N relevés » quand une référence existe, et « référence en construction » sinon.
- [ ] Calendrier des prix par destination : `build_auto.py` ajoute à chaque offre automatique `alt_dates` (autres dates relevées pour la même destination, prix) ; le tiroir de détail affiche une mini-grille date → prix (style Kiwi), la date la moins chère en évidence.
- [ ] Premier visiteur : bandeau repliable « Comment lire ce site » (note = économie × confiance, prix avec frais connus, piste vs vérifié), mémorisé dans le navigateur.
- [ ] Accueil : rangée « Escapades de week-end » (2 à 4 nuits, départ jeudi-samedi) à partir des offres automatiques.
- [ ] Tiroir de détail : lien vers l'avis aux voyageurs du pays (voyage.gc.ca) et rappel des documents d'entrée.
- [ ] Vue « Destination » (lien #d-CODE) : toutes les offres vers une ville, courbe des prix relevés, meilleures dates.
- [ ] Performance : n'afficher que 60 cartes par grille avec un bouton « Voir plus » ; alléger public.json (retirer les champs non affichés).
- [ ] Accessibilité : contraste des étiquettes, focus visibles, libellés ARIA des cartes ; vérification à 360 px de large.
- [ ] Historique par route : `build_auto.py` exporte une série compacte (prix minimal par jour relevé) pour les 40 routes les plus suivies ; l'onglet Historique l'affiche.
- [ ] Signaux : extraire prix et destination des titres du fil (expressions régulières prudentes) pour les relier aux offres existantes.
- [ ] Partage : image d'aperçu (Open Graph) et titre dynamique quand on ouvre un lien #o-ID.

## Fait
- [x] 2026-12-03 Mise à jour automatique gratuite toutes les 2 h (GitHub Actions), prix du marché Travelpayouts, flux RSS, agenda, alertes Telegram facultatives, formulaire de signalement.
