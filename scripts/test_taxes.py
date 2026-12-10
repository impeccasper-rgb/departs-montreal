"""Test de la ligne « Taxe d'entrée ou de sortie » (index.html : txHtml) : hors ligne, sans réseau.

Le code testé est celui de la page, extrait puis exécuté par node. Cas : rien pour un pays non listé, le Canada, un fichier absent ou sans pays ;
un pays listé donne « à vérifier » ; un montant n'apparaît qu'avec devise valide, source https et date de lecture ; jamais ajouté au prix ; texte échappé.
Lancement : python scripts/test_taxes.py (code de sortie 1 au moindre échec ; sauté sans échec si node est absent ; appelé par smoke_test.py).
"""
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


if not shutil.which('node'):
    print('SAUTÉ  node absent : test de la ligne « taxe » non exécuté')
    sys.exit(0)
h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
a, b = h.find('const TX={'), h.find('function txDw(){')
if a < 0 or b < a:
    print('ÉCHEC  txHtml() introuvable dans index.html'); sys.exit(1)
une = lambda m: re.search(m, h, re.M).group(0)
SRC = '\n'.join([une(r'^const esc=.*$'), une(r'^const url=.*$'), une(r'^const pd=.*$'), "const PTF=new Intl.NumberFormat('fr-CA');",
                 "const fmtD=new Intl.DateTimeFormat('fr-CA',{day:'numeric',month:'short'});", h[a:b]])
LU = {'montant': 25000, 'devise': 'IDR', 'qui': 'chaque voyageur', 'quand': "à l'arrivée", 'src': 'https://exemple.test/taxe', 'lu': '2099-12-20'}
D = {'country': 'Indonésie', 'price_cad': 1200}
CAS = [  # (nom, données du fichier, offre)
    ('montant lu', {'pays': {'Indonésie': LU}}, D),
    ('listé sans montant', {'pays': {'Indonésie': {'montant': None, 'src': None, 'lu': None}}}, D),
    ('pays non listé', {'pays': {'Thaïlande': LU}}, D),
    ('pays vide', {'pays': {}}, D),
    ('Canada', {'pays': {'Canada': LU}}, dict(D, country='Canada')),
    ('sans pays dans l\'offre', {'pays': {'Indonésie': LU}}, {'price_cad': 900}),
    ('fichier absent', {'err': 1}, D),
    ('clé héritée', {'pays': {}}, dict(D, country='constructor')),
    ('entrée nulle', {'pays': {'Indonésie': None}}, D),
    ('source non https', {'pays': {'Indonésie': dict(LU, src='http://exemple.test/taxe')}}, D),
    ('sans date de lecture', {'pays': {'Indonésie': dict(LU, lu=None)}}, D),
    ('devise invalide', {'pays': {'Indonésie': dict(LU, devise='rupiah')}}, D),
    ('montant nul', {'pays': {'Indonésie': dict(LU, montant=0)}}, D),
    ('montant négatif', {'pays': {'Indonésie': dict(LU, montant=-5)}}, D),
    ('montant texte', {'pays': {'Indonésie': dict(LU, montant='25000')}}, D),
    ('balise', {'pays': {'Indonésie': dict(LU, qui='<script>x</script>')}}, D),
    ('qui trop long', {'pays': {'Indonésie': dict(LU, qui='x' * 81)}}, D),
]
JS = SRC + '\nconst CAS=' + json.dumps(CAS) + ';\nconsole.log(JSON.stringify(CAS.map(([n,f,d])=>{TX.d=f;return txHtml(d)})));\n'
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 't.js'); open(f, 'w', encoding='utf-8').write(JS)
    r = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if r.returncode != 0:
    print('ÉCHEC  node : ' + r.stderr.strip()[-300:]); sys.exit(1)
S = dict(zip([c[0] for c in CAS], json.loads(r.stdout)))
check('montant lu : montant, devise, source et date de lecture affichés',
      all(x in S['montant lu'] for x in ('🧾', 'Indonésie', 'montant lu :', '25\u00a0000 IDR', 'chaque voyageur', "à l'arrivée", 'https://exemple.test/taxe', 'source lue le', "rien n'est ajouté")), S['montant lu'])
check('pays listé sans montant : « à vérifier » seulement',
      'à vérifier avant de réserver' in S['listé sans montant'] and 'montant lu' not in S['listé sans montant'], S['listé sans montant'])
check('pays non listé, vide, Canada, offre sans pays, fichier absent, clé héritée, entrée nulle : rien',
      all(S[k] == '' for k in ('pays non listé', 'pays vide', 'Canada', "sans pays dans l'offre", 'fichier absent', 'clé héritée', 'entrée nulle')))
check('montant non lu ou mal formé (source non https, sans lecture, devise invalide, nul, négatif, texte) : jamais affiché',
      all('montant lu' not in S[k] and 'à vérifier' in S[k] for k in ('source non https', 'sans date de lecture', 'devise invalide', 'montant nul', 'montant négatif', 'montant texte')))
check('texte avec balise : échappé', '<script>' not in S['balise'] and '&lt;script&gt;' in S['balise'], S['balise'])
check('texte trop long : ignoré', 'xxxx' not in S['qui trop long'] and 'montant lu' in S['qui trop long'])
check('jamais « aucune taxe » ni prix du billet', not any(re.search(r'aucune taxe|1\s?200', v) for v in S.values()))
sys.exit(0 if ok else 1)
