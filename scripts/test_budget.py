"""Test du plafond du jour du forfait SerpApi : balayage.plafond_jour() répartit ce qui reste du mois sur les jours restants.

Cas (hors ligne, faux insights.json) : 17 déc. avec 132 recherches au matin → au plus 7 ; 30 déc. avec 232 → au moins 1 ; jamais plus que le
forfait ; billets et Explorer du jour comptés ensemble ; le matin est reconstitué (used − faites aujourd'hui) ; mois neuf → 8 ; compteurs d'un
autre jour ignorés. Vérifie aussi que fetch_signals applique le plafond aux deux budgets (billets et Explorer).
Lancement : python scripts/test_budget.py (code de sortie 1 au moindre échec ; appelé par smoke_test.py).
"""
import os, sys, datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import balayage as B

ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


def t(j, m=12, h=1):
    return datetime.datetime(2026, m, j, h, tzinfo=datetime.timezone.utc)


p, f = B.plafond_jour({'used': 132, 'day': '2026-12-16', 'used_day': 0}, t(17))
check('17 déc., 132 utilisées au matin : (235 − 132) / 15 jours → 7 par jour', (p, f) == (7, 0), (p, f))
p, f = B.plafond_jour({'used': 232, 'day': '2026-12-30', 'used_day': 0}, t(30))
check('30 déc., 232 utilisées : 3 restantes sur 2 jours → 2, au moins 1', (p, f) == (2, 0), (p, f))
p, f = B.plafond_jour({'used': 235, 'day': '2026-12-31', 'used_day': 0}, t(31))
check('forfait épuisé : au moins 1 (la limite mensuelle `235 − used` arrête les appels)', p == 1, p)
check('jamais plus que le forfait de 235 : plafond du jour ≤ 235', B.plafond_jour({'used': 0}, t(31))[0] <= 235)
p, f = B.plafond_jour({'used': 0}, t(1))
check('mois neuf (1er déc.) : 235 / 31 jours → 8', p == 8, p)
ins = {'used': 138, 'day': '2026-12-17', 'used_day': 4, 'ex': {'day': '2026-12-17', 'n': 2}}
p, f = B.plafond_jour(ins, t(17, h=15))
check('billets (4) et Explorer (2) du jour comptés ensemble, matin = 138 − 6 = 132 → plafond 7, 6 faites', (p, f) == (7, 6), (p, f))
ins = {'used': 132, 'day': '2026-12-16', 'used_day': 5, 'ex': {'day': '2026-12-16', 'n': 3}}
p, f = B.plafond_jour(ins, t(17))
check('compteurs d\'un autre jour ignorés (nouveau jour : 0 faite, matin = 132)', (p, f) == (7, 0), (p, f))
p, f = B.plafond_jour({'used': 100, 'day': '2026-02-27', 'used_day': 0}, datetime.datetime(2026, 2, 27, 1, tzinfo=datetime.timezone.utc))
check('février (28 jours) : 2 jours restants, 135 à répartir → 68', p == 68, p)
# le plafond est bien appliqué par fetch_signals aux deux budgets
src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fetch_signals.py'), encoding='utf-8').read()
check('fetch_signals : plafond du jour appliqué aux billets ET à l\'Explorer', src.count('B.plafond_jour(ins, NOW)') == 2 and src.count('plafond - fait)') == 2, src.count('B.plafond_jour'))
sys.exit(0 if ok else 1)
