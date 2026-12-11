"""Test de la ligne « Devise de facturation » (index.html : fxHtml) : hors ligne, sans réseau.

Le code testé est celui de la page, extrait puis exécuté par node. Cas : un taux lu donne le montant évité ; sans taux, une fourchette lue (source https + date) est affichée telle quelle,
sans aucun montant en dollars ; une fourchette mal formée est ignorée ; le Canada et une offre sans prix donnent rien ; texte échappé ; rien n'est ajouté au prix.
Lancement : python scripts/test_fx.py (code de sortie 1 au moindre échec ; sauté sans échec si node est absent ; appelé par smoke_test.py).
"""
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


if not shutil.which('node'):
    print('SAUTÉ  node absent : test de la ligne « devise de facturation » non exécuté')
    sys.exit(0)
h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
a, b = h.find('const FX={'), h.find('function fxDw(){')
if a < 0 or b < a:
    print('ÉCHEC  fxHtml() introuvable dans index.html'); sys.exit(1)
une = lambda m: re.search(m, h, re.M).group(0)
SRC = '\n'.join([une(r'^const esc=.*$'), une(r'^const url=.*$'), une(r'^const pd=.*$'), "const $$=n=>new Intl.NumberFormat('fr-CA').format(n);",
                 "const fmtD=new Intl.DateTimeFormat('fr-CA',{day:'numeric',month:'short'});", "function fxDw(){}", h[a:b]])
FR = {'fourchette_pct': [1, 4], 'fourchette_src': 'https://exemple.test/fx', 'fourchette_lu': '2099-12-20'}
D = {'country': 'Mexique', 'price_cad': 1200}
CAS = [
    ('taux lu', {'taux_pct': 2.5, 'src': 'https://exemple.test/t', 'lu': '2099-12-20'}, D),
    ('fourchette lue', FR, D),
    ('rien lu', {}, D),
    ('fichier absent', {'err': 1}, D),
    ('fourchette source non https', dict(FR, fourchette_src='http://exemple.test/fx'), D),
    ('fourchette sans date', dict(FR, fourchette_lu=None), D),
    ('fourchette à l\'envers', dict(FR, fourchette_pct=[4, 1]), D),
    ('fourchette texte', dict(FR, fourchette_pct=['1', '4']), D),
    ('fourchette trop haute', dict(FR, fourchette_pct=[1, 40]), D),
    ('fourchette à trois valeurs', dict(FR, fourchette_pct=[1, 2, 4]), D),
    ('balise dans la source', dict(FR, fourchette_src='https://exemple.test/"><script>x</script>'), D),
    ('Canada', FR, dict(D, country='Canada')),
    ('sans prix', FR, {'country': 'Mexique'}),
    ('décimale', dict(FR, fourchette_pct=[1.5, 3.5]), D),
]
JS = SRC + '\nconst CAS=' + json.dumps(CAS) + ';\nconsole.log(JSON.stringify(CAS.map(([n,f,d])=>{FX.d=f;return fxHtml(d)})));\n'
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 't.js'); open(f, 'w', encoding='utf-8').write(JS)
    r = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if r.returncode != 0:
    print('ÉCHEC  node : ' + r.stderr.strip()[:500]); sys.exit(1)
S = dict(zip([x[0] for x in CAS], json.loads(r.stdout)))
check('taux lu : montant évité, taux et source affichés', all(x in S['taux lu'] for x in ('2,5 %', '30', 'source lue le')) and 'fourchette' not in S['taux lu'] and 'environ' not in S['taux lu'], S['taux lu'])
check('fourchette lue : 1 % à 4 %, source, date, « pas forcément le taux de votre carte »',
      all(x in S['fourchette lue'] for x in ('environ 1 % à 4 %', 'https://exemple.test/fx', 'source lue le', 'pas forcément le taux de votre carte', "rien n'est ajouté")), S['fourchette lue'])
check('fourchette : aucun montant en dollars ni prix du billet', not re.search(r'\d\s?\$|1\s?200|\b12\b|\b48\b', S['fourchette lue']), S['fourchette lue'])
check('décimales à la française', 'environ 1,5 % à 3,5 %' in S['décimale'], S['décimale'])
BASE = lambda s: 'à vérifier à la dernière étape' in s and 'environ' not in s and 'source lue' not in s
check('rien lu, fichier absent, fourchette mal formée ou sans source valide : « à vérifier » seulement',
      all(BASE(S[k]) for k in ('rien lu', 'fichier absent', 'fourchette source non https', 'fourchette sans date', "fourchette à l'envers", 'fourchette texte', 'fourchette trop haute', 'fourchette à trois valeurs')))
check('Canada, offre sans prix : rien', S['Canada'] == '' and S['sans prix'] == '')
check('adresse avec balise : échappée', '<script>' not in S['balise dans la source'], S['balise dans la source'])
sys.exit(0 if ok else 1)
