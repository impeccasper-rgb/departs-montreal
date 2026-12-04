"""Calendriers de prix ALLER SIMPLE, jour par jour, pour le planificateur multi-destination.

Pourquoi : Google Flights oblige à fixer chaque date d'un voyage multi-destination et ne dit
jamais qu'un autre hub ou d'autres dates coûteraient moins cher. On relève donc, pour un
graphe de tronçons choisis (Montréal ↔ hubs européens, Europe ↔ Asie/Afrique/Moyen-Orient,
vols internes en Asie, en Europe et en Amérique latine, positionnement New York/Boston),
le prix aller simple le moins cher de chaque jour. La page combine ensuite ces tronçons.

Source : API Data de Travelpayouts (prix en cache Aviasales, 2 à 7 jours). Rien n'est
inventé : un jour sans prix relevé reste vide. Tout est à confirmer chez le vendeur.

Rotation : à chaque passage (toutes les 2 h), on rafraîchit d'abord ce qui n'a jamais été
relevé, puis ce qui est le plus ancien, dans la limite d'un budget d'appels et à un rythme
bien inférieur aux limites publiées de l'API (600 requêtes par minute pour ces méthodes).
"""
import json, os, re, time, datetime, urllib.request, urllib.parse, urllib.error
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('DATA_DIR') or os.path.join(ROOT, 'data')
NOW = datetime.datetime.now(datetime.timezone.utc)
TODAY = NOW.date()
UA = 'DepartsMontreal/1.0 (+https://github.com/impeccasper-rgb/departs-montreal; veille publique non commerciale)'
MONTHS = 7                      # mois couverts, à partir du mois courant
RATE = float(os.environ.get('LEGS_RATE', '5'))          # requêtes par seconde (limite publiée : 10/s)
MAX_AGE_H = 8 * 24              # au-delà, un relevé est jeté
TIER_TARGET_H = {1: 10, 2: 22}  # fraîcheur visée par niveau de priorité

E = 'PAR LON LIS MAD BCN AMS BRU ROM MIL IST DUB FRA ATH OPO'.split()
E_CORE = 'PAR LON IST AMS FRA MAD LIS ROM'.split()
E_AFR = 'PAR MAD LIS BRU IST LON ROM'.split()
ASIA = 'BKK HKT CNX KBV USM SGN HAN DAD DPS MNL CEB KUL SIN HKG TPE TYO OSA SEL DEL BOM CMB'.split()
ASIA_CORE = 'BKK HKT CNX SGN HAN DPS MNL KUL SIN HKG TYO SEL DEL CMB'.split()
SEA = 'BKK HKT CNX KBV USM SGN HAN DAD DPS KUL SIN MNL'.split()
NEA = 'TYO OSA SEL HKG TPE'.split()
ME = 'DXB DOH AMM'.split()
AFR = 'CMN RAK ALG TUN CAI DKR NBO ADD CPT JNB'.split()
LATAM = 'MEX CUN BOG MDE CTG LIM CUZ SJO PTY GRU RIO EZE SCL UIO'.split()
US = 'NYC BOS YTO'.split()          # positionnement : Toronto, New York et Boston ont des caches bien plus fournis


def graph():
    """Liste ordonnée (tier, origine, destination). Tier 1 = corridors les plus demandés."""
    p = {}

    def both(a, b, t):
        if a != b:
            p.setdefault((a, b), t)
            p.setdefault((b, a), t)

    for x in E:
        both('YUL', x, 1)
    for a in E_CORE:
        for b in ASIA_CORE:
            both(a, b, 1)
    for a in SEA:
        for b in SEA:
            both(a, b, 1)
    for x in ASIA + LATAM:
        both('YUL', x, 1)
    for a in E:
        for b in E:
            both(a, b, 1 if a in E_CORE and b in E_CORE else 2)
    for x in ME + AFR:
        both('YUL', x, 2)
    for a in E_CORE:
        for b in ME:
            both(a, b, 2)
    for a in ('DXB', 'DOH'):
        for b in ASIA_CORE:
            both(a, b, 2)
    for a in E_AFR:
        for b in AFR:
            both(a, b, 2)
    for a in NEA:
        for b in NEA + ['BKK', 'SIN', 'MNL']:
            both(a, b, 2)
    for a in LATAM:
        for b in LATAM:
            both(a, b, 2)
    for u in US:
        both('YUL', u, 1)
        for b in E_CORE:
            both(u, b, 1)
    for u in ('YTO', 'NYC'):
        for b in ASIA_CORE + LATAM:
            both(u, b, 2)
    return sorted(((t, a, b) for (a, b), t in p.items()), key=lambda x: (x[0], x[1], x[2]))


