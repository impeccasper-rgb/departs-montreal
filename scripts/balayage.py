"""Planification du balayage « toutes les aubaines » : quoi interroger, dans quel ordre, et comment lire les réponses.

Module pur : aucun réseau, aucune écriture. fetch_signals fait les appels et tient l'état (balayage.json) ; ce module décide.

  cellules_tp        cellules Travelpayouts (destination soleil × jour de départ d'une fenêtre, ou × mois), en rotation
  cellules_explorer  requêtes de l'Explorer de Google (SerpApi google_travel_explore), parcimonieuses
  lire_explorer      réponse de l'Explorer -> lignes de prix
  grille             lectures directes de Google Flights sur la grille destinations soleil × itinéraires types des fenêtres
  veille / indices   annonces des publicateurs d'aubaines (destination et prix lus dans le titre) -> priorités
  plafond_jour       plafond du jour du forfait SerpApi : ce qui reste du mois réparti sur les jours restants
"""
import calendar, datetime, math, re, unicodedata
import fenetres as F

D, H = datetime.date, datetime.timedelta


def heure(now):
    return int(now.timestamp() // 3600)


# ---------------------------------------------------------------- cellules Travelpayouts (gratuit, large)
TTL_J = ((21, 16), (60, 36), (10 ** 6, 72))        # (jours avant la fenêtre, heures avant de réinterroger une cellule « jour »)
TTL_M = 48                                         # heures avant de réinterroger une cellule « mois »


def _ttl_j(av):
    return next(h for lim, h in TTL_J if av <= lim)


def cellules_tp(now, st, n, hints=()):
    """Jusqu'à n cellules à interroger. Une cellule « jour » = destination soleil A × un jour de départ d'une fenêtre (billets
    aller-retour au départ de Montréal ce jour-là, tous retours confondus) ; une cellule « mois » = destination soleil × mois (7 mois).
    Ordre : destinations de la veille humaine d'abord, puis fenêtre la plus proche, puis jours au centre de la fenêtre, puis cellule la
    plus ancienne. Quotas pour que la fenêtre la plus proche ne prenne pas tout (60 %), ni les mois (20 %). st['tp'] = {cellule: heure}."""
    today, nowh, seen, hints = now.date(), heure(now), (st.get('tp') or {}), set(hints)
    rows = []
    for w in F.fenetres(today, 100):
        av = F.avant(w, today)
        if w['prio'] > 1 and av > 45:
            continue
        ttl = _ttl_j(av)
        d0, d1, centre = max(w['dep'][0], today + H(days=3)), w['dep'][1], w['typ'][0][0]
        d = d0
        while d <= d1:
            for dest in F.SOLEIL_A:
                k = f'j|{dest}|{d.isoformat()}'
                age = nowh - seen.get(k, 0)
                if age >= ttl:
                    rows.append(((0 if dest in hints else 1, w['prio'], av, abs((d - centre).days), -age, k),
                                 {'k': k, 'kind': 'j', 'dest': dest, 'val': d.isoformat(), 'g': w['id']}))
            d += H(days=1)
    for i in range(7):
        m = (D(today.year, today.month, 1) + H(days=32 * i)).strftime('%Y-%m')
        for dest in F.SOLEIL_A + F.SOLEIL_B:
            k = f'm|{dest}|{m}'
            age = nowh - seen.get(k, 0)
            if age >= TTL_M:
                rows.append(((0 if dest in hints else 1, 3, 999 + i, 0, -age, k), {'k': k, 'kind': 'm', 'dest': dest, 'val': m, 'g': 'mois'}))
    rows.sort(key=lambda r: r[0])
    out, rest, cnt, first = [], [], {}, None
    for _, c in rows:
        if len(out) >= n:
            break
        g = c['g']
        if first is None and g != 'mois':
            first = g
        cap = int(n * 0.2) if g == 'mois' else int(n * 0.6) if g == first else int(n * 0.3)
        if cnt.get(g, 0) < max(1, cap):
            out.append(c)
            cnt[g] = cnt.get(g, 0) + 1
        else:
            rest.append(c)
    for c in rest:
        if len(out) >= n:
            break
        out.append(c)
    return out


def purger(st, now):
    """Oublie les cellules interrogées il y a plus de 10 jours (état compact)."""
    nowh = heure(now)
    st['tp'] = {k: v for k, v in (st.get('tp') or {}).items() if nowh - v < 240}
    cut = (now - H(days=14)).isoformat()
    st['ex'] = {k: v for k, v in (st.get('ex') or {}).items() if v >= cut}
    return st


# ---------------------------------------------------------------- Explorer de Google (SerpApi google_travel_explore)
EX_TTL = ((21, 24), (60, 48), (10 ** 6, 96))       # heures avant de redemander une cellule d'Explorer, selon la proximité de la fenêtre
EX_TTL_MOIS = 168


def cellules_explorer(now, st, n):
    """Requêtes de l'Explorer à faire (n au plus) : d'abord les itinéraires types des fenêtres proches (avec le thème « plages », puis
    sans thème), ensuite les grands mois (durée 1 ou 2 semaines). st['ex'] = {cellule: instant ISO}."""
    today, seen = now.date(), (st.get('ex') or {})
    rows = []
    for w in F.fenetres(today, 100):
        av = F.avant(w, today)
        if w['prio'] > 1 and av > 45:
            continue
        ttl = next(h for lim, h in EX_TTL if av <= lim)
        for i, (a, b) in enumerate(F.itineraires(w, today)[:2]):
            for interet in ('plage', 'tout'):
                k = f"x|{w['id']}|{i}|{interet}"
                if _vieux(seen.get(k), now, ttl):
                    rows.append(((w['prio'], av, i, interet != 'plage', seen.get(k, ''), k),
                                 {'k': k, 'outbound': a.isoformat(), 'return': b.isoformat(), 'interest': '/m/0b3yr' if interet == 'plage' else '', 'g': w['id']}))
    for i in range(6):
        mo = (today.month - 1 + i) % 12 + 1
        for dur in (2, 3):
            for interet in ('plage', 'tout'):
                k = f'x|m|{mo}|{dur}|{interet}'
                if _vieux(seen.get(k), now, EX_TTL_MOIS):
                    rows.append(((3, 999 + i, dur, interet != 'plage', seen.get(k, ''), k),
                                 {'k': k, 'month': mo, 'travel_duration': dur, 'interest': '/m/0b3yr' if interet == 'plage' else '', 'g': 'mois'}))
    rows.sort(key=lambda r: r[0])
    return [c for _, c in rows[:n]]


def _vieux(iso, now, heures):
    return not iso or iso < (now - H(hours=heures)).isoformat()


def lire_explorer(j, c, now):
    """Réponse de google_travel_explore -> lignes {d, a, b, p, cie, st, min, vu, c} (d = code aéroport, p = prix en dollars canadiens)."""
    out = []
    for x in (j.get('destinations') or []):
        if not isinstance(x, dict):
            continue
        code = str((x.get('destination_airport') or {}).get('code') or '').upper()
        p, a, b = x.get('flight_price'), str(x.get('start_date') or '')[:10], str(x.get('end_date') or '')[:10]
        if not code or not isinstance(p, (int, float)) or p <= 0 or not a or not b:
            continue
        out.append({'d': code, 'a': a, 'b': b, 'p': round(p), 'cie': x.get('airline'), 'st': x.get('number_of_stops'),
                    'min': x.get('flight_duration'), 'vu': now.isoformat(), 'c': c['k']})
    return out


def fusionner_explorer(anciens, nouveaux, now, jours=10, plafond=800):
    """Garde les lignes des `jours` derniers jours ; une ligne (destination, départ, retour) revue remplace l'ancienne."""
    cut = (now - H(days=jours)).isoformat()
    m = {(x['d'], x['a'], x['b']): x for x in anciens if isinstance(x, dict) and x.get('vu', '') >= cut and x.get('d')}
    for x in nouveaux:
        m[(x['d'], x['a'], x['b'])] = x
    return sorted(m.values(), key=lambda x: x['vu'], reverse=True)[:plafond]


# ---------------------------------------------------------------- grille de lectures directes
def couverts(items, today):
    """{fenêtre: destinations soleil qui ont déjà un prix du cache de moins de 7 jours dans cette fenêtre} (billets de tp_latest.json)."""
    lim = (today - H(days=7)).isoformat()
    out = {}
    for x in items:
        dest = (x.get('route') or '-').split('-')[-1]
        if dest not in F.SOLEIL or (x.get('found') or lim) < lim:
            continue
        w = F.fenetre_de(x.get('depart'), x.get('retour'))
        if w:
            out.setdefault(w['id'], set()).add(dest)
    return out


def grille(now, lectures, n, hints=(), cov=None):
    """Candidats de lecture directe sur Google Flights : destination soleil A × itinéraire type d'une fenêtre de priorité 1 qui commence
    dans moins de 60 jours (par roulement d'un itinéraire à l'autre). On saute ce qui a été lu depuis moins de 36 h. Ordre : destinations
    de la veille, puis celles SANS prix du cache dans la fenêtre (angles morts), puis la fenêtre la plus proche, puis la lecture la plus ancienne."""
    today, hints = now.date(), set(hints)
    last = {}
    for x in lectures:
        if x.get('fen') and x.get('vu') and x.get('destination'):
            v, c = last.get((x['destination'], x['fen']), ('', 0))
            last[(x['destination'], x['fen'])] = (max(v, x['vu']), c + 1)
    lim = (now - H(hours=36)).isoformat()
    rows = []
    for w in F.fenetres(today, 60):
        if w['prio'] > 1:
            continue
        its = F.itineraires(w, today)
        if not its:
            continue
        av = F.avant(w, today)
        for dest in F.SOLEIL_A:
            v, c = last.get((dest, w['id']), ('', 0))
            if v >= lim:
                continue
            a, b = its[c % len(its)]
            vide = cov is not None and dest not in cov.get(w['id'], ())
            rows.append(((0 if dest in hints else 1, 0 if vide else 1, av, v, dest),
                         {'id': f'grille-yul-{dest.lower()}-{a.isoformat()}-{b.isoformat()}', 'kind': 'grille', 'origin': 'YUL', 'destination': dest,
                          'date_start': a.isoformat(), 'date_end': b.isoformat(), 'nights': (b - a).days, 'price_cad': 0, 'fen': w['id']}))
    rows.sort(key=lambda r: r[0])
    return [c for _, c in rows[:n]]


# ---------------------------------------------------------------- veille humaine : destination et prix lus dans les titres
ALIAS = {
    'cancun': 'CUN', 'playa del carmen': 'CUN', 'riviera maya': 'CUN', 'tulum': 'CUN TQO', 'punta cana': 'PUJ', 'puerto vallarta': 'PVR',
    'los cabos': 'SJD', 'cabo san lucas': 'SJD', 'ixtapa': 'ZIH', 'zihuatanejo': 'ZIH', 'mazatlan': 'MZT', 'huatulco': 'HUX', 'acapulco': 'ACA',
    'cozumel': 'CZM', 'merida': 'MID', 'guadalajara': 'GDL', 'mexico city': 'MEX', 'ciudad de mexico': 'MEX',
    'mexico': 'CUN PVR SJD MEX ZIH MZT HUX GDL', 'mexique': 'CUN PVR SJD MEX ZIH MZT HUX GDL',
    'dominican republic': 'PUJ SDQ POP STI LRM', 'republique dominicaine': 'PUJ SDQ POP STI LRM', 'santo domingo': 'SDQ', 'puerto plata': 'POP',
    'cuba': 'VRA HAV HOG CCC CYO SNU', 'varadero': 'VRA', 'havana': 'HAV', 'la havane': 'HAV', 'holguin': 'HOG', 'cayo coco': 'CCC', 'santa clara': 'SNU',
    'jamaica': 'MBJ KIN', 'jamaique': 'MBJ KIN', 'montego bay': 'MBJ', 'kingston': 'KIN', 'bahamas': 'NAS FPO', 'nassau': 'NAS',
    'turks and caicos': 'PLS', 'turks et caicos': 'PLS', 'grand cayman': 'GCM', 'cayman': 'GCM', 'barbados': 'BGI', 'barbade': 'BGI', 'aruba': 'AUA',
    'curacao': 'CUR', 'bonaire': 'BON', 'st maarten': 'SXM', 'sint maarten': 'SXM', 'saint martin': 'SXM', 'st martin': 'SXM', 'saint lucia': 'UVF',
    'sainte lucie': 'UVF', 'antigua': 'ANU', 'grenada': 'GND', 'grenade': 'GND', 'trinidad': 'POS', 'tobago': 'TAB', 'martinique': 'FDF',
    'guadeloupe': 'PTP', 'puerto rico': 'SJU', 'porto rico': 'SJU', 'san juan': 'SJU', 'st thomas': 'STT', 'saint kitts': 'SKB',
    'costa rica': 'SJO LIR', 'liberia': 'LIR', 'panama': 'PTY', 'belize': 'BZE', 'guatemala': 'GUA', 'el salvador': 'SAL', 'roatan': 'RTB',
    'honduras': 'RTB TGU', 'cartagena': 'CTG', 'santa marta': 'SMR', 'san andres': 'ADZ', 'colombia': 'CTG BOG MDE SMR', 'colombie': 'CTG BOG MDE SMR',
    'fortaleza': 'FOR', 'recife': 'REC', 'natal': 'NAT', 'guayaquil': 'GYE',
    'orlando': 'MCO', 'miami': 'MIA', 'fort lauderdale': 'FLL', 'tampa': 'TPA', 'fort myers': 'RSW', 'west palm beach': 'PBI', 'sarasota': 'SRQ',
    'florida': 'MCO MIA FLL TPA RSW PBI', 'floride': 'MCO MIA FLL TPA RSW PBI', 'honolulu': 'HNL', 'hawaii': 'HNL OGG KOA LIH', 'maui': 'OGG',
    'las vegas': 'LAS', 'phoenix': 'PHX', 'los angeles': 'LAX', 'san diego': 'SAN', 'palm springs': 'PSP',
    'tenerife': 'TFS', 'canary islands': 'TFS LPA ACE FUE', 'canaries': 'TFS LPA ACE FUE', 'gran canaria': 'LPA', 'lanzarote': 'ACE',
    'fuerteventura': 'FUE', 'madeira': 'FNC', 'madere': 'FNC', 'cape verde': 'SID', 'cap vert': 'SID', 'agadir': 'AGA', 'marrakech': 'RAK',
    'hurghada': 'HRG', 'sharm el sheikh': 'SSH', 'malaga': 'AGP', 'faro': 'FAO', 'algarve': 'FAO',
    # noms anglais des grandes destinations dont le nom français diffère (le référentiel est en français)
    'london': 'LON', 'lisbon': 'LIS', 'athens': 'ATH', 'brussels': 'BRU', 'barcelona': 'BCN', 'frankfurt': 'FRA', 'manila': 'MNL',
    'rio de janeiro': 'GIG', 'cairo': 'CAI', 'marrakesh': 'RAK', 'mumbai': 'BOM', 'new delhi': 'DEL', 'delhi': 'DEL', 'johannesburg': 'JNB',
    'cape town': 'CPT', 'mauritius': 'MRU', 'tahiti': 'PPT', 'bali': 'DPS', 'phuket': 'HKT', 'ho chi minh city': 'SGN', 'sao paulo': 'SAO',
}
ORIGINES = {'montreal', 'canada', 'quebec', 'toronto', 'ottawa', 'yul', 'yyz', 'yow', 'yqb'}


def norm(s):
    s = unicodedata.normalize('NFKD', str(s or '').lower())
    s = ''.join(c for c in s if not unicodedata.combining(c))
    return ' ' + re.sub(r'[^a-z0-9]+', ' ', s).strip() + ' '


def index_noms(cities, codes):
    """{nom normalisé: [codes]} : noms de villes du référentiel (pour les codes voulus) + noms usuels en anglais et en français."""
    noms = {k: v.split() for k, v in ALIAS.items()}
    for c in codes:
        v = cities.get(c)
        if v and v[0]:
            k = norm(v[0]).strip()
            if k and k not in ORIGINES and k not in noms:
                noms[k] = [c]
    return noms


def prix_titre(titre):
    """Plus bas prix en dollars (80 à 5 000) écrit dans un titre ; None si une autre devise est nommée."""
    t = str(titre or '')
    if re.search(r'USD|US\$|€|£|\bEUR\b|\bGBP\b', t):
        return None
    v = []
    for m in re.finditer(r'(?<!\d)(\d{1,4}(?:[ \u00a0\u202f,.]\d{3})?)\s*\$|\$\s*(\d{1,4}(?:[,.]\d{3})?)', t):
        n = int(re.sub(r'\D', '', m.group(1) or m.group(2)))
        if 80 <= n <= 5000:
            v.append(n)
    return min(v) if v else None


def indice(titre, noms):
    """(codes de la destination, prix) lus dans le titre d'une annonce. La destination est le premier nom connu APRÈS « Montréal » ;
    une annonce dont le seul nom connu précède « Montréal » (« Paris à Montréal ») est un vol à destination de Montréal : ignorée,
    sauf tournure « Cancún depuis Montréal »."""
    t = norm(titre)
    trouves = []
    for nom, codes in noms.items():
        if nom in ORIGINES:
            continue
        i = t.find(' ' + nom + ' ')
        if i >= 0:
            trouves.append((i, -len(nom), codes))
    if not trouves:
        return [], prix_titre(titre)
    o = min([i for i in (t.find(' montreal '), t.find(' yul ')) if i >= 0] or [-1])
    if o < 0:
        return sorted(trouves)[0][2], prix_titre(titre)
    apres = [x for x in trouves if x[0] > o]
    if apres:
        return sorted(apres)[0][2], prix_titre(titre)
    if re.search(r' (depuis|from|ex) montreal ', t):
        return sorted(trouves)[0][2], prix_titre(titre)
    return [], prix_titre(titre)


def veille(signaux, noms, now, jours=14):
    """Annonces « deal » des publicateurs (signals.json) des `jours` derniers jours dont on lit la destination. Liste compacte."""
    cut = (now - H(days=jours)).isoformat()
    out = []
    for x in signaux:
        if x.get('kind') != 'deal' or (x.get('t') or '') < cut:
            continue
        codes, prix = indice(x.get('title'), noms)
        if codes:
            out.append({'t': x['t'], 'src': x.get('source'), 'titre': x.get('title'), 'lien': x.get('link'), 'codes': codes, 'prix': prix,
                        'as': bool(re.search(r'one[- ]?way|aller[- ]simple', str(x.get('title') or ''), re.I))})
    return out


def indices(vl, now, jours=7):
    """{code: annonce la plus récente} pour les annonces des `jours` derniers jours."""
    cut = (now - H(days=jours)).isoformat()
    out = {}
    for x in sorted(vl or [], key=lambda x: x.get('t') or ''):
        if (x.get('t') or '') >= cut:
            for c in x.get('codes') or []:
                out[c] = x
    return out


def plafond_jour(ins, now, total=235):
    """Plafond de recherches SerpApi pour AUJOURD'HUI (billets + Explorer ensemble) : ce qui reste du forfait du mois au matin, réparti sur les
    jours restants (aujourd'hui compris), arrondi vers le haut, au moins 1, jamais au-delà de 250 par mois. `ins` = insights.json
    (`used` : recherches du mois ; `used_day` : billets du jour ; `ex.n` : Explorer du jour). Retourne (plafond, déjà faites aujourd'hui).
    Sans cela, un rythme de 12 par jour épuise le mois vers le 27 et laisse les Fêtes sans vérification en direct."""
    jour = now.strftime('%Y-%m-%d')
    ex = ins.get('ex') or {}
    fait = (ins.get('used_day', 0) if ins.get('day') == jour else 0) + (ex.get('n', 0) if ex.get('day') == jour else 0)
    matin = max(0, ins.get('used', 0) - fait)
    jours = calendar.monthrange(now.year, now.month)[1] - now.day + 1
    return max(1, math.ceil((min(total, 250) - matin) / jours)), fait
