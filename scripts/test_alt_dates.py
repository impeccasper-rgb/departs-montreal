"""Test du calendrier des prix : build_auto.alt_dates() (autres dates du cache pour la même route). Hors ligne, dates de 2099.

Cas : les autres dates de la même route ressortent, une par date de départ, les moins chères d'abord, au plus 4 ; la date de l'offre elle-même et
celles déjà publiées comme offres sont écartées ; une autre route, un séjour hors 2 à 60 nuits, un départ dans moins de 3 jours et un prix
absent ou > 6000 $ sont ignorés ; seules les offres « marché » (id tp-, aller-retour) en reçoivent ; aucun prix n'est modifié.
Lancement : python scripts/test_alt_dates.py (code de sortie 1 au moindre échec ; appelé par smoke_test.py).
"""
import os, sys, tempfile, datetime

os.environ['DATA_DIR'] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_auto as BA

NOW = datetime.datetime(2099, 11, 20, 12, 0, tzinfo=datetime.timezone.utc)
BA.NOW, BA.TODAY = NOW, NOW.date()
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


def it(route, dep, ret, p):
    return {'route': route, 'depart': dep, 'retour': ret, 'price_cad': p}


def deal(i, dest, ds, de, p, tier='marche', tt='aller-retour'):
    return {'id': i, 'origin': 'YUL', 'destination': dest, 'date_start': ds, 'date_end': de, 'price_cad': p, 'confidence_tier': tier, 'trip_type': tt}


offre = deal('tp-yul-lis-a', 'LIS', '2099-12-22', '2100-01-02', 700)
publie = deal('tp-yul-lis-b', 'LIS', '2100-01-20', '2100-01-30', 650)
ailleurs = deal('tp-yul-cun-a', 'CUN', '2099-12-22', '2100-01-02', 500)
live = deal('ex-yul-lis-c', 'LIS', '2100-02-01', '2100-02-10', 620, tier='metamoteur-live')
simple = deal('tp-yul-lis-d', 'LIS', '2099-12-23', '2099-12-23', 300, tt='aller simple')
items = [
    it('YUL-LIS', '2099-12-22', '2100-01-02', 700),   # la date de l'offre elle-même
    it('YUL-LIS', '2099-12-22', '2100-01-02', 690),   # même date, un autre prix du cache : toujours écartée
    it('YUL-LIS', '2100-01-20', '2100-01-30', 650),   # déjà publiée comme offre
    it('YUL-LIS', '2100-01-06', '2100-01-16', 610),
    it('YUL-LIS', '2100-01-06', '2100-01-20', 640),   # même départ que la précédente : une seule par date de départ
    it('YUL-LIS', '2100-02-03', '2100-02-12', 580),
    it('YUL-LIS', '2100-03-03', '2100-03-12', 590),
    it('YUL-LIS', '2100-03-10', '2100-03-19', 600),
    it('YUL-LIS', '2100-04-10', '2100-04-19', 605),   # 5e date : coupée (4 au plus)
    it('YUL-LIS', '2100-05-01', '2100-05-02', 400),   # séjour d'une nuit : ignoré
    it('YUL-LIS', '2099-11-21', '2099-12-01', 300),   # départ dans moins de 3 jours : ignoré
    it('YUL-LIS', '2100-06-01', '2100-06-10', None),  # prix absent : ignoré
    it('YUL-LIS', '2100-06-02', '2100-06-11', 7000),  # prix > 6000 $ : ignoré
    it('YUL-CUN', '2100-01-06', '2100-01-16', 300),   # une autre route
    {'route': 'YUL-LIS', 'depart': 'pas une date', 'retour': 'x', 'price_cad': 100},
]
avant = [dict(d) for d in (offre, publie, ailleurs, live, simple)]
a = BA.alt_dates([offre, publie, ailleurs, live, simple], items)
l = a.get('tp-yul-lis-a', [])
check('la même route : 4 autres dates, une par départ, les moins chères d\'abord', [x['p'] for x in l] == [580, 590, 600, 605], l)
check('forme {ds, de, p} seulement', all(set(x) == {'ds', 'de', 'p'} for x in l), l)
check('la date de l\'offre et celle déjà publiée sont écartées', all(x['ds'] not in ('2099-12-22', '2100-01-20') for x in l), l)
g = [x for x in BA.alt_dates([offre, publie, ailleurs, live, simple], items, k=10).get('tp-yul-lis-b', []) if x['ds'] == '2100-01-06']
check('une seule date par jour de départ (la moins chère : 610, pas 640)', len(g) == 1 and g[0]['p'] == 610, g)
check('une autre route reçoit ses propres dates', a.get('tp-yul-cun-a') == [{'ds': '2100-01-06', 'de': '2100-01-16', 'p': 300}], a.get('tp-yul-cun-a'))
check('aucune date ne vient d\'une autre route', all(x['p'] != 300 for x in l), l)
check('une offre vérifiée en direct n\'en reçoit pas', 'ex-yul-lis-c' not in a, a.keys())
check('un aller simple n\'en reçoit pas', 'tp-yul-lis-d' not in a, a.keys())
check('séjour d\'une nuit, départ imminent, prix absent ou trop haut : ignorés', all(x['p'] not in (400, 300, 100, 7000) for x in l + a.get('tp-yul-lis-b', [])), a)
check('aucun prix d\'offre modifié', [dict(d) for d in (offre, publie, ailleurs, live, simple)] == avant)
check('sans relevé, rien', BA.alt_dates([offre], []) == {})
# fraîcheur : un billet du cache relevé il y a plus de 7 jours n'est pas montré ; la date du relevé (found) est gardée dans f quand elle est lue
yyz = deal('tp-yul-yyz-a', 'YYZ', '2099-12-22', '2100-01-02', 400)
fr = [
    dict(it('YUL-YYZ', '2100-03-01', '2100-03-08', 200), found='2099-11-18'),   # 2 jours : gardé, avec f
    dict(it('YUL-YYZ', '2100-03-05', '2100-03-12', 150), found='2099-11-05'),   # 15 jours : écarté
    dict(it('YUL-YYZ', '2100-03-09', '2100-03-16', 170), found='2099-11-13'),   # 7 jours pile : gardé
    it('YUL-YYZ', '2100-03-15', '2100-03-22', 250),                             # date de relevé inconnue : gardé, sans f
    dict(it('YUL-YYZ', '2100-03-20', '2100-03-27', 260), found='pas une date'), # date illisible : gardé, sans f
]
b = BA.alt_dates([yyz], fr).get('tp-yul-yyz-a', [])
check('billet de plus de 7 jours écarté', all(x['p'] != 150 for x in b), b)
check('7 jours pile gardé, avec sa date de relevé', {'ds': '2100-03-09', 'de': '2100-03-16', 'p': 170, 'f': '2099-11-13'} in b, b)
check('relevé récent : f = date du relevé', {'ds': '2100-03-01', 'de': '2100-03-08', 'p': 200, 'f': '2099-11-18'} in b, b)
check('date de relevé inconnue ou illisible : gardé, sans f', {'ds': '2100-03-15', 'de': '2100-03-22', 'p': 250} in b and {'ds': '2100-03-20', 'de': '2100-03-27', 'p': 260} in b, b)
check('triées par prix, 4 au plus', [x['p'] for x in b] == [170, 200, 250, 260], b)
sys.exit(0 if ok else 1)
