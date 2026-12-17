"""Construit data/auto.json à partir des prix relevés (Travelpayouts), sans IA et sans jeton.

Chaque offre automatique est un « prix du marché » : un prix en cache (2 à 7 jours) vu par
Aviasales, à confirmer chez le vendeur. Sa référence est la médiane des prix que NOUS avons
relevés pour la même route et le même mois (historique maison), jamais un prix barré.
"""
import json, os, re, sys, datetime, statistics, urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gflink
import fenetres as F
import balayage as B
import couverture

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('DATA_DIR') or os.path.join(ROOT, 'data')
NOW = datetime.datetime.now(datetime.timezone.utc)
TODAY = NOW.date()
UA = 'DepartsMontreal/1.0 (+https://github.com/impeccasper-rgb/departs-montreal)'
INS = {}
HISTF = {}                # relevés par fenêtre (tp_fen.json), pour la norme de la saison
MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']


def fmt_cad(n):
    """Montant entier avec espace fine insécable pour les milliers (« 1\u202f559 »), comme le reste du site : un seul format pour tous les titres."""
    return f'{round(n):,}'.replace(',', '\u202f')


def titre_au_prix(titre, prix):
    """Remplace le montant « N $ » d'un titre de vol par `prix` (le prix vérifié sur Google Flights) : le titre ne doit jamais
    afficher le prix du cache quand price_cad a été remplacé par le prix vérifié (16 titres faux le 8 déc., ex. Phuket 1547 $ pour 2550 $)."""
    return re.sub(r'\d[\d \u00a0\u202f]*\$', f'{fmt_cad(prix)} $', titre or '', count=1)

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


# Noms de ville du fournisseur trop bruts pour un titre (« Ville de Madrid en janvier : 680 $ ») : mêmes noms que les pages de destination (build_pages.NOMS).
NOMS_VILLES = {'Ville de Madrid': 'Madrid', 'Mahe Ile': 'Mahé (Seychelles)', 'Teneriffe': 'Tenerife', 'Los Ángeles': 'Los Angeles',
               'Fort De France': 'Fort-de-France', 'Île Grand Cayman': 'Grand Caïman', 'Bombay': 'Mumbai'}


def noms_naturels(cities):
    """Renvoie une copie du dictionnaire de villes avec les noms de NOMS_VILLES corrigés (le cache ref.json garde les noms d'origine)."""
    return {k: ([NOMS_VILLES.get(v[0], v[0])] + list(v[1:])) if isinstance(v, (list, tuple)) and v else v for k, v in (cities or {}).items()}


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


CAP = 400               # plafond des offres « ordinaires » ; les meilleurs billets de fenêtre, la grille et l'Explorer sont en plus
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


def baseline_for(hist, dest, name, a, b):
    """Norme de prix pour des dates précises : médiane des prix de la MÊME FENÊTRE (Fêtes, relâche…) quand l'itinéraire y loge, sinon des
    départs à ±7 jours (historique maison, jamais un prix barré). Retourne {'med', 'n', 'src', 'w'} ; med vaut None s'il manque des relevés."""
    w = F.fenetre_de(a, b)
    if w:
        wn = F.norme(hist or {}, dest, w, histf=HISTF)
        if wn:
            return {'med': wn[0], 'n': wn[1], 'w': w,
                    'src': f"Médiane de {wn[1]} prix relevés pour Montréal–{name}, départs du {F.libelle(w['dep'][0], w['dep'][1])} ({w['label']})"}
    try:
        d0 = datetime.date.fromisoformat(str(a)[:10])
    except ValueError:
        return {'med': None, 'n': 0, 'src': '', 'w': w}
    near = set()
    for k2 in (d0.strftime('%Y-%m'), (d0.replace(day=1) - datetime.timedelta(days=1)).strftime('%Y-%m'), (d0.replace(day=28) + datetime.timedelta(days=5)).strftime('%Y-%m')):
        for e in (hist or {}).get(f'YUL-{dest}|{k2}', []):
            if len(e) >= 3 and e[1] and e[2]:
                try:
                    if abs((datetime.date.fromisoformat(e[2]) - d0).days) <= 7:
                        near.add((e[0], e[2], e[1]))
                except ValueError:
                    pass
    if len(near) >= 6 and len({x[0] for x in near}) >= 3:
        return {'med': statistics.median([x[2] for x in near]), 'n': len(near), 'w': w,
                'src': f"Médiane de {len(near)} prix relevés pour Montréal–{name}, départs à ±7 jours (60 derniers jours)"}
    return {'med': None, 'n': len(near), 'src': '', 'w': w}


