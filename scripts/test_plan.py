"""Test de régression de plan() (planificateur multi-destination de index.html) : hors ligne, jeu de vols fixe, comparé à une recherche exhaustive.

Le code testé est celui de la page : plan(), buildSteps(), perms(), aoff(), pd() sont extraits de index.html puis exécutés par node
sur un petit jeu de tronçons fabriqué ici (dates de 2099, graine fixe : le test ne vieillit pas). Python refait le même calcul par
énumération complète et exige les mêmes prix, dans le même ordre : le moins cher, puis les suivants (au plus 2 par trajet, 10 en tout).
Cas : ordre fixe, ordre libre, fenêtre qui commence dans le passé, durée min/max, budget, aller-retour simple avec et sans « vol avec escale »,
fenêtre vide, aucune étape.
Lancement : python scripts/test_plan.py (code de sortie 1 au moindre échec ; sauté sans échec si node est absent ; appelé par smoke_test.py).
"""
import json, os, random, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


if not shutil.which('node'):
    print('SAUTÉ  node absent : test de plan() non exécuté')
    sys.exit(0)

h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()


def une_ligne(motif):
    m = re.search(motif, h, re.M)
    if not m:
        print('ÉCHEC  extraction impossible :', motif); sys.exit(1)
    return m.group(0)


a, b = h.find('function buildSteps(c){'), h.find('function legUrls(l){')
if a < 0 or b < a:
    print('ÉCHEC  buildSteps()/plan() introuvables dans index.html'); sys.exit(1)
SRC = '\n'.join([une_ligne(r'^const pd=.*$'), une_ligne(r'^const aoff=.*$'), une_ligne(r'^function perms\(a\).*$'), h[a:b]])

# ---- jeu de tronçons : {(origine, destination): {jour: (prix, escales, décalage d'arrivée)}}, jour 0 = 1er mars 2099 ----
rng = random.Random(20990301)
LEGS = {}


def tronçon(o, d, j0, j1, off, manque=0.2):
    m = {}
    for j in range(j0, j1 + 1):
        if rng.random() >= manque:
            m[j] = (rng.randint(80, 420), rng.choice([0, 0, 1]), off)
    LEGS[(o, d)] = m


tronçon('YUL', 'LIS', 0, 14, 1); tronçon('LIS', 'YUL', 8, 27, 0)
for c in ('ROM', 'MIL'):
    tronçon('LIS', c, 5, 22, 0); tronçon(c, 'YUL', 8, 27, 0)
    tronçon('YUL', c, 3, 14, 1); tronçon(c, 'LIS', 5, 22, 0)
# billets très bas mais hors fenêtre (avant le jour 2) : ne doivent jamais servir
LEGS[('YUL', 'LIS')][0] = (20, 0, 1); LEGS[('YUL', 'LIS')][1] = (20, 0, 1)
# vols de nuit très bas le dernier jour de la fenêtre courte (jours 4 à 20) : ils arrivent le jour 21, après la fin, donc exclus
for o in ('LIS', 'ROM', 'MIL'):
    LEGS[(o, 'YUL')][20] = (30, 0, 1)
LEGS[('LIS', 'ROM')][17] = (30, 0, 0)   # rend ce piège atteignable : YUL-LIS jour 13, LIS-ROM jour 17, ROM-YUL de nuit jour 20
# vols avec 2 escales, les moins chers de tous : exclus d'un aller-retour simple tant que le plafond d'escales est de 1
LEGS[('YUL', 'LIS')][5] = (40, 2, 1); LEGS[('LIS', 'YUL')][12] = (40, 2, 0)

PLACES = {'c:LIS': ['LIS'], 'c:ITA': ['ROM', 'MIL']}
BASE = '2099-03-01'
J = lambda n: '2099-03-%02d' % (n + 1)   # jour n (0 = 1er mars) en date ISO


