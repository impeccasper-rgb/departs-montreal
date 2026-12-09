"""Test de la ligne « Assurance maladie voyage et absence du Québec » (index.html : asHtml) : hors ligne, sans réseau.

Le code testé est celui de la page, extrait puis exécuté par node. Cas : la ligne apparaît à 14 nuits ou plus hors du Canada, pas à 13 ni à 5,
jamais pour le Canada ni sans durée ; sans règle lue (texte, https, date) aucune règle ni chiffre n'est affiché ; une règle lue s'affiche avec sa source
et sa date ; une source non https ou un texte avec balises ne passe pas ; fichier absent = seuil par défaut de 14 nuits.
Lancement : python scripts/test_assurance.py (code de sortie 1 au moindre échec ; sauté sans échec si node est absent ; appelé par smoke_test.py).
"""
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


if not shutil.which('node'):
    print('SAUTÉ  node absent : test de la ligne « assurance » non exécuté')
    sys.exit(0)
h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
a, b = h.find('const AS={'), h.find('function asDw(){')
if a < 0 or b < a:
    print('ÉCHEC  asHtml() introuvable dans index.html'); sys.exit(1)
une = lambda m: re.search(m, h, re.M).group(0)
SRC = '\n'.join([une(r'^const esc=.*$'), une(r'^const url=.*$'), une(r'^const pd=.*$'),
                 "const fmtD=new Intl.DateTimeFormat('fr-CA',{dateStyle:'long'});const nightsOf=d=>+d.nights||null;", h[a:b]])
LU = {'texte': "Règle d'essai de 183 jours", 'jours_absence': 183, 'src': 'https://exemple.test/ramq', 'lu': '2099-01-01'}
CAS = [  # (nom, données du fichier, offre)
    ('Mexique 14 nuits', {'seuil_nuits': 14}, {'country': 'Mexique', 'nights': 14}),
    ('Mexique 13 nuits', {'seuil_nuits': 14}, {'country': 'Mexique', 'nights': 13}),
    ('Mexique 5 nuits', {'seuil_nuits': 14}, {'country': 'Mexique', 'nights': 5}),
    ('Canada 20 nuits', {'seuil_nuits': 14}, {'country': 'Canada', 'nights': 20}),
    ('sans durée', {'seuil_nuits': 14}, {'country': 'Mexique'}),
    ('sans pays', {'seuil_nuits': 14}, {'nights': 20}),
    ('règle lue', {'seuil_nuits': 14, 'regle': LU}, {'country': 'Japon', 'nights': 21}),
    ('règle non https', {'seuil_nuits': 14, 'regle': dict(LU, src='http://exemple.test/ramq')}, {'country': 'Japon', 'nights': 21}),
    ('règle sans date', {'seuil_nuits': 14, 'regle': dict(LU, lu=None)}, {'country': 'Japon', 'nights': 21}),
    ('règle avec balise', {'seuil_nuits': 14, 'regle': dict(LU, texte='<script>x</script>')}, {'country': 'Japon', 'nights': 21}),
    ('seuil 21 à 14 nuits', {'seuil_nuits': 21}, {'country': 'Japon', 'nights': 14}),
    ('fichier absent à 14 nuits', {'err': 1}, {'country': 'Japon', 'nights': 14}),
    ('fichier absent à 13 nuits', {'err': 1}, {'country': 'Japon', 'nights': 13}),
]
JS = SRC + '\nconst CAS=' + json.dumps(CAS) + ';\nconsole.log(JSON.stringify(CAS.map(([n,f,d])=>{AS.d=f;return asHtml(d)})));\n'
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 't.js'); open(f, 'w', encoding='utf-8').write(JS)
    r = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if r.returncode != 0:
    print('ÉCHEC  node : ' + r.stderr.strip()[-300:]); sys.exit(1)
S = dict(zip([c[0] for c in CAS], json.loads(r.stdout)))
check('14 nuits hors Canada : la ligne apparaît avec le lien RAMQ', '🏥' in S['Mexique 14 nuits'] and 'ramq.gouv.qc.ca' in S['Mexique 14 nuits'], S['Mexique 14 nuits'])
check('13 et 5 nuits : rien', S['Mexique 13 nuits'] == '' and S['Mexique 5 nuits'] == '')
check('Canada, sans durée, sans pays : rien', S['Canada 20 nuits'] == '' and S['sans durée'] == '' and S['sans pays'] == '')
check('sans règle lue : aucun chiffre ni « source officielle »', not re.search(r'\d', re.sub(r'<[^>]*>', '', S['Mexique 14 nuits'])) and 'source officielle' not in S['Mexique 14 nuits'], S['Mexique 14 nuits'])
check('règle lue : texte, source et date affichés', all(x in S['règle lue'] for x in ("Règle d&#39;essai de 183 jours", 'https://exemple.test/ramq', 'source officielle, lue le')), S['règle lue'])
check('règle non https ou sans date : aucune règle affichée', "183" not in S['règle non https'] and "183" not in S['règle sans date'])
check('texte avec balise : échappé', '<script>' not in S['règle avec balise'] and '&lt;script&gt;' in S['règle avec balise'], S['règle avec balise'])
check('seuil du fichier respecté (21 nuits)', S['seuil 21 à 14 nuits'] == '')
check('fichier absent : seuil par défaut de 14 nuits', '🏥' in S['fichier absent à 14 nuits'] and S['fichier absent à 13 nuits'] == '')
sys.exit(0 if ok else 1)
