"""Vérification EN DIRECT sur Google Flights par Bright Data (API « Google Flights Scraper », forfait gratuit).

Forfait gratuit : 5 000 « records » par mois (un record ≈ une option de vol renvoyée), sans carte.
Pour tenir dans le gratuit : au plus 8 records par recherche (limit_per_input), 140 par jour,
4 500 par mois, et au plus 3 recherches lancées par passage.

Fonctionnement asynchrone, réparti sur deux passages de 2 h : on lance une collecte (trigger), on la
récupère au passage suivant (progress puis snapshot). Les résultats rejoignent insights.json, avec les
vérifications SerpApi ; build_auto.py les applique (prix confirmé, corrigé ou introuvable).

Prudence : tant qu'on n'a pas vu la devise dans les données (CAD), les prix sont gardés pour contrôle
(brightdata_sample.json) mais PAS appliqués aux offres.
"""
import json, os, re, sys, datetime, urllib.request, urllib.error

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gflink

DATA = os.environ.get('DATA_DIR') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')
NOW = datetime.datetime.now(datetime.timezone.utc)
DATASET = 'gd_mhng7wen1rw0a3gvpf'          # Google Flights Scraper API
API = 'https://api.brightdata.com/datasets/v3'
PER_SEARCH, PER_RUN, DAY_CAP, MONTH_CAP = 8, 3, 96, 3000      # bien sous les 5 000 gratuits : au-delà, Bright Data facture


def load(name, default):
    try:
        return json.load(open(os.path.join(DATA, name)))
    except Exception:
        return default


def save(name, obj):
    with open(os.path.join(DATA, name), 'w') as f:
        json.dump(obj, f, ensure_ascii=False, separators=(',', ':'))


