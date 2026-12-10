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


APPELS = []


def lancer(reponses, pause=None):
    """reponses : liste de valeurs rendues tour à tour par search() (une exception de classe Refused est levée).
    pause : valeur de gfd.pause_until écrite dans insights_etat.json (copie de la branche etat) ; None = fichier absent."""
    seq = iter(reponses)
    del APPELS[:]

    def search(legs, **kw):
        APPELS.append(legs)
        v = next(seq)
        if isinstance(v, Exception):
            raise v
        return v

    fake.search = search
    sys.modules['gfdirect'] = fake
    d = tempfile.mkdtemp()
    plan = [{'o': 'YUL', 'd': x, 'dep': '2026-12-24', 'ret': '2027-01-02', 'n': 9, 'cache': None} for x in ('LIS', 'MAD', 'CUN', 'PUJ')]
    json.dump(plan, open(os.path.join(d, 'fetes_plan.json'), 'w'))
    if pause is not None:
        json.dump({'gfd': {'pause_until': pause, 'level': 20}}, open(os.path.join(d, 'insights_etat.json'), 'w'))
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

# pause Google du relevé régulier : en cours = aucune recherche ; échue ou fichier absent = recherches normales
import datetime
maintenant = datetime.datetime.now(datetime.timezone.utc)
futur, passe = (maintenant + datetime.timedelta(hours=5)).isoformat(), (maintenant - datetime.timedelta(hours=1)).isoformat()
r = lancer([[VOL]] * 4, pause=futur)
verif('pause en cours : 0 recherche', len(APPELS) == 0 and r['faits'] == 0 and r['pause'] == futur and r['items'] == [])
r = lancer([[VOL]] * 4, pause=passe)
verif('pause échue : recherches normales', len(APPELS) == 4 and r['faits'] == 4 and 'pause' not in r)
r = lancer([[VOL]] * 4)
verif('aucun fichier de pause : recherches normales', len(APPELS) == 4 and r['faits'] == 4)

# résumé et recopie d'un refus dans la pause du relevé régulier
mod = runpy.run_path(os.path.join(ROOT, 'scripts', 'fetes.py'), run_name='fetes_module')
d = tempfile.mkdtemp()
tr, et = os.path.join(d, 'tranches'), os.path.join(d, 'etat')
os.makedirs(tr), os.makedirs(et)
fiches = [dict(o='YUL', d=x, dep='2026-12-24', ret='2027-01-02', n=9, cache=None, t='2026-12-10T10:00+00:00', url='u', lecture='prix', gf=g, al='AC', st=0)
          for x, g in (('LIS', 612), ('MAD', 480), ('CUN', 700))]
json.dump({'shard': 0, 'candidats': 8, 'faits': 3, 'vides': 0, 'non_lues': 0, 'refus': None, 'items': fiches}, open(os.path.join(tr, 'fetes_0.json'), 'w'))
json.dump({'shard': 1, 'candidats': 8, 'faits': 1, 'vides': 1, 'non_lues': 1, 'refus': 'HTTP 429', 'items': [dict(fiches[0], d='PUJ', lecture='page vide, non lue')]}, open(os.path.join(tr, 'fetes_1.json'), 'w'))
json.dump({'gfd': {'level': 20, 'used_day': 6}}, open(os.path.join(et, 'insights.json'), 'w'))
res = mod['resume'](tr, et)
ins = json.load(open(os.path.join(et, 'insights.json')))['gfd']
verif('résumé : prix triés, sans fiche vide', [i['d'] for i in res['meilleurs']] == ['MAD', 'LIS', 'CUN'] and res['avec_prix'] == 3 and res['faits'] == 4)
verif('résumé : compteurs et refus', res['tranches_lues'] == 2 and res['non_lues'] == 1 and res['refus'] == ['HTTP 429'])
verif('résumé écrit sur la branche etat', json.load(open(os.path.join(et, 'fetes_resume.json')))['avec_prix'] == 3)
verif('refus recopié : pause 12 h', 11.9 < (datetime.datetime.fromisoformat(ins['pause_until']) - maintenant).total_seconds() / 3600 < 12.1)
verif('refus recopié : palier à 70 % et trace', ins['level'] == 14 and ins['refused_day'] is True and ins['refus'][0]['palier'] == 20 and ins['last_error'] == 'Fêtes : HTTP 429')
res = mod['resume'](tr, et)
ins2 = json.load(open(os.path.join(et, 'insights.json')))['gfd']
verif('pause déjà en cours : palier non rabaissé deux fois', ins2['level'] == 14 and ins2['pause_until'] == ins['pause_until'] and len(ins2['refus']) == 2)
os.remove(os.path.join(tr, 'fetes_1.json'))
json.dump({'gfd': {'level': 20}}, open(os.path.join(et, 'insights.json'), 'w'))
mod['resume'](tr, et)
verif('sans refus : relevé régulier intact', json.load(open(os.path.join(et, 'insights.json'))) == {'gfd': {'level': 20}})
verif('pas de tranche : rien écrit', mod['resume'](os.path.join(d, 'vide'), et) is None)
sys.exit(0 if ok else 1)
