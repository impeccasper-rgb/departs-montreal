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
import datetime, json, os, statistics, sys, time, urllib.parse, urllib.request, urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from build_auto import REG          # pays (code ISO) -> région

DATA = os.environ.get('DATA_DIR') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')
NOW = datetime.datetime.now(datetime.timezone.utc)
TODAY = NOW.date()
UA = 'Mozilla/5.0 (compatible; DepartsMontreal/1.0; +https://impeccasper-rgb.github.io/departs-montreal/)'
SW = 'https://www.sunwing.ca'
SLUGS = ['last-minute-vacations', 'all-inclusive-vacation-packages', 'christmas-vacation-deals', 'do-it-all-in-mexico', 'exclusives',
         'adult-vacations', 'family-vacations', 'luxury-vacations', 'smile-resorts', 'solo-travel', 'family-of-five-vacations']
GATEWAYS = {'YUL'}                 # Montréal (Québec et Ottawa possibles plus tard : YQB, YOW)
PER_SLOT = 4                       # au plus 4 hôtels par (destination, date de départ), les moins chers
MAX_DEALS = 900
EVERY_H = 5.5

C, AN, AC = 'Caraïbes', 'Amérique centrale', 'Amérique centrale'   # le Mexique est classé avec l'Amérique centrale, comme pour les vols (build_auto.REG)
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
    'Panama': ('PTY', 8.98, -79.52, AC), 'Ville de Panama': ('PTY', 8.98, -79.52, AC), 'Playa Blanca': ('RIH', 8.37, -80.13, AC), 'Playa Bonita': ('PTY', 8.93, -79.60, AC), 'Playa Blanca-Playa Bonita': ('RIH', 8.37, -80.13, AC), 'Belize': ('BZE', 17.50, -88.20, AC),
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


class Refused(Exception):
    """Le voyagiste refuse ou affiche un défi anti-robot : on s'arrête net pour ce voyagiste et on se met en pause 24 h."""


def get_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json', 'Accept-Language': 'fr-CA,fr;q=0.9'})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            raw = r.read()
    except urllib.error.HTTPError as ex:
        if ex.code in (401, 403, 429, 503):
            raise Refused(f'HTTP {ex.code}')
        raise
    if raw[:1] not in (b'{', b'['):
        raise Refused('réponse non JSON (page de défi anti-robot ?)')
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
    found, errs = {}, 0
    for slug in SLUGS:
        url = f'{SW}/page-data/fr/promotion/packages/{slug}/page-data.json'
        try:
            j = get_json(url)
        except Refused as ex:
            log.append(f'Sunwing refuse ({ex}) : arrêt et pause de 24 h, aucun contournement')
            return found, False
        except Exception as ex:
            log.append(f'Sunwing {slug} : {str(ex)[:80]}')
            errs = errs + 1
            if errs >= 3:
                log.append('Sunwing : 3 erreurs de suite, arrêt pour ce passage')
                return found, True
            continue
        errs = 0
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


TR = 'https://api.transat.com/cbapi/fr-CA'
TR_CAMPAIGNS = ['lm_detente', 'lm_nature', 'lm_culture', 'lm_romance']   # dernière minute : plage, nature, culture, romance
MEALS = {'AI': 'Tout inclus', 'EP': 'Plan européen (sans repas)', 'BB': 'Petit-déjeuner', 'CP': 'Petit-déjeuner', 'MAP': 'Demi-pension', 'HB': 'Demi-pension', 'FB': 'Pension complète'}


