"""Test hors ligne de scripts/fetes.py (recherche ponctuelle des Fêtes) : faux gfdirect, aucun appel réseau.

Garde-fou vérifié : une page arrivée sans résultats calculés (None, même après la nouvelle demande) n'est JAMAIS notée
« aucun résultat » ; seule la réponse explicite [] de Google l'est. Un refus arrête la tranche et reste noté.
Lancement : python scripts/test_fetes.py (code de sortie 1 au moindre échec ; appelé par smoke_test.py).
"""
import json, os, runpy, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
time.sleep = lambda s: None

fake = types.ModuleType('gfdirect')


class Refused(Exception):
    pass


fake.Refused = Refused
VOL = {'prix': 612.0, 'cies': ['Air Transat'], 'escales': 0, 'via': [], 'duree_min': 480}


def lancer(reponses):
    """reponses : liste de valeurs rendues tour à tour par search() (une exception de classe Refused est levée)."""
    seq = iter(reponses)

    def search(legs, **kw):
        v = next(seq)
        if isinstance(v, Exception):
            raise v
        return v

    fake.search = search
    sys.modules['gfdirect'] = fake
    d = tempfile.mkdtemp()
    plan = [{'o': 'YUL', 'd': x, 'dep': '2026-12-24', 'ret': '2027-01-02', 'n': 9, 'cache': None} for x in ('LIS', 'MAD', 'CUN', 'PUJ')]
    json.dump(plan, open(os.path.join(d, 'fetes_plan.json'), 'w'))
    old = os.getcwd(), sys.argv[:]
    os.chdir(d)
    sys.argv = ['fetes.py', '0', '1']
    try:
        runpy.run_path(os.path.join(ROOT, 'scripts', 'fetes.py'), run_name='__main__')
        return json.load(open('fetes_0.json'))
    finally:
        os.chdir(old[0])
        sys.argv = old[1]


ok = True


def verif(nom, cond):
    global ok
    print(('OK ' if cond else 'ÉCHEC ') + nom)
    ok &= bool(cond)


# LIS : prix ; MAD : aucun résultat explicite ; CUN : page vide deux fois (nouvelle demande comprise) ; PUJ : page vide puis prix
r = lancer([[VOL], [], None, None, None, [VOL]])
lec = {i['d']: i['lecture'] for i in r['items']}
verif('prix lu', lec.get('LIS') == 'prix')
verif('[] explicite = aucun résultat', lec.get('MAD') == 'aucun résultat')
verif('page vide deux fois ≠ aucun vol', lec.get('CUN') == 'page vide, non lue')
verif('page vide puis prix = prix', lec.get('PUJ') == 'prix')
verif('compteurs', r['faits'] == 4 and r['vides'] == 2 and r['non_lues'] == 1 and r['refus'] is None)
verif('fiche sans prix : pas de champ gf', all('gf' not in i for i in r['items'] if i['lecture'] != 'prix'))

# refus au deuxième essai : la tranche s'arrête, le refus est noté, la première fiche est gardée
r = lancer([[VOL], Refused('HTTP 429')])
verif('refus : arrêt et trace', r['refus'] == 'HTTP 429' and r['faits'] == 1)
sys.exit(0 if ok else 1)