def retenir(d, w, hors_base, hints):
    """Décide si l'offre d (complète) est gardée. hors_base = offre ajoutée en plus des deux moins chères de la destination (meilleur
    billet d'une fenêtre, lecture de la grille, Explorer) : elle doit être une vraie aubaine (au moins 10 % sous la norme de la saison)
    ou, faute de norme, viser une destination soleil ou signalée par la veille. Les offres qui passent ce test sont hors plafond ('_p')."""
    pc = round((1 - d['price_cad'] / d['baseline_cad']) * 100) if d.get('baseline_cad') else None
    if w:
        d['fenetre'], d['fenetre_label'] = w['id'], w['label']
    bon = (pc is not None and pc >= 10) or (pc is None and (d.get('destination') in F.SOLEIL or d.get('destination') in hints))
    if hors_base and not bon:
        return False
    if bon and (w or hors_base):
        d['_p'] = 1
    return True


def _jour(iso):
    return f"{int(iso[8:10])} {MOIS[int(iso[5:7]) - 1]}"


def sonde_deals(C, K, A, EXCL, hist=None, hints=()):
    """Offres « vérifiées sur Google Flights » tirées de NOS lectures directes (data/sondes.json, écrit par fetch_signals.direct) : lecture de
    la page publique de Google Flights, valable 48 h, jamais un prix inventé. Deux sortes : les SONDES du long-courrier (dates choisies par la
    sonde : un mardi ou un mercredi, 10 ou 17 nuits ; référence = médiane de nos sondages quand il y en a 3 ou plus, « estimé », jamais une
    aubaine ni une alerte) et la GRILLE des fenêtres (itinéraire type d'une fenêtre, p. ex. 24 → 30 déc. ; référence = norme de la saison)."""
    its = [x for x in load('sondes.json', {}).get('items', []) if isinstance(x, dict) and x.get('destination') and isinstance(x.get('prix'), (int, float))
           and x.get('vu') and x.get('date_start') and x.get('date_end')]
    cut, cut10, soon = [(NOW - datetime.timedelta(**k)).isoformat() for k in ({'hours': FRESH_H}, {'days': 10})] + [(TODAY + datetime.timedelta(days=3)).isoformat()]
    wins = {w['id']: w for w in F.fenetres(TODAY, 420)}
    by = {}
    for x in its:
        if x['vu'] >= cut10:
            by.setdefault(x['destination'], []).append(x)
    out = []
    for dest, arr in by.items():
        city = C.get(dest)
        if not city or city[1] in EXCL:
            continue
        name, cc, lat, lon = city
        libres = [x for x in arr if not x.get('fen')]
        med = statistics.median([x['prix'] for x in libres]) if len(libres) >= 3 else None
        frais = [x for x in arr if x['vu'] >= cut and x['date_start'] >= soon]
        choix = [(x, False) for x in sorted((x for x in frais if not x.get('fen')), key=lambda x: x['prix'])[:2]]
        gr = {}
        for x in frais:
            if x.get('fen') in wins and (x['fen'] not in gr or x['prix'] < gr[x['fen']]['prix']):
                gr[x['fen']] = x
        choix += [(x, True) for x in gr.values()]                    # la moins chère lue pour chaque fenêtre
        for x, est_grille in choix:
            quand = x['vu'][:10]
            jour = _jour(quand)
            mname = MOIS[int(x['date_start'][5:7]) - 1]
            esc_n = x.get('escales')
            esc = '' if esc_n is None else (', direct' if esc_n == 0 else f", {esc_n} escale{'s' if esc_n > 1 else ''}")
            al = A.get(x.get('cie') or '', x.get('cie') or '')
            w = wins.get(x.get('fen')) if est_grille else None
            d = {
                'id': x.get('id') or f"sonde-yul-{dest.lower()}-{x['date_start']}-{x['date_end']}",
                'category': 'vol', 'title': f"{name} en {mname} : {fmt_cad(x['prix'])} $ aller-retour",
                'origin': 'YUL', 'destination': dest, 'destination_city': name, 'country': K.get(cc, cc), 'region': REG.get(cc, 'Asie' if cc else ''),
                'lat': lat, 'lon': lon, 'trip_type': 'aller-retour', 'date_start': x['date_start'], 'date_end': x['date_end'],
                'dates_kind': 'itinéraire', 'nights': (datetime.date.fromisoformat(x['date_end']) - datetime.date.fromisoformat(x['date_start'])).days,
                'price_cad': round(x['prix']), 'price_basis': 'par personne, aller-retour, prix lu sur Google Flights (dollars canadiens)',
                'stops': esc_n, 'airline': al, 'cabin': 'économique',
                'source_name': 'Google Flights (' + ('lecture de la grille des fenêtres' if est_grille else 'sondage direct') + ')', 'booking_channel': 'métamoteur', 'status': 'piste',
                'confidence_tier': 'metamoteur-live', 'verified_at': x['vu'], 'tags': ['google-flights', 'sondage'],
                'why': f"Prix lu sur Google Flights pour {name} (lecture du {jour}).",
            }
            if est_grille and w:
                d['verification_notes'] = (f"Lecture directe de Google Flights le {jour} (valable 48 h) : {fmt_cad(x['prix'])} $ ({al or 'compagnie inconnue'}{esc}) pour l'itinéraire type "
                                           f"de la fenêtre « {w['label']} » ({F.libelle(x['date_start'], x['date_end'])}). Le prix change avec vos dates : à confirmer chez la compagnie avant de réserver.")
            else:
                d['verification_notes'] = (f"Sondage direct de Google Flights le {jour} (valable 48 h) : {fmt_cad(x['prix'])} $ ({al or 'compagnie inconnue'}{esc}). "
                                           "Dates choisies par notre sonde pour mesurer la destination : le prix change avec vos dates, à confirmer chez la compagnie avant de réserver.")
            try:
                d['source_url'] = d['booking_url'] = gflink.url([(x['date_start'], 'YUL', dest), (x['date_end'], dest, 'YUL')])
            except Exception:
                continue
            if est_grille:
                bl = baseline_for(hist, dest, name, x['date_start'], x['date_end'])
                if bl['med']:
                    pct = round((1 - x['prix'] / bl['med']) * 100)
                    d.update({'baseline_cad': round(bl['med']), 'baseline_kind': 'historique', 'baseline_n': bl['n'], 'baseline_source': bl['src']})
                    if pct > 0:
                        d['why'] = f"{pct} % sous la norme de la saison pour {name} ({w['label']})."
            elif med:
                pct = round((1 - x['prix'] / med) * 100)
                d.update({'baseline_cad': round(med), 'baseline_kind': 'estimé', 'baseline_n': len(libres),
                          'baseline_source': f"Médiane de {len(libres)} sondages Google Flights de nos relevés pour Montréal–{name} (dates variées, 10 derniers jours)"})
                if pct > 0:
                    d['why'] = f"{pct} % sous la médiane de nos sondages Google Flights pour {name} (dates variées)."
            if re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', str(x.get('arr') or '')):
                d['arr_loc'] = x['arr']                # heure locale d'arrivée de l'aller, lue sur Google Flights (étiquette « arrivée de nuit »)
            if x.get('duree_min'):
                m = x['duree_min']
                d['dur_to'], d['duration_text'] = m, f"aller {m // 60} h{m % 60:02d}"
                if m > 24 * 60:
                    d['tags'].append('trajet-long')
                    d['risks'] = [f"Trajet très long à l'aller : {m // 60} h {m % 60:02d} (correspondances comprises)."]
            if est_grille and not retenir(d, w, True, set(hints)):
                continue
            out.append({k: v for k, v in d.items() if v not in (None, '', [])})
    return out