def transat(log):
    """API publique des pages « dernière minute » de transat.com : destinations par campagne, puis 18 forfaits au plus par destination."""
    found, calls, errs = {}, 0, 0

    def call(path, **q):
        nonlocal calls
        calls += 1
        time.sleep(2)
        return get_json(f"{TR}/{path}?{urllib.parse.urlencode(q)}")

    for camp in TR_CAMPAIGNS:
        try:
            od = call('CampaignOriDest', campaignCode=camp)
        except Refused as ex:
            log.append(f'Transat refuse ({ex}) : arrêt et pause de 24 h, aucun contournement')
            return found, False
        except Exception as ex:
            log.append(f'Transat {camp} : {str(ex)[:80]}')
            errs += 1
            if errs >= 3:
                log.append('Transat : 3 erreurs de suite, arrêt pour ce passage')
                return found, True
            continue
        errs = 0
        c = od.get('campaign') or {}
        ids = []
        for o in c.get('origins') or []:
            if o.get('code') in GATEWAYS:
                ids += [x for x in o.get('destinations') or [] if isinstance(x, int)]
        n = 0
        for did in (sorted(set(ids)) or [None])[:20]:
            q = dict(campaignCode=camp, nbDeals=18, originCode='YUL', includeHotelDescription='false')
            if did is not None:
                q['destinationId'] = did
            try:
                r = call('CampaignPackages', **q)
            except Refused as ex:
                log.append(f'Transat refuse ({ex}) : arrêt et pause de 24 h, aucun contournement')
                return found, False
            except Exception as ex:
                log.append(f'Transat {camp}/{did} : {str(ex)[:60]}')
                errs += 1
                if errs >= 3:
                    log.append('Transat : 3 erreurs de suite, arrêt pour ce passage')
                    return found, True
                continue
            errs = 0
            for p in ((r.get('campaign') or {}).get('packages') or []):
                try:
                    h = p.get('hotel') or {}
                    start = datetime.date.fromisoformat(p['departureDate'][:10])
                    trip = int(p.get('tripDuration') or p['hotelDuration'])
                    nights = int(p.get('hotelDuration') or trip)
                    price = float(p['totalPrice'] if p.get('includeTaxes', True) else float(p['price']) + float(p.get('taxes') or 0))
                except Exception:
                    continue
                if start <= TODAY or price <= 0 or p.get('originAirport') not in GATEWAYS:
                    continue
                key = f"tr-{p['originAirport'].lower()}-{str(h.get('code') or h.get('name', '')).lower()}-{start.isoformat()}-{nights}"
                if key in found and found[key]['price'] <= price:
                    continue
                found[key] = {'src': 'transat', 'gw': p['originAirport'], 'hotel': h.get('name') or '', 'stars': h.get('starRating'), 'city': h.get('city') or '',
                              'country': h.get('country') or '', 'cc': h.get('countryCode') or '', 'iata': p.get('destinationAirport'),
                              'start': start, 'trip': trip, 'nights': nights, 'price': price, 'meal': MEALS.get(p.get('mealPlanCode'), p.get('mealPlanCode') or ''),
                              'room': p.get('roomName') or '', 'book': p.get('bookUrl') or '', 'camp': camp,
                              'times': f"aller {str(p.get('outboundDepartureTime', ''))[:5]}, retour {str(p.get('returnDepartureTime', ''))[:5]}" if p.get('outboundDepartureTime') else ''}
                n += 1
        log.append(f'Transat {camp} : {n} forfaits')
    log.append(f'Transat : {calls} requêtes')
    return found, True


def normalize(sw, tr, ref):
    """Un format commun pour les forfaits des deux voyagistes."""
    cities = (ref or {}).get('cities') or {}
    out = {}
    for k, f in sw.items():
        name, country = f['dest'].get('Name') or '', f['dest'].get('CountryName') or ''
        iata, lat, lon, region = PLACES.get(name, (None, None, None, COUNTRY.get(country, '')))
        out[k] = {'src': 'Sunwing', 'gw': f['gw'], 'hotel': (f['acc'].get('AccommodationName') or '').strip(), 'stars': f['acc'].get('StarRating'),
                  'city': name, 'country': country, 'iata': iata, 'lat': lat, 'lon': lon, 'region': region, 'start': f['start'],
                  'trip': f['dur'], 'nights': f['dur'], 'price': f['price'], 'reg': f.get('reg'), 'meal': f['meal'],
                  'book': f['deep'] if f['deep'].startswith('https://') else '', 'source_url': f"{SW}/fr/promotion/packages/{f['slug']}",
                  'source_name': 'Sunwing (page promotions, relevé automatique)', 'airline': 'Sunwing / WestJet', 'times': '', 'room': ''}
    for k, f in tr.items():
        c = cities.get(f['iata']) or []
        pl = PLACES.get(f['city'])
        lat, lon = (pl[1], pl[2]) if pl else ((c[2], c[3]) if len(c) >= 4 else (None, None))
        out[k] = {'src': 'Transat', 'gw': f['gw'], 'hotel': f['hotel'].strip(), 'stars': f['stars'], 'city': f['city'], 'country': f['country'],
                  'iata': f['iata'], 'lat': lat, 'lon': lon, 'region': REG.get(f['cc'], COUNTRY.get(f['country'], '')), 'start': f['start'],
                  'trip': f['trip'], 'nights': f['nights'], 'price': f['price'], 'reg': None, 'meal': f['meal'],
                  'book': f['book'] if f['book'].startswith('https://') else '', 'source_url': 'https://www.transat.com/fr-CA/voyage-derniere-minute/sud?depart=YUL',
                  'source_name': 'Transat (dernière minute, relevé automatique)', 'airline': 'Air Transat', 'times': f['times'], 'room': f['room']}
    return out


