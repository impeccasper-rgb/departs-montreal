"""Forfaits vacances (vol + hôtel + transferts) relevés chez les voyagistes, sans IA.

Sunwing : les pages « promotions » de sunwing.ca sont un site statique (Gatsby) dont les données sont
publiées dans un fichier page-data.json par page : hôtel, étoiles, date, durée, ville de départ,
formule repas, prix par adulte (occupation double, taxes incluses), ancien prix, lien de réservation.
Une requête par page, toutes les 6 heures environ, avec une pause entre deux pages : c'est moins que
ce que charge un seul visiteur qui parcourt le site.

Garde-fous : aucun contournement. Si le voyagiste refuse (403, 429, défi anti-robot), on garde les
dernières données connues et on le note dans le journal ; on ne réessaie qu'au passage suivant.
Le moteur de réservation (book.sunwing.ca) est protégé par un service anti-robot : on ne l'interroge pas.

Sortie : DATA_DIR/packages.json (publié) et packages_hist.json (historique des prix par forfait, publié aussi :
ce ne sont que des prix).
"""
import datetime, json, os, statistics, sys, time, urllib.request, urllib.error

DATA = os.environ.get('DATA_DIR') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')
NOW = datetime.datetime.now(datetime.timezone.utc)
TODAY = NOW.date()
UA = 'Mozilla/5.0 (compatible; DepartsMontreal/1.0; +https://impeccasper-rgb.github.io/departs-montreal/)'
SW = 'https://www.sunwing.ca'
SLUGS = ['last-minute-vacations', 'all-inclusive-vacation-packages', 'christmas-vacation-deals', 'do-it-all-in-mexico', 'exclusives',
         'adult-vacations', 'family-vacations', 'luxury-vacations', 'smile-resorts', 'solo-travel', 'family-of-five-vacations']
GATEWAYS = {'YUL'}                 # Montréal (Québec et Ottawa possibles plus tard : YQB, YOW)
PER_SLOT = 4                       # au plus 4 hôtels par (destination, date de départ), les moins chers
MAX_DEALS = 600
EVERY_H = 5.5

C, AN, AC = 'Caraïbes', 'Amérique du Nord', 'Amérique centrale'
# destination Sunwing -> (aéroport, latitude, longitude, région) ; coordonnées de la zone hôtelière, approximatives
PLACES = {
    'Cancun': ('CUN', 21.13, -86.75, AN), 'Playa Mujeres': ('CUN', 21.24, -86.80, AN), 'Riviera Maya': ('CUN', 20.63, -87.07, AN),
    'Isla Holbox': ('CUN', 21.52, -87.38, AN), 'Cozumel': ('CZM', 20.51, -86.95, AN), 'Puerto Vallarta': ('PVR', 20.65, -105.23, AN),
    'Riviera Nayarit': ('PVR', 20.75, -105.33, AN), 'Mazatlán': ('MZT', 23.24, -106.43, AN), 'Mazatlan': ('MZT', 23.24, -106.43, AN),
    'Los Cabos': ('SJD', 22.95, -109.80, AN), 'Huatulco': ('HUX', 15.77, -96.13, AN), 'Ixtapa': ('ZIH', 17.66, -101.60, AN),
    'Puerto Plata': ('POP', 19.79, -70.69, C), 'Punta Cana': ('PUJ', 18.68, -68.41, C), 'Miches': ('PUJ', 18.98, -69.05, C),
    'La Romana': ('LRM', 18.42, -68.97, C), 'Samana': ('AZS', 19.20, -69.33, C), 'Samaná': ('AZS', 19.20, -69.33, C),
    'Santo Domingo': ('SDQ', 18.45, -69.65, C), 'Montego Bay': ('MBJ', 18.47, -77.92, C), 'Negril': ('MBJ', 18.27, -78.35, C),
    'Ocho Rios': ('MBJ', 18.41, -77.10, C), 'Jamaïque': ('MBJ', 18.45, -77.60, C), 'Runaway Bay': ('MBJ', 18.46, -77.33, C),
    'Grand Bahama': ('FPO', 26.53, -78.70, C), 'Nassau': ('NAS', 25.05, -77.35, C), 'Saint-Martin': ('SXM', 18.04, -63.06, C),
    'Aruba': ('AUA', 12.52, -70.03, C), 'Curaçao': ('CUR', 12.17, -68.98, C), 'Varadero': ('VRA', 23.15, -81.25, C),
    'Cayo Coco': ('CCC', 22.54, -78.36, C), 'Cayo Santa Maria': ('SNU', 22.66, -79.00, C), 'Holguin': ('HOG', 21.07, -75.70, C),
    'Roatan': ('RTB', 16.32, -86.52, AC), 'Liberia': ('LIR', 10.59, -85.54, AC), 'Nicaragua': ('MGA', 11.82, -86.51, AC),
    'Panama': ('PTY', 8.98, -79.52, AC), 'Playa Blanca-Playa Bonita': ('RIH', 8.37, -80.13, AC), 'Belize': ('BZE', 17.50, -88.20, AC),
}
COUNTRY = {'Mexique': AN, 'République dominicaine': C, 'Jamaïque': C, 'Bahamas': C, 'St Maarten': C, 'Cuba': C, 'Aruba': C,
           'Curaçao': C, 'Honduras': AC, 'Costa Rica': AC, 'Nicaragua': AC, 'Panama': AC, 'Belize': AC, 'Guatemala': AC, 'Salvador': AC}


