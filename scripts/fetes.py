"""Recherche ponctuelle « Fêtes » : meilleurs allers-retours de la fenêtre publique des Fêtes (20 déc. – 4 janv.)
au départ de Montréal (YUL), Ottawa (YOW) et Québec (YQB), hors Canada et États-Unis, séjours de 5 à 12 nuits.

1. Découverte : prix en cache Travelpayouts (toutes destinations, puis long-courrier destination par destination).
2. Vérification EN DIRECT sur la page publique de Google Flights (scripts/gfdirect.py, mêmes garde-fous :
   client HTTP ordinaire, arrêt au premier refus, page vide jamais lue comme « aucun vol »), répartie en
   tranches (une par machine GitHub) : python scripts/fetes.py <tranche> <nb_tranches> → fetes_<tranche>.json
"""
import datetime, json, os, sys, time, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(__file__))
import gflink, gfdirect
import re as _re
_src = open(os.path.join(os.path.dirname(__file__), 'fetch_signals.py'), encoding='utf-8').read()
LONGHAUL = ' '.join(_re.findall(r"'([A-Z ]+)'", _re.search(r"LONGHAUL = \((.*?)\)\.split\(\)", _src, _re.S).group(1))).split()

PLAN = len(sys.argv) > 1 and sys.argv[1] == 'plan'
SHARD, NSH = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (0, 1)
TOK = os.environ.get('TRAVELPAYOUTS_TOKEN', '')
ORIG = ('YUL', 'YOW', 'YQB')
DEP0, DEP1, RET_MAX = '2026-12-20', '2026-12-26', '2027-01-04'
EXCL_CC = {'CA', 'US', 'PR', 'VI', 'GU', 'AS', 'MP'}
PROBES = ('LIS OPO MAD BCN PAR LON ROM MIL DUB KEF AMS BRU FRA ATH IST CMN RAK ALG TUN CAI DSS ACC ADD NBO '
          'CUN PVR SJD PUJ SDQ POP LRM HAV VRA SNU MBJ KIN NAS AUA CUR SXM BGI UVF ANU GND PTP FDF LIR SJO PTY '
          'SAL GUA BZE RTB BOG MDE CTG LIM UIO SCL EZE GRU RIO DXB DOH BKK MNL TYO SEL HKG DEL').split()
PAIRS = (('2026-12-21', '2026-12-28'), ('2026-12-22', '2026-12-31'), ('2026-12-24', '2027-01-02'))


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': 'departs-montreal/1.0'})
    with urllib.request.urlopen(req, timeout=40) as h:
        return json.loads(h.read().decode('utf-8'))


def tp(**q):
    q.update({'one_way': 'false', 'sorting': 'price', 'direct': 'false', 'currency': 'cad', 'page': 1, 'unique': 'false', 'token': TOK})
    q.setdefault('limit', 1000)
    try:
        return get('https://api.travelpayouts.com/aviasales/v3/prices_for_dates?' + urllib.parse.urlencode(q)).get('data', [])
    except Exception:
        return []
    finally:
        time.sleep(0.4)


