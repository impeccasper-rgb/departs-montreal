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
c1_, c2_ = h.find('function consVariants('), h.find('const consWhen=')
if c1_ < 0 or c2_ < c1_:
    print('ÉCHEC  consVariants() introuvable dans index.html'); sys.exit(1)
CONS = h[c1_:c2_]
SRC = '\n'.join([une_ligne(r'^const pd=.*$'), une_ligne(r'^const aoff=.*$'), une_ligne(r'^function perms\(a\).*$'), h[a:b], une_ligne(r'^const iso=.*$'), une_ligne(r'^const addD=.*$'), CONS])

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

# « le prix de chaque contrainte » : fenêtre jours 5 à 20, durée 6 à 9 jours, vols de 24 h au plus ; une contrainte relâchée à la fois
CONS_CFG = cfg_multi(**{'from': J(5), 'to': J(20), 'dmin': 6, 'dmax': 9, 'maxh': 24})
fx_cons = {'cfg': CONS_CFG, 'lo': J(2), 'debut': cfg_multi(), 'un_jour': cfg_multi(**{'from': J(3)})}
fx = {'base': BASE, 'legs': {o + '-' + d: [[j, *v] for j, v in sorted(m.items())] for (o, d), m in LEGS.items()},
      'places': PLACES, 'cons': fx_cons, 'cases': {k: v[0] for k, v in CAS.items()}}
cfg_vide = cfg_multi(**{'from': J(20), 'to': J(10)}); cfg_sans = cfg_multi(steps=[])
fx['cases']['fenêtre vide'] = cfg_vide; fx['cases']['aucune étape'] = cfg_sans

JS = r'''const fs=require('fs');const fx=JSON.parse(fs.readFileSync(process.argv[2],'utf8'));
%s
const PLACE={};for(const k in fx.places)PLACE[k]={n:k,c:fx.places[k]};
const idx={};for(const k in fx.legs){const [o,d]=k.split('-');const m=new Map();for(const [j,p,s,ao] of fx.legs[k])m.set(j,[j,p,'XX',s,480,null,ao,null,0,1,0,null,null]);idx[k]={h:0,ap:[o,d],m}}
const PS={legs:{base:pd(fx.base),idx,al:{},n:0,pairs:0},rt:null};const today=pd(fx.base),REGC=()=>'Europe';
const out={};for(const k in fx.cases){const R=plan(fx.cases[k]);out[k]=R.err?{err:R.err}:{res:R.res.map(it=>({cost:it.cost,legs:it.legs.map(l=>[l.o,l.d,l.day])})),cov:R.cov,D0:R.D0,D1:R.D1}}
console.log(JSON.stringify(out));
const CC=fx.cons.cfg,bs=JSON.stringify(CC),base=plan(CC),V=consVariants(CC,fx.cons.lo);
console.log(JSON.stringify({base:base.res[0].cost,intact:JSON.stringify(CC)===bs,v:V.map(v=>{const r=plan(v.cfg);return{t:v.t,cfg:v.cfg,cost:r.res&&r.res.length?r.res[0].cost:null,diff:Object.keys(v.cfg).filter(k=>JSON.stringify(v.cfg[k])!==JSON.stringify(CC[k]))}}),debut:consVariants(fx.cons.debut,fx.cons.lo).map(v=>v.t),un_jour:consVariants(fx.cons.un_jour,fx.cons.lo).map(v=>v.t)}));'''
d = tempfile.mkdtemp()
fj, fi = os.path.join(d, 'fx.json'), os.path.join(d, 'run.js')
open(fj, 'w', encoding='utf-8').write(json.dumps(fx))
open(fi, 'w', encoding='utf-8').write(JS % SRC)
r = subprocess.run(['node', fi, fj], capture_output=True, text=True, timeout=120)
if r.returncode != 0:
    check('plan() s\'exécute sous node', False, r.stderr.strip()[-300:])
    sys.exit(1)
L_ = r.stdout.strip().split('\n')
S = json.loads(L_[0]); K = json.loads(L_[1])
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
# ---- « le prix de chaque contrainte » : chaque variante relâche UNE contrainte et son meilleur prix est refait à la main (recherche exhaustive) ----
def meilleur_prix(places, D0, D1, **kw):
    r = brute(places, D0, D1, **kw)
    return min(r.values()) if r else None


