# Carnet d'amélioration continue

Chaque passage de l'agent d'amélioration prend le **premier élément non coché**, le réalise, vérifie avec `python3 scripts/smoke_test.py`, coche la case avec la date et ajoute une ligne au CHANGELOG. Un changement à la fois, petit et sûr. Jamais de donnée personnelle, de nouveau compte ou de service payant.

## À faire (ordre de priorité)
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
- [ ] Planificateur : départ depuis Ottawa, Québec, Burlington ou Plattsburgh (coût du trajet au sol ajouté) et positionnement par autocar vers New York ou Boston.
- [ ] Planificateur : alléger legs.json (index des compagnies, découpage par région chargé à la demande) si le fichier dépasse 3 Mo.
- [x] 2026-12-03 Pied de page : liens visibles « S'abonner » (flux RSS `data/feed.xml`, agenda `data/calendar.ics`) et « Signaler une aubaine » (formulaire GitHub `issues/new?template=signaler-une-aubaine.yml`).
- [x] 2026-12-03 Cartes « prix du marché » : afficher « −X % · N relevés » quand une référence existe, et « référence en construction » sinon.
- [ ] Calendrier des prix par destination : `build_auto.py` ajoute à chaque offre automatique `alt_dates` (autres dates relevées pour la même destination, prix) ; le tiroir de détail affiche une mini-grille date → prix (style Kiwi), la date la moins chère en évidence.
- [ ] Premier visiteur : bandeau repliable « Comment lire ce site » (Deal Score = valeur × confiance, prix porte-à-porte, piste vs vérifié), mémorisé dans le navigateur.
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
