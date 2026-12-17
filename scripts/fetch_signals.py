"""Relevé automatique toutes les 2 heures (GitHub Actions).

1. Flux RSS/Atom publics des publicateurs d'aubaines : on garde les annonces qui
   concernent Montréal, le Québec ou le Canada (titre, lien, date, source).
2. Facultatif : API Data de Travelpayouts (si le secret TRAVELPAYOUTS_TOKEN existe) :
   prix en cache depuis YUL, par mois, pour bâtir des références de prix.
3. Facultatif : SerpApi Google Flights (si le secret SERPAPI_KEY existe) : offres automatiques et billets
   aller-retour du planificateur vérifiés en direct, en alternance ; fourchette
   de « prix habituels » pour quelques routes suivies (≤ 8 requêtes par jour).

Rien n'est inventé : chaque élément garde sa source et son heure. Ces signaux ne sont
PAS des offres vérifiées : la veille hebdomadaire et les vérifications en direct les confirment.
"""
import json, os, re, time, datetime, statistics, urllib.request, urllib.parse, urllib.error, socket
import feedparser
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gflink
import gfdirect
import concurrent.futures
import fenetres as F
import balayage as B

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
    ('Secret Flying', 'https://www.secretflying.com/posts/category/departures/_canada/_montreal/feed/'),    # adresse à confirmer au premier passage (sans effet si elle échoue)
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
    prev = {x.get('source'): x for x in load('signals.json', {}).get('status', [])}
    status = []
    for src, url in FEEDS:
        p = prev.get(src, {})
        fails = 0 if p.get('ok', True) else p.get('fails', 1)
        if fails >= 6 and p.get('t', '') > (NOW - datetime.timedelta(hours=24)).isoformat():
            status.append(dict(p))                          # source muette depuis 6 passages : un seul essai par 24 h (30 s d'attente de moins par passage)
            continue
        try:
            d = feedparser.parse(get(url, timeout=10 if fails else 30))        # un flux déjà en échec n'a droit qu'à 10 s d'attente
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
            status.append({'source': src, 'ok': True, 'new': n, 't': NOW.isoformat()})
        except Exception as ex:
            st = {'source': src, 'ok': False, 'error': str(ex)[:120], 'fails': fails + 1, 't': NOW.isoformat()}
            if not fails:
                st['depuis'] = NOW.isoformat()                      # 1er échec de la série
            elif p.get('depuis'):
                st['depuis'] = p['depuis']                          # série déjà datée ; sinon on ne date rien (la dernière tentative n'est pas le début)
            status.append(st)
        time.sleep(1)
    cutoff = (NOW - datetime.timedelta(days=21)).isoformat()
    items = sorted((x for x in old.values() if (x.get('t') or '') >= cutoff), key=lambda x: x.get('t') or '', reverse=True)[:200]
    save('signals.json', {'updated': NOW.isoformat(), 'items': items, 'status': status})
    return status


def flux_muets(status, now=None):
    """Lignes « flux muet depuis N jours : <nom> » (ou « flux muet : N échecs d'affilée : <nom> » si le début de la série est inconnu) pour chaque flux en échec depuis 7 passages ou plus (constat visible, rien n'est retiré ni contourné)."""
    now = now or NOW
    out = []
    for x in status or []:
        if x.get('ok', True) or x.get('fails', 0) < 7:
            continue
        try:
            d0 = datetime.datetime.fromisoformat(x['depuis'])
            n = max(1, (now - d0).days)
        except Exception:                                           # début de la série inconnu : on dit le nombre d'échecs, jamais une durée devinée
            out.append("flux muet : %d échecs d'affilée : %s" % (x.get('fails', 0), x.get('source', '?')))
            continue
        out.append('flux muet depuis %d jour%s : %s' % (n, 's' if n > 1 else '', x.get('source', '?')))
    return out


def veille():
    """Veille humaine : lit la destination et le prix dans le titre des annonces des publicateurs d'aubaines (signals.json) et les range dans
    balayage.json ('veille'). Elles servent à (1) passer ces destinations en tête du balayage, (2) signaler « signalé aussi par … » sur nos
    offres, (3) mesurer la capture (couverture.json). Aucun contenu n'est republié : le titre et le lien sont déjà publics dans signals.json."""
    ref = load('ref.json', {})
    noms = B.index_noms(ref.get('cities') or {}, set(F.SOLEIL) | set(LONGHAUL) | RT_HUBS)
    vl = B.veille(load('signals.json', {}).get('items', []), noms, NOW)
    st = load('balayage.json', {})
    st['veille'] = vl
    save('balayage.json', st)
    return f'{len(vl)} annonce(s) avec destination lue'


LONGHAUL = ('DXB AUH DOH MCT AMM CAI IST TLV BKK HKT CNX MNL CEB KUL PEN SIN CGK DPS SGN HAN DAD PNH REP TYO OSA SEL TPE HKG '
            'PEK SHA DEL BOM GOI CMB MLE KTM NBO DAR ZNZ JNB CPT RAK CMN ACC DSS ADD MRU SEZ SYD MEL AKL PPT LIM CUZ BOG '
            'MDE GIG SAO EZE SCL UIO').split()

SONDE_PRIO = 'DXB MNL KUL BKK TYO DPS SIN HKG SEL TPE SGN HAN DEL DOH IST CAI NBO JNB SYD AKL'.split()    # destinations citées par l'utilisateur d'abord