AP2CITY = {}
for _c, _aps in gflink.CITY.items():
    for _a in _aps.split(','):
        AP2CITY.setdefault(_a, _c)
for _c, _a in gflink.MAIN.items():
    AP2CITY.setdefault(_a, _c)


def explorer_deals(C, K, A, EXCL, hist=None, hints=()):
    """Offres lues dans l'Explorer de Google (data/explorer.json, écrit par fetch_signals.explorer) : prix Google pour des dates précises,
    valable 72 h, jamais inventé. Gardées seulement si ce sont de vraies aubaines (voir retenir) ; référence = norme de la saison."""
    lim, soon = (NOW - datetime.timedelta(hours=72)).isoformat(), (TODAY + datetime.timedelta(days=3)).isoformat()
    out = []
    for x in load('explorer.json', {}).get('items', []):
        if not isinstance(x, dict) or x.get('vu', '') < lim or not x.get('d') or not x.get('a') or not x.get('b') or x['a'] < soon:
            continue
        dest = AP2CITY.get(x['d'], x['d'])
        city = C.get(dest)
        try:
            nights = (datetime.date.fromisoformat(x['b']) - datetime.date.fromisoformat(x['a'])).days
        except ValueError:
            continue
        p = x.get('p')
        if not city or city[1] in EXCL or dest in ('YMQ', 'YUL') or not isinstance(p, (int, float)) or not (80 <= p <= 6000) or not (2 <= nights <= 60):
            continue
        name, cc, lat, lon = city
        jour, mname = _jour(x['vu'][:10]), MOIS[int(x['a'][5:7]) - 1]
        esc_n = x.get('st')
        esc = '' if esc_n is None else (', direct' if esc_n == 0 else f", {esc_n} escale{'s' if esc_n > 1 else ''}")
        al = A.get(x.get('cie') or '', x.get('cie') or '')
        d = {
            'id': f"ex-yul-{dest.lower()}-{x['a']}-{x['b']}",
            'category': 'vol', 'title': f"{name} en {mname} : {fmt_cad(p)} $ aller-retour",
            'origin': 'YUL', 'destination': dest, 'destination_city': name, 'country': K.get(cc, cc), 'region': REG.get(cc, 'Asie' if cc else ''),
            'lat': lat, 'lon': lon, 'trip_type': 'aller-retour', 'date_start': x['a'], 'date_end': x['b'], 'dates_kind': 'itinéraire', 'nights': nights,
            'price_cad': round(p), 'price_basis': 'par personne, aller-retour, prix de l\'Explorer de Google Flights (dollars canadiens)',
            'stops': esc_n, 'airline': al, 'cabin': 'économique', 'source_name': 'Google Flights (Explorer)', 'booking_channel': 'métamoteur',
            'status': 'piste', 'confidence_tier': 'metamoteur-live', 'verified_at': x['vu'], 'tags': ['google-flights', 'explorer'],
            'verification_notes': (f"Prix lu dans l'Explorer de Google Flights le {jour} (valable 72 h) : {fmt_cad(p)} $ ({al or 'compagnie inconnue'}{esc}) "
                                   f"pour {F.libelle(x['a'], x['b'])}. À confirmer chez la compagnie avant de réserver."),
            'why': f"Prix de l'Explorer de Google Flights pour {name} ({F.libelle(x['a'], x['b'])}).",
        }
        if x.get('min'):
            m = x['min']
            d['dur_to'], d['duration_text'] = m, f"aller {m // 60} h{m % 60:02d}"
        try:
            d['source_url'] = d['booking_url'] = gflink.url([(x['a'], 'YUL', dest), (x['b'], dest, 'YUL')])
        except Exception:
            continue
        bl = baseline_for(hist, dest, name, x['a'], x['b'])
        if bl['med']:
            pct = round((1 - p / bl['med']) * 100)
            d.update({'baseline_cad': round(bl['med']), 'baseline_kind': 'historique', 'baseline_n': bl['n'], 'baseline_source': bl['src']})
            if pct > 0:
                d['why'] = f"{pct} % sous la norme de la saison pour {name} (Explorer de Google Flights)."
        if retenir(d, bl['w'], True, set(hints)):
            out.append({k: v for k, v in d.items() if v not in (None, '', [])})
    return out


