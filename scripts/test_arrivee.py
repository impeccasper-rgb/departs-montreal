"""Hors ligne : heure d'arrivée locale lue sur Google Flights (gfdirect.arrivee, fetch_signals.arr_champ, build_auto.sonde_deals -> arr_loc).
Les segments viennent de l'échantillon RÉEL du 13 déc. 2026 (YUL-LIS du 25 janvier 2027). Sort 0 si tout passe."""
import datetime, json, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ['DATA_DIR'] = tempfile.mkdtemp()
os.environ['TRAVELPAYOUTS_TOKEN'] = 'essai'
import gfdirect
import fetch_signals as f
import build_auto as BA

ok = True


def check(nom, cond):
    global ok
    print(('OK    ' if cond else 'ÉCHEC ') + nom)
    ok &= bool(cond)


def seg(arr, dep, ar, d1, d2):
    s = [None] * 22
    s[6], s[8], s[10], s[20], s[21] = arr, dep, ar, d1, d2
    return s


J25, J26 = [2027, 1, 25], [2027, 1, 26]
TS = [seg('LIS', [20, 15], [7, 45], J25, J26)]
AC = [seg('LIS', [21, 40], [9, 20], J25, J26)]
BRU = [seg('BRU', [18, 50], [7, 50], J25, J26), seg('LIS', [10, 50], [12, 45], J26, J26)]
check('arrivée : vol direct Air Transat 20 h 15 -> 07:45 le lendemain', gfdirect.arrivee(TS) == '07:45')
check('arrivée : vol direct Air Canada -> 09:20', gfdirect.arrivee(AC) == '09:20')
check('arrivée : via Bruxelles = heure du DERNIER segment (12:45), pas de la première escale', gfdirect.arrivee(BRU) == '12:45')

# confirmation de l'interprétation : durées de bloc plausibles une fois le décalage horaire (janvier : Montréal -5, Lisbonne 0, Bruxelles +1) appliqué
FUSEAU = {'YUL': -5, 'LIS': 0, 'BRU': 1}


def bloc(origine, s):
    d0 = datetime.datetime(*s[20], *s[8]) - datetime.timedelta(hours=FUSEAU[origine])
    d1 = datetime.datetime(*s[21], *s[10]) - datetime.timedelta(hours=FUSEAU[s[6]])
    return int((d1 - d0).total_seconds() // 60)


b = [bloc('YUL', TS[0]), bloc('YUL', AC[0]), bloc('YUL', BRU[0]), bloc('BRU', BRU[1])]
check('interprétation : blocs de 6 h 30, 6 h 40, 7 h 00 et 2 h 55 (%s)' % b, b == [390, 400, 420, 175])
check('interprétation : escale de Bruxelles de 3 h dans le même fuseau', (datetime.datetime(*J26, *BRU[1][8]) - datetime.datetime(*J26, *BRU[0][10])).seconds == 3 * 3600)

check('arrivée de nuit : 1 h 20 -> 01:20', gfdirect.arrivee([seg('LIS', [20, 15], [1, 20], J25, J26)]) == '01:20')
mauvais = {
    'heure pile écrite autrement (minute absente)': [seg('LIS', [20, 15], [7], J25, J26)],
    'heure nulle (None)': [seg('LIS', [20, 15], [None, 5], J25, J26)],
    'heure 24': [seg('LIS', [20, 15], [24, 0], J25, J26)],
    'minute 60': [seg('LIS', [20, 15], [7, 60], J25, J26)],
    'booléens': [seg('LIS', [20, 15], [True, 5], J25, J26)],
    'texte': [seg('LIS', [20, 15], ['07', '45'], J25, J26)],
    'arrivée avant le départ': [seg('LIS', [20, 15], [7, 45], J26, J25)],
    'arrivée 3 jours après': [seg('LIS', [20, 15], [7, 45], J25, [2027, 1, 28])],
    'date impossible': [seg('LIS', [20, 15], [7, 45], J25, [2027, 2, 30])],
    'date absente': [seg('LIS', [20, 15], [7, 45], J25, None)],
    'segment trop court': [[None] * 8],
    'aucun segment': [],
    'pas une liste': None,
}
for nom, segs in mauvais.items():
    check('arrivée : %s -> None' % nom, gfdirect.arrivee(segs) is None)

check('arr_champ : heure valide gardée', f.arr_champ({'arr': '01:20'}) == {'arr': '01:20'})
check('arr_champ : absente, mal formée ou hors plage = rien', all(f.arr_champ(x) == {} for x in ({}, {'arr': None}, {'arr': '1:20'}, {'arr': '24:00'}, {'arr': '07:60'}, {'arr': 120}, None, 'x')))

# sondes.json -> offre : arr_loc seulement si l'heure est valide
T = BA.TODAY
vu = BA.NOW.isoformat()
deb, fin = (T + datetime.timedelta(days=40)).isoformat(), (T + datetime.timedelta(days=50)).isoformat()
base = {'destination': 'LIS', 'date_start': deb, 'date_end': fin, 'nights': 10, 'prix': 700, 'cie': 'Air Transat', 'escales': 0, 'via': [], 'duree_min': 390, 'vu': vu}
sd = {'items': [dict(base, id='s1', arr='01:20'), dict(base, id='s2', destination='OPO', arr='7:45'), dict(base, id='s3', destination='MAD')]}
json.dump(sd, open(os.path.join(BA.DATA, 'sondes.json'), 'w'))
C = {k: [n, 'PT' if k != 'MAD' else 'ES', 38.7, -9.1] for k, n in (('LIS', 'Lisbonne'), ('OPO', 'Porto'), ('MAD', 'Madrid'))}
res = {d['destination']: d for d in BA.sonde_deals(C, {'PT': 'Portugal', 'ES': 'Espagne'}, {}, set())}
check('offre : heure valide -> arr_loc', res.get('LIS', {}).get('arr_loc') == '01:20')
check('offre : heure mal formée ou absente -> pas d\'arr_loc', 'OPO' in res and 'arr_loc' not in res['OPO'] and 'MAD' in res and 'arr_loc' not in res['MAD'])
sys.exit(0 if ok else 1)
