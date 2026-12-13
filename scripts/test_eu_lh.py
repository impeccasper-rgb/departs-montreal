"""Hors ligne : long-courrier au départ de l'Europe (fetch_signals.eu_lh_pairs, eu_lh_rows, eu_longhaul et europe()). Sort 0 si tout passe."""
import datetime, json, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ['DATA_DIR'] = tempfile.mkdtemp()
os.environ['TRAVELPAYOUTS_TOKEN'] = 'essai'
import fetch_signals as f

f.time.sleep = lambda s: None
ok = True


def check(nom, cond):
    global ok
    print(('OK    ' if cond else 'ÉCHEC ') + nom)
    ok &= bool(cond)


def jour(n):
    return (f.NOW + datetime.timedelta(days=n)).strftime('%Y-%m-%d')


# 1. rotation : jamais lues d'abord, destinations citées d'abord, une ville par destination en bloc, aucune paire d'une ville avec elle-même
tous = f.eu_lh_pairs({}, 10 ** 6)
check('rotation : toutes les paires, sans doublon, sans ville = destination', len(tous) == len(set(tous)) == len(f.EU_LH_ORIGINS) * len(f.EU_LH_DESTS) and all(o != d for o, d in tous))
check('rotation : REP (refusé en HTTP 400 à deux relevés) hors de la rotation, KTI/SGN et le reste du long-courrier gardés', 'REP' not in f.EU_LH_DESTS and not any(d == 'REP' for o, d in tous) and 'REP' in f.LONGHAUL and 'SGN' in f.EU_LH_DESTS and 'BKK' in f.EU_LH_DESTS)
check('rotation : DXB (citée) en tête, toutes les villes ensemble', [d for o, d in f.eu_lh_pairs({}, 5)] == ['DXB'] * 5 and {o for o, d in f.eu_lh_pairs({}, 5)} == set(f.EU_LH_ORIGINS))
check('rotation : une paire déjà lue passe après celles jamais lues, la plus ancienne avant la plus récente',
      ('PAR', 'DXB') not in f.eu_lh_pairs({'PAR-DXB': '2026-12-09T00:00'}, 60) and f.eu_lh_pairs({'PAR-DXB': 'b', 'LON-DXB': 'a'}, 10 ** 6)[-2:] == [('LON', 'DXB'), ('PAR', 'DXB')])

# 2. lignes : un prix par mois (le moins cher), départs passés ou prix invalides écartés, 2 mois les moins chers, lien et date de vue
t = jour(0)
rows = [{'price': 700, 'departure_at': jour(-3) + 'T10:00:00+01:00'},
        {'price': 650, 'departure_at': jour(40) + 'T10:00:00+01:00', 'airline': 'TG', 'transfers': 1},
        {'price': 600, 'departure_at': jour(40) + 'T18:00:00+01:00', 'airline': 'EK', 'transfers': 1, 'duration_to': 900,
         'link': '/search/PAR2001BKK1?search_date=09122026&marker=x'},
        {'price': 800, 'departure_at': jour(75) + 'T10:00:00+01:00'}, {'price': 500, 'departure_at': jour(110) + 'T10:00:00+01:00'},
        {'price': 0, 'departure_at': jour(120)}, {'price': None, 'departure_at': jour(121)}, {'price': '99', 'departure_at': jour(122)}, {'departure_at': jour(123)}]
r = f.eu_lh_rows(rows, 'PAR', 'BKK', t)
check('lignes : 2 mois les moins chers, un prix par mois, dans l\'ordre des prix', [x['p'] for x in r] == [500, 600] and r[1]['m'] == jour(40)[:7])
check('lignes : la compagnie, la durée, le lien Aviasales sans paramètres et la date de vue viennent du billet le moins cher',
      r[1]['al'] == 'EK' and r[1]['du'] == 900 and r[1]['l'] == 'https://www.aviasales.com/search/PAR2001BKK1' and r[1]['f'] == '2026-12-09' and r[0]['l'] is None)
check('lignes : rien de valide donne une liste vide', f.eu_lh_rows([{'price': 5, 'departure_at': jour(-1)}, {}], 'PAR', 'BKK', t) == [])