def dedupe(deals):
    """Un seul billet par destination et par fenêtre (le meilleur : un prix lu sur Google compte 10 % de moins qu'un prix du cache, qui peut avoir
    disparu) ; hors fenêtre, un seul par destination et dates exactes. Les prix ne sont jamais modifiés."""
    best = {}
    for d in deals:
        w = F.fenetre_de(d.get('date_start'), d.get('date_end'))
        if w and not d.get('fenetre'):
            d['fenetre'], d['fenetre_label'] = w['id'], w['label']
        k = (d.get('destination'), d.get('fenetre') or (d.get('date_start'), d.get('date_end')))
        s = d['price_cad'] * (0.9 if d.get('confidence_tier') == 'metamoteur-live' else 1)
        if k not in best or s < best[k][0]:
            best[k] = (s, d)
    return [d for _, d in best.values()]


def alt_dates(deals, items, k=4):
    """Calendrier des prix : pour chaque offre du marché (cache Aviasales), les autres dates relevées sur la MÊME route, une par date de départ,
    les moins chères d'abord (au plus k), hors dates déjà publiées comme offres (le tiroir les montre déjà). {id: [{ds, de, p}]}. Rien d'inventé :
    chaque ligne est un billet du cache (relevé il y a 7 jours au plus quand sa date `found` est connue, qui est gardée dans `f`) ; aucun prix modifié."""
    pris = {(d.get('origin'), d.get('destination'), d.get('date_start'), d.get('date_end')) for d in deals}
    routes = {}
    for it in items:
        r = (it.get('route') or '').split('-')
        try:
            d0 = datetime.date.fromisoformat(it['depart'][:10])
            d1 = datetime.date.fromisoformat(it['retour'][:10])
        except Exception:
            continue
        p = it.get('price_cad')
        f = str(it.get('found') or '')[:10]                 # date du relevé de ce billet dans le cache : au-delà de 7 jours le prix est trop vieux pour être montré
        try:
            age = (TODAY - datetime.date.fromisoformat(f)).days if f else None
        except Exception:
            f, age = '', None
        if len(r) != 2 or not p or p > 6000 or not (2 <= (d1 - d0).days <= 60) or (d0 - TODAY).days < 3 or (age is not None and age > 7):
            continue
        cell = routes.setdefault((r[0], r[1]), {})
        key = (it['depart'][:10], it['retour'][:10])
        if key not in cell or p < cell[key][0]:
            cell[key] = (p, f)
    out = {}
    for d in deals:
        if not str(d.get('id', '')).startswith('tp-') or d.get('confidence_tier') != 'marche' or d.get('trip_type') != 'aller-retour':
            continue
        seen, alts = set(), []
        for (ds, de), (p, f) in sorted(routes.get((d.get('origin'), d.get('destination')), {}).items(), key=lambda x: x[1][0]):
            if (d.get('origin'), d.get('destination'), ds, de) in pris or ds in seen:
                continue
            seen.add(ds)
            alts.append({'ds': ds, 'de': de, 'p': p, **({'f': f} if f else {})})
            if len(alts) >= k:
                break
        if alts:
            out[d['id']] = alts
    return out


