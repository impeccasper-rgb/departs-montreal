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
import json, os, time, datetime, urllib.request, urllib.parse, urllib.error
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
US = 'NYC BOS'.split()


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
        both('YUL', u, 2)
        for b in E_CORE:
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


def entry(r, ref):
    """[prix, compagnie, escales, durée min, départ min, +jours à l'arrivée, arrivée min, aéroport départ, aéroport arrivée]."""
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
                                    dep.hour * 60 + dep.minute, off, arrm, oa, da]


def probe(api):
    """Teste une fois par passage quelle méthode donne des calendriers aller simple complets."""
    m = months()[4]
    out = {}
    for name, path, params in (
        ('grouped_prices', '/aviasales/v3/grouped_prices', {'origin': 'PAR', 'destination': 'BKK', 'group_by': 'departure_at', 'departure_at': m}),
        ('prices_for_dates', '/aviasales/v3/prices_for_dates', {'origin': 'PAR', 'destination': 'BKK', 'departure_at': m, 'one_way': 'true',
                                                                 'sorting': 'price', 'limit': 1000, 'unique': 'false'}),
    ):
        rs = rows(api.get(path, params))
        days = {(x.get('departure_at') or '')[:10] for x in rs}
        rt = sum(1 for x in rs if x.get('return_at'))
        out[name] = {'rows': len(rs), 'days': len(days), 'avec_retour': rt}
    g, p = out['grouped_prices'], out['prices_for_dates']
    best = 'grouped_prices' if g['days'] >= p['days'] and g['days'] > 0 and g['avec_retour'] == 0 else 'prices_for_dates'
    return best, out


def fetch(api, method, o, d, m):
    """None si l'appel a échoué (on réessaiera au prochain passage), sinon la liste des billets."""
    if method == 'grouped_prices':
        j = api.get('/aviasales/v3/grouped_prices', {'origin': o, 'destination': d, 'group_by': 'departure_at', 'departure_at': m})
    else:
        j = api.get('/aviasales/v3/prices_for_dates', {'origin': o, 'destination': d, 'departure_at': m, 'one_way': 'true',
                                                       'sorting': 'price', 'limit': 1000, 'unique': 'false'})
    if j is None or j.get('success') is False:
        return None
    return rows(j)


def main():
    tok = os.environ.get('TRAVELPAYOUTS_TOKEN')
    store = load('legs_store.json', {'pairs': {}})
    pairs = store.setdefault('pairs', {})
    report = {'run': NOW.isoformat()}
    if not tok:
        report['statut'] = 'jeton absent'
    else:
        api = Api(tok)
        ref = tzref()
        method, report['sonde'] = probe(api)
        report['methode'] = method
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
            rs = fetch(api, method, o, d, m)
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
                for ap in (e[7], e[8]):
                    if ap not in aps:
                        aps.append(ap)
                used.add(e[1])
                ent.append([off, e[0], e[1], e[2], e[3], e[4], e[5], e[6], aps.index(e[7]), aps.index(e[8])])
        if ent:
            oldest = min(a for a in ages if a) if any(ages) else NOW.isoformat()
            out[k] = {'h': round((NOW - datetime.datetime.fromisoformat(oldest)).total_seconds() / 3600), 'ap': aps,
                      'd': sorted(ent)}
    save('legs.json', {'g': NOW.isoformat(), 'b': base.isoformat(), 'src': 'Travelpayouts (cache Aviasales, 2 à 7 jours)',
                       'al': {c: airl.get(c, c) for c in sorted(used) if c}, 'p': out})


if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    main()
