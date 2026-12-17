"""Test de l'historique par offre : la courbe `history` d'auto.json ne compare que des séjours de MÊME durée (± 1 nuit).

Cas (hors ligne, dates de 2099, dossier de données temporaire, build_auto.main() complet) : pour un départ le 22 déc., un séjour de 11 nuits
ne voit que les relevés de 10 à 12 nuits du même départ ; un séjour plus court (4 nuits) moins cher, un séjour plus long, un ancien relevé
sans date de retour et un autre jour de départ sont écartés. Aussi : `ajoute_releve` (pas de doublon, un ancien relevé reçoit son retour,
deux retours différents restent distincts) et `meme_sejour`.
Lancement : python scripts/test_historique.py (code de sortie 1 au moindre échec ; appelé par smoke_test.py).
"""
import os, sys, json, tempfile, datetime

DATA = tempfile.mkdtemp()
os.environ['DATA_DIR'] = DATA
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_auto as BA
import fenetres as F

NOW = datetime.datetime(2099, 11, 20, 12, 0, tzinfo=datetime.timezone.utc)
BA.NOW, BA.TODAY = NOW, NOW.date()
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


# --- ajoute_releve
lst = [['2099-11-11', 431, '2099-12-22']]                                   # ancien relevé, sans retour
check('doublon exact : rien d\'ajouté', F.ajoute_releve(lst, ['2099-11-11', 431, '2099-12-22']) is False and len(lst) == 1, lst)
check('l\'ancien relevé identique reçoit le retour (pas de doublon)', F.ajoute_releve(lst, ['2099-11-11', 431, '2099-12-22', '2100-01-02']) is False
      and lst == [['2099-11-11', 431, '2099-12-22', '2100-01-02']], lst)
check('même jour, prix et départ mais autre retour : un autre billet', F.ajoute_releve(lst, ['2099-11-11', 431, '2099-12-22', '2099-12-26']) is True and len(lst) == 2, lst)
check('même billet revu : toujours un seul relevé', F.ajoute_releve(lst, ['2099-11-11', 431, '2099-12-22', '2099-12-26']) is False and len(lst) == 2, lst)
l2 = []
F.ajoute_releve(l2, ['2099-11-12', 100, '2099-12-22'])
check('billet sans retour (aller simple) : relevé à 3 éléments', l2 == [['2099-11-12', 100, '2099-12-22']], l2)

# --- meme_sejour
e = ['2099-11-11', 431, '2099-12-22', '2100-01-02']                          # 11 nuits
check('même durée', F.meme_sejour(e, 11) is True)
check('± 1 nuit accepté', F.meme_sejour(e, 10) is True and F.meme_sejour(e, 12) is True)
check('± 2 nuits refusé', F.meme_sejour(e, 9) is False and F.meme_sejour(e, 13) is False)
check('sans date de retour : durée inconnue, refusé', F.meme_sejour(['2099-11-11', 431, '2099-12-22'], 11) is False)
check('date illisible : refusé', F.meme_sejour(['2099-11-11', 431, '2099-12-22', 'n/a'], 11) is False and F.meme_sejour(['j', 1, 'x', 'y'], 5) is False)

# --- build_auto.main() complet
def w(nom, obj):
    json.dump(obj, open(os.path.join(DATA, nom), 'w', encoding='utf-8'))


w('ref.json', {'updated': NOW.isoformat(), 'cities': {'CUN': ['Cancún', 'MX', 21.04, -86.87], 'YUL': ['Montréal', 'CA', 45.5, -73.6]},
               'countries': {'MX': 'Mexique', 'CA': 'Canada'}, 'airlines': {'AC': 'Air Canada'}})
w('tp_latest.json', {'updated': NOW.isoformat(), 'items': [
    {'route': 'YUL-CUN', 'month': '2099-12', 'price_cad': 409, 'depart': '2099-12-22', 'retour': '2100-01-02', 'airline': 'AC', 'stops': 0,
     'found': '2099-11-19', 'link': 'https://www.aviasales.com/search/YUL2212CUN0201'}]})
w('tp_history.json', {'YUL-CUN|2099-12': [
    ['2099-11-10', 217, '2099-12-22', '2099-12-26'],      # 4 nuits : autre séjour, écarté
    ['2099-11-11', 431, '2099-12-22', '2100-01-02'],      # 11 nuits : gardé
    ['2099-11-12', 420, '2099-12-22', '2100-01-01'],      # 10 nuits : gardé (± 1)
    ['2099-11-13', 206, '2099-12-22'],                    # ancien relevé sans retour : écarté
    ['2099-11-14', 300, '2099-12-22', '2100-01-20'],      # 29 nuits : écarté
    ['2099-11-15', 450, '2099-12-23', '2100-01-03'],      # autre jour de départ : écarté
]})
BA.INS = {}
BA.main()
auto = json.load(open(os.path.join(DATA, 'auto.json'), encoding='utf-8'))
cun = [d for d in auto['deals'] if d.get('destination') == 'CUN' and d.get('date_start') == '2099-12-22']
check('l\'offre Cancún du 22 déc. est publiée', len(cun) == 1, [d.get('id') for d in auto['deals']])
if cun:
    h = cun[0].get('history')
    check('courbe : seulement les séjours de 10 à 12 nuits du même départ', h == [{'t': '2099-11-11T12:00:00Z', 'p': 431}, {'t': '2099-11-12T12:00:00Z', 'p': 420}], h)
    check('le prix affiché n\'est pas modifié', cun[0]['price_cad'] == 409, cun[0]['price_cad'])
sys.exit(0 if ok else 1)
