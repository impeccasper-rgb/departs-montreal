"""Test de « Jours de congé à poser » (index.html : ferAn, ideesFenetres) : hors ligne, jours fériés FICTIFS de 2099 (le test ne vieillit pas).

Le code testé est celui de la page, extrait puis exécuté par node ; Python refait le calcul par énumération et compare. Cas : une année sans
donnée (non lue, moins de 8 jours, adresse non https, pas de date de lecture) ne donne rien ; une fenêtre autour du Vendredi saint fictif a de 0 à 5 jours
à poser ; week-ends et fériés sont gratuits ; 7 à 16 jours ; aucune fenêtre dans le passé ni qui se chevauchent.
Lancement : python scripts/test_conges.py (code de sortie 1 au moindre échec ; sauté sans échec si node est absent ; appelé par smoke_test.py).
"""
import datetime as dt, json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


if not shutil.which('node'):
    print('SAUTÉ  node absent : test de « jours à poser » non exécuté')
    sys.exit(0)
h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
a, b = h.find('const ferAn='), h.find('function ideesHtml(){')
if a < 0 or b < a:
    print('ÉCHEC  ferAn()/ideesFenetres() introuvables dans index.html'); sys.exit(1)
une = lambda m: re.search(m, h, re.M).group(0)
SRC = '\n'.join([une(r'^const pd=.*$'), une(r'^const iso=.*$'), h[a:b]])

D = dt.date
def nieme(an, mois, jsem, n):
    d = D(an, mois, 1)
    while d.weekday() != jsem: d += dt.timedelta(1)
    return d + dt.timedelta(7 * (n - 1))
vs = nieme(2099, 4, 4, 1)  # un vendredi d'avril (fictif)
FER = {'2099': {'src': 'https://exemple.test/feries', 'lu': '2099-01-01', 'jours': [
    {'date': D(2099, 1, 1).isoformat(), 'nom': "Jour de l'An (essai)"}, {'date': vs.isoformat(), 'nom': 'Vendredi saint (essai)'},
    {'date': D(2099, 5, 25).isoformat(), 'nom': 'Patriotes (essai)'}, {'date': D(2099, 6, 24).isoformat(), 'nom': 'Fête nationale (essai)'},
    {'date': D(2099, 7, 1).isoformat(), 'nom': 'Fête du Canada (essai)'}, {'date': nieme(2099, 9, 0, 1).isoformat(), 'nom': 'Fête du Travail (essai)'},
    {'date': nieme(2099, 10, 0, 2).isoformat(), 'nom': 'Action de grâce (essai)'}, {'date': D(2099, 12, 25).isoformat(), 'nom': 'Noël (essai)'}]},
    '2098': {'src': 'https://exemple.test/feries', 'lu': '2098-01-01', 'jours': [{'date': '2098-01-01', 'nom': 'seul'}] * 7},
    '2097': {'src': 'http://exemple.test/feries', 'lu': '2097-01-01', 'jours': []},
    '2096': {'src': None, 'lu': None, 'jours': []}}
FER['2097']['jours'] = [dict(j, date=j['date'].replace('2099', '2097')) for j in FER['2099']['jours']]
FER['2095'] = {'src': 'https://exemple.test/feries', 'lu': None, 'jours': [dict(j, date=j['date'].replace('2099', '2095')) for j in FER['2099']['jours']]}
code = SRC + '''
const F={annees:%s},out={};
for(const an of ['2099','2098','2097','2096','2095','2094'])out[an]=ideesFenetres(an,F,pd('2099-01-01'),60);
out.six=ideesFenetres('2099',F,pd('2099-01-01'),6);out.tard=ideesFenetres('2099',F,pd('2099-06-01'),60);
console.log(JSON.stringify(out));''' % json.dumps(FER)
with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False, encoding='utf-8') as f:
    f.write(code)
r = subprocess.run(['node', f.name], capture_output=True, text=True, timeout=60)
os.unlink(f.name)
if r.returncode:
    print('ÉCHEC  node :', r.stderr[-400:]); sys.exit(1)
O = json.loads(r.stdout)

for an, nom in [('2098', 'moins de 8 jours'), ('2097', 'adresse non https'), ('2096', 'année non lue'), ('2095', 'sans date de lecture'), ('2094', 'année absente')]:
    check('aucune fenêtre : ' + nom, O[an] == [], O[an][:1])

fer = {j['date']: j['nom'] for j in FER['2099']['jours']}
libre = lambda d: d.weekday() >= 5 or d.isoformat() in fer
def attendu(dep, n):
    C = []
    d0 = dep
    while d0.year == 2099:
        for L in range(7, 17):
            e = d0 + dt.timedelta(L - 1)
            if e.year != 2099: break
            if not (libre(d0) and libre(e)): continue
            ap, no = 0, []
            for i in range(L):
                d = d0 + dt.timedelta(i)
                if d.weekday() >= 5: continue
                if d.isoformat() in fer: no.append(fer[d.isoformat()])
                else: ap += 1
            if no: C.append((ap / L, -L, d0.isoformat(), e.isoformat(), L, ap))
        d0 += dt.timedelta(1)
    C.sort(); R = []
    for c in C:
        if len(R) >= n: break
        if all(c[3] < r[2] or c[2] > r[3] for r in R): R.append(c)
    return [(c[2], c[3], c[4], c[5]) for c in sorted(R, key=lambda c: c[2])]
for n, cle in [(60, '2099'), (6, 'six')]:
    att = attendu(D(2099, 1, 1), n)
    got = [(w['start'], w['end'], w['jours'], w['aPoser']) for w in O[cle]]
    check('mêmes fenêtres que l\'énumération complète (n=%d)' % n, got == att and len(att) > 0, (got[:2], att[:2]))
W = O['2099']
check('de 7 à 16 jours', all(7 <= w['jours'] <= 16 for w in W))
check('aucun chevauchement', all(W[i]['end'] < W[i + 1]['start'] for i in range(len(W) - 1)))
vsw = [w for w in W if 'Vendredi saint (essai)' in w['feries']]
check('une fenêtre autour du Vendredi saint : 0 à 5 jours à poser', bool(vsw) and all(0 <= w['aPoser'] <= 5 for w in vsw), vsw[:1])
check('chaque fenêtre commence et finit un jour gratuit',
      all(libre(D.fromisoformat(w['start'])) and libre(D.fromisoformat(w['end'])) for w in W))
check('aucune fenêtre dans le passé', O['tard'] and all(w['start'] >= '2099-06-01' for w in O['tard']), O['tard'][:1])
print('RÉSULTAT :', 'OK' if ok else 'ÉCHEC')
sys.exit(0 if ok else 1)