def months():
    out, d = [], TODAY.replace(day=1)
    for _ in range(MONTHS):
        out.append(d.strftime('%Y-%m'))
        d = (d + datetime.timedelta(days=32)).replace(day=1)
    return out


def load(name, default):
    try:
        return json.load(open(os.path.join(DATA, name)))
    except Exception:
        return default


def save(name, obj):
    with open(os.path.join(DATA, name), 'w') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))


class Api:
    def __init__(self, tok):
        self.tok, self.calls, self.errors, self.r429, self.last = tok, 0, 0, 0, 0.0

    def get(self, path, params):
        gap = 1.0 / RATE - (time.time() - self.last)
        if gap > 0:
            time.sleep(gap)
        self.last = time.time()
        self.calls += 1
        q = urllib.parse.urlencode(dict(params, currency='cad', token=self.tok))
        req = urllib.request.Request('https://api.travelpayouts.com' + path + '?' + q,
                                     headers={'User-Agent': UA, 'Accept': 'application/json', 'Accept-Encoding': 'identity'})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as ex:
            if ex.code == 429:
                self.r429 += 1
                time.sleep(30)
            self.errors += 1
            return None
        except Exception:
            self.errors += 1
            return None


def rows(j):
    """Normalise une réponse (dict par date ou liste) en liste de billets."""
    if not j:
        return []
    d = j.get('data')
    if isinstance(d, dict):
        return [v for v in d.values() if isinstance(v, dict)]
    if isinstance(d, list):
        return [v for v in d if isinstance(v, dict)]
    return []


def tzref():
    """Fuseau horaire de chaque aéroport et ville (données publiques Travelpayouts), cache 7 jours."""
    ref = load('legs_ref.json', {})
    if ref.get('updated', '') >= (NOW - datetime.timedelta(days=7)).isoformat() and ref.get('tz'):
        return ref
    tz, city = {}, {}
    try:
        for url in ('https://api.travelpayouts.com/data/en/airports.json', 'https://api.travelpayouts.com/data/en/cities.json'):
            req = urllib.request.Request(url, headers={'User-Agent': UA})
            with urllib.request.urlopen(req, timeout=60) as r:
                for a in json.loads(r.read()):
                    if a.get('code') and a.get('time_zone'):
                        tz.setdefault(a['code'], a['time_zone'])
                    if 'airports' in url and a.get('code') and a.get('city_code'):
                        city[a['code']] = a['city_code']
        ref = {'updated': NOW.isoformat(), 'tz': tz, 'city': city}
        save('legs_ref.json', ref)
    except Exception as ex:
        print('fuseaux indisponibles :', ex)
    return ref or {'tz': {}, 'city': {}}


# Lien Aviasales, paramètre t : par sens « départ Unix (10) · arrivée Unix (10) · durée en min (6) · chaîne d'aéroports »
# ex. réel : …YULYYZMUCTLS = Montréal → Toronto → Munich → Toulouse.
DIR = re.compile(r'(\d{10})(\d{10})(\d{6})((?:[A-Z]{3})+)')
# transporteurs qui ne vendent pas de correspondances : une escale chez eux = assemblage d'agence, non protégé
NO_CONNECT = set('FR RK W6 W4 W9 5W U2 EC DS HV TO V7 ZG F8'.split())


def decode(link, oa='', da=''):
    """Premier sens du lien : horaires Unix, durée, aéroports traversés, et date où le prix a été vu."""
    out = {'dir': None, 'found': None}
    try:
        q = urllib.parse.parse_qs(urllib.parse.urlparse(link or '').query)
        t = (q.get('t') or [''])[0].split('_')[0]
        m = DIR.search(t)
        if m:
            chain = [m.group(4)[i:i + 3] for i in range(0, len(m.group(4)), 3)]
            if da and da in chain[1:]:
                chain = chain[:chain.index(da, 1) + 1]          # coupe ce qui suit l'arrivée (codes de compagnie collés)
            out['dir'] = {'dep': int(m.group(1)), 'arr': int(m.group(2)), 'dur': int(m.group(3)), 'chain': chain}
        sd = (q.get('search_date') or [''])[0]
        if len(sd) == 8:
            out['found'] = datetime.date(int(sd[4:]), int(sd[2:4]), int(sd[:2])).isoformat()
    except Exception:
        pass
    return out


