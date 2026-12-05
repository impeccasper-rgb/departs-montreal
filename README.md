# Départs Montréal

Un outil **gratuit** pour découvrir les meilleures occasions de voyage au départ de Montréal : vols, tout-inclus et croisières, classés au **prix réel** (bagages et frais connus compris) et selon la **fiabilité** de chaque prix.

**Le site :** https://impeccasper-rgb.github.io/departs-montreal/

## Ce qui le distingue

- **Partir du budget, pas de la destination** : n'importe où, n'importe quand, depuis Montréal et les aéroports voisins (Saint-Hubert, Québec, Ottawa, Toronto, Plattsburgh, Burlington, New York, Boston). Le trajet jusqu'à l'aéroport reste à la charge du voyageur et n'est pas ajouté au prix.
- **Vos disponibilités d'abord** : inscrivez vos plages libres (même floues) ; chaque offre vous dit si elle *tient dedans*.
- **Une couche d'honnêteté** : chaque prix a une source, une heure et un niveau de confiance (vu chez la compagnie, sur Google Flights, sur une page de route, chez un publicateur de deals…). Les prix barrés des voyagistes ne comptent pas comme rabais. Les agences en ligne et les billets séparés sont toujours signalés.
- **Comparer côte à côte** prix, escales, durée, horaires, bagages, canal de réservation et risques.
- **Codes promo du jour** et **alertes** (grèves, dates interdites).
- **Historique des prix** construit jour après jour, pour juger une offre contre la normale de sa propre route.

## Planificateur multi-destination

Google Flights oblige à fixer chaque date d'un voyage multi-destination et ne dit jamais qu'un autre hub ou d'autres dates coûteraient moins cher. Ici, on donne des étapes souples (« Europe, la ville la moins chère, 2 à 5 nuits, facultative » puis « Thaïlande, n'importe où, 8 à 14 nuits ») et une fenêtre. Toutes les 2 heures, `scripts/fetch_legs.py` relève le prix aller simple le moins cher de chaque jour sur environ 1 170 tronçons (cache Aviasales via l'API Data de Travelpayouts). La page combine ensuite ces tronçons par programmation dynamique, en quelques dixièmes de seconde, et affiche les 10 meilleures combinaisons. Ce sont des billets séparés : le voyageur choisit sa correspondance minimum (jauge de risque, de 1 h 30 à « J'en profite » quelques nuits). Chaque itinéraire s'ouvre en un clic dans Google Flights, dates et escales déjà remplies, pour vérifier le billet unique.

## Vérification en direct

Deux sources gratuites, chacune dans son forfait sans frais, vérifient chaque jour les offres automatiques les plus prometteuses sur Google Flights : SerpApi (secret `SERPAPI_KEY`, 8 recherches par jour au plus) et Bright Data (secret `BRIGHTDATA_TOKEN`, 3 000 résultats par mois au plus, budget réservé avant chaque collecte, aucun appel sur une simple mise à jour du code). Un prix confirmé passe en « vérifié sur Google Flights » pour 4 jours, avec le bas de la fourchette habituelle de Google comme référence ; un vol que SerpApi déclare introuvable est retiré.

## Forfaits des voyagistes

Environ toutes les 6 heures, `scripts/fetch_packages.py` relève les forfaits vol + hôtel + transferts au départ de Montréal publiés par **Sunwing** (fichiers de données de ses pages de promotions) et **Transat** (données de ses pages « dernière minute ») : quelques centaines de forfaits, tout-inclus ou non, avec hôtel, étoiles, dates, formule repas, prix par adulte (occupation double, taxes incluses) et lien de réservation. Résultat dans `data/packages.json`, historique des prix dans `data/packages_hist.json`. Rythme modéré (une requête toutes les 2 secondes, une vingtaine par voyagiste), aucun contournement : si un voyagiste refuse ou affiche un défi anti-robot, on garde les données précédentes et on n'insiste pas. Les moteurs de réservation protégés par un service anti-robot (book.sunwing.ca, par exemple) ne sont pas interrogés. Le prix affiché est celui du voyagiste : le trajet jusqu'à l'aéroport n'y est jamais ajouté.

## Comment ça marche

1. **Toutes les 2 heures**, une tâche GitHub Actions (`.github/workflows/releve.yml`) relève les flux publics des publicateurs d'aubaines et, si les clés sont fournies, des prix en cache (Travelpayouts) et des fourchettes de prix habituels (SerpApi). Résultats dans `data/signals.json` et `data/tp_*.json`. Ce sont des **signaux non vérifiés**.
2. **Chaque matin**, une veille par IA lit ces signaux et une trentaine de sources (compagnies, voyagistes, pages de route), **confirme les prix chez le vendeur** quand c'est possible, calcule le Deal Score et publie `data/public.json`.
3. Le site (`index.html`, une seule page statique) lit ces fichiers. Vos réglages (disponibilités, liste de suivi, réactions) restent **dans votre navigateur**.

## La note d'aubaine (ex-Deal Score)

Score = **valeur** (économie démontrée, coût réel au km ou à la nuit, qualité, rareté prouvée, adéquation à vos disponibilités) **× confiance** dans le prix. Une piste non vérifiée ne peut pas être « exceptionnelle ». La méthode complète est affichée dans l'onglet *Système* du site.

## Règles

- Aucun prix inventé ; chaque offre renvoie à sa source.
- Aucune réservation, aucun compte, aucune publicité, aucun pistage.
- Respect des conditions d'utilisation des sites : flux publics, consultation raisonnable, aucun contournement de blocage. Le projet n'extrait pas lui-même Google Flights, Kayak ou Skyscanner : les vérifications en direct passent par deux services tiers (SerpApi, Bright Data), selon leurs conditions et dans leurs forfaits gratuits, à quelques recherches par jour.
- Les prix changent vite : **confirmez toujours chez le vendeur avant de réserver**.

## Contribuer

Une source à ajouter, une route à suivre (`data/watch_routes.json`), une erreur ? Ouvrez une *issue* ou une demande de modification.

Tous droits réservés depuis le 3 décembre 2026 (voir LICENSE ; les versions antérieures restent sous licence MIT). Les données de prix appartiennent à leurs sources respectives et sont reprises à titre informatif avec lien vers l'original.