def brute(places, D0, D1, smx=9, dmin=0, dmax=0, bud=0):
    """Énumération complète. places = [(codes, séjour min, séjour max)]. Renvoie {(trajet, jours): coût}."""
    nodes = [['YUL']] + [p[0] for p in places] + [['YUL']]
    out = {}

    def rec(i, cur, t, start, cost, sig, days):
        if i == len(nodes) - 1:
            out[(sig, tuple(days))] = cost; return
        if i == 0:
            lo, hi = D0, D1
        else:
            mn, mx = places[i - 1][1], max(places[i - 1][1], places[i - 1][2])
            lo, hi = t + mn, min(D1, t + mx)
        for d in range(lo, hi + 1):
            if i > 0 and d - t < 1:
                continue
            for c in nodes[i + 1]:
                if c == cur:
                    continue
                e = LEGS.get((cur, c), {}).get(d)
                if not e or e[1] > smx:
                    continue
                arr = d + e[2]
                s0 = d if i == 0 else start
                if arr > D1 or (dmax and arr - s0 > dmax):
                    continue
                if i + 1 == len(nodes) - 1 and dmin and arr - s0 < dmin:
                    continue
                if bud and cost + e[0] > bud:
                    continue
                rec(i + 1, c, arr, s0, cost + e[0], sig + cur + c, days + [d])
    rec(0, 'YUL', None, None, 0, '', [])
    return out


def attendu(resultats):
    """Ce que plan() garde : au plus 2 par trajet, les moins chers d'abord, 10 au plus."""
    par = {}
    for (sig, jours), cout in resultats.items():
        par.setdefault(sig, []).append(cout)
    tous = []
    for v in par.values():
        tous += sorted(v)[:2]
    return sorted(tous)[:10]


def cfg_multi(**kw):
    c = {'mode': 'multi', 'conn': 0, 'from': J(1), 'to': J(27), 'free': False, 'dest': {'p': 'c:LIS', 'mn': 2, 'mx': 4},
         'steps': [{'p': 'c:LIS', 'mn': 2, 'mx': 4}, {'p': 'c:ITA', 'mn': 2, 'mx': 3}]}
    c.update(kw); return c


P2 = [(['LIS'], 2, 4), (['ROM', 'MIL'], 2, 3)]
P1 = [(['LIS'], 5, 9)]
CAS = {}          # nom -> (cfg, attendu brut)
meilleur = min(brute(P2, 2, 27).values())
CAS['ordre fixe, fenêtre qui commence avant le jour 2'] = (cfg_multi(), brute(P2, 2, 27))
CAS['ordre libre (deux étapes permutées)'] = (cfg_multi(free=True), {**brute(P2, 2, 27), **brute(P2[::-1], 2, 27)})
CAS['durée du voyage de 6 à 7 jours'] = (cfg_multi(dmin=6, dmax=7), brute(P2, 2, 27, dmin=6, dmax=7))
CAS['budget serré'] = (cfg_multi(bud=meilleur + 60), brute(P2, 2, 27, bud=meilleur + 60))
CAS['fenêtre courte (jours 4 à 20)'] = (cfg_multi(**{'from': J(4), 'to': J(20)}), brute(P2, 4, 20))
SIMPLE = {'mode': 'simple', 'conn': 0, 'from': J(1), 'to': J(27), 'dest': {'p': 'c:LIS', 'mn': 5, 'mx': 9}}
CAS['aller-retour simple, 1 escale au plus'] = (dict(SIMPLE), brute(P1, 2, 27, smx=1))
CAS['aller-retour simple, 2 escales permises'] = (dict(SIMPLE, smax=2), brute(P1, 2, 27, smx=2))

fx = {'base': BASE, 'legs': {o + '-' + d: [[j, *v] for j, v in sorted(m.items())] for (o, d), m in LEGS.items()},
      'places': PLACES, 'cases': {k: v[0] for k, v in CAS.items()}}
cfg_vide = cfg_multi(**{'from': J(20), 'to': J(10)}); cfg_sans = cfg_multi(steps=[])
fx['cases']['fenêtre vide'] = cfg_vide; fx['cases']['aucune étape'] = cfg_sans