LIS, ITA = (['LIS'], 2, 4), (['ROM', 'MIL'], 2, 3)
ATT = {  # intitulé -> meilleur prix attendu (jours 5 à 20, durée 6 à 9 jours, sauf la contrainte relâchée)
    'Partir 2 jours plus tôt': meilleur_prix(P2, 3, 20, dmin=6, dmax=9),
    'Rentrer 2 jours plus tard': meilleur_prix(P2, 5, 22, dmin=6, dmax=9),
    'Voyage de 11 jours au plus (au lieu de 9)': meilleur_prix(P2, 5, 20, dmin=6, dmax=11),
    'Voyage d\'au moins 4 jours (au lieu de 6)': meilleur_prix(P2, 5, 20, dmin=4, dmax=9),
    'Aucune limite de durée par vol (au lieu de 24 h)': meilleur_prix(P2, 5, 20, dmin=6, dmax=9),
    'Une nuit de plus : c:LIS': meilleur_prix([(['LIS'], 2, 5), ITA], 5, 20, dmin=6, dmax=9),
    'Une nuit de moins : c:LIS': meilleur_prix([(['LIS'], 1, 4), ITA], 5, 20, dmin=6, dmax=9),
    'Une nuit de plus : c:ITA': meilleur_prix([LIS, (['ROM', 'MIL'], 2, 4)], 5, 20, dmin=6, dmax=9),
    'Une nuit de moins : c:ITA': meilleur_prix([LIS, (['ROM', 'MIL'], 1, 3)], 5, 20, dmin=6, dmax=9),
}
base_att = meilleur_prix(P2, 5, 20, dmin=6, dmax=9)
check('prix des contraintes : le meilleur prix de départ est celui de la recherche exhaustive (%s $)' % base_att, K['base'] == base_att, (K['base'], base_att))
check('prix des contraintes : le plan de départ n\'est pas modifié', K['intact'])
vus = {v['t']: v for v in K['v']}
check('prix des contraintes : %d variantes, une par contrainte relâchable' % len(ATT), sorted(vus) == sorted(ATT), sorted(vus))
for t, att in ATT.items():
    v = vus.get(t)
    if v is None:
        continue
    check('prix des contraintes : « %s » = recherche exhaustive (%s $)' % (t, att), v['cost'] == att, (v['cost'], att))
    check('prix des contraintes : « %s » ne change qu\'une chose (%s)' % (t, ','.join(v['diff'])), len(v['diff']) == 1, v['diff'])
VALEURS = {  # la contrainte relâchée prend exactement la valeur annoncée (une jambe de plus ou de moins se verrait ici, pas dans le prix)
    'Partir 2 jours plus tôt': lambda c: c['from'] == J(3),
    'Rentrer 2 jours plus tard': lambda c: c['to'] == J(22),
    'Voyage de 11 jours au plus (au lieu de 9)': lambda c: c['dmax'] == 11,
    'Voyage d\'au moins 4 jours (au lieu de 6)': lambda c: c['dmin'] == 4,
    'Aucune limite de durée par vol (au lieu de 24 h)': lambda c: c['maxh'] == 0,
    'Une nuit de plus : c:LIS': lambda c: (c['steps'][0]['mn'], c['steps'][0]['mx'], c['steps'][1]['mx']) == (2, 5, 3),
    'Une nuit de moins : c:LIS': lambda c: (c['steps'][0]['mn'], c['steps'][0]['mx'], c['steps'][1]['mn']) == (1, 4, 2),
    'Une nuit de plus : c:ITA': lambda c: (c['steps'][1]['mn'], c['steps'][1]['mx'], c['steps'][0]['mx']) == (2, 4, 4),
    'Une nuit de moins : c:ITA': lambda c: (c['steps'][1]['mn'], c['steps'][1]['mx'], c['steps'][0]['mn']) == (1, 3, 2),
}
for t, f in VALEURS.items():
    check('prix des contraintes : « %s » règle la valeur annoncée' % t, t in vus and f(vus[t]['cfg']), vus.get(t, {}).get('cfg'))
check('prix des contraintes : au moins une contrainte fait vraiment baisser le prix (sinon le test ne prouve rien)',
      any(v['cost'] is not None and v['cost'] < K['base'] for v in K['v']), [(v['t'], v['cost']) for v in K['v']])
check('prix des contraintes : « sans limite de durée » ne change rien sur ce jeu (vols de 8 h)', vus.get('Aucune limite de durée par vol (au lieu de 24 h)', {}).get('cost') == K['base'])
check('prix des contraintes : fenêtre qui commence au premier jour utilisable : pas de « partir plus tôt »', not any('plus tôt' in t for t in K['debut']), K['debut'])
check('prix des contraintes : un seul jour de marge : « Partir 1 jour plus tôt » (singulier)', 'Partir 1 jour plus tôt' in K['un_jour'], K['un_jour'])
print('RÉSULTAT plan() :', 'OK' if ok else 'ÉCHEC')
sys.exit(0 if ok else 1)
