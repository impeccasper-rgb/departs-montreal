"""Construit data/auto.json à partir des prix relevés (Travelpayouts), sans IA et sans jeton.

Chaque offre automatique est un « prix du marché » : un prix en cache (2 à 7 jours) vu par
Aviasales, à confirmer chez le vendeur. Sa référence est la médiane des prix que NOUS avons
relevés pour la même route et le même mois (historique maison), jamais un prix barré.
"""
import json, os, re, datetime, statistics, urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('DATA_DIR') or os.path.join(ROOT, 'data')
NOW = datetime.datetime.now(datetime.timezone.utc)
TODAY = NOW.date()
UA = 'DepartsMontreal/1.0 (+https://github.com/impeccasper-rgb/departs-montreal)'
INS = {}
MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']

REG = {}
for region, codes in {
    'Europe': 'AD AL AT BA BE BG BY CH CY CZ DE DK EE ES FI FO FR GB GI GR HR HU IE IS IT LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SK SM UA VA XK TR GE AM AZ',
    'Amérique du Nord': 'CA US GL PM',
    'Caraïbes': 'AG AI AW BB BL BM BQ BS CU CW DM DO GD GP HT JM KN KY LC MF MQ MS PR SX TC TT VC VG VI',
    'Amérique centrale': 'BZ CR GT HN NI PA SV MX',
    'Amérique du Sud': 'AR BO BR CL CO EC FK GF GY PE PY SR UY VE',
    'Moyen-Orient': 'AE BH IL IQ IR JO KW LB OM PS QA SA SY YE',
    'Afrique': 'DZ AO BJ BW BF BI CM CV CF TD KM CG CD DJ EG GQ ER SZ ET GA GM GH GN GW CI KE LS LR LY MG MW ML MR MU YT MA MZ NA NE NG RE RW ST SN SC SL SO ZA SS SD TZ TG TN UG EH ZM ZW',
    'Océanie': 'AU NZ FJ PF NC PG WS TO VU SB GU MP KI MH FM PW NR TV CK',
}.items():
    for c in codes.split():
        REG[c] = region


def get_json(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())


def load(name, default):
    try:
        return json.load(open(os.path.join(DATA, name)))
    except Exception:
        return default


def save(name, obj):
    json.dump(obj, open(os.path.join(DATA, name), 'w'), ensure_ascii=False, separators=(',', ':'))


def reference():
    """Villes, pays et compagnies (données publiques Travelpayouts), mises en cache une semaine."""
    ref = load('ref.json', {})
    if ref.get('updated', '') >= (NOW - datetime.timedelta(days=7)).isoformat() and ref.get('cities'):
        return ref
    cities, countries, airlines = {}, {}, {}
    try:
        try:
            raw = get_json('https://api.travelpayouts.com/data/fr/cities.json')
        except Exception:
            raw = get_json('https://api.travelpayouts.com/data/en/cities.json')
        for c in raw:
            co = c.get('coordinates') or {}
            if c.get('code') and co.get('lat') is not None:
                name = c.get('name') or (c.get('name_translations') or {}).get('en') or c['code']
                cities[c['code']] = [name, c.get('country_code'), round(co['lat'], 2), round(co['lon'], 2)]
        try:
            rawc = get_json('https://api.travelpayouts.com/data/fr/countries.json')
        except Exception:
            rawc = get_json('https://api.travelpayouts.com/data/en/countries.json')
        for c in rawc:
            countries[c.get('code')] = c.get('name') or (c.get('name_translations') or {}).get('en')
        for a in get_json('https://api.travelpayouts.com/data/en/airlines.json'):
            if a.get('code'):
                airlines[a['code']] = a.get('name') or (a.get('name_translations') or {}).get('en') or a['code']
    except Exception as ex:
        print('référence indisponible :', ex)
        return ref or {'cities': {}, 'countries': {}, 'airlines': {}}
    ref = {'updated': NOW.isoformat(), 'cities': cities, 'countries': countries, 'airlines': airlines}
    save('ref.json', ref)
    return ref


FRESH_H = 48            # au-delà de 48 h, une vérification en direct ne s'applique plus (même valeur partout)


