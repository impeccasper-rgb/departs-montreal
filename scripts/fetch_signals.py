"""Relevé automatique toutes les 2 heures (GitHub Actions).

1. Flux RSS/Atom publics des publicateurs d'aubaines : on garde les annonces qui
   concernent Montréal, le Québec ou le Canada (titre, lien, date, source).
2. Facultatif : API Data de Travelpayouts (si le secret TRAVELPAYOUTS_TOKEN existe) :
   prix en cache depuis YUL, par mois, pour bâtir des références de prix.
3. Facultatif : SerpApi Google Flights (si le secret SERPAPI_KEY existe) : fourchette
   de « prix habituels » pour quelques routes suivies (≤ 8 requêtes par jour).

Rien n'est inventé : chaque élément garde sa source et son heure. Ces signaux ne sont
PAS des offres vérifiées : la veille quotidienne les confirme chez le vendeur.
"""
import json, os, re, time, datetime, statistics, urllib.request, urllib.parse
import feedparser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.environ.get('DATA_DIR') or os.path.join(ROOT, 'data')
NOW = datetime.datetime.now(datetime.timezone.utc)
UA = 'DepartsMontreal/1.0 (+https://github.com/impeccasper-rgb/departs-montreal; veille publique non commerciale)'
FEEDS = [
    ('Flytrippers', 'https://flytrippers.com/fr/feed/'),
    ('Travelzoo Canada', 'https://www.travelzoo.com/ca/feed/'),
    ('Milesopedia', 'https://milesopedia.com/feed/'),
    ('Prince of Travel', 'https://princeoftravel.com/feed/'),
    ('Frugal Flyer', 'https://frugalflyer.ca/feed/'),
    ('The Flight Deal', 'https://www.theflightdeal.com/feed/'),
    ('Thrifty Traveler', 'https://thriftytraveler.com/feed/'),
]
KEEP = re.compile(r'montr[ée]al|\bYUL\b|qu[ée]bec|\bYQB\b|ottawa|\bYOW\b|canad|plattsburgh|burlington|toronto|\bYYZ\b|aeroplan|a[ée]roplan|air transat|sunwing|porter|flair|westjet|error fare|erreur de prix|mistake fare', re.I)


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json, application/rss+xml, */*'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def load(name, default):
    p = os.path.join(DATA, name)
    try:
        return json.load(open(p))
    except Exception:
        return default


def save(name, obj):
    with open(os.path.join(DATA, name), 'w') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))


def feeds():
    old = {x['link']: x for x in load('signals.json', {}).get('items', [])}
    status = []
    for src, url in FEEDS:
        try:
            d = feedparser.parse(get(url))
            n = 0
            for e in d.entries[:40]:
                title = re.sub(r'\s+', ' ', e.get('title', '')).strip()
                link = e.get('link', '')
                if not title or not link.startswith('https://'):
                    continue
                blob = title + ' ' + e.get('summary', '')[:400]
                if not KEEP.search(blob):
                    continue
                kind = 'points' if re.search(r'points?|aeroplan|a[ée]roplan|sc[eè]ne\+|viporter|carte de cr[ée]dit|credit card|miles', title, re.I) else 'deal'
                t = None
                for k in ('published_parsed', 'updated_parsed'):
                    if e.get(k):
                        t = datetime.datetime(*e[k][:6], tzinfo=datetime.timezone.utc).isoformat()
                        break
                if link not in old:
                    old[link] = {'title': title[:160], 'link': link, 'source': src, 'kind': kind, 't': t or NOW.isoformat(), 'seen': NOW.isoformat()}
                    n += 1
            status.append({'source': src, 'ok': True, 'new': n})
        except Exception as ex:
            status.append({'source': src, 'ok': False, 'error': str(ex)[:120]})
        time.sleep(1)
    cutoff = (NOW - datetime.timedelta(days=21)).isoformat()
    items = sorted((x for x in old.values() if (x.get('t') or '') >= cutoff), key=lambda x: x.get('t') or '', reverse=True)[:200]
    save('signals.json', {'updated': NOW.isoformat(), 'items': items, 'status': status})
    return status


def travelpayouts():
    tok = os.environ.get('TRAVELPAYOUTS_TOKEN')
    if not tok:
        return 'absent'
    hist = load('tp_history.json', {})          # route|mois -> [[jour, prix], ...]
    found = []
    for i in range(0, 7):
        m = (NOW.replace(day=1) + datetime.timedelta(days=32 * i)).strftime('%Y-%m')
        q = urllib.parse.urlencode({'origin': 'YUL', 'departure_at': m, 'one_way': 'false', 'sorting': 'price', 'direct': 'false',
                                    'currency': 'cad', 'limit': 1000, 'page': 1, 'unique': 'false', 'token': tok})
        try:
            j = json.loads(get('https://api.travelpayouts.com/aviasales/v3/prices_for_dates?' + q))
        except Exception as ex:
            return f'erreur {str(ex)[:80]}'
        for r in j.get('data', []):
            key = f"YUL-{r.get('destination')}|{m}"
            pt = [NOW.strftime('%Y-%m-%d'), r.get('price'), (r.get('departure_at') or '')[:10]]
            if pt not in hist.setdefault(key, []):      # plusieurs passages le même jour = un seul relevé
                hist[key].append(pt)
            lk = r.get('link') or ''
            sd = re.search(r'search_date=(\d{2})(\d{2})(\d{4})', lk)
            found.append({'route': f"YUL-{r.get('destination')}", 'month': m, 'price_cad': r.get('price'), 'depart': (r.get('departure_at') or '')[:10],
                          'retour': (r.get('return_at') or '')[:10], 'airline': r.get('airline'), 'stops': r.get('transfers'),
                          'found': f'{sd.group(3)}-{sd.group(2)}-{sd.group(1)}' if sd else None,
                          'link': 'https://www.aviasales.com' + lk.split('?')[0] if lk else None})
        time.sleep(1)
    # garde 60 jours d'historique par route|mois et calcule médiane et anomalies
    cut = (NOW - datetime.timedelta(days=60)).strftime('%Y-%m-%d')
    for k in list(hist):
        hist[k] = [p for p in hist[k] if p[0] >= cut and p[1]][-600:]
    base = {k: {'median': statistics.median([p[1] for p in v]), 'n': len(v), 'days': len({p[0] for p in v}), 'min': min(p[1] for p in v)} for k, v in hist.items() if v}
    alerts = []
    for f in found:
        b = base.get(f"{f['route']}|{f['month']}")
        if b and b['n'] >= 8 and b.get('days', 0) >= 3 and f['price_cad'] and f['price_cad'] <= 0.65 * b['median']:
            alerts.append(dict(f, median=b['median'], ratio=round(f['price_cad'] / b['median'], 2)))
    save('tp_history.json', hist)
    # les 8 moins chers de chaque route et de chaque mois : toutes les destinations gardent des dates (avant : 1 500 au total, surtout des vols courts)
    by = {}
    for f in found:
        by.setdefault((f['route'], f['month']), []).append(f)
    keep = [x for v in by.values() for x in sorted(v, key=lambda x: x['price_cad'] or 1e9)[:8]]
    save('tp_latest.json', {'updated': NOW.isoformat(), 'note': 'Prix en cache Aviasales (2 à 7 jours), à confirmer chez le vendeur', 'items': sorted(keep, key=lambda x: x['price_cad'] or 1e9)})
    save('tp_baselines.json', {'updated': NOW.isoformat(), 'routes': base})
    save('tp_alerts.json', {'updated': NOW.isoformat(), 'items': sorted(alerts, key=lambda x: x['ratio'])[:50]})
    return f'{len(found)} prix, {len(alerts)} anomalies'


def serpapi():
    key = os.environ.get('SERPAPI_KEY')
    if not key or NOW.hour not in (11, 12):      # une fois par jour, vers 6-7 h à Montréal
        return 'absent ou hors créneau'
    try:
        watch = json.load(open(os.path.join(ROOT, 'data', 'watch_routes.json'))).get('routes', [])[:8]
    except Exception:
        watch = []
    out = load('insights.json', {'items': {}})
    for w in watch:
        q = urllib.parse.urlencode({'engine': 'google_flights', 'departure_id': w.get('from', 'YUL'), 'arrival_id': w['to'], 'outbound_date': w['out'],
                                    'return_date': w.get('back', ''), 'currency': 'CAD', 'hl': 'fr', 'gl': 'ca', 'api_key': key})
        try:
            j = json.loads(get('https://serpapi.com/search.json?' + q, timeout=60))
            pi = j.get('price_insights') or {}
            out['items'][f"{w.get('from','YUL')}-{w['to']}|{w['out']}|{w.get('back','')}"] = {'lowest': pi.get('lowest_price'), 'level': pi.get('price_level'),
                                                                                              'typical': pi.get('typical_price_range'), 'seen': NOW.isoformat()}
        except Exception as ex:
            out.setdefault('errors', []).append(str(ex)[:80])
        time.sleep(2)
    out['updated'] = NOW.isoformat()
    save('insights.json', out)
    return f'{len(watch)} routes'


if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    report = {'run': NOW.isoformat(), 'feeds': feeds(), 'travelpayouts': travelpayouts(), 'serpapi': serpapi()}
    log = load('runs_log.json', [])
    log = (log + [report])[-100:]
    save('runs_log.json', log)
    print(json.dumps(report, ensure_ascii=False, indent=1))
