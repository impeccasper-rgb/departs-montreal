# Carnet d'amélioration continue

Chaque passage de l'agent d'amélioration prend le **premier élément non coché**, le réalise, vérifie avec `python3 scripts/smoke_test.py`, coche la case avec la date et ajoute une ligne au CHANGELOG. Un changement à la fois, petit et sûr. Jamais de donnée personnelle, de nouveau compte ou de service payant.

## À faire (ordre de priorité)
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