def main():
    if os.environ.get('EVENT') == 'push':
        print('Forfaits : passage déclenché par une mise à jour du code, aucune requête')
        return
    prev = load('packages.json', {})
    state = load('packages_state.json', {})
    last = max(state.get('attempt') or '', prev.get('fetched_at') or '') or None
    if last:                                     # cadence fixe, quel que soit l'événement (passage manuel compris), même après un plantage
        age = (NOW - datetime.datetime.fromisoformat(last)).total_seconds() / 3600
        if age < EVERY_H:
            print(f'Forfaits : relevé il y a {age:.1f} h, prochain relevé après {EVERY_H} h')
            return
    pause = {k: v for k, v in (state.get('pause') or {}).items() if v > NOW.isoformat()}
    state['attempt'] = NOW.isoformat()
    save('packages_state.json', dict(state, pause=pause))
    log = []
    sw, tr = {}, {}
    if 'Sunwing' in pause:
        log.append(f"Sunwing en pause jusqu'au {pause['Sunwing'][:16]} (refus précédent)")
    else:
        sw, ok = sunwing(log)
        if not ok:
            pause['Sunwing'] = (NOW + datetime.timedelta(hours=24)).isoformat()
            save('packages_state.json', dict(state, pause=pause))      # mémorisée tout de suite
    if 'Transat' in pause:
        log.append(f"Transat en pause jusqu'au {pause['Transat'][:16]} (refus précédent)")
    else:
        tr, ok = transat(log)
        if not ok:
            pause['Transat'] = (NOW + datetime.timedelta(hours=24)).isoformat()
    save('packages_state.json', dict(state, pause=pause, updated=NOW.isoformat()))
    found = normalize(sw, tr, load('ref.json', {}))
    keep_prev = {}
    srcs_now = {f['src'] for f in found.values()}
    fresh = (NOW - datetime.timedelta(hours=24)).isoformat()
    for d in prev.get('deals', []):              # voyagiste muet ce passage : ses forfaits précédents restent 24 h, pas plus
        if d.get('_src') and d['_src'] not in srcs_now and d.get('date_start', '') > TODAY.isoformat() and d.get('verified_at', '') >= fresh:
            keep_prev[d['id']] = d
    st = load('packages_log.json', [])
    if not found and not keep_prev:              # rien de frais : on ne republie pas de vieux prix
        print('Forfaits : aucune offre relevée ce passage ·', ' · '.join(log))
        save('packages.json', {'generated_at': prev.get('generated_at'), 'fetched_at': NOW.isoformat(), 'sources': [], 'count': 0, 'deals': []})
        save('packages_log.json', (st + [[NOW.isoformat()] + log])[-40:])
        return

    hist = load('packages_hist.json', {})
    day = TODAY.isoformat()
    for k, f in found.items():                     # historique : un prix par jour et par forfait
        h = [p for p in hist.get(k, []) if p[0] != day] + [[day, round(f['price'])]]
        hist[k] = h[-30:]
    hist = {k: v for k, v in hist.items() if v and v[-1][0] >= (TODAY - datetime.timedelta(days=60)).isoformat()}

    slots = {}                                     # au plus PER_SLOT hôtels par (voyagiste, destination, date, durée), les moins chers
    for k, f in found.items():
        slots.setdefault((f['src'], f['gw'], f['city'], f['start'], f['nights']), []).append((f['price'], k))
    keep = set()
    for lst in slots.values():
        keep.update(k for _, k in sorted(lst)[:PER_SLOT])
    stamp = NOW.isoformat()
    deals = list(keep_prev.values())
    for k in keep:
      try:
        f = found[k]
        end = f['start'] + datetime.timedelta(days=f['trip'])
        price = round(f['price'])
        meal = f['meal']
        ti = meal.lower().startswith('tout')
        d = {
            'id': k, '_src': f['src'], 'category': 'tout-inclus' if ti else 'forfait',
            'title': f"{f['hotel']} ({f['city']}) : {price} $ par adulte, {f['nights']} nuits",
            'origin': f['gw'], 'destination': f['iata'], 'destination_city': f['city'], 'country': f['country'], 'region': f['region'],
            'lat': f['lat'], 'lon': f['lon'], 'trip_type': 'aller-retour', 'date_start': f['start'].isoformat(), 'date_end': end.isoformat(),
            'dates_kind': 'itinéraire', 'nights': f['nights'], 'price_cad': price,
            'price_basis': 'par adulte, occupation double, taxes et frais inclus (vol + hôtel + transferts)',
            'hotel': f['hotel'], 'hotel_rating': f['stars'], 'inclusions': ' · '.join(x for x in (meal, f['room'], 'vol + hôtel + transferts') if x),
            'airline': f['airline'], 'dep_times': f['times'], 'source_name': f['source_name'], 'source_url': f['source_url'],
            'booking_url': f['book'] or f['source_url'], 'booking_channel': 'voyagiste', 'status': 'vérifié', 'confidence_tier': 'voyagiste-auto',
            'verified_at': stamp,
            'verification_notes': f"Prix affiché par {f['src']} sur son site, relevé automatiquement le {fmt_day(TODAY)}. Le prix final se confirme chez {f['src']} (il peut changer).",
            'tags': [f['src'].lower(), 'auto-forfait'] + ([] if ti else ['sans-tout-inclus']),
        }
        h = hist.get(k, [])
        days = {p[0] for p in h}
        if len(days) >= 3:
            med = statistics.median(p[1] for p in h)
            d.update({'baseline_cad': round(med), 'baseline_kind': 'historique', 'baseline_n': len(days),
                      'baseline_source': f"Médiane des prix relevés chez {f['src']} pour ce forfait ({len(days)} jours)"})
            d['history'] = [{'t': p[0], 'p': p[1]} for p in h]
        elif f.get('reg') and str(f['reg']).replace('.', '', 1).isdigit() and float(f['reg']) > price:
            d.update({'baseline_cad': round(float(f['reg'])), 'baseline_kind': 'marketing', 'baseline_source': f"Prix barré affiché par {f['src']} (« était »), non vérifié"})
        stars = f['stars']
        d['why'] = f"{meal or 'Forfait'}{f', {stars} étoiles' if stars else ''}, {f['nights']} nuits, vol + hôtel + transferts au départ de Montréal ({f['src']})."
        deals.append({kk: v for kk, v in d.items() if v not in (None, '', [])})
      except Exception as ex:                    # offre mal formée : on la saute
        log.append(f'offre {k} ignorée : {str(ex)[:60]}')
    deals = sorted(deals, key=lambda d: d['price_cad'] / max(1, d.get('nights') or 1))[:MAX_DEALS]
    deals.sort(key=lambda d: (d['date_start'], d['price_cad']))
    srcs = sorted({d.get('_src', '?') for d in deals})
    save('packages.json', {'generated_at': stamp, 'fetched_at': stamp, 'sources': srcs, 'count': len(deals), 'deals': deals})
    save('packages_hist.json', hist)
    save('packages_log.json', (st + [[stamp] + log + [f'{len(deals)} forfaits publiés sur {len(found)} relevés']])[-40:])
    print(f"Forfaits : {len(deals)} publiés sur {len(found)} relevés ({', '.join(srcs)}) ·", ' · '.join(log))


if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    main()
