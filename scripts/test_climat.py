"""Test de la ligne « Climat du voyage » (index.html : clHtml) : hors ligne, sans réseau.

Le code testé est celui de la page, extrait puis exécuté par node. Cas : une destination lue donne « En <mois> à <ville> : environ X °C » (mois d'arrivée) ;
rien pour une ville non listée, un trajet à étapes, des dates qui ne sont pas un itinéraire exact, un mois non lu, une valeur mal formée, une source non https,
une absence de date de lecture ou un fichier absent ; texte échappé ; toujours « normale, pas une prévision ».
Lancement : python scripts/test_climat.py (code de sortie 1 au moindre échec ; sauté sans échec si node est absent ; appelé par smoke_test.py).
"""
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


if not shutil.which('node'):
    print('SAUTÉ  node absent : test de la ligne « climat » non exécuté')
    sys.exit(0)
h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
a, b = h.find('const CL={'), h.find('function clDw(){')
if a < 0 or b < a:
    print('ÉCHEC  clHtml() introuvable dans index.html'); sys.exit(1)
une = lambda m: re.search(m, h, re.M).group(0)
SRC = '\n'.join([une(r'^const esc=.*$'), une(r'^const url=.*$'), une(r'^const fmtD=.*$'), une(r'^const pd=.*$'), une(r'^const span=.*$'), une(r'^const dk=.*$'), h[a:b]])
TM = [28.5, 29.3, 30.6, 32.1, 33.3, 33.6, 34.0, 34.2, 33.3, 31.6, 30.1, 28.9]
V = {'nom': 'Cancún', 'station': 'aéroport de Cancún', 'periode': '1991–2020', 'tmax': TM, 'src': 'https://exemple.test/cun', 'source': 'Exemple', 'lu': '2099-12-20'}
F = {'villes': {'CUN': V}}
D = {'destination': 'CUN', 'destination_city': 'Cancún', 'date_start': '2099-02-10', 'date_end': '2099-02-17', 'price_cad': 700}
CAS = [  # (nom, données du fichier, offre)
    ('février', F, D),
    ('décembre', F, dict(D, date_start='2099-12-20', date_end='2099-12-27')),
    ('ville non listée', F, dict(D, destination='LIS')),
    ('fichier absent', {'err': 1}, D),
    ('fichier sans villes', {}, D),
    ('trajet à étapes', F, dict(D, destination_city='Lisbonne → Madrid')),
    ('validité', F, dict(D, date_end='2099-05-01')),
    ('validité déclarée', F, dict(D, dates_kind='validité')),
    ('sans date', F, {'destination': 'CUN', 'destination_city': 'Cancún'}),
    ('mois non lu', {'villes': {'CUN': dict(V, tmax=TM[:1] + [None] + TM[2:])}}, D),
    ('douze valeurs requises', {'villes': {'CUN': dict(V, tmax=TM[:11])}}, D),
    ('valeur texte', {'villes': {'CUN': dict(V, tmax=TM[:1] + ['29.3'] + TM[2:])}}, D),
    ('valeur aberrante', {'villes': {'CUN': dict(V, tmax=TM[:1] + [99] + TM[2:])}}, D),
    ('source non https', {'villes': {'CUN': dict(V, src='http://exemple.test/cun')}}, D),
    ('sans date de lecture', {'villes': {'CUN': dict(V, lu=None)}}, D),
    ('sans nom', {'villes': {'CUN': dict(V, nom='')}}, D),
    ('entrée nulle', {'villes': {'CUN': None}}, D),
    ('clé héritée', {'villes': {}}, dict(D, destination='constructor')),
    ('code en minuscules', {'villes': {'cun': V}}, dict(D, destination='cun')),
    ('balise', {'villes': {'CUN': dict(V, nom='<script>x</script>', station='<b>x</b>')}}, D),
    ('note', {'villes': {'CUN': dict(V, note='Le centre-ville est plus frais.')}}, D),
    ('note trop longue', {'villes': {'CUN': dict(V, note='x' * 261)}}, D),
    ('sans station ni période', {'villes': {'CUN': {k: v for k, v in V.items() if k not in ('station', 'periode')}}}, D),
]
JS = SRC + '\nconst CAS=' + json.dumps(CAS) + ';\nconsole.log(JSON.stringify(CAS.map(([n,f,d])=>{CL.d=f;return clHtml(d)})));\n'
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 't.js'); open(f, 'w', encoding='utf-8').write(JS)
    r = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if r.returncode != 0:
    print('ÉCHEC  node : ' + r.stderr.strip()[-300:]); sys.exit(1)
S = dict(zip([c[0] for c in CAS], json.loads(r.stdout)))
check('février : mois d\'arrivée, ville, température arrondie, station, période, source et date de lecture',
      all(x in S['février'] for x in ('🌡️', 'En février à Cancún', 'environ 29 °C', 'aéroport de Cancún', 'normales 1991–2020', 'https://exemple.test/cun', 'source : <a', 'Exemple ↗</a>, lue le', 'normale climatique, pas une prévision')), S['février'])
check('décembre : le mois vient de la date d\'arrivée', 'En décembre à Cancún' in S['décembre'] and 'environ 29 °C' in S['décembre'], S['décembre'])
check('ville non listée, fichier absent ou sans villes, trajet à étapes, clé héritée, code en minuscules, entrée nulle : rien',
      all(S[k] == '' for k in ('ville non listée', 'fichier absent', 'fichier sans villes', 'trajet à étapes', 'clé héritée', 'code en minuscules', 'entrée nulle')))
check('dates de validité (pas un itinéraire exact) ou absentes : rien', all(S[k] == '' for k in ('validité', 'validité déclarée', 'sans date')))
check('mois non lu, tableau incomplet, valeur texte ou aberrante : rien', all(S[k] == '' for k in ('mois non lu', 'douze valeurs requises', 'valeur texte', 'valeur aberrante')))
check('source non https, sans date de lecture ou sans nom : rien', all(S[k] == '' for k in ('source non https', 'sans date de lecture', 'sans nom')))
check('texte avec balise : échappé', '<script>' not in S['balise'] and '<b>x' not in S['balise'] and '&lt;script&gt;' in S['balise'], S['balise'])
check('note courte affichée, note trop longue ignorée', 'Le centre-ville est plus frais.' in S['note'] and 'xxxx' not in S['note trop longue'] and 'environ 29 °C' in S['note trop longue'])
check('sans station ni période : température et source seulement', 'environ 29 °C' in S['sans station ni période'] and 'normales' not in S['sans station ni période'] and '()' not in S['sans station ni période'])
check('jamais le prix du billet ni « prévision » sans « pas une »', not any(re.search(r'700', v) for v in S.values()) and all('pas une prévision' in v for v in S.values() if v))
sys.exit(0 if ok else 1)