def entry(r, ref):
    """[prix, compagnie, escales, durée min, départ min, +jours à l'arrivée, arrivée min, aéroport départ, aéroport arrivée,
        drapeaux (1 = changement d'aéroport pendant une escale, 2 = trajet décodé, 4 = assemblage d'agence non protégé), attente (inconnue), date où le prix a été vu]."""
    try:
        price = int(round(float(r.get('price') or r.get('value'))))
        dep = datetime.datetime.fromisoformat((r.get('departure_at') or '').replace('Z', '+00:00'))
    except Exception:
        return None, None
    if dep.tzinfo is None:
        return None, None
    dur = int(r.get('duration_to') or r.get('duration') or 0)
    oa = r.get('origin_airport') or r.get('origin') or ''
    da = r.get('destination_airport') or r.get('destination') or ''
    info = decode(r.get('link'), oa, da)
    flags, lay = 0, None
    dd = info['dir']
    if dd and dd['chain'] and dd['chain'][0] == oa and dd['chain'][-1] == da:
        flags |= 2
        city = ref.get('city', {})
        ch = dd['chain']
        for x, y in zip(ch[1:-1], ch[2:-1]):                    # deux aéroports de suite dans la même ville = changement d'aéroport
            if city.get(x, x) == city.get(y, y):
                flags |= 1
        if not dur:
            dur = dd['dur'] or (dd['arr'] - dd['dep']) // 60
    if int(r.get('transfers') or 0) > 0 and (r.get('airline') or '') in NO_CONNECT:
        flags |= 4                                              # assemblage d'agence : correspondance non protégée
    off, arrm = None, None
    z = ref.get('tz', {}).get(da) or ref.get('tz', {}).get(r.get('destination') or '')
    if dur and z:
        try:
            arr = (dep + datetime.timedelta(minutes=dur)).astimezone(ZoneInfo(z))
            off = (arr.date() - dep.date()).days
            arrm = arr.hour * 60 + arr.minute
        except Exception:
            pass
    return dep.date().isoformat(), [price, r.get('airline') or '', int(r.get('transfers') or 0), dur,
                                    dep.hour * 60 + dep.minute, off, arrm, oa, da, flags, lay, info['found']]


def probe(api):
    """Une fois par passage : quel marché (ca, us, fr ou défaut) et quelle méthode donnent les calendriers les plus complets."""
    m = months()[4]
    out, best_mk, best_n = {}, 'ca', -1
    for mk in ('ca', 'us', 'fr', ''):
        n = 0
        for o, d in (('PAR', 'HKT'), ('YUL', 'PAR')):
            p = {'origin': o, 'destination': d, 'group_by': 'departure_at', 'departure_at': m}
            if mk:
                p['market'] = mk
            rs = rows(api.get('/aviasales/v3/grouped_prices', p))
            n += len({(x.get('departure_at') or '')[:10] for x in rs if not (x.get('return_at') or '').strip()})
        out['grouped_' + (mk or 'defaut')] = n
        if n > best_n:
            best_mk, best_n = mk, n
    p = {'origin': 'PAR', 'destination': 'HKT', 'departure_at': m, 'one_way': 'true', 'sorting': 'price', 'limit': 1000, 'unique': 'false'}
    if best_mk:
        p['market'] = best_mk
    rs = rows(api.get('/aviasales/v3/prices_for_dates', p))
    pfd = len({(x.get('departure_at') or '')[:10] for x in rs})
    out['prices_for_dates_PAR-HKT'] = pfd
    method = 'grouped_prices' if best_n > 0 and best_n >= pfd else 'prices_for_dates'
    return method, best_mk, out


def fetch(api, method, market, o, d, m):
    """None si l'appel a échoué (on réessaiera au prochain passage), sinon la liste des billets."""
    if method == 'grouped_prices':
        p = {'origin': o, 'destination': d, 'group_by': 'departure_at', 'departure_at': m}
    else:
        p = {'origin': o, 'destination': d, 'departure_at': m, 'one_way': 'true', 'sorting': 'price', 'limit': 1000, 'unique': 'false'}
    if market:
        p['market'] = market
    j = api.get('/aviasales/v3/' + method, p)
    if j is None or j.get('success') is False:
        return None
    return rows(j)