def main():
    global INS, HISTF
    INS = load('insights.json', {}).get('items', {}) or {}
    HISTF = load('tp_fen.json', {})
    latest = load('tp_latest.json', {})
    items = latest.get('items', [])
    base = load('tp_baselines.json', {}).get('routes', {})
    hist = load('tp_history.json', {})
    ref = reference()
    try:
        EXCL = set(json.load(open(os.path.join(ROOT, 'data', 'exclusions.json'))).get('countries', []))
    except Exception:
        EXCL = set()
    C, K, A = noms_naturels(ref.get('cities', {})), ref.get('countries', {}), ref.get('airlines', {})
    vl = load('balayage.json', {}).get('veille') or []        # annonces des publicateurs d'aubaines dont on lit destination et prix
    hint_map = B.indices(vl, NOW)                              # destination -> annonce la plus récente (7 derniers jours)
    hints = set(hint_map)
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
        if not city or dest in ('YMQ', 'YUL') or not price or price > 6000 or not (2 <= nights <= 60) or (d0 - TODAY).days < 3:
            continue
        w = F.fenetre_de(it.get('depart'), it.get('retour'))
        key = (dest, 'w:' + w['id'] if w else it.get('month'))     # meilleur prix par fenêtre (Fêtes, relâche…) ou, hors fenêtre, par mois
        if key not in best or price < best[key]['price_cad']:
            best[key] = it
    per_dest = {}
    for (dest, bk), it in best.items():
        per_dest.setdefault(dest, []).append((bk, it))
    deals = []
    for dest, arr in per_dest.items():
        arr = sorted(arr, key=lambda x: x[1]['price_cad'])
        # les 2 moins chers de la destination, comme avant ; EN PLUS le meilleur billet de chaque fenêtre (gardé seulement si c'est une aubaine)
        todo = [(it, False) for _, it in arr[:2]] + [(it, True) for bk, it in arr[2:] if bk.startswith('w:')]
        for it, hors_base in todo:
            w = F.fenetre_de(it.get('depart'), it.get('retour'))

            def emit(d, w=w, hors_base=hors_base):
                if retenir(d, w, hors_base, hints):
                    deals.append({k: v for k, v in d.items() if v not in (None, '', [])})

            name, cc, lat, lon = C[dest]
            month = it.get('month') or it['depart'][:7]
            mname = MOIS[int(month[5:7]) - 1]
            d0 = datetime.date.fromisoformat(it['depart'][:10])
            near, h = [], {}
            try:
                nuits_it = (datetime.date.fromisoformat(it['retour'][:10]) - d0).days
            except (ValueError, KeyError, TypeError):
                nuits_it = None
            for k2 in (f"YUL-{dest}|{month}", f"YUL-{dest}|{(d0.replace(day=1) - datetime.timedelta(days=1)).strftime('%Y-%m')}", f"YUL-{dest}|{(d0.replace(day=28) + datetime.timedelta(days=5)).strftime('%Y-%m')}"):
                for e in hist.get(k2, []):
                    if len(e) >= 3 and e[1] and e[2]:
                        try:
                            dd = datetime.date.fromisoformat(e[2])
                        except Exception:
                            continue
                        if abs((dd - d0).days) <= 7:
                            near.append((e[0], e[2], e[1]))
                            if dd == d0 and nuits_it is not None and F.meme_sejour(e, nuits_it) and (e[0] not in h or e[1] < h[e[0]]):   # courbe : même départ ET même durée (± 1 nuit)
                                h[e[0]] = e[1]
            near = sorted(set(near))                       # un relevé = (jour, départ, prix), sans doublons de passages
            ndays = len({x[0] for x in near})
            med = statistics.median([x[2] for x in near]) if len(near) >= 6 and ndays >= 3 else None
            b = {'n': len(near)}
            wn = F.norme(hist, dest, w, histf=HISTF) if w else None
            if wn:
                med, b['n'] = wn[0], wn[1]                  # billet de fenêtre : norme = prix de la même saison (départs dans la fenêtre)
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
                'category': 'vol', 'title': f"{name} en {mname} : {fmt_cad(it['price_cad'])} $ aller-retour",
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
                'why': ((f"{pct} % sous la norme de la saison ({w['label']}) pour {name}." if w else f"{pct} % sous la médiane de nos relevés pour {name} à ±7 jours de cette date.")
                        if pct and pct > 0 else (f"Meilleur prix relevé pour {name} dans la fenêtre « {w['label']} »." if w else f"Prix le plus bas relevé pour {name} en {mname}.")),
            }
            if med:
                d.update({'baseline_cad': round(med), 'baseline_kind': 'historique', 'baseline_n': b['n'],
                          'baseline_source': (f"Médiane de {b['n']} prix relevés pour Montréal–{name}, départs du {F.libelle(w['dep'][0], w['dep'][1])} ({w['label']})" if wn
                                              else f"Médiane de {b['n']} prix relevés pour Montréal–{name}, départs à ±7 jours (60 derniers jours)")})
            g = INS.get(d['id'])
            bd = g.get('src') in ('brightdata', 'google-direct') if g else False   # « aucun vol » de ces sources : jamais appliqué
            if g and g.get('n') and g.get('gf_min') and not (0.5 * g.get('cache_price', g['gf_min']) <= g['gf_min'] <= 3 * g.get('cache_price', g['gf_min'])):
                g = None                                       # prix lu invraisemblable : on n'applique rien
            if g and g.get('checked', '') >= (NOW - datetime.timedelta(hours=FRESH_H)).isoformat() and not g.get('error') and g.get('apply', True) and (g.get('n') or g.get('none')):
                quand = g['checked'][:10]
                if not g.get('n'):
                    if g.get('none') and not bd:
                        continue                               # Google Flights (SerpApi) ne trouve aucun vol à ces dates : on retire
                    emit(d)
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
                    emit(d)
                    continue
                note = f"Vérifié en direct sur Google Flights le {jour} (valable 48 h) : {gp} $, même compagnie et mêmes escales (le cache indiquait {d['price_cad']} $)."
                d.update({'price_cad': gp, 'gf_cache_price': g.get('cache_price'), 'verified_at': g['checked'], 'verification_notes': note,
                          'source_name': {'brightdata': 'Google Flights (vérifié en direct par Bright Data)', 'serpapi': 'Google Flights (vérifié en direct par SerpApi)'}.get(g.get('src'), 'Google Flights (vérifié en direct)'), 'confidence_tier': 'metamoteur-live'})
                d['title'] = titre_au_prix(d.get('title'), gp)    # le titre suit le prix vérifié (et non celui du cache)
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
            emit(d)

    def key(d):
        s = (1 - d['price_cad'] / d['baseline_cad']) if d.get('baseline_cad') else 0
        return -s, d['price_cad']
    sonde = sonde_deals(C, K, A, EXCL, hist, hints)  # sondages et grille Google Flights : toujours gardés, hors du plafond
    exp = explorer_deals(C, K, A, EXCL, hist, hints)  # Explorer de Google Flights : seulement les vraies aubaines, hors du plafond
    prot = [d for d in deals if d.get('_p')]         # meilleurs billets de fenêtre qui sont des aubaines : hors du plafond aussi
    deals = sorted([d for d in deals if not d.get('_p')], key=key)[:max(150, CAP - len(prot) - len(sonde) - len(exp))] + prot + sonde + exp
    deals = sorted(dedupe(deals), key=key)
    alts = alt_dates(deals, items)
    for d in deals:
        d.pop('_p', None)
        if d['id'] in alts:
            d['alt_dates'] = alts[d['id']]
        v = hint_map.get(d.get('destination'))
        if v and 'Signalé aussi' not in (d.get('verification_notes') or ''):
            d['signale_par'] = v.get('src')
            d['verification_notes'] = ((d.get('verification_notes') or '') + f" Signalé aussi par {v.get('src')} le {_jour(str(v['t'])[:10])}.").strip()
    gen = NOW.isoformat()
    if os.environ.get('EVENT') == 'push':                 # passage sans appel aux API : la date du dernier vrai relevé ne bouge pas
        gen = load('auto.json', {}).get('generated_at') or gen
    save('auto.json', {'generated_at': gen, 'source': 'Travelpayouts (Aviasales)', 'count': len(deals), 'deals': deals})
    try:
        save('couverture.json', couverture.mesurer(NOW, deals, items, vl, load('couverture.json', {})))
    except Exception as ex:                          # la mesure ne doit jamais empêcher la publication des offres
        print('couverture.json non écrit :', str(ex)[:120])
    print(f"auto.json : {len(deals)} offres ({sum(1 for d in deals if 'anomalie' in d.get('tags', []))} anomalies, {len(sonde)} sondages Google Flights)")


if __name__ == '__main__':
    main()
