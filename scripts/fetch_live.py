"""Vérification EN DIRECT sur Google Flights par Bright Data (API « Google Flights Scraper », forfait gratuit).

Forfait gratuit : 5 000 « records » par mois (un record ≈ une option de vol renvoyée), sans carte.
Pour tenir dans le gratuit : au plus 8 records par recherche (limit_per_input), 140 par jour,
4 500 par mois, et au plus 3 recherches lancées par passage.

Fonctionnement asynchrone, réparti sur deux passages de 2 h : on lance une collecte (trigger), on la
récupère au passage suivant (progress puis snapshot). Les résultats rejoignent insights.json, avec les
vérifications SerpApi ; build_auto.py les applique (prix confirmé, corrigé ou introuvable).

Prudence : tant qu'on n'a pas vu la devise dans les données (CAD), les prix sont gardés pour contrôle
(échantillon dans live_state.json, jamais publié) mais PAS appliqués aux offres.

Deux façons de demander : par critères (origine, destination, dates : mode « filtres ») ou par lien
Google Flights (mode « url », format de l'exemple officiel). Tant qu'aucun mode n'a donné de prix en CAD,
on alterne ; ensuite, le meilleur sert (bilan dans live_state.json → modes).
"""
import json, os, re, sys, datetime, urllib.request, urllib.error, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gflink

DATA = os.environ.get('DATA_DIR') or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data')
NOW = datetime.datetime.now(datetime.timezone.utc)
DATASET = 'gd_mhng7wen1rw0a3gvpf'          # Google Flights Scraper API
API = 'https://api.brightdata.com/datasets/v3'
PER_SEARCH, PER_RUN, DAY_CAP, MONTH_CAP = 8, 3, 96, 3000      # bien sous les 5 000 gratuits : au-delà, Bright Data facture
MODES = ('filtres', 'url')     # « filtres » : origine, destination et dates ; « url » : lien Google Flights (format officiel)


def tfs(u):
    try:
        return urllib.parse.parse_qs(urllib.parse.urlparse(u).query).get('tfs', [''])[0].rstrip('=')
    except Exception:
        return ''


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


def prices_in(rec):
    """Prix d'un record : au premier niveau, ou dans la liste « flights » (une option de vol par élément)."""
    p, c = price_of(rec)
    if p:
        return [(p, c)]
    out = []
    for f in rec.get('flights') or []:
        if isinstance(f, dict):
            q, d = price_of(f)
            if q:
                out.append((q, d or c))
    return out