def main():
    tok = os.environ.get('TRAVELPAYOUTS_TOKEN')
    store = load('legs_store.json', {'pairs': {}})
    pairs = store.setdefault('pairs', {})
    report = {'run': NOW.isoformat()}
    if os.environ.get('EVENT') == 'push':
        report['statut'] = 'mise à jour du code : aucun appel'
    elif store.get('last_fetch', '') > (NOW - datetime.timedelta(hours=3.5)).isoformat():
        report['statut'] = f"calendriers relevés il y a moins de 3 h 30 ({store['last_fetch'][11:16]} UTC) : pas de nouveau relevé, quel que soit le déclencheur"
    elif not tok:
        report['statut'] = 'jeton absent'
    else:
        api = Api(tok)
        ref = tzref()
        method, market, report['sonde'] = probe(api)
        report['methode'], report['marche'] = method, market or 'défaut'
        G = graph()
        ms = months()
        tasks = []
        for tier, o, d in G:
            k = f'{o}-{d}'
            for i, m in enumerate(ms):
                t = pairs.get(k, {}).get(m, {}).get('t')
                age = (NOW - datetime.datetime.fromisoformat(t)).total_seconds() / 3600 if t else 1e6
                due = age / TIER_TARGET_H[tier]
                if due < 1:
                    continue
                tasks.append((-(due + (2 if i < 3 else 0)), tier, i, o, d, m))
        tasks.sort()
        total = len(G) * len(ms)
        covered = sum(1 for _, o, d in G for m in ms if pairs.get(f'{o}-{d}', {}).get(m))
        budget = int(os.environ.get('LEGS_BUDGET') or (3200 if covered < 0.5 * total else 1500))
        t0, done, filled = time.time(), 0, 0
        for _, tier, i, o, d, m in tasks[:budget]:
            if api.r429 >= 3 or time.time() - t0 > 22 * 60:
                break
            rs = fetch(api, method, market, o, d, m)
            if rs is None:
                continue
            days = {}
            for r in rs:
                if (r.get('return_at') or '').strip():
                    continue
                day, e = entry(r, ref)
                if not day or day[:7] != m or day < (TODAY + datetime.timedelta(days=2)).isoformat():
                    continue
                if day not in days or e[0] < days[day][0]:
                    days[day] = e
            pairs.setdefault(f'{o}-{d}', {})[m] = {'t': NOW.isoformat(), 'd': days}
            done += 1
            filled += bool(days)
        # nettoyage : mois passés, relevés trop vieux, paires retirées du graphe
        keep = {f'{o}-{d}' for _, o, d in G}
        cut = (NOW - datetime.timedelta(hours=MAX_AGE_H)).isoformat()
        for k in list(pairs):
            if k not in keep:
                del pairs[k]
                continue
            for m in list(pairs[k]):
                if m < ms[0] or pairs[k][m].get('t', '') < cut:
                    del pairs[k][m]
        report.update({'taches_dues': len(tasks), 'budget': budget, 'releves': done, 'avec_prix': filled, 'appels': api.calls,
                       'erreurs': api.errors, 'r429': api.r429, 'couverture_avant': f'{covered}/{total}', 'duree_s': round(time.time() - t0)})
        store['last_fetch'] = NOW.isoformat()       # cadence par temps écoulé (3 h 30), indépendante de l'heure et du déclencheur
        save('legs_store.json', store)
    publish(store)
    log = load('legs_log.json', [])
    save('legs_log.json', (log + [report])[-60:])
    print(json.dumps(report, ensure_ascii=False))


def publish(store):
    """legs.json compact pour la page : jours en décalage depuis une date de base."""
    base = TODAY
    refx = load('ref.json', {})
    airl = refx.get('airlines', {})
    out, used = {}, set()
    for k, ms in store.get('pairs', {}).items():
        ent, ages, aps = [], [], []
        for m, blk in ms.items():
            ages.append(blk.get('t', ''))
            for day, e in blk.get('d', {}).items():
                try:
                    off = (datetime.date.fromisoformat(day) - base).days
                except Exception:
                    continue
                if off < 2:
                    continue
                fd = None
                if len(e) > 11 and e[11]:
                    try:
                        fd = (datetime.date.fromisoformat(e[11]) - base).days
                    except Exception:
                        fd = None
                    if fd is not None and fd < -8:
                        continue                          # prix vu il y a plus de 8 jours : on ne le montre plus
                for ap in (e[7], e[8]):
                    if ap not in aps:
                        aps.append(ap)
                used.add(e[1])
                ent.append([off, e[0], e[1], e[2], e[3], e[4], e[5], e[6], aps.index(e[7]), aps.index(e[8]),
                            e[9] if len(e) > 9 else 0, e[10] if len(e) > 10 else None, fd])
        if ent:
            oldest = min(a for a in ages if a) if any(ages) else NOW.isoformat()
            out[k] = {'h': round((NOW - datetime.datetime.fromisoformat(oldest)).total_seconds() / 3600), 'ap': aps,
                      'd': sorted(ent)}
    save('legs.json', {'g': NOW.isoformat(), 'b': base.isoformat(), 'src': 'Travelpayouts (cache Aviasales, 2 à 7 jours)',
                       'al': {c: airl.get(c, c) for c in sorted(used) if c}, 'p': out})


if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    main()