def load(name, default):
    try:
        with open(os.path.join(DATA, name)) as f:
            return json.load(f)
    except Exception:
        return default


def save(name, obj):
    with open(os.path.join(DATA, name), 'w') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))


def get_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json', 'Accept-Language': 'fr-CA,fr;q=0.9'})
    with urllib.request.urlopen(req, timeout=40) as r:
        raw = r.read()
    if raw[:1] not in (b'{', b'['):
        raise ValueError('réponse non JSON (page de défi anti-robot ?)')
    return json.loads(raw)


def offers_in(o, out):
    if isinstance(o, dict):
        if isinstance(o.get('Offers'), list):
            out.extend(x for x in o['Offers'] if isinstance(x, dict))
            return
        for v in o.values():
            offers_in(v, out)
    elif isinstance(o, list):
        for v in o:
            offers_in(v, out)


def fmt_day(d):
    m = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.'][d.month - 1]
    return f"{d.day} {m}"


def sunwing(log):
    found = {}
    for slug in SLUGS:
        url = f'{SW}/page-data/fr/promotion/packages/{slug}/page-data.json'
        try:
            j = get_json(url)
        except urllib.error.HTTPError as ex:
            log.append(f'Sunwing {slug} : HTTP {ex.code}')
            if ex.code in (403, 429):
                log.append('Sunwing refuse les requêtes : arrêt pour ce passage (aucun contournement)')
                return found, False
            continue
        except Exception as ex:
            log.append(f'Sunwing {slug} : {str(ex)[:80]}')
            continue
        offs = []
        offers_in(j, offs)
        n = 0
        for x in offs:
            try:
                gw = (x.get('Gateway') or {}).get('Code')
                if gw not in GATEWAYS or x.get('OfferType', 'Package') != 'Package':
                    continue
                acc = x.get('AccommodationInfo') or {}
                dest = x.get('Destination') or {}
                start = datetime.date.fromisoformat(str(x['DepartureDate'])[:10])
                dur = int(x['Duration'])
                price = float(x['Price'])
            except Exception:
                continue
            if start <= TODAY or price <= 0:
                continue
            key = f"sw-{gw.lower()}-{str(acc.get('AccommodationCode') or acc.get('AccommodationName', '')).lower()}-{start.isoformat()}-{dur}"
            old = found.get(key)
            if old and old['price'] <= price:
                continue
            found[key] = {'gw': gw, 'acc': acc, 'dest': dest, 'start': start, 'dur': dur, 'price': price,
                          'reg': x.get('RegPrice'), 'meal': x.get('MealPlan') or '', 'deep': x.get('DeepLink') or '', 'slug': slug}
            n += 1
        log.append(f'Sunwing {slug} : {len(offs)} offres, {n} retenues')
        time.sleep(2)
    return found, True