# 3. eu_longhaul : état écrit, paire en échec relue en premier, pas de répétition des paires lues, trois échecs d'affilée = arrêt, péremption
appels = []


def faux(o, d):
    appels.append((o, d))
    if (o, d) == ('PAR', 'MNL'):
        raise RuntimeError('panne')
    return rows if (o, d) == ('PAR', 'DXB') else []


it, n, e = f.eu_longhaul('essai', 6, faux)
st = json.load(open(os.path.join(f.DATA, 'eu_lh.json')))
check('passage 1 : 5 lectures, 1 échec, 2 lignes pour PAR-DXB', (n, e) == (5, 1) and sorted(it) == sorted(f'PAR-DXB|{x["m"]}' for x in r) and len(st['seen']) == 5 and 'PAR-MNL' not in st['seen'])
appels.clear()
f.eu_longhaul('essai', 6, faux)
check('passage 2 : la paire en échec est relue en premier, aucune paire déjà lue ne l\'est', appels[0] == ('PAR', 'MNL') and not ({'PAR-DXB', 'LON-DXB', 'AMS-DXB', 'FRA-DXB', 'MAD-DXB'} & {f'{o}-{d}' for o, d in appels}))
av = open(os.path.join(f.DATA, 'eu_lh.json')).read()
appels.clear()


def panne(o, d):
    appels.append((o, d))
    raise RuntimeError('quota')


it2, n2, e2 = f.eu_longhaul('essai', 60, panne)
check('trois échecs d\'affilée : arrêt après 3 essais, état inchangé, lignes déjà lues conservées', len(appels) == 3 and (n2, e2) == (0, 3) and open(os.path.join(f.DATA, 'eu_lh.json')).read() == av and len(it2) == 2)
# 3 bis. une destination refusée en permanence (jamais lue, donc toujours en tête de rotation) ne bloque pas le reste (constat du 13 déc. : REP, 3 échecs par passage, plus aucune lecture depuis le 10 déc.)
json.dump({'seen': {}, 'items': {}}, open(os.path.join(f.DATA, 'eu_lh.json'), 'w'))
appels.clear()


def refus_dest(o, d):
    appels.append((o, d))
    if d == 'DXB':
        raise RuntimeError('refus')
    return []


_, n4, e4 = f.eu_longhaul('essai', 12, refus_dest)
check('destination refusée : une seule tentative (pas une par ville), les destinations suivantes sont lues', e4 == 1 and n4 >= 5 and sum(1 for o, d in appels if d == 'DXB') == 1)
appels.clear()
_, n5, e5 = f.eu_longhaul('essai', 60, panne)
check('trois destinations différentes en échec : arrêt (quota, panne)', len(appels) == 3 and len({d for o, d in appels}) == 3 and (n5, e5) == (0, 3))
vieux = (f.NOW - datetime.timedelta(hours=f.EU_LH_KEEP_H + 1)).isoformat()
json.dump({'seen': {'PAR-DXB': vieux, 'LON-DXB': f.NOW.isoformat(), 'MAD-DXB': f.NOW.isoformat()},
           'items': {'PAR-DXB|x': {'ds': jour(30), 'p': 1}, 'LON-DXB|y': {'ds': jour(30), 'p': 2}, 'MAD-DXB|z': {'ds': jour(-1), 'p': 3}}}, open(os.path.join(f.DATA, 'eu_lh.json'), 'w'))
it3, n3, e3 = f.eu_longhaul('essai', 0, faux)
check('péremption : une paire non relue depuis 72 h et un départ passé sortent, le reste reste', sorted(it3) == ['LON-DXB|y'])

# 4. europe() : le long-courrier rejoint le relevé, un prix plus bas remplace celui du mois, un mois sans prix de marché apparaît, nom du compteur
f.DATA = tempfile.mkdtemp()
mois = lambda n: jour(n)[:7]