def call(method, path, tok, body=None, timeout=60):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={'Authorization': 'Bearer ' + tok, 'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
    try:
        return json.loads(raw)
    except Exception:
        return [json.loads(x) for x in raw.decode().splitlines() if x.strip()]


def num(v):
    """Prix numérique et devise devinée (« 1 234 $CA », « CA$1,234 », « 1 234,56 $ », 1234)."""
    if isinstance(v, (int, float)):
        return float(v), None
    if isinstance(v, str):
        cur = 'CAD' if re.search(r'CA\s?\$|\$\s?CA|CAD', v) else 'USD' if re.search(r'US\s?\$|USD', v) else None
        m = re.search(r'\d[\d\s.,]*\d|\d', v.replace(' ', ' ').replace('\xa0', ' '))
        if not m:
            return None, cur
        t = m.group(0).replace(' ', '')
        if ',' in t and '.' in t:                       # le dernier séparateur est la décimale
            t = t.replace(',', '') if t.rfind('.') > t.rfind(',') else t.replace('.', '').replace(',', '.')
        elif ',' in t:
            t = t.replace(',', '') if len(t) - t.rfind(',') == 4 else t.replace(',', '.')
        elif t.count('.') > 1 or (len(t) - t.rfind('.') == 4 and '.' in t):
            t = t.replace('.', '')
        try:
            return float(t), cur
        except ValueError:
            return None, cur
    return None, None


def price_of(rec):
    """Cherche un prix dans un record, quelle que soit la forme exacte du jeu de données."""
    cur = rec.get('currency') if isinstance(rec.get('currency'), str) else None
    for k in ('price', 'total_price', 'price_value', 'lowest_price', 'final_price', 'amount'):
        if k in rec:
            p, c = num(rec[k] if not isinstance(rec[k], dict) else rec[k].get('value') or rec[k].get('amount'))
            if isinstance(rec[k], dict) and isinstance(rec[k].get('currency'), str):
                c = rec[k]['currency']
            if p:
                return p, (c or cur)
    for k, v in rec.items():
        if 'price' in k.lower() and not isinstance(v, (dict, list)):
            p, c = num(v)
            if p:
                return p, (c or cur)
    return None, cur


def main():
    tok = os.environ.get('BRIGHTDATA_TOKEN')
    if not tok:
        print('Bright Data : jeton absent')
        return
    if os.environ.get('EVENT') == 'push':
        print('Bright Data : passage déclenché par une mise à jour du code, aucun appel payant')
        return
    st = load('live_state.json', {})
    month, day = NOW.strftime('%Y-%m'), NOW.strftime('%Y-%m-%d')
    if st.get('month') != month:
        st['month'], st['records_month'] = month, 0
    if st.get('day') != day:
        st['day'], st['records_day'] = day, 0
    ins = load('insights.json', {})
    if not isinstance(ins.get('items'), dict):
        ins['items'] = {}
    items, log = ins['items'], []

    # 1) récupérer la collecte lancée au passage précédent
    pend = st.get('pending')
    if pend:
        try:
            pr = call('GET', f"/progress/{pend['snapshot_id']}", tok)
            status = (pr or {}).get('status') if isinstance(pr, dict) else None
        except Exception as ex:
            status = 'erreur ' + str(ex)[:80]
        log.append(f"collecte {pend['snapshot_id']} : {status}")
        if status == 'ready':
            try:
                recs = call('GET', f"/snapshot/{pend['snapshot_id']}?format=json", tok, timeout=120)
            except Exception as ex:
                recs, status = [], 'erreur ' + str(ex)[:80]
            recs = recs if isinstance(recs, list) else []
            extra = max(0, len(recs) - pend.get('reserved', 0))     # le budget a été réservé au lancement
            st['records_month'] += extra
            st['records_day'] += extra
            save('brightdata_sample.json', {'when': NOW.isoformat(), 'n': len(recs), 'keys': sorted({k for r in recs if isinstance(r, dict) for k in r}),
                                            'sample': recs[:3]})
            by = {}
            for r in recs:
                if not isinstance(r, dict):
                    continue
                src = r.get('input', {}).get('url') if isinstance(r.get('input'), dict) else r.get('url')
                did = pend['urls'].get(src) if src in pend['urls'] else None
                if did is None and len(pend['urls']) == 1:
                    did = next(iter(pend['urls'].values()))
                p, cur = price_of(r)
                if did and p:
                    by.setdefault(did, []).append((p, cur))
            for did, cache in pend['ids'].items():
                got = by.get(did, [])
                cad = [p for p, c in got if c == 'CAD' and 0.5 * cache <= p <= 3 * cache]   # devise sûre ET prix vraisemblable
                prev = items.get(did, {})
                if prev.get('apply', True) and prev.get('n') and prev.get('checked', '') > pend['t'] and not cad:
                    continue                                       # ne jamais remplacer un résultat applicable par un résultat qui ne l'est pas
                items[did] = {'checked': NOW.isoformat(), 'src': 'brightdata', 'cache_price': cache,
                              'n': len(got), 'gf_min': min(cad) if cad else None,
                              'currencies': sorted({c or '?' for _, c in got}),
                              'apply': bool(cad)}          # appliqué seulement si la devise CAD est certaine
            st['pending'] = None
        elif status in ('failed',) or str(status).startswith('erreur') or (NOW - datetime.datetime.fromisoformat(pend['t'])).total_seconds() > 12 * 3600:
            st['pending'] = None

    # 2) lancer une nouvelle collecte si le budget gratuit le permet
    if not st.get('pending'):
        left = min(DAY_CAP - st['records_day'], MONTH_CAP - st['records_month'])
        n = min(PER_RUN, max(0, left // PER_SEARCH))
        old = (NOW - datetime.timedelta(hours=72)).isoformat()
        soon = (NOW + datetime.timedelta(days=3)).strftime('%Y-%m-%d')
        auto = load('auto.json', {}).get('deals', [])
        cands = [d for d in auto if d.get('destination') and len(gflink.airports(d['destination'])) == 1 and (d.get('date_start') or '') >= soon and d.get('date_end')
                 and items.get(d['id'], {}).get('checked', '') < old]

        def prio(d):
            s = (1 - d['price_cad'] / d['baseline_cad']) if d.get('baseline_cad') else 0
            return (-('anomalie' in d.get('tags', [])), d.get('region') in ('Amérique du Nord',), -s, -d['price_cad'])   # anomalies, puis long-courriers d'abord : les vols courts vers Toronto ou New York gaspillent les vérifications
        pick = sorted(cands, key=prio)[:n]
        if pick:
            urls = {gflink.url([(d['date_start'], 'YUL', d['destination']), (d['date_end'], d['destination'], 'YUL')]): d['id'] for d in pick}
            try:
                r = call('POST', f'/trigger?dataset_id={DATASET}&format=json', tok,
                         {'input': [{'url': u} for u in urls], 'limit_per_input': PER_SEARCH})
                sid = r.get('snapshot_id') if isinstance(r, dict) else None
                if sid:
                    res = len(pick) * PER_SEARCH                     # budget réservé tout de suite, état sauvé avant toute autre étape
                    st['records_month'] += res
                    st['records_day'] += res
                    st['pending'] = {'snapshot_id': sid, 't': NOW.isoformat(), 'urls': urls, 'ids': {d['id']: d['price_cad'] for d in pick}, 'reserved': res}
                    save('live_state.json', st)
                log.append(f"collecte lancée : {len(pick)} recherche(s) {sid or r}")
            except urllib.error.HTTPError as ex:
                log.append(f"lancement refusé : HTTP {ex.code} {ex.read()[:200]!r}")
            except Exception as ex:
                log.append(f"lancement impossible : {str(ex)[:120]}")
        else:
            log.append(f'rien à lancer (budget restant {left} records)')

    st['log'] = (st.get('log', []) + [[NOW.isoformat()] + log])[-40:]
    save('live_state.json', st)
    save('insights.json', ins)
    print('Bright Data :', ' · '.join(log), f"· {st['records_month']} records ce mois-ci")


if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    main()