def main():
    if os.environ.get('EVENT') == 'push':
        print('Forfaits : passage déclenché par une mise à jour du code, aucune requête')
        return
    prev = load('packages.json', {})
    last = prev.get('fetched_at')
    if last and os.environ.get('EVENT') != 'workflow_dispatch':
        age = (NOW - datetime.datetime.fromisoformat(last)).total_seconds() / 3600
        if age < EVERY_H:
            print(f'Forfaits : relevé il y a {age:.1f} h, prochain relevé après {EVERY_H} h')
            return
    log = []
    found, ok = sunwing(log)
    if not found:
        print('Forfaits : aucune offre relevée, données précédentes conservées ·', ' · '.join(log))
        st = load('packages_log.json', [])
        save('packages_log.json', (st + [[NOW.isoformat()] + log])[-40:])
        return

    hist = load('packages_hist.json', {})
    day = TODAY.isoformat()
    for k, f in found.items():                     # historique : un prix par jour et par forfait
        h = [p for p in hist.get(k, []) if p[0] != day] + [[day, round(f['price'])]]
        hist[k] = h[-30:]
    hist = {k: v for k, v in hist.items() if v and v[-1][0] >= (TODAY - datetime.timedelta(days=60)).isoformat()}

    # au plus PER_SLOT hôtels par (destination, date), les moins chers ; puis plafond global
    slots = {}
    for k, f in found.items():
        slots.setdefault((f['gw'], f['dest'].get('Name'), f['start'], f['dur']), []).append((f['price'], k))
    keep = set()
    for lst in slots.values():
        keep.update(k for _, k in sorted(lst)[:PER_SLOT])
    stamp = NOW.isoformat()
    deals = []
    for k in keep:
        f = found[k]
        name = f['dest'].get('Name') or ''
        country = f['dest'].get('CountryName') or ''
        iata, lat, lon, region = PLACES.get(name, (None, None, None, COUNTRY.get(country, '')))
        hotel = (f['acc'].get('AccommodationName') or '').strip()
        end = f['start'] + datetime.timedelta(days=f['dur'])
        price = round(f['price'])
        meal = f['meal']
        ti = meal.lower().startswith('tout')
        d = {
            'id': k, 'category': 'tout-inclus' if ti else 'forfait',
            'title': f"{hotel} ({name}) : {price} $ par adulte, {f['dur']} nuits",
            'origin': f['gw'], 'destination': iata, 'destination_city': name, 'country': country, 'region': region, 'lat': lat, 'lon': lon,
            'trip_type': 'aller-retour', 'date_start': f['start'].isoformat(), 'date_end': end.isoformat(), 'dates_kind': 'itinéraire',
            'nights': f['dur'], 'price_cad': price,
            'price_basis': 'par adulte, occupation double, taxes et frais inclus (vol + hôtel + transferts)',
            'hotel': hotel, 'hotel_rating': f['acc'].get('StarRating'), 'inclusions': f"{meal} · vol + hôtel + transferts" if meal else 'vol + hôtel + transferts',
            'airline': 'Sunwing / WestJet', 'source_name': 'Sunwing (page promotions, relevé automatique)',
            'source_url': f"{SW}/fr/promotion/packages/{f['slug']}", 'booking_url': f['deep'] if f['deep'].startswith('https://') else f"{SW}/fr/promotion/packages/{f['slug']}",
            'booking_channel': 'voyagiste', 'status': 'vérifié', 'confidence_tier': 'vendeur', 'verified_at': stamp,
            'verification_notes': f"Prix affiché par Sunwing sur sa page de promotions, relevé automatiquement le {fmt_day(TODAY)}. Le prix final se confirme sur sunwing.ca (il peut changer).",
            'tags': ['sunwing', 'auto-forfait'] + ([] if ti else ['sans-tout-inclus']),
        }
        h = hist.get(k, [])
        days = {p[0] for p in h}
        if len(days) >= 3:
            med = statistics.median(p[1] for p in h)
            d.update({'baseline_cad': round(med), 'baseline_kind': 'historique', 'baseline_n': len(days),
                      'baseline_source': f"Médiane des prix relevés chez Sunwing pour ce forfait ({len(days)} jours)"})
            d['history'] = [{'t': p[0], 'p': p[1]} for p in h]
        elif f.get('reg') and float(f['reg']) > price:
            d.update({'baseline_cad': round(float(f['reg'])), 'baseline_kind': 'marketing', 'baseline_source': 'Prix barré affiché par Sunwing (« était »), non vérifié'})
        stars = f['acc'].get('StarRating')
        d['why'] = f"{meal or 'Forfait'}{f', {stars} étoiles' if stars else ''}, {f['dur']} nuits, vol + hôtel + transferts au départ de Montréal."
        deals.append({kk: v for kk, v in d.items() if v not in (None, '', [])})
    deals.sort(key=lambda d: (d['date_start'], d['price_cad']))
    deals = sorted(deals, key=lambda d: d['price_cad'] / max(1, d['nights']))[:MAX_DEALS]
    deals.sort(key=lambda d: (d['date_start'], d['price_cad']))
    save('packages.json', {'generated_at': stamp, 'fetched_at': stamp, 'sources': ['Sunwing'], 'count': len(deals), 'deals': deals})
    save('packages_hist.json', hist)
    st = load('packages_log.json', [])
    save('packages_log.json', (st + [[stamp] + log + [f'{len(deals)} forfaits publiés sur {len(found)} relevés']])[-40:])
    print(f"Forfaits : {len(deals)} publiés sur {len(found)} relevés ·", ' · '.join(log))


if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    main()
