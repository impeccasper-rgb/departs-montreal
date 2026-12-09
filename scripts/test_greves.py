"""Test de la ligne « Grève annoncée » (index.html : grHtml) : hors ligne, sans réseau.

Le code testé est celui de la page, extrait puis exécuté par node. Cas : une grève LUE (résumé, aéroports, dates, source https, date de lecture)
s'affiche seulement si elle recoupe les dates ET un aéroport du vol (bornes incluses, aller simple compris) ; sinon rien, jamais « aucune grève » ;
une source non https, une date de lecture absente, un résumé vide ou un avis mal formé ne passent pas ; le texte est échappé ; fichier absent ou
sans avis = rien ; seuls les vols sont concernés ; trois lignes au plus.
Lancement : python scripts/test_greves.py (code de sortie 1 au moindre échec ; sauté sans échec si node est absent ; appelé par smoke_test.py).
"""
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


if not shutil.which('node'):
    print('SAUTÉ  node absent : test de la ligne « grève » non exécuté')
    sys.exit(0)
h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
a, b = h.find('const GR={'), h.find('function grDw(){')
if a < 0 or b < a:
    print('ÉCHEC  grHtml() introuvable dans index.html'); sys.exit(1)
une = lambda m: re.search(m, h, re.M).group(0)
SRC = '\n'.join([une(r'^const esc=.*$'), une(r'^const url=.*$'), une(r'^const pd=.*$'),
                 "const fmtD=new Intl.DateTimeFormat('fr-CA',{day:'numeric',month:'short'});", h[a:b]])
AV = {'aeroports': ['BCN'], 'du': '2099-12-26', 'au': '2099-12-27', 'resume': "Préavis d'essai de 24 h", 'src': 'https://exemple.test/greve', 'lu': '2099-12-20'}
AR = {'category': 'vol', 'origin': 'YUL', 'destination': 'BCN', 'date_start': '2099-12-20', 'date_end': '2100-01-03'}
CAS = [  # (nom, données du fichier, offre)
    ('destination touchée', {'avis': [AV]}, AR),
    ('origine touchée', {'avis': [dict(AV, aeroports=['YUL'])]}, AR),
    ('autre aéroport', {'avis': [dict(AV, aeroports=['CDG'])]}, AR),
    ('avant le départ', {'avis': [dict(AV, du='2099-12-10', au='2099-12-19')]}, AR),
    ('après le retour', {'avis': [dict(AV, du='2100-01-04', au='2100-01-05')]}, AR),
    ('jour du départ', {'avis': [dict(AV, du='2099-12-18', au='2099-12-20')]}, AR),
    ('jour du retour', {'avis': [dict(AV, du='2100-01-03', au='2100-01-03')]}, AR),
    ('aller simple, jour exact', {'avis': [dict(AV, du='2099-12-20', au='2099-12-20')]}, dict(AR, date_end=None)),
    ('aller simple, autre jour', {'avis': [AV]}, dict(AR, date_end=None)),
    ('source non https', {'avis': [dict(AV, src='http://exemple.test/greve')]}, AR),
    ('sans date de lecture', {'avis': [dict(AV, lu=None)]}, AR),
    ('résumé vide', {'avis': [dict(AV, resume='')]}, AR),
    ('sans aéroports', {'avis': [dict(AV, aeroports=None)]}, AR),
    ('sans dates', {'avis': [dict(AV, du=None)]}, AR),
    ('avis nul', {'avis': [None, 5, 'x']}, AR),
    ('résumé avec balise', {'avis': [dict(AV, resume='<script>x</script>')]}, AR),
    ('fichier absent', {'err': 1}, AR),
    ('sans avis', {'avis': []}, AR),
    ('forfait', {'avis': [AV]}, dict(AR, category='forfait')),
    ('sans date de départ', {'avis': [AV]}, dict(AR, date_start=None)),
    ('quatre avis', {'avis': [dict(AV, resume='N%d' % i) for i in range(4)]}, AR),
]
JS = SRC + '\nconst CAS=' + json.dumps(CAS) + ';\nconsole.log(JSON.stringify(CAS.map(([n,f,d])=>{GR.d=f;return grHtml(d)})));\n'
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 't.js'); open(f, 'w', encoding='utf-8').write(JS)
    r = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if r.returncode != 0:
    print('ÉCHEC  node : ' + r.stderr.strip()[-300:]); sys.exit(1)
S = dict(zip([c[0] for c in CAS], json.loads(r.stdout)))
check('destination ou origine touchée : la ligne apparaît avec source et date de lecture',
      all(x in S['destination touchée'] for x in ('⚠', 'BCN', 'https://exemple.test/greve', 'source officielle, lue le', "rien n'est ajouté")) and 'YUL' in S['origine touchée'], S['destination touchée'])
check('autre aéroport, hors des dates : rien', all(S[k] == '' for k in ('autre aéroport', 'avant le départ', 'après le retour')))
check('bornes incluses (jour du départ, jour du retour, aller simple)', all(S[k] != '' for k in ('jour du départ', 'jour du retour', 'aller simple, jour exact')) and S['aller simple, autre jour'] == '')
check('avis mal formé (source non https, sans lecture, sans résumé, sans aéroports ou dates, nul) : rien',
      all(S[k] == '' for k in ('source non https', 'sans date de lecture', 'résumé vide', 'sans aéroports', 'sans dates', 'avis nul')))
check('texte avec balise : échappé', '<script>' not in S['résumé avec balise'] and '&lt;script&gt;' in S['résumé avec balise'], S['résumé avec balise'])
check('fichier absent, sans avis, forfait, sans date : rien', all(S[k] == '' for k in ('fichier absent', 'sans avis', 'forfait', 'sans date de départ')))
check('jamais « aucune grève » ni chiffre de coût', not any(re.search(r'aucune grève|\$', v) for v in S.values()))
check('trois lignes au plus', S['quatre avis'].count('<p class="note">') == 3, S['quatre avis'].count('<p class="note">'))
sys.exit(0 if ok else 1)
