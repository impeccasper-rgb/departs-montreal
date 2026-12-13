"""Hors ligne : échantillon brut des heures de segment (gfdirect.echantillon, fetch_signals.noter_echantillon). Sort 0 si tout passe."""
import json, os, sys, tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ['DATA_DIR'] = tempfile.mkdtemp()
os.environ['TRAVELPAYOUTS_TOKEN'] = 'essai'
import gfdirect
import fetch_signals as f

ok = True


def check(nom, cond):
    global ok
    print(('OK    ' if cond else 'ÉCHEC ') + nom)
    ok &= bool(cond)


def seg(dep, arr, h=(1, 20)):
    s = [None] * 22
    s[6], s[8], s[10], s[20], s[21] = arr, [14, 5], list(h), [2026, 12, 20], [2026, 12, 21]
    return s


def vol(prix, segs):
    return [['x', ['AC'], segs], [[None, prix]]]


p = [None, None, [[vol(900, [seg('YUL', 'LIS')]), vol(950, [seg('YUL', 'MAD'), seg('MAD', 'LIS', (23, 5))])]], None]
e = gfdirect.echantillon(p)
check('échantillon : prix, compagnies et cases brutes de chaque segment', e and e[0]['prix'] == 900 and e[0]['cies'] == ['AC'] and e[0]['segs'] == [['LIS', [14, 5], [1, 20], [2026, 12, 20], [2026, 12, 21]]])
check('échantillon : un vol à deux segments garde les deux', e and len(e[1]['segs']) == 2 and e[1]['segs'][1][2] == [23, 5])
check('échantillon : 3 vols au plus par bloc', len(gfdirect.echantillon([None, None, [[vol(i, [seg('A', 'B')]) for i in range(9)]], None])) == 3)
check('échantillon : rien de lisible = None', gfdirect.echantillon([None, None, None, None]) is None and gfdirect.echantillon([None, None, [[]], None]) is None)
check('échantillon : trop gros = None', gfdirect.echantillon([None, None, [[vol(1, [seg('A', 'B')] * 400)]], None]) is None)

# noter_echantillon : trois échantillons au plus, rien quand il n'y en a pas, jamais d'exception
legs = [('2026-12-20', 'YUL', 'LIS')]
gfdirect.DERNIER_ECHANTILLON = None
f.noter_echantillon(legs)
check('noter : aucun échantillon = aucun fichier', not os.path.exists(os.path.join(f.DATA, 'gf_echantillon.json')))
for i in range(5):
    gfdirect.DERNIER_ECHANTILLON = e
    f.noter_echantillon(legs)
d = json.load(open(os.path.join(f.DATA, 'gf_echantillon.json')))
check('noter : 3 échantillons au plus, puis plus rien', len(d['echantillons']) == 3 and d['echantillons'][0]['trajet'] == ['2026-12-20:YUL-LIS'] and d['echantillons'][0]['vols'] == e)
open(os.path.join(f.DATA, 'gf_echantillon.json'), 'w').write('pas du json')
gfdirect.DERNIER_ECHANTILLON = e
try:
    f.noter_echantillon(legs)
    check('noter : fichier abîmé relu sans erreur (on repart de zéro)', json.load(open(os.path.join(f.DATA, 'gf_echantillon.json')))['echantillons'][0]['vols'] == e)
except Exception as ex:
    check('noter : fichier abîmé relu sans erreur ' + repr(ex), False)
sys.exit(0 if ok else 1)