def rec_key(r):
    """Retrouve la recherche d'origine d'un record (lien ou critères)."""
    i = r.get('input') if isinstance(r.get('input'), dict) else {}
    if i.get('url') or r.get('url'):
        return tfs(i.get('url') or r.get('url'))
    dest = i.get('destination') or r.get('destination')
    dep = i.get('departure') or r.get('departure_date')
    ret = i.get('return') or r.get('return_date')
    return f"{dest}|{str(dep)[:10]}|{str(ret)[:10]}"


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
            raw = recs
            recs = recs if isinstance(recs, list) else []
            errs = [r for r in recs if isinstance(r, dict) and (r.get('error') or r.get('error_code')) and price_of(r)[0] is None]
            good = [r for r in recs if isinstance(r, dict) and r not in errs]
            extra = len(good) - pend.get('reserved', 0)     # budget réservé au lancement ; Bright Data ne facture que les records livrés : on rend la différence
            st['records_month'] = max(0, st['records_month'] + extra)
            if pend['t'][:10] == day:
                st['records_day'] = max(0, st['records_day'] + extra)
            st['sample'] = {'when': NOW.isoformat(), 'n': len(good), 'errors': len(errs), 'keys': sorted({k for r in good for k in r}),
                            'sample': good[:2], 'error_sample': errs[:3], 'raw': None if isinstance(raw, list) else str(raw)[:500]}
            keys = pend.get('keys') or {tfs(u): did for u, did in pend.get('urls', {}).items()}
            by = {}
            bydates = {}
            for k, v in keys.items():                    # secours si la destination revient en nom de ville : les dates seules, si elles sont uniques
                dk = '|'.join(k.split('|')[1:])
                bydates[dk] = None if dk in bydates else v
            for r in good:
                rk = rec_key(r)
                did = keys.get(rk) or bydates.get('|'.join(rk.split('|')[1:]))
                if did is None and len(keys) == 1:
                    did = next(iter(keys.values()))
                if did:
                    by.setdefault(did, []).extend(prices_in(r))
            ms = st.setdefault('modes', {})              # bilan par mode : collectes, collectes avec prix, collectes avec prix en CAD
            m = ms.setdefault(pend.get('mode', 'url'), [0, 0, 0])
            allp = [x for v in by.values() for x in v]
            m[0] += 1
            m[1] += bool(allp)
            m[2] += any(c == 'CAD' for _, c in allp)
            st['empty_streak'] = 0 if good else st.get('empty_streak', 0) + 1
            if not good:                                  # offres d'une collecte vide : pas reprises par Bright Data avant 72 h
                skip = st.setdefault('bd_skip', {})
                for did in pend['ids']:
                    skip[did] = (NOW + datetime.timedelta(hours=72)).isoformat()
            for did, cache in pend['ids'].items():
                got = by.get(did, [])
                if not got:
                    continue                             # rien reçu pour cette offre : on n'écrit rien (elle reste candidate pour SerpApi)
                cad = [p for p, c in got if c == 'CAD' and 0.5 * cache <= p <= 3 * cache]   # devise sûre ET prix vraisemblable
                prev = items.get(did, {})
                if prev.get('apply', True) and prev.get('n') and prev.get('checked', '') > pend['t'] and not cad:
                    continue                                       # ne jamais remplacer un résultat applicable par un résultat qui ne l'est pas
                items[did] = {'checked': NOW.isoformat(), 'src': 'brightdata', 'cache_price': cache,
                              'n': len(got), 'gf_min': min(cad) if cad else None,
                              'currencies': sorted({c or '?' for _, c in got}),
                              'apply': bool(cad)}          # appliqué seulement si la devise CAD est certaine
            log.append(f"{len(good)} record(s), {len(errs)} erreur(s)" + (f" : {str(errs[0].get('error') or errs[0].get('error_code'))[:120]}" if errs else ''))
            st['pending'] = None
        elif status in ('failed',) or str(status).startswith('erreur') or (NOW - datetime.datetime.fromisoformat(pend['t'])).total_seconds() > 12 * 3600:
            st['pending'] = None
            st['empty_streak'] = st.get('empty_streak', 0) + 1     # une collecte en échec compte comme vide

    ms0 = st.get('modes') or {}
    never = sum(v[0] for v in ms0.values()) >= 5 and not any(v[1] for v in ms0.values())
    if st.get('paused_until', '') <= NOW.isoformat() and (st.get('empty_streak', 0) >= 3 or (never and not st.get('last_pause'))):
        st['paused_until'] = (NOW + datetime.timedelta(hours=72)).isoformat()   # disjoncteur : 3 collectes vides ou refusées de suite
        st['last_pause'], st['empty_streak'] = NOW.isoformat(), 0
        log.append('collectes vides à répétition : Bright Data en pause 72 h')
    st['bd_skip'] = {k: v for k, v in (st.get('bd_skip') or {}).items() if v > NOW.isoformat()}
    # purge : anciens échecs Bright Data (aucun résultat) qui bloquaient SerpApi pendant 72 h
    for k in [k for k, v in items.items() if v.get('src') == 'brightdata' and not v.get('n')]:
        del items[k]
    # 2) lancer une nouvelle collecte si le budget gratuit le permet (et si le disjoncteur n'est pas déclenché)
    if st.get('paused_until', '') > NOW.isoformat():
        log.append(f"en pause jusqu'au {st['paused_until'][:16]} (collectes vides)")
    elif not st.get('pending'):
        left = min(DAY_CAP - st['records_day'], MONTH_CAP - st['records_month'])
        n = min(PER_RUN, max(0, left // PER_SEARCH))
        old = (NOW - datetime.timedelta(hours=72)).isoformat()
        soon = (NOW + datetime.timedelta(days=3)).strftime('%Y-%m-%d')
        auto = load('auto.json', {}).get('deals', [])
        cands = [d for d in auto if d.get('destination') and len(gflink.airports(d['destination'])) == 1 and (d.get('date_start') or '') >= soon and d.get('date_end')
                 and items.get(d['id'], {}).get('checked', '') < old and d['id'] not in st['bd_skip']]

        def prio(d):
            s = (1 - d['price_cad'] / d['baseline_cad']) if d.get('baseline_cad') else 0
            return (-('anomalie' in d.get('tags', [])), d.get('region') in ('Amérique du Nord',), -s, -d['price_cad'])   # anomalies, puis long-courriers d'abord : les vols courts vers Toronto ou New York gaspillent les vérifications
        pick = sorted(cands, key=prio)[:n]
        if pick:
            ms = st.get('modes', {})
            ok = [k for k in MODES if ms.get(k, [0, 0, 0])[2]]
            mode = max(ok, key=lambda k: ms[k][2] / ms[k][0]) if ok else min(MODES, key=lambda k: ms.get(k, [0])[0])   # sinon, alterner
            keys = {}
            if mode == 'filtres':                        # critères structurés : pas de lien à interpréter
                # valeurs lues dans le formulaire du tableau de bord Bright Data (la documentation en ligne diffère) :
                # trip_type « Round trip » | « One way » | « Multi-city », cabin « Economy »…, country = code pays, currency libre
                inp = [{'origin': 'YUL', 'destination': d['destination'], 'departure': d['date_start'] + 'T00:00:00.000Z',
                        'return': d['date_end'] + 'T00:00:00.000Z', 'trip_type': 'Round trip', 'adults': 1, 'cabin': 'Economy',
                        'currency': 'CAD', 'language': '', 'country': ''} for d in pick]   # langue et pays vides comme l'exemple : le robot attend l'interface anglaise
                for d in pick:
                    keys[f"{d['destination']}|{d['date_start']}|{d['date_end']}"] = d['id']
                path = f'/trigger?dataset_id={DATASET}&type=discover_new&discover_by=input_filters&format=json&include_errors=true'
            else:
                inp = []
                for d in pick:
                    u = gflink.search_url([(d['date_start'], 'YUL', d['destination']), (d['date_end'], d['destination'], 'YUL')], params={'curr': 'CAD'})
                    inp.append({'url': u})
                    keys[tfs(u)] = d['id']
                path = f'/trigger?dataset_id={DATASET}&format=json&include_errors=true'
            try:
                r = call('POST', path, tok, {'input': inp, 'limit_per_input': PER_SEARCH})
                sid = r.get('snapshot_id') if isinstance(r, dict) else None
                if sid:
                    res = len(pick) * PER_SEARCH                     # budget réservé tout de suite, état sauvé avant toute autre étape
                    st['records_month'] += res
                    st['records_day'] += res
                    st['pending'] = {'snapshot_id': sid, 't': NOW.isoformat(), 'mode': mode, 'keys': keys, 'ids': {d['id']: d['price_cad'] for d in pick}, 'reserved': res}
                    save('live_state.json', st)
                log.append(f"collecte lancée ({mode}) : {len(pick)} recherche(s) {sid or r}")
            except urllib.error.HTTPError as ex:
                body = ex.read()
                try:
                    j = json.loads(body)
                    body = f"{j.get('error')} {j.get('code')} {str(j.get('line'))[:80]} {json.dumps({k: v for k, v in j.items() if k not in ('error', 'code', 'line', 'type')}, ensure_ascii=False)[:300]}"
                except Exception:
                    body = body[:400]
                log.append(f"lancement refusé ({mode}) : HTTP {ex.code} {body}")
                if ex.code in (400, 422):                 # demande refusée : compte comme un essai raté pour ce mode (la rotation passe à l'autre)
                    st.setdefault('modes', {}).setdefault(mode, [0, 0, 0])[0] += 1
                    st['empty_streak'] = st.get('empty_streak', 0) + 1
            except Exception as ex:
                log.append(f"lancement impossible : {str(ex)[:120]}")
        else:
            log.append(f'rien à lancer (budget restant {left} records)')

    try:
        os.remove(os.path.join(DATA, 'brightdata_sample.json'))   # ancien échantillon : ne doit pas être publié
    except OSError:
        pass
    st['log'] = (st.get('log', []) + [[NOW.isoformat()] + log])[-40:]
    save('live_state.json', st)
    save('insights.json', ins)
    print('Bright Data :', ' · '.join(log), f"· {st['records_month']} records ce mois-ci")


if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    main()