def _norm(x):
    return re.sub(r'[^a-z]', '', str(x or '').lower())


def same_flight(d, g):
    """Le moins cher relevé sur Google est-il le même vol que le billet du cache (même compagnie, mêmes escales) ?
    Dans le doute (compagnie ou escales inconnues), on répond non : le prix Google n'est alors pas collé sur ce billet."""
    if g.get('stops') is None or d.get('stops') is None or int(g['stops']) != int(d['stops']):
        return False
    a, b = _norm(d.get('airline')), _norm(g.get('airline'))
    return bool(a and b and (a in b or b in a))


def main():
    global INS
    INS = load('insights.json', {}).get('items', {}) or {}
    latest = load('tp_latest.json', {})
    items = latest.get('items', [])
    base = load('tp_baselines.json', {}).get('routes', {})
    hist = load('tp_history.json', {})
    ref = reference()
    try:
        EXCL = set(json.load(open(os.path.join(ROOT, 'data', 'exclusions.json'))).get('countries', []))
    except Exception:
        EXCL = set()
    C, K, A = ref.get('cities', {}), ref.get('countries', {}), ref.get('airlines', {})
    best = {}
    for it in items:
        dest = (it.get('route') or '-').split('-')[1]
        city = C.get(dest)
        try:
            d0 = datetime.date.fromisoformat(it['depart'][:10])
            d1 = datetime.date.fromisoformat(it['retour'][:10])
        except Exception:
            continue
        nights = (d1 - d0).days
        price = it.get('price_cad')
        if city and city[1] in EXCL:
            continue
        if not city or dest in ('YMQ', 'YUL') or not price or price > 6000 or not (2 <= nights <= 30) or (d0 - TODAY).days < 3:
            continue
        key = (dest, it.get('month'))
        if key not in best or price < best[key]['price_cad']:
            best[key] = it
    per_dest = {}
    for (dest, month), it in best.items():
        per_dest.setdefault(dest, []).append(it)
    deals = []
    for dest, arr in per_dest.items():
        for it in sorted(arr, key=lambda x: x['price_cad'])[:2]:
            name, cc, lat, lon = C[dest]
            month = it.get('month') or it['depart'][:7]
            mname = MOIS[int(month[5:7]) - 1]
            d0 = datetime.date.fromisoformat(it['depart'][:10])
            near, h = [], {}
            for k2 in (f"YUL-{dest}|{month}", f"YUL-{dest}|{(d0.replace(day=1) - datetime.timedelta(days=1)).strftime('%Y-%m')}", f"YUL-{dest}|{(d0.replace(day=28) + datetime.timedelta(days=5)).strftime('%Y-%m')}"):
                for e in hist.get(k2, []):
                    if len(e) >= 3 and e[1] and e[2]:
                        try:
                            dd = datetime.date.fromisoformat(e[2])
                        except Exception:
                            continue
                        if abs((dd - d0).days) <= 7:
                            near.append((e[0], e[2], e[1]))
                            if dd == d0 and (e[0] not in h or e[1] < h[e[0]]):
                                h[e[0]] = e[1]
            near = sorted(set(near))                       # un relevé = (jour, départ, prix), sans doublons de passages
            ndays = len({x[0] for x in near})
            med = statistics.median([x[2] for x in near]) if len(near) >= 6 and ndays >= 3 else None
            b = {'n': len(near)}
            history = [{'t': f"{d}T12:00:00Z", 'p': p} for d, p in sorted(h.items())][-14:]
            pct = round((1 - it['price_cad'] / med) * 100) if med else None
            al = A.get(it.get('airline') or '', it.get('airline') or '')
            link = it.get('link') if (it.get('link') or '').startswith('https://') else 'https://www.aviasales.com/'
            fm = re.search(r'search_date=(\d{2})(\d{2})(\d{4})', it.get('raw_link') or link)
            found = None
            if it.get('found'):
                try:
                    found = datetime.date.fromisoformat(it['found'])
                except ValueError:
                    found = None
            elif fm:
                try:
                    found = datetime.date(int(fm.group(3)), int(fm.group(2)), int(fm.group(1)))
                except ValueError:
                    found = None
            if found and (TODAY - found).days > 7:
                continue                                   # prix trouvé il y a plus de 7 jours : trop vieux pour être montré
            d = {
                'id': f"tp-yul-{dest.lower()}-{it['depart'][:10]}-{it['retour'][:10]}",
                'category': 'vol', 'title': f"{name} en {mname} : {round(it['price_cad'])} $ aller-retour",
                'origin': 'YUL', 'destination': dest, 'destination_city': name, 'country': K.get(cc, cc), 'region': REG.get(cc, 'Asie' if cc else ''),
                'lat': lat, 'lon': lon, 'trip_type': 'aller-retour', 'date_start': it['depart'][:10], 'date_end': it['retour'][:10],
                'dates_kind': 'itinéraire', 'nights': (datetime.date.fromisoformat(it['retour'][:10]) - datetime.date.fromisoformat(it['depart'][:10])).days,
                'price_cad': round(it['price_cad']), 'price_basis': 'par personne, aller-retour, prix en cache (taxes selon le transporteur)',
                'stops': it.get('stops'), 'airline': al, 'cabin': 'économique',
                'source_name': 'Aviasales via Travelpayouts (prix en cache, 2 à 7 jours)', 'source_url': link, 'booking_url': link,
                'booking_channel': 'métamoteur', 'status': 'piste', 'confidence_tier': 'marche', 'verified_at': found.isoformat() if found else latest.get('updated'),
                'verification_notes': (f"Prix vu par un voyageur le {found.day} {MOIS[found.month - 1]} (cache Aviasales), relevé automatiquement ; à confirmer chez la compagnie avant de réserver." if found else 'Relevé automatique ; à confirmer chez la compagnie avant de réserver.'),
                'tags': ['marche'] + (['anomalie'] if pct is not None and pct >= 35 else []),
                'history': history,
                'why': (f"{pct} % sous la médiane de nos relevés pour {name} à ±7 jours de cette date." if pct and pct > 0 else f"Prix le plus bas relevé pour {name} en {mname}."),
            }
            if med:
                d.update({'baseline_cad': round(med), 'baseline_kind': 'historique', 'baseline_n': b['n'],
                          'baseline_source': f"Médiane de {b['n']} prix relevés pour Montréal–{name}, départs à ±7 jours (60 derniers jours)"})
            g = INS.get(d['id'])
            bd = g.get('src') in ('brightdata', 'google-direct') if g else False   # « aucun vol » de ces sources : jamais appliqué
            if g and g.get('n') and g.get('gf_min') and not (0.5 * g.get('cache_price', g['gf_min']) <= g['gf_min'] <= 3 * g.get('cache_price', g['gf_min'])):
                g = None                                       # prix lu invraisemblable : on n'applique rien
            if g and g.get('checked', '') >= (NOW - datetime.timedelta(hours=FRESH_H)).isoformat() and not g.get('error') and g.get('apply', True) and (g.get('n') or g.get('none')):
                quand = g['checked'][:10]
                if not g.get('n'):
                    if g.get('none') and not bd:
                        continue                               # Google Flights (SerpApi) ne trouve aucun vol à ces dates : on retire
                    deals.append({k: v for k, v in d.items() if v not in (None, '', [])})
                    continue
                gp = round(g['gf_min'])
                jour = f"{int(quand[8:10])} {MOIS[int(quand[5:7]) - 1]}"
                if not same_flight(d, g):
                    # Le moins cher de Google est un AUTRE vol (compagnie ou escales différentes) : on garde le prix du billet du
                    # cache, ses durées et son lien, et on signale le prix Google à côté (correctif de supervision du 4 déc.).
                    st_g = g.get('stops')
                    esc = '' if st_g is None else (', direct' if st_g == 0 else f", {st_g} escale{'s' if st_g > 1 else ''}")
                    d['verification_notes'] = (f"Sur Google Flights le {jour} : dès {gp} $ pour ces dates ({g.get('airline') or 'compagnie inconnue'}{esc}), "
                                               f"un autre vol que ce billet du cache ({d.get('airline') or 'compagnie inconnue'}). "
                                               + ("Le prix du cache n'y apparaît pas : à confirmer." if gp > d['price_cad'] else "Il existe donc moins cher ailleurs."))
                    d['gf_alt'] = {'p': gp, 'al': g.get('airline'), 'st': st_g, 't': g['checked']}
                    if gp > 1.5 * d['price_cad']:
                        continue                               # Google 50 % plus cher : le prix du cache n'existe très probablement plus (supervision 5 déc.)
                    if gp > 1.25 * d['price_cad']:
                        d['tags'] = d.get('tags', []) + ['prix-remonte']
                    deals.append({k: v for k, v in d.items() if v not in (None, '', [])})
                    continue
                note = f"Vérifié en direct sur Google Flights le {jour} (valable 48 h) : {gp} $, même compagnie et mêmes escales (le cache indiquait {d['price_cad']} $)."
                d.update({'price_cad': gp, 'gf_cache_price': g.get('cache_price'), 'verified_at': g['checked'], 'verification_notes': note,
                          'source_name': {'brightdata': 'Google Flights (vérifié en direct par Bright Data)', 'serpapi': 'Google Flights (vérifié en direct par SerpApi)'}.get(g.get('src'), 'Google Flights (vérifié en direct)'), 'confidence_tier': 'metamoteur-live'})
                d['tags'] = [t for t in d.get('tags', []) if t != 'anomalie'] + ['google-flights']
                ty = g.get('typical')
                if isinstance(ty, list) and len(ty) == 2 and all(isinstance(x, (int, float)) for x in ty):
                    ref = round(ty[0])                         # référence = BAS de la fourchette habituelle (prudent)
                    pct2 = round((1 - gp / ref) * 100)
                    d.update({'baseline_cad': ref, 'baseline_kind': 'démontré', 'baseline_source': f"Bas de la fourchette habituelle selon Google Flights ({ty[0]} à {ty[1]} $)"})
                    d.pop('baseline_n', None)
                    d['why'] = (f"{pct2} % sous le bas de la fourchette habituelle de Google Flights ({ty[0]} à {ty[1]} $)." if pct2 > 0 else f"Prix dans la fourchette habituelle de Google Flights ({ty[0]} à {ty[1]} $).")
                    if pct2 >= 15 and g.get('level') == 'low':
                        d['tags'].append('anomalie')
                if gp > 1.25 * (g.get('cache_price') or gp):
                    d['tags'].append('prix-remonte')
            dt, db = it.get('dur_to'), it.get('dur_back')        # durée de chaque sens (minutes, escales comprises), lue dans le lien
            if dt or db:
                hm = lambda m: f"{m // 60} h {m % 60:02d}" if m % 60 else f"{m // 60} h"
                d['duration_text'] = ' · '.join(x for x in (f"aller {hm(dt)}" if dt else '', f"retour {hm(db)}" if db else '') if x)
                d['dur_to'], d['dur_back'], d['stops_back'] = dt, db, it.get('stops_back')
                if max(dt or 0, db or 0) > 24 * 60:
                    d['tags'].append('trajet-long')
                    d.setdefault('risks', []).append(f"Trajet très long : {d['duration_text']} (correspondances comprises).")
                if it.get('arr_back') and it['arr_back'] > it['retour'][:10]:
                    d.setdefault('risks', []).append(f"Retour à Montréal le {it['arr_back'][8:10].lstrip('0')} {MOIS[int(it['arr_back'][5:7]) - 1]}, après la date de retour affichée.")
            deals.append({k: v for k, v in d.items() if v not in (None, '', [])})

    def key(d):
        s = (1 - d['price_cad'] / d['baseline_cad']) if d.get('baseline_cad') else 0
        return -s, d['price_cad']
    deals = sorted(deals, key=key)[:300]
    gen = NOW.isoformat()
    if os.environ.get('EVENT') == 'push':                 # passage sans appel aux API : la date du dernier vrai relevé ne bouge pas
        gen = load('auto.json', {}).get('generated_at') or gen
    save('auto.json', {'generated_at': gen, 'source': 'Travelpayouts (Aviasales)', 'count': len(deals), 'deals': deals})
    print(f"auto.json : {len(deals)} offres ({sum(1 for d in deals if 'anomalie' in d.get('tags', []))} anomalies)")


if __name__ == '__main__':
    main()