def faux_get(url, timeout=30):
    q = {k: v[0] for k, v in __import__('urllib.parse').parse.parse_qs(__import__('urllib.parse').parse.urlparse(url).query).items()}
    o, d = q.get('origin'), q.get('destination')
    if d:
        if (o, d) == ('PAR', 'BKK'):
            data = [{'price': 520, 'departure_at': jour(30) + 'T08:00:00+01:00', 'airline': 'TG', 'transfers': 1},
                    {'price': 560, 'departure_at': jour(200) + 'T08:00:00+01:00', 'airline': 'TG', 'transfers': 1}]
        else:
            data = []
    else:
        m = q['departure_at']
        data = [{'destination': 'BKK', 'price': 900, 'departure_at': m + '-15T08:00:00+01:00', 'airline': 'AF', 'transfers': 1},
                {'destination': 'BCN', 'price': 40, 'departure_at': m + '-16T08:00:00+01:00', 'airline': 'FR', 'transfers': 0}] if o == 'PAR' else []
    return json.dumps({'data': data}).encode()


f.get = faux_get
res = f.europe()
eu = json.load(open(os.path.join(f.DATA, 'europe.json')))
cle = {f"{x['o']}-{x['d']}|{x['m']}": x for x in eu['items']}
check('europe() : le relevé annonce le long-courrier', 'long-courrier' in res and 'dont 2 routes long-courrier' in res)
check('europe() : le prix long-courrier plus bas remplace celui du mois (520 au lieu de 900)', cle.get('PAR-BKK|' + mois(30), {}).get('p') == 520 and cle['PAR-BKK|' + mois(30)]['al'] == 'TG')
check('europe() : un mois hors du relevé mensuel apparaît (560), le court-courrier reste (40)', cle.get('PAR-BKK|' + mois(200), {}).get('p') == 560 and cle.get('PAR-BCN|' + mois(0), {}).get('p') == 40)
check('europe() : une ligne par route et par mois', len(cle) == len(eu['items']))

# 5. motif de l'échec (constat du 13 déc. : REP échouait à chaque passage sans qu'on sache pourquoi) : code HTTP, réponse non JSON, délai, type ; jamais le texte de l'erreur
import urllib.error
http400 = lambda: urllib.error.HTTPError('https://api.travelpayouts.com/x?token=SECRET', 400, 'Bad Request', {}, None)
check('motif_erreur : HTTP 400, réponse non JSON, délai dépassé, réseau, autre type ; jamais le texte (jeton)',
      f.motif_erreur(http400()) == 'HTTP 400' and f.motif_erreur(json.JSONDecodeError('x', 'y', 0)) == 'réponse non JSON' and f.motif_erreur(TimeoutError('t')) == 'délai dépassé'
      and f.motif_erreur(urllib.error.URLError(ConnectionResetError('r'))) == 'réseau : ConnectionResetError' and f.motif_erreur(RuntimeError('token=SECRET')) == 'RuntimeError')
json.dump({'seen': {}, 'items': {}}, open(os.path.join(f.DATA, 'eu_lh.json'), 'w'))
appels.clear()


def refus_400(o, d):
    appels.append((o, d))
    if d == f.EU_LH_DESTS[0]:
        raise http400()
    return []


mot = []
_, n6, e6 = f.eu_longhaul('essai', 12, refus_400, mot)
check('eu_longhaul : la première erreur de la destination en échec est gardée (une seule fois, sans le jeton) et la rotation continue',
      mot == [f'{appels[0][0]}-{f.EU_LH_DESTS[0]} : HTTP 400'] and e6 == 1 and n6 >= 5 and 'SECRET' not in ' '.join(mot))
check('eu_longhaul sans liste de motifs : comportement inchangé', f.eu_longhaul('essai', 0, refus_400)[1:] == (0, 0))

# 5 bis. europe() : le motif apparaît dans la chaîne rendue (runs_log.json, champ « europe »)
f.DATA = tempfile.mkdtemp()


def get_400(url, timeout=30):
    if 'destination=BKK' in url:
        raise http400()
    return faux_get(url, timeout)


f.get = get_400
res2 = f.europe()
check('europe() : une destination en échec nomme son motif dans le relevé (« BKK : HTTP 400 »), sans jeton', 'lecture(s) long-courrier en échec (' in res2 and 'BKK : HTTP 400' in res2 and 'essai' not in res2 and 'token' not in res2)
f.get = faux_get
sys.exit(0 if ok else 1)