def sonde_dates(k, i):
    """Dates d'un aller-retour type pour la k-ième sonde de la destination n° i : départ un mardi ou un mercredi dans 2 à 6 mois,
    10 ou 17 nuits ; la rotation fait que deux sondes d'une même destination ne tombent jamais sur les mêmes dates."""
    base = NOW.date() + datetime.timedelta(days=60 + 7 * ((k * 5 + i * 3) % 17))
    d0 = base + datetime.timedelta(days=(1 - base.weekday()) % 7 + (k // 2) % 2)      # mardi, puis mercredi un tour sur deux
    n = (10, 17)[k % 2]
    return d0.isoformat(), (d0 + datetime.timedelta(days=n)).isoformat(), n


def sonde_candidates(sd, n):
    """Sondage actif du long-courrier : n destinations de LONGHAUL sans sonde de moins de 48 h (jamais sondées d'abord, puis les plus
    anciennes ; celles que l'utilisateur a nommées passent en premier). Une destination qui n'a rien donné n'est redemandée qu'après 6 h
    (48 h après 3 échecs de suite), pour ne pas gaspiller le budget sur une page que Google ne calcule pas."""
    fresh = (NOW - datetime.timedelta(hours=48)).isoformat()
    last = {}
    for x in sd.get('items', []):
        last[x['destination']] = max(x.get('vu', ''), last.get(x['destination'], ''))
    tries = sd.setdefault('essais', {})
    def waited(d):
        e = tries.get(d, {})
        return e.get('t', '') < (NOW - datetime.timedelta(hours=6 if e.get('ko', 0) < 3 else 48)).isoformat()
    stale = sorted((d for d in LONGHAUL if last.get(d, '') < fresh and waited(d)),
                   key=lambda d: (last.get(d, ''), SONDE_PRIO.index(d) if d in SONDE_PRIO else 99))
    out = []
    for d in stale[:n]:
        d0, d1, nn = sonde_dates(tries.get(d, {}).get('n', 0), LONGHAUL.index(d))
        out.append({'id': f'sonde-yul-{d.lower()}-{d0}-{d1}', 'kind': 'sonde', 'origin': 'YUL', 'destination': d,
                    'date_start': d0, 'date_end': d1, 'nights': nn, 'price_cad': 0})
    return out



def jour_releve(lk, now=None):
    """Jour d'un relevé d'historique : la date de découverte du billet dans le cache (search_date du lien Aviasales,
    JJMMAAAA) si elle existe et n'est pas future, sinon le jour du passage. Revoir le même billet 5 jours de suite
    n'ajoute donc qu'un seul relevé, au lieu de faire croire à 5 observations quotidiennes."""
    now = now or NOW
    sd = re.search(r'search_date=(\d{2})(\d{2})(\d{4})', lk or '')
    if sd:
        try:
            d = datetime.date(int(sd.group(3)), int(sd.group(2)), int(sd.group(1)))
            if d <= now.date():
                return d.isoformat()
        except ValueError:
            pass
    return now.strftime('%Y-%m-%d')


def tp_cellule(tok, c, limite):
    """Une cellule Travelpayouts : (destination, jour de départ) -> les 40 allers-retours les moins chers de CE jour (tous retours) ;
    (destination, mois) -> les 100 moins chers du mois. `limite` : heure (time.time) au-delà de laquelle on n'appelle plus."""
    if time.time() > limite:
        raise TimeoutError('temps du balayage écoulé')
    q = urllib.parse.urlencode({'origin': 'YUL', 'destination': c['dest'], 'departure_at': c['val'], 'one_way': 'false', 'sorting': 'price',
                                'direct': 'false', 'currency': 'cad', 'limit': 40 if c['kind'] == 'j' else 100, 'page': 1, 'unique': 'false', 'token': tok})
    j = json.loads(get('https://api.travelpayouts.com/aviasales/v3/prices_for_dates?' + q, timeout=30))
    time.sleep(0.35)
    return j.get('data', [])


def travelpayouts():
    tok = os.environ.get('TRAVELPAYOUTS_TOKEN')
    if not tok:
        return 'absent'
    hist = load('tp_history.json', {})          # route|mois -> [[jour, prix, départ, retour], ...]
    histf = load('tp_fen.json', {})             # route|fenêtre -> [[jour, prix, départ], ...] : prix de la SAISON (Fêtes, relâche…), norme des billets de fenêtre
    found = []

    def add(r, m, cellule=False):
        dep, ret = (r.get('departure_at') or '')[:10], (r.get('return_at') or '')[:10]
        w = F.fenetre_de(dep, ret)
        if cellule and not w:
            return                                  # cellule « jour » : seuls les billets qui logent dans une fenêtre nous intéressent
        m = m or dep[:7]
        key = f"YUL-{r.get('destination')}|{m}"
        lk = r.get('link') or ''
        pt = [jour_releve(lk), r.get('price'), dep] + ([ret] if ret else [])     # 4e élément : date de retour (la courbe de l'offre ne compare que des séjours de même durée)
        if not cellule:
            F.ajoute_releve(hist.setdefault(key, []), list(pt))     # même billet du cache revu = un seul relevé (jour = date de découverte)
        if w and r.get('price'):
            F.ajoute_releve(histf.setdefault(f"YUL-{r.get('destination')}|{w['id']}", []), list(pt))
        sd = re.search(r'search_date=(\d{2})(\d{2})(\d{4})', lk)
        it = {'route': f"YUL-{r.get('destination')}", 'month': m, 'price_cad': r.get('price'), 'depart': (r.get('departure_at') or '')[:10],
              'retour': (r.get('return_at') or '')[:10], 'airline': r.get('airline'), 'stops': r.get('transfers'),
              'found': f'{sd.group(3)}-{sd.group(2)}-{sd.group(1)}' if sd else None,
              'link': 'https://www.aviasales.com' + lk.split('?')[0] if lk else None}
        # durées et escales de CHAQUE sens, lues dans le paramètre t= du lien (départ, arrivée, durée en minutes, aéroports)
        tq = re.search(r'[?&]t=([^&]+)', lk)
        dirs = re.findall(r'(\d{10})(\d{10})(\d{6})((?:[A-Z]{3})+)', tq.group(1)) if tq else []
        if len(dirs) >= 2:
            it['dur_to'], it['dur_back'] = int(dirs[0][2]), int(dirs[1][2])
            it['stops_back'] = max(0, len(dirs[1][3]) // 3 - 2)
            it['arr_back'] = datetime.datetime.fromtimestamp(int(dirs[1][1]), datetime.timezone.utc).strftime('%Y-%m-%d')
        else:
            if r.get('duration_to'):
                it['dur_to'] = r.get('duration_to')
            if r.get('duration_back'):
                it['dur_back'] = r.get('duration_back')
            if r.get('return_transfers') is not None:
                it['stops_back'] = r.get('return_transfers')
        found.append(it)

    for i in range(0, 7):
        m = (NOW.replace(day=1) + datetime.timedelta(days=32 * i)).strftime('%Y-%m')
        q = urllib.parse.urlencode({'origin': 'YUL', 'departure_at': m, 'one_way': 'false', 'sorting': 'price', 'direct': 'false',
                                    'currency': 'cad', 'limit': 1000, 'page': 1, 'unique': 'false', 'token': tok})
        try:
            j = json.loads(get('https://api.travelpayouts.com/aviasales/v3/prices_for_dates?' + q))
        except Exception as ex:
            return f'erreur {str(ex)[:80]}'
        for r in j.get('data', []):
            add(r, m)
        time.sleep(1)
    # LONG-COURRIER (constat de l'utilisateur, 6 déc. : Dubaï, Manille, Malaisie… absents) : la requête par mois sans
    # destination ne rend que les routes les plus vendues, surtout court-courrier. On interroge donc chaque grande
    # destination lointaine une par une (un appel chacune, les moins chers des prochains mois), toutes les 6 h.
    lst = load('lh_state.json', {})
    if lst.get('at', '') < (NOW - datetime.timedelta(hours=5.5)).isoformat():
        n_lh = ko_lh = 0
        for dst in LONGHAUL:
            q = urllib.parse.urlencode({'origin': 'YUL', 'destination': dst, 'one_way': 'false', 'sorting': 'price', 'direct': 'false',
                                        'currency': 'cad', 'limit': 30, 'page': 1, 'unique': 'false', 'token': tok})
            try:
                for r in json.loads(get('https://api.travelpayouts.com/aviasales/v3/prices_for_dates?' + q)).get('data', []):
                    add(r, None)
                    n_lh += 1
            except Exception:
                ko_lh += 1
            time.sleep(0.6)
        if ko_lh < len(LONGHAUL):                        # tout a échoué (quota, panne) : on ne marque pas le passage comme fait, nouvel essai dans 2 h
            save('lh_state.json', {'at': NOW.isoformat(), 'n': n_lh, 'ko': ko_lh})
    # BALAYAGE DES FENÊTRES (demande de l'utilisateur, 7 déc. : « on doit vraiment trouver TOUTES LES AUBAINES ») : la requête par mois ne rend
    # que les billets les moins chers du mois, donc jamais ceux des Fêtes. Ici, une requête par destination soleil ET par jour de départ d'une
    # fenêtre, plus une par mois ; les cellules les plus anciennes d'abord, 220 par passage (balayage.cellules_tp).
    cel = {'faites': 0, 'echecs': 0, 'billets': 0}
    try:
        stb = load('balayage.json', {})
        cells = B.cellules_tp(NOW, stb, int(os.environ.get('TP_CELLS_PER_RUN', '220')), set(B.indices(stb.get('veille'), NOW)))
        nowh, limite = B.heure(NOW), time.time() + 420
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futs = {pool.submit(tp_cellule, tok, c, limite): c for c in cells}
            for fu in concurrent.futures.as_completed(futs):
                c = futs[fu]
                try:
                    rows = fu.result()
                except Exception:
                    cel['echecs'] += 1
                    if cel['echecs'] >= 12 and not cel['faites']:      # quota ou panne : on cesse d'insister
                        for g in futs:
                            g.cancel()
                        break
                    continue
                cel['faites'] += 1
                stb.setdefault('tp', {})[c['k']] = nowh
                for r in rows:
                    if r.get('price'):
                        add(r, None, cellule=(c['kind'] == 'j'))
                        cel['billets'] += 1
        stb['tp_cellules'] = dict(cel, t=NOW.isoformat())
        save('balayage.json', B.purger(stb, NOW))
    except Exception as ex:
        cel['erreur'] = str(ex)[:80]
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
    cutf = (NOW - datetime.timedelta(days=45)).strftime('%Y-%m-%d')
    histf = {k: v for k, v in ((k, [p for p in v if p[0] >= cutf and p[1]][-500:]) for k, v in histf.items()) if v}
    save('tp_fen.json', histf)
    # les 8 moins chers de chaque route et de chaque mois, ET les 5 moins chers de chaque fenêtre (Fêtes, relâche, Pâques…) : sans ce second
    # volet, les billets des Fêtes, plus chers que ceux du reste du mois, étaient écartés (c'est ainsi que Punta Cana au 24 déc. se perdait)
    by = {}
    for f in found:
        w = F.fenetre_de(f.get('depart'), f.get('retour'))
        by.setdefault((f['route'], 'w:' + w['id'] if w else f['month']), []).append(f)
    keep = [x for k, v in by.items() for x in sorted(v, key=lambda x: x['price_cad'] or 1e9)[:(5 if k[1].startswith('w:') else 8)]]
    save('tp_latest.json', {'updated': NOW.isoformat(), 'note': 'Prix en cache Aviasales (2 à 7 jours), à confirmer chez le vendeur', 'items': sorted(keep, key=lambda x: x['price_cad'] or 1e9)})
    save('tp_baselines.json', {'updated': NOW.isoformat(), 'routes': base})
    save('tp_alerts.json', {'updated': NOW.isoformat(), 'items': sorted(alerts, key=lambda x: x['ratio'])[:50]})
    return f"{len(found)} prix, {len(alerts)} anomalies ; cellules soleil : {cel['faites']} faites, {cel['echecs']} en échec, {cel['billets']} billets" + (f" ({cel['erreur']})" if cel.get('erreur') else '')

# Aubaines AU DÉPART DE L'EUROPE (demande de l'utilisateur, 4 déc. : « va au-delà de Montréal ») : allers simples les moins
# chers depuis les grands hubs européens vers toutes les destinations (briques des voyages multi-destination). Données
# du partenariat Travelpayouts (déjà autorisé), en CAD. Aucune compagnie n'est aspirée directement : Ryanair, entre
# autres, poursuit les sites qui republient ses tarifs.
EU_ORIGINS = 'PAR LON AMS BCN MAD LIS ROM MIL BRU DUB FRA IST'.split()


EU_NOMS = {'Ville de Madrid': 'Madrid', 'Teneriffe': 'Tenerife', 'Buda': 'Budapest'}     # noms bruts du fournisseur à corriger

# LONG-COURRIER AU DÉPART DE L'EUROPE : la requête par mois et par ville ne rend que les 1 000 billets les moins chers, donc du court-courrier.
# On interroge aussi, une paire (ville, destination lointaine) à la fois, les plus longtemps non lues d'abord, à chaque relevé d'Europe
# (toutes les 6 h : 60 paires par passage, tout le tour en ~34 h) ; l'état et les prix lus restent dans `eu_lh.json` (72 h au plus), jamais de prix estimé.
EU_LH_ORIGINS = 'PAR LON AMS FRA MAD'.split()
EU_LH_EXCLUS = {'REP'}      # Aviasales refuse PAR-REP (HTTP 400) à deux relevés d'Europe distincts (13 déc., 05 h 53 et 11 h 53 UTC) : retiré de la rotation
_EU_LH = [d for d in LONGHAUL if d != 'IST' and d not in EU_LH_EXCLUS]
EU_LH_DESTS = [d for d in SONDE_PRIO if d in _EU_LH] + [d for d in _EU_LH if d not in SONDE_PRIO] + 'YUL YTO NYC MIA LAX CUN PUJ'.split()
EU_LH_PER_RUN = 60          # paires lues par passage
EU_LH_MONTHS = 2            # mois les moins chers gardés par paire (un prix par route et par mois, comme le reste du fichier)
EU_LH_KEEP_H = 72           # un prix long-courrier non relu depuis 72 h sort du fichier


def eu_item(r, o, d, m):
    """Une ligne `europe.json` (prix, date, compagnie, escales, durée, lien Aviasales) à partir d'une rangée de prices_for_dates."""
    lk = r.get('link') or ''
    sd = re.search(r'search_date=(\d{2})(\d{2})(\d{4})', lk)
    return {'o': o, 'd': d, 'm': m, 'p': r.get('price'), 'ds': (r.get('departure_at') or '')[:10], 'al': r.get('airline'),
            'st': r.get('transfers'), 'du': r.get('duration_to') or r.get('duration'),
            'f': f'{sd.group(3)}-{sd.group(2)}-{sd.group(1)}' if sd else None,
            'l': 'https://www.aviasales.com' + lk.split('?')[0] if lk else None}


def eu_lh_pairs(seen, n):
    """Les n paires (ville d'Europe, destination lointaine) les plus longtemps non lues : jamais lues d'abord ; à égalité, les destinations
    citées par l'utilisateur (SONDE_PRIO) d'abord, toutes les villes d'une même destination ensemble."""
    pairs = [(o, d) for d in EU_LH_DESTS for o in EU_LH_ORIGINS if o != d]
    rang = {p: i for i, p in enumerate(pairs)}
    return sorted(pairs, key=lambda p: (seen.get(f'{p[0]}-{p[1]}', ''), rang[p]))[:n]


def eu_lh_rows(rows, o, d, today):
    """Un prix par mois (le moins cher, départ aujourd'hui ou plus tard) parmi les rangées d'une paire ; les EU_LH_MONTHS mois les moins chers."""
    best = {}
    for r in rows:
        p, ds = r.get('price'), (r.get('departure_at') or '')[:10]
        if not isinstance(p, (int, float)) or p <= 0 or len(ds) != 10 or ds < today:
            continue
        if ds[:7] not in best or p < best[ds[:7]]['p']:
            best[ds[:7]] = eu_item(r, o, d, ds[:7])
    return sorted(best.values(), key=lambda x: x['p'])[:EU_LH_MONTHS]


def motif_erreur(ex):
    """Motif COURT d'une lecture en échec, pour le journal : code HTTP, « réponse non JSON », « délai dépassé », « réseau : <type> » ou le type de l'erreur.
    Jamais le texte de l'erreur (il pourrait contenir l'adresse demandée, donc le jeton)."""
    if isinstance(ex, urllib.error.HTTPError):
        return f'HTTP {ex.code}'
    if isinstance(ex, ValueError):                     # json.JSONDecodeError (page HTML, réponse vide) est une ValueError
        return 'réponse non JSON'
    if isinstance(ex, (TimeoutError, socket.timeout)):
        return 'délai dépassé'
    if isinstance(ex, urllib.error.URLError):
        return 'réseau : ' + type(ex.reason).__name__
    return type(ex).__name__[:40]


def eu_longhaul(tok, per_run=EU_LH_PER_RUN, fetch=None, motifs=None):
    """Lit `per_run` paires long-courrier (rotation dans `eu_lh.json`) ; rend ({'PAR-BKK|2027-02': ligne}, appels, erreurs). Trois échecs d'affilée
    (quota, panne) arrêtent le passage sans marquer les paires restantes comme lues ; une paire lue sans résultat n'a simplement aucun prix.
    `motifs` (liste, facultative) reçoit « ORIGINE-DESTINATION : motif » pour la PREMIÈRE erreur de chaque destination en échec (3 au plus : voir motif_erreur)."""
    def lire(o, d):
        q = urllib.parse.urlencode({'origin': o, 'destination': d, 'one_way': 'true', 'sorting': 'price', 'direct': 'false',
                                    'currency': 'cad', 'limit': 30, 'page': 1, 'unique': 'false', 'token': tok})
        return json.loads(get('https://api.travelpayouts.com/aviasales/v3/prices_for_dates?' + q)).get('data', [])
    fetch = fetch or lire
    st = load('eu_lh.json', {})
    seen, items = dict(st.get('seen') or {}), dict(st.get('items') or {})
    now_s, today = NOW.isoformat(), NOW.strftime('%Y-%m-%d')
    calls = errs = ko = 0
    mauvaises = set()                                  # destinations en échec dans ce passage : leurs autres villes sont sautées (une destination
    for o, d in eu_lh_pairs(seen, per_run):            # refusée en permanence, jamais lue, resterait en tête de rotation et bloquerait tout le reste)
        if d in mauvaises:
            continue
        try:
            rows = fetch(o, d)
            calls += 1
            ko = 0
        except Exception as ex:
            errs += 1
            mauvaises.add(d)
            if motifs is not None:
                motifs.append(f'{o}-{d} : {motif_erreur(ex)}')
            ko += 1                                    # donc 3 échecs d'affilée = 3 destinations différentes (quota, panne) : arrêt
            if ko >= 3:
                break
            continue
        pair = f'{o}-{d}'
        seen[pair] = now_s
        items = {k: x for k, x in items.items() if not k.startswith(pair + '|')}
        for x in eu_lh_rows(rows, o, d, today):
            items[f"{pair}|{x['m']}"] = x
        time.sleep(0.6)
    cut = (NOW - datetime.timedelta(hours=EU_LH_KEEP_H)).isoformat()
    seen = {k: v for k, v in seen.items() if v >= cut}
    items = {k: x for k, x in items.items() if k.split('|')[0] in seen and (x.get('ds') or '') >= today}
    if calls:
        save('eu_lh.json', {'at': now_s, 'seen': seen, 'items': items})
    return items, calls, errs


def eu_names(items):
    """Noms de villes (ref.json, données publiques Travelpayouts) des codes d'europe.json : la page n'en connaît que 70 (table PN)
    et affichait « VCE → WAW » pour le reste. Un code sans nom connu reste absent (la page garde alors le code)."""
    cities, out = load('ref.json', {}).get('cities', {}), {}
    for x in items:
        for c in (x.get('o'), x.get('d')):
            v = cities.get(c) if isinstance(c, str) else None
            n = str(v[0]).strip() if isinstance(v, (list, tuple)) and v and v[0] else ''
            if n and n != c:
                out[c] = EU_NOMS.get(n, n)[:40]
    return dict(sorted(out.items()))


def europe():
    tok = os.environ.get('TRAVELPAYOUTS_TOKEN')
    if not tok:
        return 'absent'
    prev = load('europe.json', {})
    if prev.get('updated', '') > (NOW - datetime.timedelta(hours=5.5)).isoformat():
        if prev.get('items') and not prev.get('names'):      # relevé récent sans noms : on les ajoute sans refaire d'appels
            prev['names'] = eu_names(prev['items'])
            save('europe.json', prev)
            return 'relevé il y a moins de 6 h ; noms de villes ajoutés (%d)' % len(prev['names'])
        return 'relevé il y a moins de 6 h'
    hist = load('eu_history.json', {})                 # route|mois -> [[jour, prix, départ, retour], ...] (minimum du jour)
    best, calls, errs = {}, 0, 0
    for o in EU_ORIGINS:
        for i in range(0, 4):
            m = (NOW.replace(day=1) + datetime.timedelta(days=32 * i)).strftime('%Y-%m')
            q = urllib.parse.urlencode({'origin': o, 'departure_at': m, 'one_way': 'true', 'sorting': 'price', 'direct': 'false',
                                        'currency': 'cad', 'limit': 1000, 'page': 1, 'unique': 'false', 'token': tok})
            try:
                j = json.loads(get('https://api.travelpayouts.com/aviasales/v3/prices_for_dates?' + q))
                calls += 1
            except Exception:
                errs += 1
                if errs >= 3:
                    break
                continue
            for r in j.get('data', []):
                d, p = r.get('destination'), r.get('price')
                if not d or not p or d == o:
                    continue
                k = f'{o}-{d}|{m}'
                if k not in best or p < best[k]['p']:
                    best[k] = eu_item(r, o, d, m)
            time.sleep(0.6)
        if errs >= 3:
            break
    lh_n = lh_ko = 0
    lh_motifs = []                                     # « PAR-REP : HTTP 400 » : la cause d'une destination en échec devient lisible dans runs_log.json
    if errs < 3:                                       # long-courrier : destinations lointaines, une paire à la fois, en rotation (eu_longhaul)
        lh, lh_calls, lh_errs = eu_longhaul(tok, motifs=lh_motifs)
        calls += lh_calls
        lh_ko = lh_errs                                # lectures en échec ce passage, notées dans le relevé (rien n'était visible avant)
        for k, x in lh.items():
            if k not in best or x['p'] < best[k]['p']:
                best[k] = dict(x)
                lh_n += 1
    if not best:
        return f'aucun prix ({errs} erreurs)'
    day = NOW.strftime('%Y-%m-%d')
    for k, x in best.items():
        h = hist.setdefault(k, [])
        if h and h[-1][0] == day:
            h[-1][1] = min(h[-1][1], x['p'])
        else:
            h.append([day, x['p']])
    cut = (NOW - datetime.timedelta(days=21)).strftime('%Y-%m-%d')
    hist = {k: [pt for pt in v if pt[0] >= cut] for k, v in hist.items()}
    hist = {k: v for k, v in hist.items() if v}
    n_an = 0
    for k, x in best.items():
        v = [pt[1] for pt in hist.get(k, [])]
        if len(v) >= 4:
            x['md'] = round(statistics.median(v))
            if x['p'] <= 0.7 * x['md']:
                x['an'] = 1                                 # nettement sous la médiane de nos relevés (au moins 4 jours)
                n_an += 1
    items = sorted(best.values(), key=lambda x: (x['o'], x['p']))
    gi, lim = (load('insights.json', {}).get('items') or {}), (NOW - datetime.timedelta(hours=72)).isoformat()
    for x in items:                                  # vérification directe sur Google Flights (direct(), moins de 72 h) : gf = prix, gfa = compagnie, gfs = escales, gft = vu le
        v = gi.get(eu_id(x)) if x.get('ds') else None
        if v and v.get('src') == 'google-direct' and v.get('gf_min') and v.get('checked', '') >= lim:
            x.update({'gf': v['gf_min'], 'gfa': v.get('airline'), 'gfs': v.get('stops'), 'gft': v['checked']})
    save('eu_history.json', hist)
    save('europe.json', {'updated': NOW.isoformat(), 'origins': EU_ORIGINS,
                         'note': "Allers simples au départ de l'Europe, prix en cache Aviasales (2 à 7 jours) en CAD, à confirmer chez le vendeur ; "
                                 "un prix par route et par mois (le moins cher relevé) ; an = nettement sous la médiane de nos relevés.",
                         'names': eu_names(items), 'items': items})
    return f'{len(items)} routes-mois depuis {len(EU_ORIGINS)} villes européennes ({calls} appels, dont {lh_n} routes long-courrier), {n_an} anomalies' + (f' ; {lh_ko} lecture(s) long-courrier en échec' + (' (' + ', '.join(lh_motifs) + ')' if lh_motifs else '') if lh_ko else '')


# grands hubs long-courriers : le planificateur bâtit ses combinaisons sur un billet aller-retour Montréal ⇄ hub
RT_HUBS = set('PAR LON LIS MAD BCN AMS BRU ROM MIL IST DUB FRA ATH OPO DXB DOH BKK TYO OSA SEL HKG TPE SIN KUL MNL DEL BOM '
              'MEX BOG LIM GRU EZE SCL PTY'.split())


def eu_id(x):
    return f"eu-{(x.get('o') or '').lower()}-{(x.get('d') or '').lower()}-{x.get('ds') or ''}"


def eu_candidates(items, pend, old):
    """Anomalies de data/europe.json (aller simple depuis une ville d'Europe) à faire vérifier en direct : départ dans plus de
    3 jours, pas vérifiées depuis 48 h ; d'abord les plus nettement sous leur médiane."""
    soon = (NOW + datetime.timedelta(days=3)).strftime('%Y-%m-%d')
    out = []
    for x in load('europe.json', {}).get('items', []):
        if not x.get('an') or not x.get('o') or not x.get('d') or not x.get('p') or (x.get('ds') or '') < soon:
            continue
        i = eu_id(x)
        if i in pend or items.get(i, {}).get('checked', '') >= old:
            continue
        out.append((x['p'] / (x.get('md') or x['p']), x['p'], {'id': i, 'kind': 'eu', 'origin': x['o'], 'destination': x['d'],
                                                                'date_start': x['ds'], 'price_cad': x['p']}))
    return [c for _, _, c in sorted(out, key=lambda t: t[:2])]


def rt_id(x):
    return f"tp-yul-{(x.get('route') or '-').split('-')[1].lower()}-{(x.get('depart') or '')[:10]}-{(x.get('retour') or '')[:10]}"


def rt_candidates():
    """Billets aller-retour du cache (tp_latest.json) Montréal ⇄ grand hub, ceux que le planificateur montre d'abord :
    les 3 moins chers de chaque hub et de chaque mois ; d'abord le moins cher, puis les mois proches, puis les prix
    les plus bas par rapport aux autres dates de la même route (les plus douteux)."""
    soon = (NOW + datetime.timedelta(days=3)).strftime('%Y-%m-%d')
    fresh = (NOW - datetime.timedelta(days=7)).strftime('%Y-%m-%d')
    by, allp = {}, {}
    for x in load('tp_latest.json', {}).get('items', []):
        h = (x.get('route') or '-').split('-')[1]
        p, a, b = x.get('price_cad'), (x.get('depart') or '')[:10], (x.get('retour') or '')[:10]
        if h not in RT_HUBS or not p or a < soon or len(b) < 10 or (x.get('found') or fresh) < fresh:
            continue
        try:
            if (datetime.date.fromisoformat(b) - datetime.date.fromisoformat(a)).days < 2:
                continue
        except ValueError:
            continue
        allp.setdefault(h, []).append(p)
        by.setdefault((h, a[:7]), []).append(x)
    rows = []
    for (h, m), arr in by.items():
        mi = (int(m[:4]) - NOW.year) * 12 + int(m[5:7]) - NOW.month
        for r, x in enumerate(sorted(arr, key=lambda x: x['price_cad'])[:3]):
            rows.append(((r, mi > 3, x['price_cad'] / statistics.median(allp[h])),
                         {'id': rt_id(x), 'kind': 'rt', 'destination': h, 'date_start': x['depart'][:10], 'date_end': x['retour'][:10], 'price_cad': x['price_cad']}))
    return [c for _, c in sorted(rows, key=lambda t: t[0])]


def annotate_rt():
    """Reporte sur chaque billet de tp_latest.json sa vérification Google Flights de moins de 48 h : gf_t (heure),
    gf_p, gf_al, gf_st (prix, compagnie et escales du vol Google le moins cher) ou gf_none (aucun vol à ces dates).
    La page garde le prix du cache sur le billet et affiche le prix Google À CÔTÉ, sans les confondre."""
    lat = load('tp_latest.json', {})
    if not lat.get('items'):
        return 'aucun billet'
    ins = load('insights.json', {}).get('items') or {}
    lim = (NOW - datetime.timedelta(hours=48)).isoformat()      # au-delà de 48 h, une vérification ne dit plus rien
    n = 0
    for x in lat['items']:
        for k in ('gf_t', 'gf_p', 'gf_none', 'gf_al', 'gf_st'):
            x.pop(k, None)
        g = ins.get(rt_id(x)) if x.get('depart') and x.get('retour') else None
        if not g or g.get('checked', '') < lim or g.get('error') or not g.get('apply', True):
            continue
        if g.get('n') and g.get('gf_min'):
            c = g.get('cache_price') or g['gf_min']
            if not (0.5 * c <= g['gf_min'] <= 3 * c):
                continue                                   # prix lu invraisemblable : on n'affiche rien
            x['gf_t'], x['gf_p'] = g['checked'], round(g['gf_min'])
            if g.get('airline'):
                x['gf_al'] = g['airline']                  # compagnie et escales du vol Google le moins cher (pas forcément le billet du cache)
            if g.get('stops') is not None:
                x['gf_st'] = g['stops']
        elif g.get('none') and g.get('src') not in ('brightdata', 'google-direct'):
            x['gf_t'], x['gf_none'] = g['checked'], 1
        else:
            continue
        n += 1
    save('tp_latest.json', lat)
    return f'{n} billet(s) aller-retour avec vérification Google Flights'


def grille_candidates(sd, n):
    """Lectures directes de la GRILLE : destinations soleil × itinéraires types des fenêtres (balayage.grille), les angles morts d'abord
    (aucun prix du cache dans la fenêtre), puis les destinations de la veille humaine."""
    stb = load('balayage.json', {})
    cov = B.couverts(load('tp_latest.json', {}).get('items', []), NOW.date())
    return B.grille(NOW, sd.get('items', []), n, set(B.indices(stb.get('veille'), NOW)), cov)


def leg_id(o, d, day):
    return f'leg-{o}-{d}-{day}'.lower()


def legs_candidates(items, pend, old, n):
    """Tronçons (aller simple) de legs.json, ceux que le planificateur multi-destination additionne : pour chaque paire, les 2 moins chers
    des 4 prochains mois, départ dans plus de 3 jours, pas vérifiés depuis 48 h ; d'abord le moins cher de chaque paire, puis les prix les plus
    bas par rapport à la médiane de la paire (les plus douteux). Aucun appel : lecture locale de legs.json (publié par fetch_legs.py)."""
    lg = load('legs.json', {})
    try:
        base = datetime.date.fromisoformat(lg.get('b') or '')
    except ValueError:
        return []
    rows = []
    for k, v in (lg.get('p') or {}).items():
        o, _, d = k.partition('-')
        ent = [e for e in v.get('d', []) if len(e) > 1 and e[1] and 3 <= (base + datetime.timedelta(days=e[0]) - NOW.date()).days <= 120]
        if not o or not d or not ent:
            continue
        med = statistics.median(e[1] for e in ent)
        for r, e in enumerate(sorted(ent, key=lambda e: e[1])[:2]):
            day = (base + datetime.timedelta(days=e[0])).isoformat()
            i = leg_id(o, d, day)
            if i in pend or items.get(i, {}).get('checked', '') >= old:
                continue
            rows.append(((r, e[1] / med), {'id': i, 'kind': 'leg', 'origin': o, 'destination': d, 'date_start': day, 'price_cad': e[1]}))
    return [c for _, c in sorted(rows, key=lambda t: t[0])][:n]


def annotate_legs():
    """data/legs_live.json : {'legs': {'ORI-DES-AAAA-MM-JJ': {t, p, al, st}}} = vérification Google Flights de moins de 48 h d'un tronçon du planificateur
    (heure, prix, compagnie et escales du vol Google le moins cher, pas forcément celui du cache). La page l'affiche À CÔTÉ du prix du cache, jamais à sa place."""
    ins = load('insights.json', {}).get('items') or {}
    lim = (NOW - datetime.timedelta(hours=48)).isoformat()
    today = NOW.strftime('%Y-%m-%d')
    out = {}
    for g in ins.values():
        if g.get('kind') != 'leg' or g.get('checked', '') < lim or g.get('error') or not g.get('o') or (g.get('day') or '') < today:
            continue
        c, p = g.get('cache_price') or 0, g.get('gf_min')
        if not (g.get('n') and p and c and 0.5 * c <= p <= 3 * c):
            continue                                       # prix lu invraisemblable : on n'affiche rien
        out[f"{g['o']}-{g['d']}-{g['day']}"] = {'t': g['checked'], 'p': round(p), 'al': g.get('airline') or '', 'st': g.get('stops')}
    save('legs_live.json', {'updated': NOW.isoformat(), 'legs': out})
    return f'{len(out)} tronçon(s) vérifié(s) sur Google Flights'


def build_queue(ins, budget, eu=False, sd=None, lg=False):
    """File des vérifications Google Flights : une sur deux pour les billets aller-retour du planificateur
    (rt_candidates), une sur deux pour les offres automatiques les plus prometteuses ; rien de revérifié avant 72 h.
    eu=True (lecture directe seulement) : une vérification sur huit est un aller simple « anomalie » au départ de l'Europe (europe.json).
    sd (lecture directe seulement) : état de sondes.json ; une recherche sur quatre est une sonde long-courrier (sonde_candidates) et une sur
    quatre une lecture de la grille des fenêtres (grille_candidates) ; le reste vérifie les billets et offres les plus prometteurs.
    lg=True (lecture directe seulement) : une vérification sur cinq est un tronçon aller simple du planificateur multi-destination (legs_candidates)."""
    items = ins['items']
    old = (NOW - datetime.timedelta(hours=48)).isoformat()      # même fraîcheur que build_auto (FRESH_H) et annotate_rt
    soon = (NOW + datetime.timedelta(days=3)).strftime('%Y-%m-%d')
    auto = load('auto.json', {}).get('deals', [])
    pend = set(((load('live_state.json', {}) or {}).get('pending') or {}).get('ids', {}) or {})   # déjà en cours chez Bright Data
    cands = [d for d in auto if d.get('destination') and (d.get('date_start') or '') >= soon and d.get('date_end')
             and d['id'] not in pend and (items.get(d['id'], {}).get('checked', '') < old)]
    def prio(d):
        s = (1 - d['price_cad'] / d['baseline_cad']) if d.get('baseline_cad') else 0
        return (-('anomalie' in d.get('tags', [])), d.get('region') in ('Amérique du Nord',), -s, -d['price_cad'])   # anomalies, puis long-courriers d'abord
    autoc = sorted(cands, key=prio)
    rtc = [c for c in rt_candidates() if c['id'] not in pend and items.get(c['id'], {}).get('checked', '') < old]
    euc = eu_candidates(items, pend, old)[:budget // 8] if eu else []
    soc = sonde_candidates(sd, budget // 4) if sd is not None else []
    grc = grille_candidates(sd, budget // 4) if sd is not None else []
    lgc = legs_candidates(items, pend, old, budget // 5) if lg else []
    queue, seen, turn = [], set(), ins.get('turn', 'rt')
    while len(queue) < budget - len(euc) - len(soc) - len(grc) - len(lgc) and (autoc or rtc):
        src = rtc if (turn == 'rt' and rtc) or not autoc else autoc
        d = src.pop(0)
        turn = 'auto' if src is rtc else 'rt'
        if d['id'] not in seen:
            seen.add(d['id'])
            queue.append(d)
    ins['turn'] = turn
    for j, c in enumerate(soc):
        queue.insert(min(1 + 4 * j, len(queue)), c)         # une sur quatre, répartie dans la file
    for j, c in enumerate(grc):
        queue.insert(min(2 + 4 * j, len(queue)), c)         # une sur quatre, répartie dans la file
    for j, c in enumerate(euc):
        queue.insert(min(3 + 8 * j, len(queue)), c)         # une sur huit, répartie dans la file
    for j, c in enumerate(lgc):
        queue.insert(min(4 + 5 * j, len(queue)), c)         # une sur cinq, répartie dans la file
    return queue



def heure_creuse(hh):
    """Heure UTC où Google ne calcule presque rien : au moins 30 recherches et moins de 10 % de fiches, OU au moins 16 recherches sans aucune fiche
    (chaque passage s'arrête après 8 pages vides : à 07 h et 09 h UTC le seuil de 30 n'était jamais atteint, constat du 8 déc.)."""
    n = hh['ok'] + hh['vide'] + hh['err']
    return (n >= 30 and hh['ok'] < 0.10 * n) or (n >= 16 and hh['ok'] == 0)



def compter_motif_erreur(st, message):
    """Compte les erreurs de la lecture directe Google par motif (20 premiers caractères du message), pour la journée en cours dans
    `st['erreurs_motif']` ; au plus 12 motifs distincts, le reste va dans « autres ». Sert à mesurer avant d'assouplir une garde (ex. « devise inattendue »)."""
    m = st.setdefault('erreurs_motif', {})
    k = str(message)[:20] or 'vide'
    if k not in m and len(m) >= 12:
        k = 'autres'
    m[k] = m.get(k, 0) + 1
    # forme de la page sans bloc de données (écrite par gfdirect : blocs ds:N, taille, titre) : au plus 8 formes par jour, aucun prix ni contenu
    s = str(message)
    if s.startswith('bloc de données absent') and len(s) > 25:
        f = st.setdefault('erreurs_forme', {})
        c = s[22:].strip(' ()')[:70]
        if c in f or len(f) < 8:
            f[c] = f.get(c, 0) + 1

def arr_champ(b):
    """{'arr': 'HH:MM'} si la lecture Google Flights donne une heure locale d'arrivée valide, sinon rien (jamais d'heure inventée)."""
    a = b.get('arr') if isinstance(b, dict) else None
    return {'arr': a} if isinstance(a, str) and re.fullmatch(r'([01]\d|2[0-3]):[0-5]\d', a) else {}


def noter_echantillon(legs):
    """Garde dans `gf_echantillon.json` (3 échantillons au plus, puis plus rien) les heures de segment brutes de la dernière lecture directe réussie
    (gfdirect.DERNIER_ECHANTILLON), pour confirmer avec l'horaire affiché par Google Flights où se trouve l'heure d'arrivée (BACKLOG « Arrivée de nuit »,
    étape 1b). Fichier interne : retiré du site par releve.yml ; aucun prix inventé, rien d'affiché."""
    ech, aut = getattr(gfdirect, 'DERNIER_ECHANTILLON', None), getattr(gfdirect, 'DERNIERS_AUTRES', None)
    if not ech and not aut:
        return
    st = load('gf_echantillon.json', {})
    lst = st.get('echantillons') if isinstance(st.get('echantillons'), list) else []
    # blocs hors vols (fourchette de « prix habituels » et niveau, BACKLOG « Lecture directe Google Flights ») : 3 au plus, comptés à part pour ne pas dépendre des heures de segment
    la = st.get('autres_blocs') if isinstance(st.get('autres_blocs'), list) else []
    trajet = [f'{d}:{o}-{a}' for d, o, a in legs]
    neuf = False
    if ech and len(lst) < 3:
        lst.append({'vu': NOW.isoformat(), 'trajet': trajet, 'vols': ech})
        neuf = True
    if aut and len(la) < 3:
        la.append({'vu': NOW.isoformat(), 'trajet': trajet, 'blocs': aut})
        neuf = True
    if not neuf:
        return
    save('gf_echantillon.json', {'note': 'cases brutes s[6], s[8], s[10], s[20], s[21] de chaque segment et forme compacte des blocs de ds:1 hors vols : à comparer à l\'écran de Google Flights avant toute lecture', 'echantillons': lst, 'autres_blocs': la})


def direct():
    """Vérifie EN DIRECT sur la page publique de Google Flights (scripts/gfdirect.py), sans intermédiaire payant.
    Même file et même format de résultat que serpapi() (insights.json). Garde-fous : « palier » recherches par passage
    (15 au départ, +5 par jour utile sans refus, 80 au plus), plafond min(palier × 12, 400) par jour, 8 s entre deux recherches ; à la première page de vérification ou au premier refus (403, 429, 503),
    on s'arrête, pause de 12 h et retour à 70 % du palier (SerpApi prend le relais)."""
    if os.environ.get('EVENT') == 'push':
        return 'passage de mise à jour du code : aucun appel'
    ins = load('insights.json', {})
    if not isinstance(ins.get('items'), dict):
        ins['items'] = {}
    st = ins.setdefault('gfd', {})
    day = NOW.strftime('%Y-%m-%d')
    # Montée graduelle (décision de l'utilisateur, 4 déc. 16 h 11) : on part de 15 recherches par passage et on ajoute 5
    # après chaque journée complète sans refus ; au premier refus, pause 12 h et retour à 70 % du palier atteint.
    st.setdefault('level', 15)
    if st.get('day') != day:
        u, v = st.get('used_day', 0), st.get('vides', 0)
        if st.get('day') and not st.get('refused_day') and u >= 0.3 * min(st['level'] * 12, 400) and v <= 0.35 * max(u, 1):
            st['level'] = min(st['level'] + 5, 80)          # monte seulement si la journée a vraiment servi et peu de pages vides
        st['day'], st['used_day'], st['vides'], st['refused_day'] = day, 0, 0, False
        st['erreurs_forme_veille'], st['erreurs_forme'] = st.get('erreurs_forme', {}), {}
        st['erreurs_motif_veille'], st['erreurs_motif'] = st.get('erreurs_motif', {}), {}   # motifs d'erreur : remis à zéro chaque jour, la veille gardée pour comparer
    if st.get('pause_until') and st['pause_until'] <= NOW.isoformat():
        st['err_streak'], st['pause_until'] = 0, ''          # fin de pause : on repart à zéro
    if st.get('pause_until', '') > NOW.isoformat():
        return f"en pause jusqu'à {st['pause_until'][:16]} ({st.get('last_error', '')})"
    cap = min(st['level'] * 12, 400)
    budget = min(int(os.environ.get('GF_PER_RUN', st['level'])), cap - st['used_day'])
    if budget <= 0:
        return 'plafond du jour atteint'
    hh = st.setdefault('heures', {}).setdefault(f'{NOW.hour:02d}', {'ok': 0, 'vide': 0, 'err': 0})   # rendement par heure UTC (cumul réduit de moitié au-delà de 200)
    h_tot = hh['ok'] + hh['vide'] + hh['err']
    if heure_creuse(hh) and budget > 4:
        budget = 4                                         # heure où Google ne calcule presque rien : 4 recherches de contrôle seulement, sans contournement
        st['heure_creuse'] = f'{NOW.hour:02d} h UTC : {hh["ok"]} fiche(s) sur {h_tot} recherche(s), passage réduit à 4'
    else:
        st.pop('heure_creuse', None)
    sd = load('sondes.json', {})
    if not isinstance(sd.get('items'), list):
        sd['items'] = []
    items = ins['items']
    for k in [k for k, v in items.items() if v.get('src') == 'google-direct' and v.get('none')]:
        del items[k]                                       # fiches « aucun vol » écrites par la première version : non fiables
    vk = {k: v for k, v in st.get('vk', {}).items() if v['t'] >= (NOW - datetime.timedelta(hours=72)).isoformat()}
    st['vk'] = vk
    skip = {k for k, v in vk.items() if v['t'] >= (NOW - datetime.timedelta(hours=24 if v['n'] < 2 else 72)).isoformat()}
    queue = [d for d in build_queue(ins, budget + len(skip), eu=True, sd=sd, lg=True) if d['id'] not in skip][:budget]
    done = nrt = neu = nso = ngr = nlg = serie = 0              # serie : pages vides d'affilée dans ce passage

    st['vides_suite'] = 0                                      # « 6 pages vides de suite » se compte DANS ce passage (done == 0) : sans cette remise à zéro, 4 pages vides d'une heure creuse (07 h UTC) + 2 à 09 h déclenchaient une pause de 12 h qui privait le site des meilleures heures (11 h à 19 h UTC)

    def ask(legs):
        st['used_day'] += 1                                # chaque requête HTTP compte, nouvel essai compris
        r = gfdirect.search(legs)
        noter_echantillon(legs)
        return r

    for i, d in enumerate(queue):
        if st['used_day'] >= cap:
            break
        if i:
            time.sleep(8)
        dest = d['destination']
        if d.get('kind') == 'sonde':
            e = sd.setdefault('essais', {}).setdefault(dest, {'n': 0, 'ko': 0})
            e['n'], e['t'] = e.get('n', 0) + 1, NOW.isoformat()
        try:
            legs = [(d['date_start'], d['origin'], dest)] if d.get('kind') in ('eu', 'leg') else [(d['date_start'], 'YUL', dest), (d['date_end'], dest, 'YUL')]
            fl = ask(legs)
            if fl is None and st['used_day'] < cap and not (st['used_day'] >= 15 and st.get('vides', 0) > 0.6 * st['used_day']):         # page arrivée sans résultats calculés : un seul nouvel essai
                time.sleep(10)
                fl = ask(legs)
        except gfdirect.Refused as ex:
            st['pause_until'] = (NOW + datetime.timedelta(hours=12)).isoformat()   # 12 h (décision de l'utilisateur)
            st['refused_day'] = True
            st['refus'] = (st.get('refus', []) + [{'t': NOW.isoformat(), 'palier': st['level'], 'lus_du_jour': st['used_day'], 'motif': str(ex)[:60]}])[-20:]
            st['level'] = max(5, int(st['level'] * 0.7))
            st['last_error'] = str(ex)[:80]
            break
        except Exception as ex:
            hh['err'] += 1
            st['err_streak'] = st.get('err_streak', 0) + 1   # série d'erreurs, d'un passage à l'autre
            compter_motif_erreur(st, ex)
            st['last_error'] = str(ex)[:80]
            if d.get('kind') == 'sonde':
                sd['essais'][dest]['err'] = str(ex)[:60]     # motif lisible au passage suivant (Dubaï, Le Caire, Istanbul n'ont rien donné le 7 déc.)
            if st['err_streak'] >= 3:
                st['pause_until'] = (NOW + datetime.timedelta(hours=6)).isoformat()
                break
            continue
        st['err_streak'] = 0
        if fl:
            st['vides_suite'] = 0
        if not fl:
            st['vides_suite'] = st.get('vides_suite', 0) + 1
            if st['vides_suite'] >= 6 and done == 0:
                # 6 pages vides de suite sans aucun vol lu : Google sert des pages sans résultats (refus discret,
                # constaté le 10 déc. après ~350 recherches en 3 h) : traité comme un refus.
                st['pause_until'] = (NOW + datetime.timedelta(hours=12)).isoformat()
                st['refused_day'] = True
                st['refus'] = (st.get('refus', []) + [{'t': NOW.isoformat(), 'palier': st['level'], 'lus_du_jour': st['used_day'], 'motif': 'pages vides en série'}])[-20:]
                st['level'] = max(5, int(st['level'] * 0.7))
                st['last_error'] = 'pages vides en série (refus discret)'
                break
            # Page sans vols lisibles (None) ou « aucun résultat » de Google ([]) : ce n'est PAS la preuve qu'aucun vol
            # n'existe. On n'écrit rien : SerpApi ou un passage suivant tranchera.
            hh['vide'] += 1
            st['vides'] = st.get('vides', 0) + 1
            vk = st.setdefault('vk', {})
            n = (vk.get(d['id'], {}).get('n', 0) + 1) if vk.get(d['id']) else 1
            vk[d['id']] = {'t': NOW.isoformat(), 'n': n}   # recherche vide : pas redemandée avant 24 h (72 h après 2 vides)
            if d.get('kind') == 'sonde':
                sd['essais'][dest]['ko'] = sd['essais'][dest].get('ko', 0) + 1
            serie += 1
            if serie >= 8:                                 # Google ne calcule plus rien (le 7 déc. à 7 h 53 : 1 fiche sur 20) : on cesse de le solliciter, sans pause
                st['last_error'] = f'{serie} pages vides de suite'
                break
            continue
        serie = 0
        hh['ok'] += 1
        done += 1
        nrt += d.get('kind') == 'rt'
        neu += d.get('kind') == 'eu'
        nlg += d.get('kind') == 'leg'
        b = fl[0]
        if d.get('kind') == 'grille':
            if 200 <= b['prix'] <= 9000:                # même garde-fou que les sondes ; le prix lu vaut pour l'itinéraire type de la fenêtre
                sd['items'].append({'id': d['id'], 'destination': dest, 'date_start': d['date_start'], 'date_end': d['date_end'], 'nights': d['nights'],
                                    'prix': round(b['prix']), 'cie': (b['cies'] or [None])[0], 'escales': b['escales'], 'via': b['via'][:4], 'duree_min': b['duree_min'],
                                    'vu': NOW.isoformat(), 'fen': d['fen'], **arr_champ(b)})
                ngr += 1
            continue
        if d.get('kind') == 'sonde':
            if 200 <= b['prix'] <= 9000:                # aller-retour long-courrier : hors de cette fourchette, la lecture est douteuse
                sd['items'].append({'id': d['id'], 'destination': dest, 'date_start': d['date_start'], 'date_end': d['date_end'], 'nights': d['nights'],
                                    'prix': round(b['prix']), 'cie': (b['cies'] or [None])[0], 'escales': b['escales'], 'via': b['via'][:4], 'duree_min': b['duree_min'], 'vu': NOW.isoformat(), **arr_champ(b)})
                sd['essais'][dest]['ko'] = 0
                nso += 1
            else:
                sd['essais'][dest]['ko'] = sd['essais'][dest].get('ko', 0) + 1
            continue
        items[d['id']] = {'checked': NOW.isoformat(), 'src': 'google-direct', 'cache_price': d['price_cad'], 'gf_min': b['prix'], 'n': len(fl),
                          'airline': (b['cies'] or [None])[0], 'stops': b['escales'], 'via': b['via'][:4], 'dur': b['duree_min'],
                          'kind': d.get('kind', 'auto')}
        if d.get('kind') == 'leg':
            items[d['id']].update({'o': d['origin'], 'd': dest, 'day': d['date_start']})     # pour annotate_legs
    cut = (NOW - datetime.timedelta(days=10)).isoformat()
    ins['items'] = {k: v for k, v in items.items() if v.get('checked', '') >= cut}
    if hh['ok'] + hh['vide'] + hh['err'] > 200:
        for k in ('ok', 'vide', 'err'):
            hh[k] //= 2
    ins['updated'] = NOW.isoformat()
    save('insights.json', ins)
    cut10 = (NOW - datetime.timedelta(days=10)).isoformat()
    rec = {}
    for x in sorted((x for x in sd['items'] if x.get('vu', '') >= cut10), key=lambda x: x['vu'], reverse=True):
        if len(rec.setdefault(x['destination'], [])) < 8:
            rec[x['destination']].append(x)           # 8 sondes récentes au plus par destination
    sd['items'] = [x for v in rec.values() for x in v]
    sd['updated'] = NOW.isoformat()
    save('sondes.json', sd)
    msg = (f"palier {st['level']} : {done} fiche(s) écrite(s) par lecture directe de Google Flights sur {len(queue)} recherche(s), dont {nrt} billet(s) du planificateur, "
           f"{neu} aller(s) simple(s) d'Europe, {nlg} tronçon(s) du planificateur, {nso} sonde(s) long-courrier et {ngr} lecture(s) de la grille des fenêtres")
    if st.get('heure_creuse'):
        msg += f" ; heure creuse ({st['heure_creuse']})"
    if st.get('pause_until', '') > NOW.isoformat():
        msg += f" ; arrêt : {st['last_error']} (pause jusqu'à {st['pause_until'][11:16]} UTC)"
    return msg


def serpapi():
    """Vérifie EN DIRECT sur Google Flights (SerpApi) les offres automatiques les plus prometteuses,
    en alternance avec les billets aller-retour Montréal ⇄ hub dont se sert le planificateur (rt_candidates).

    Forfait gratuit SerpApi : 250 recherches par mois. On s'en tient à 1 par passage, 8 par jour, 235 par mois
    et, pour que le mois dure jusqu'au 31, au plafond du jour de `balayage.plafond_jour` (reste du mois ÷ jours restants). Cibles : les offres du passage précédent (auto.json) les plus prometteuses
    (anomalies d'abord), pas revérifiées depuis 3 jours. Résultat dans insights.json, que
    build_auto.py applique : prix confirmé, prix habituel selon Google, ou prix introuvable.
    """
    key = os.environ.get('SERPAPI_KEY')
    if not key:
        return 'absent'
    if os.environ.get('EVENT') == 'push':
        return 'passage de mise à jour du code : aucun appel'
    ins = load('insights.json', {})
    if not isinstance(ins.get('items'), dict):
        ins['items'] = {}
    month, day = NOW.strftime('%Y-%m'), NOW.strftime('%Y-%m-%d')
    if ins.get('month') != month:
        ins['month'], ins['used'] = month, 0
    if ins.get('day') != day:
        ins['day'], ins['used_day'] = day, 0
    plafond, fait = B.plafond_jour(ins, NOW)                   # le forfait du mois réparti sur les jours restants (billets + Explorer)
    budget = min(int(os.environ.get('SERPAPI_PER_RUN', '1')), 8 - ins['used_day'], 235 - ins['used'], plafond - fait)
    if budget <= 0:
        return f"budget atteint ({ins['used']} ce mois-ci" + (f", {fait} sur {plafond} aujourd'hui)" if plafond - fait <= 0 else ')')
    items = ins['items']
    st = ins.setdefault('gfd', {})      # même état « vérifié récemment » que la lecture directe (sinon NameError : relevés de 9 h 53 et 13 h 53 UTC du 7 déc. en échec)
    vk = {k: v for k, v in st.get('vk', {}).items() if v['t'] >= (NOW - datetime.timedelta(hours=72)).isoformat()}
    st['vk'] = vk
    skip = {k for k, v in vk.items() if v['t'] >= (NOW - datetime.timedelta(hours=24 if v['n'] < 2 else 72)).isoformat()}
    queue = [d for d in build_queue(ins, budget + len(skip)) if d['id'] not in skip][:budget]
    done = nrt = 0
    for d in queue:
        q = urllib.parse.urlencode({'engine': 'google_flights', 'departure_id': 'YUL', 'arrival_id': ','.join(gflink.airports(d['destination'])), 'outbound_date': d['date_start'],
                                    'return_date': d['date_end'], 'type': '1', 'currency': 'CAD', 'hl': 'fr', 'gl': 'ca', 'adults': 1, 'api_key': key})
        try:
            j = json.loads(get('https://serpapi.com/search.json?' + q, timeout=90))
        except Exception as ex:
            ins.setdefault('errors', []).append([NOW.isoformat(), str(ex)[:120]])
            ins['errors'] = ins['errors'][-20:]
            break
        ins['used'] += 1
        ins['used_day'] += 1
        done += 1
        nrt += d.get('kind') == 'rt'
        if j.get('error'):
            none = bool(re.search(r"hasn't returned any results|no results", str(j['error']), re.I))
            items[d['id']] = {'checked': NOW.isoformat(), 'cache_price': d['price_cad'], 'n': 0, 'none': True} if none else \
                {'checked': NOW.isoformat(), 'error': str(j['error'])[:120], 'cache_price': d['price_cad']}
            continue
        if ((j.get('search_parameters') or {}).get('currency') or 'CAD').upper() != 'CAD':
            items[d['id']] = {'checked': NOW.isoformat(), 'error': 'devise inattendue', 'cache_price': d['price_cad']}
            continue
        fl = (j.get('best_flights') or []) + (j.get('other_flights') or [])
        prices = sorted(f['price'] for f in fl if isinstance(f.get('price'), (int, float)))
        best = min(fl, key=lambda f: f.get('price') or 1e9) if fl else {}
        segs = best.get('flights') or []
        pi = j.get('price_insights') or {}
        items[d['id']] = {'checked': NOW.isoformat(), 'src': 'serpapi', 'cache_price': d['price_cad'], 'gf_min': prices[0] if prices else None, 'n': len(prices),
                          'typical': pi.get('typical_price_range'), 'level': pi.get('price_level'),
                          'airline': (segs[0].get('airline') if segs else None), 'stops': (len(best.get('layovers') or []) if best else None),
                          'via': [l['id'] for l in (best.get('layovers') or []) if isinstance(l, dict) and l.get('id')][:4], 'dur': best.get('total_duration'),
                          'kind': d.get('kind', 'auto')}
    cut = (NOW - datetime.timedelta(days=10)).isoformat()
    ins['items'] = {k: v for k, v in items.items() if v.get('checked', '') >= cut}
    ins['updated'] = NOW.isoformat()
    save('insights.json', ins)
    return f"{done} vérification(s) Google Flights, dont {nrt} billet(s) du planificateur ({ins['used']} ce mois-ci)"


def explorer():
    """EXPLORER de Google Flights (SerpApi, moteur google_travel_explore) : UNE requête rend les prix de nombreuses destinations pour des dates
    données ; c'est la manière la plus économique de voir « tout » Google d'un coup, y compris les vols que le cache Aviasales ne connaît pas
    (p. ex. les billets Flair). Cibles : itinéraires types des fenêtres proches (thème « plages » puis sans thème), puis les grands mois.
    Forfait gratuit SerpApi partagé avec le relais : 6 requêtes par jour au plus, 30 requêtes du mois réservées au relais, un passage sur deux
    (heures UTC multiples de 4 ; toujours en lancement manuel). Résultat : explorer.json (lignes de prix), lu par build_auto.explorer_deals."""
    key = os.environ.get('SERPAPI_KEY')
    if not key:
        return 'absent'
    if os.environ.get('EVENT') == 'push':
        return 'passage de mise à jour du code : aucun appel'
    if NOW.hour % 4 != 0 and os.environ.get('EVENT') != 'workflow_dispatch' and os.environ.get('EXPLORER_FORCE') != '1':
        return 'hors créneau (un passage sur deux)'
    ins = load('insights.json', {})
    if not isinstance(ins.get('items'), dict):
        ins['items'] = {}
    month, day = NOW.strftime('%Y-%m'), NOW.strftime('%Y-%m-%d')
    if ins.get('month') != month:
        ins['month'], ins['used'] = month, 0
    ex = ins.setdefault('ex', {})
    if ex.get('day') != day:
        ex['day'], ex['n'] = day, 0
    plafond, fait = B.plafond_jour(ins, NOW)                   # même plafond du jour que les billets (le forfait du mois réparti sur les jours restants)
    budget = min(int(os.environ.get('EXPLORER_PER_RUN', '1')), 6 - ex['n'], 205 - ins.get('used', 0), plafond - fait)
    if budget <= 0:
        return f"budget atteint ({ins.get('used', 0)} requêtes SerpApi ce mois-ci, {ex['n']} d'Explorer aujourd'hui, plafond du jour {plafond})"
    stb = load('balayage.json', {})
    cells = B.cellules_explorer(NOW, stb, budget)
    if not cells:
        return 'rien à demander'
    store = load('explorer.json', {})
    anciens = store.get('items') if isinstance(store.get('items'), list) else []
    nouveaux, infos = [], []
    for c in cells:
        q = {'engine': 'google_travel_explore', 'departure_id': 'YUL', 'currency': 'CAD', 'hl': 'fr', 'gl': 'ca', 'api_key': key}
        if c.get('outbound'):
            q['outbound_date'], q['return_date'] = c['outbound'], c['return']
        else:
            q['month'], q['travel_duration'] = c['month'], c['travel_duration']
        if c.get('interest'):
            q['interest'] = c['interest']
        try:
            j = json.loads(get('https://serpapi.com/search.json?' + urllib.parse.urlencode(q), timeout=90))
        except Exception as ex_:
            ins.setdefault('errors', []).append([NOW.isoformat(), 'explorer : ' + str(ex_)[:100]])
            ins['errors'] = ins['errors'][-20:]
            infos.append({'c': c['k'], 'erreur': str(ex_)[:80]})
            break
        ins['used'] = ins.get('used', 0) + 1
        ex['n'] += 1
        stb.setdefault('ex', {})[c['k']] = NOW.isoformat()
        if j.get('error'):
            infos.append({'c': c['k'], 'erreur': str(j['error'])[:100]})
            continue
        if ((j.get('search_parameters') or {}).get('currency') or 'CAD').upper() != 'CAD':
            infos.append({'c': c['k'], 'erreur': 'devise inattendue'})
            continue
        rows = B.lire_explorer(j, c, NOW)
        nouveaux += rows
        infos.append({'c': c['k'], 'destinations': len(j.get('destinations') or []), 'lignes': len(rows)})
    store['items'] = B.fusionner_explorer(anciens, nouveaux, NOW)
    store['updated'] = NOW.isoformat()
    store['dernieres_requetes'] = ((store.get('dernieres_requetes') or []) + [dict(i, t=NOW.isoformat()) for i in infos])[-12:]
    save('explorer.json', store)
    ins['updated'] = NOW.isoformat()
    save('insights.json', ins)
    save('balayage.json', B.purger(stb, NOW))
    return f"{len(infos)} requête(s) d'Explorer, {len(nouveaux)} ligne(s) de prix ({ins['used']} requêtes SerpApi ce mois-ci)"


if __name__ == '__main__':
    os.makedirs(DATA, exist_ok=True)
    if os.environ.get('EVENT') == 'push':      # mise à jour du code : on reconstruit avec les données existantes, sans appeler les API
        report = {'run': NOW.isoformat(), 'push': True, 'serpapi': 'aucun appel'}
    else:
        report = {'run': NOW.isoformat(), 'feeds': feeds()}
        if flux_muets(report['feeds']):
            report['flux_muets'] = flux_muets(report['feeds'])      # à retirer de FEEDS si le silence dure (voir BACKLOG.md)
        try:
            report['veille'] = veille()
        except Exception as ex:
            report['veille'] = 'échec : ' + str(ex)[:80]
        report['travelpayouts'] = travelpayouts()
        try:
            report['europe'] = europe()
        except Exception as ex:
            report['europe'] = 'échec : ' + str(ex)[:80]
        try:
            report['google_direct'] = direct()
        except Exception as ex:
            report['google_direct'] = 'échec : ' + str(ex)[:80]
        gd = report['google_direct']
        # SerpApi ne sert plus que de relais quand la lecture directe est en pause, en échec ou n'a rien pu vérifier
        try:        # un relais en échec ne doit jamais faire tomber le relevé (le 7 déc., 9 h 53 et 13 h 53 UTC : NameError, rien publié ni journalisé)
            report['serpapi'] = serpapi() if (gd.startswith(('en pause', 'échec')) or ': 0 fiche' in gd or 'arrêt' in gd) else 'inutile ce passage (lecture directe)'
        except Exception as ex:
            report['serpapi'] = 'échec : ' + str(ex)[:80]
        try:
            report['explorer'] = explorer()
        except Exception as ex:
            report['explorer'] = 'échec : ' + str(ex)[:80]
    try:
        report['billets_verifies'] = annotate_rt()          # fichiers locaux seulement, aucun appel
    except Exception as ex:
        report['billets_verifies'] = 'échec : ' + str(ex)[:80]
    try:
        report['troncons_verifies'] = annotate_legs()       # fichiers locaux seulement, aucun appel
    except Exception as ex:
        report['troncons_verifies'] = 'échec : ' + str(ex)[:80]
    log = load('runs_log.json', [])
    log = (log + [report])[-100:]
    save('runs_log.json', log)
    print(json.dumps(report, ensure_ascii=False, indent=1))