JS = r'''const fs=require('fs');const fx=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
%s
const PLACE={};for(const k in fx.places)PLACE[k]={n:k,c:fx.places[k]};
const idx={};for(const k in fx.legs){const [o,d]=k.split('-');const m=new Map();for(const [j,p,s,ao] of fx.legs[k])m.set(j,[j,p,'XX',s,480,null,ao,null,0,1,0,null,null]);idx[k]={h:0,ap:[o,d],m}}
const PS={legs:{base:pd(fx.base),idx,al:{},n:0,pairs:0},rt:null};const today=pd(fx.base),REGC=()=>'Europe';
const out={};for(const k in fx.cases){const R=plan(fx.cases[k]);out[k]=R.err?{err:R.err}:{res:R.res.map(it=>({cost:it.cost,legs:it.legs.map(l=>[l.o,l.d,l.day])})),cov:R.cov,D0:R.D0,D1:R.D1}}
console.log(JSON.stringify(out));'''
d = tempfile.mkdtemp()
fj, fi = os.path.join(d, 'fx.json'), os.path.join(d, 'run.js')
open(fj, 'w', encoding='utf-8').write(json.dumps(fx))
open(fi, 'w', encoding='utf-8').write(JS % SRC)
r = subprocess.run(['node', fi, fj], capture_output=True, text=True, timeout=120)
if r.returncode != 0:
    check('plan() s\'exécute sous node', False, r.stderr.strip()[-300:])
    sys.exit(1)
S = json.loads(r.stdout)
check('plan() s\'exécute sous node', True)

for nom, (cfg, brut) in CAS.items():
    res = S[nom].get('res')
    if res is None:
        check(nom, False, S[nom]); continue
    exp = attendu(brut)
    couts = [x['cost'] for x in res]
    check(nom + ' : mêmes prix que la recherche exhaustive (%d itinéraires, le moins cher %s $)' % (len(res), exp[0] if exp else '—'),
          couts == exp, 'plan=%s attendu=%s' % (couts, exp))
    valides = all(brut.get((''.join(l[0] + l[1] for l in x['legs']), tuple(l[2] for l in x['legs']))) == x['cost'] for x in res)
    check(nom + ' : chaque itinéraire est réalisable et son prix est la somme des tronçons', valides)
    check(nom + ' : aucun vol avant le jour 2', all(l[2] >= 2 for x in res for l in x['legs']))
    sig = [''.join(l[0] + l[1] for l in x['legs']) for x in res]
    check(nom + ' : au plus 2 itinéraires par trajet', all(sig.count(s) <= 2 for s in sig))
    check(nom + ' : le cas n\'est pas vide', len(res) > 0)

# le cas « vol avec escale » doit vraiment changer le résultat (sinon le test ne prouverait rien)
c1, c2 = S['aller-retour simple, 1 escale au plus']['res'], S['aller-retour simple, 2 escales permises']['res']
check('vol avec escale : le plafond d\'escales exclut les 2 escales (moins cher avec 2 escales permises)', c2[0]['cost'] < c1[0]['cost'], (c1[0]['cost'], c2[0]['cost']))
# couverture affichée (« Montréal → Lisbonne : N jours connus sur M ») : jours distincts avec prix, comptés ici à la main sur le jeu fixe
def jours_connus(paires, D0, D1):
    return len(set().union(*[{j for j in LEGS.get(p, {}) if D0 <= j <= D1} for p in paires]))


LIENS = {'ordre fixe, fenêtre qui commence avant le jour 2': [[('YUL', 'LIS')], [('LIS', 'ROM'), ('LIS', 'MIL')], [('ROM', 'YUL'), ('MIL', 'YUL')]],
         'aller-retour simple, 1 escale au plus': [[('YUL', 'LIS')], [('LIS', 'YUL')]]}
for nom, liens in LIENS.items():
    R = S[nom]; cov = R.get('cov') or []
    check(nom + ' : couverture, un chiffre par tronçon (%d)' % len(liens), len(cov) == len(liens), cov)
    if len(cov) == len(liens):
        N = R['D1'] - R['D0'] + 1
        check(nom + ' : jours connus = compte à la main, sur %d jours de fenêtre' % N,
              all(c['k'] == jours_connus(p, R['D0'], R['D1']) and c['N'] == N for c, p in zip(cov, liens)), cov)
        check(nom + ' : jamais plus de jours connus que de jours dans la fenêtre', all(0 <= c['k'] <= c['N'] for c in cov), cov)
check('fenêtre vide : message d\'erreur', 'fenêtre' in S['fenêtre vide'].get('err', '').lower(), S['fenêtre vide'])
check('aucune étape : message d\'erreur', 'étape' in S['aucune étape'].get('err', '').lower(), S['aucune étape'])
print('RÉSULTAT plan() :', 'OK' if ok else 'ÉCHEC')
sys.exit(0 if ok else 1)