def plan():
    cc = {}
    try:
        for c in get('https://api.travelpayouts.com/data/en/cities.json'):
            cc[c.get('code')] = c.get('country_code')
    except Exception:
        pass
    cand = {}

    def keep(o, r):
        d, dep, ret, p = r.get('destination'), (r.get('departure_at') or '')[:10], (r.get('return_at') or '')[:10], r.get('price')
        if not (d and dep and ret and p) or cc.get(d) in EXCL_CC or d in ('YMQ', 'YTO', 'YOW', 'YQB'):
            return
        if not (DEP0 <= dep <= DEP1 and ret <= RET_MAX):
            return
        n = (datetime.date.fromisoformat(ret) - datetime.date.fromisoformat(dep)).days
        if not 5 <= n <= 12 or p > 1300:
            return
        k = (o, d, dep, ret)
        if k not in cand or p < cand[k]['cache']:
            cand[k] = {'o': o, 'd': d, 'dep': dep, 'ret': ret, 'n': n, 'cache': p, 'al_cache': r.get('airline'), 'cc': cc.get(d)}

    if TOK:
        day = datetime.date.fromisoformat(DEP0)
        while day.isoformat() <= DEP1:
            for o in ORIG:
                for rm in ('2026-12', '2027-01'):
                    for r in tp(origin=o, departure_at=day.isoformat(), return_at=rm):
                        keep(o, r)
            day += datetime.timedelta(days=1)
        for d in sorted(set(LONGHAUL) | set(PROBES)):
            for rm in ('2026-12', '2027-01'):
                for r in tp(origin='YUL', destination=d, departure_at='2026-12', return_at=rm, limit=50):
                    keep('YUL', r)
    # candidats du cache : 3 au plus par destination (les moins chers, origines variées), triés par prix
    by_d = {}
    for c in sorted(cand.values(), key=lambda x: (x['cache'], x['o'], x['dep'])):
        lst = by_d.setdefault(c['d'], [])
        if len(lst) < 3 and not any(x['o'] == c['o'] and x['dep'] == c['dep'] for x in lst):
            lst.append(c)
    todo = sorted([c for v in by_d.values() for c in v], key=lambda x: (x['cache'], x['d'], x['o'], x['dep']))[:110]
    seen_d = {c['d'] for c in todo}
    # sondes : destinations sans prix en cache, 3 paires de dates types, depuis Montréal
    for d in PROBES:
        if d not in seen_d:
            for dep, ret in PAIRS:
                todo.append({'o': 'YUL', 'd': d, 'dep': dep, 'ret': ret, 'n': (datetime.date.fromisoformat(ret) - datetime.date.fromisoformat(dep)).days, 'cache': None})
    return todo


def main():
    if PLAN:
        todo = plan()
        json.dump(todo, open('fetes_plan.json', 'w'), ensure_ascii=False)
        print(f'plan : {len(todo)} recherches à faire')
        return
    todo = json.load(open('fetes_plan.json'))
    mine = [c for i, c in enumerate(todo) if i % NSH == SHARD]
    out, refused, vides = [], None, 0
    for i, c in enumerate(mine):
        if i:
            time.sleep(7)
        legs = [(c['dep'], c['o'], c['d']), (c['ret'], c['d'], c['o'])]
        try:
            fl = gfdirect.search(legs)
            if fl is None:
                time.sleep(10)
                fl = gfdirect.search(legs)
        except gfdirect.Refused as ex:
            refused = str(ex)
            break
        except Exception:
            continue
        r = dict(c, t=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='minutes'), url=gflink.url(legs))
        if fl:
            b = fl[0]
            r.update(gf=b['prix'], al=(b['cies'] or [None])[0], st=b['escales'], via=b['via'][:3], dur=b['duree_min'], nb=len(fl), lecture='prix')
        else:
            vides += 1
            # [] = Google répond « aucun résultat » ; None = page arrivée sans résultats calculés, redemandée sans succès :
            # jamais à lire comme « aucun vol » (garde-fou de gfdirect.py), d'où un statut distinct dans chaque fiche
            r['lecture'] = 'aucun résultat' if fl == [] else 'page vide, non lue'
        out.append(r)
    non_lues = sum(1 for i in out if i.get('lecture') == 'page vide, non lue')
    json.dump({'shard': SHARD, 'candidats': len(todo), 'faits': len(out), 'vides': vides, 'non_lues': non_lues, 'refus': refused, 'items': out},
              open(f'fetes_{SHARD}.json', 'w'), ensure_ascii=False)
    print(f'tranche {SHARD} : {len(out)} recherches, {vides} vides, refus : {refused or "aucun"} (candidats au total : {len(todo)})')


if __name__ == '__main__':
    main()
