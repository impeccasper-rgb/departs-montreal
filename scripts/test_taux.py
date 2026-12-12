"""Test de la conversion indicative d'un coût lu en devise étrangère (index.html : txCad, utilisée par enFiche) et de scripts/fetch_taux.py : hors ligne, sans réseau.

Le code de la page est extrait puis exécuté par node. Cas : un taux frais convertit (20 GBP, environ 37 $ CA, taux, date et source affichés) ; passé peremption_jours,
dans le futur, sans source https, sans date, taux nul ou texte, devise CAD ou invalide, montant nul ou texte, fichier absent : aucune conversion ; rien n'est ajouté au prix.
Lancement : python scripts/test_taux.py (code de sortie 1 au moindre échec ; la partie node est sautée sans échec si node est absent ; appelé par smoke_test.py).
"""
import datetime, importlib.util, json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


# --- fichier réel
T = json.load(open(os.path.join(ROOT, 'data', 'taux_change.json'), encoding='utf-8'))
g = T.get('taux', {}).get('GBP', {})
check('fichier réel : GBP lu (taux > 0, source https, dates, péremption de 1 à 14 jours)',
      isinstance(g.get('cad'), (int, float)) and 0 < g['cad'] < 1000 and str(g.get('src', '')).startswith('https://www.bankofcanada.ca/')
      and re.match(r'^\d{4}-\d{2}-\d{2}$', g.get('date', '')) and re.match(r'^\d{4}-\d{2}-\d{2}$', g.get('lu', ''))
      and isinstance(T.get('peremption_jours'), int) and 1 <= T['peremption_jours'] <= 14, g)

# --- scripts/fetch_taux.py : analyse de la réponse de l'API Valet (aucun réseau)
spec = importlib.util.spec_from_file_location('fetch_taux', os.path.join(ROOT, 'scripts', 'fetch_taux.py'))
ft = importlib.util.module_from_spec(spec); spec.loader.exec_module(ft)
J = datetime.date(2026, 12, 11)
OBS = lambda d, v: {'observations': [{'d': '2026-12-01', 'FXGBPCAD': {'v': '1.0'}}, {'d': d, 'FXGBPCAD': {'v': v}}]}
check('Valet : dernière observation lue', ft.parse(OBS('2026-12-11', '1.8570'), 'GBP', J) == (1.857, '2026-12-11'))
check('Valet : observation de la veille ou du week-end acceptée (10 jours au plus)', ft.parse(OBS('2026-12-04', '1.85'), 'GBP', J) == (1.85, '2026-12-04'))
check('Valet : trop vieille, future, taux nul, négatif, texte, date mal formée, série absente, vide : refusées',
      all(ft.parse(x, 'GBP', J) is None for x in (OBS('2026-11-20', '1.85'), OBS('2026-12-20', '1.85'), OBS('2026-12-11', '0'), OBS('2026-12-11', '-1'),
                                                  OBS('2026-12-11', 'abc'), OBS('11-12-2026', '1.85'), {'observations': [{'d': '2026-12-11'}]}, {'observations': []}, {}, None, [])))
check('Valet : autre devise non lue avec la mauvaise série', ft.parse(OBS('2026-12-11', '1.8'), 'EUR', J) is None)

# --- page : txCad et la ligne du Royaume-Uni
if not shutil.which('node'):
    print('SAUTÉ  node absent : partie « page » du test de conversion non exécutée')
    sys.exit(0 if ok else 1)
h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
a, t0, b, c = h.find('const EN={'), h.find('function txCad('), h.find('function enHtml('), h.find('/* prix pour plusieurs voyageurs')
if min(a, t0, b, c) < 0 or not a < b < c:
    print('ÉCHEC  txCad() ou enHtml() introuvable dans index.html'); sys.exit(1)
une = lambda m: re.search(m, h, re.M).group(0)
SRC = '\n'.join([une(r'^const esc=.*$'), une(r'^const url=.*$'), une(r'^const pd=.*$'), "const PTF=new Intl.NumberFormat('fr-CA');",
                 "const fmtD=new Intl.DateTimeFormat('fr-CA',{day:'numeric',month:'short'});", "function enDw(){}",
                 h[a:h.find('\n', h.find('\n', a) + 1)], h[b:c]])
today = datetime.date.today()  # même fuseau que node : l'âge du taux se compte en jours civils, pas en heures
jour = lambda n: (today - datetime.timedelta(days=n)).isoformat()
TX = lambda **k: {'peremption_jours': 7, 'taux': {'GBP': dict({'cad': 1.857, 'date': jour(0), 'lu': jour(0), 'src': 'https://exemple.test/taux'}, **k)}}
CAS = [  # (nom, EN.tx, montant, devise)
    ('frais', TX(), 20, 'GBP'), ('veille', TX(date=jour(1)), 20, 'GBP'), ('7 jours', TX(date=jour(7)), 20, 'GBP'),
    ('8 jours', TX(date=jour(8)), 20, 'GBP'), ('30 jours', TX(date=jour(30)), 20, 'GBP'), ('futur', TX(date=jour(-5)), 20, 'GBP'),
    ('source http', TX(src='http://exemple.test/taux'), 20, 'GBP'), ('sans source', TX(src=None), 20, 'GBP'),
    ('sans date', TX(date=None), 20, 'GBP'), ('sans lecture', TX(lu=None), 20, 'GBP'),
    ('taux nul', TX(cad=0), 20, 'GBP'), ('taux texte', TX(cad='1.857'), 20, 'GBP'), ('taux énorme', TX(cad=99999), 20, 'GBP'),
    ('péremption absente', {'taux': TX()['taux']}, 20, 'GBP'), ('péremption 0', dict(TX(), peremption_jours=0), 20, 'GBP'),
    ('péremption 99', dict(TX(), peremption_jours=99), 20, 'GBP'),
    ('fichier absent', None, 20, 'GBP'), ('devise absente du fichier', TX(), 20, 'EUR'), ('devise CAD', TX(), 20, 'CAD'),
    ('devise invalide', TX(), 20, 'gbp'), ('devise héritée', TX(), 20, 'constructor'), ('montant nul', TX(), 0, 'GBP'),
    ('montant texte', TX(), '20', 'GBP'), ('balise dans la source', TX(src='https://exemple.test/"><script>x</script>'), 20, 'GBP'),
]
REEL = json.load(open(os.path.join(ROOT, 'data', 'entree.json'), encoding='utf-8'))
JS = (SRC + '\nconst CAS=' + json.dumps(CAS) + ';\nconst REEL=' + json.dumps(REEL) + ';\nconst FRAIS=' + json.dumps(TX()) + ';\nconst PERIME=' + json.dumps(TX(date=jour(30))) + ';\n'
      "console.log(JSON.stringify({c:CAS.map(([n,t,m,d])=>{EN.tx=t;return txCad(m,d)}),"
      "uk:(EN.d=REEL,EN.tx=FRAIS,enHtml({country:'Royaume-Uni',price_cad:900})),uk2:(EN.tx=PERIME,enHtml({country:'Royaume-Uni',price_cad:900})),"
      "uk3:(EN.tx=null,enHtml({country:'Royaume-Uni',price_cad:900})),mx:(EN.tx=FRAIS,enHtml({country:'Mexique',price_cad:900}))}))")
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 't.js'); open(f, 'w', encoding='utf-8').write(JS)
    r = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if r.returncode != 0:
    print('ÉCHEC  node : ' + ' | '.join(l[:160] for l in r.stderr.splitlines() if l.strip() and not l.lstrip().startswith(('at ', 'console.log')))[:500]); sys.exit(1)
OUT = json.loads(r.stdout)
S = dict(zip([x[0] for x in CAS], OUT['c']))
check('taux frais : environ 37 $ CA, taux en virgule, date, source https et date de lecture affichés',
      all(x in S['frais'] for x in ('environ 37 $ CA', 'Banque du Canada', '1 GBP = 1,857 $ CA', 'https://exemple.test/taux', 'source lue le')), S['frais'])
check('taux de la veille et de 7 jours : conversion affichée', 'environ 37' in S['veille'] and 'environ 37' in S['7 jours'])
check('8 jours, 30 jours, date future : aucune conversion', all(S[k] == '' for k in ('8 jours', '30 jours', 'futur')))
check('source http ou absente, sans date, sans lecture, taux nul, texte ou énorme : aucune conversion',
      all(S[k] == '' for k in ('source http', 'sans source', 'sans date', 'sans lecture', 'taux nul', 'taux texte', 'taux énorme')))
check('péremption absente, 0 ou 99, fichier absent : aucune conversion', all(S[k] == '' for k in ('péremption absente', 'péremption 0', 'péremption 99', 'fichier absent')))
check('devise absente du fichier, CAD, invalide ou héritée ; montant nul ou texte : aucune conversion',
      all(S[k] == '' for k in ('devise absente du fichier', 'devise CAD', 'devise invalide', 'devise héritée', 'montant nul', 'montant texte')))
check('adresse de source échappée', '<script>' not in S['balise dans la source'], S['balise dans la source'])
check('Royaume-Uni (fichier réel) : coût lu 20 GBP avec la conversion indicative, « pas ajouté au prix affiché »',
      all(x in OUT['uk'] for x in ('coût lu : 20 GBP', 'environ 37 $ CA', 'pas ajouté au prix affiché')), OUT['uk'][:400])
check('Royaume-Uni avec taux périmé ou sans fichier : 20 GBP sans conversion', all('coût lu : 20 GBP' in OUT[k] and 'environ' not in OUT[k] for k in ('uk2', 'uk3')))
check('Mexique : aucune conversion (aucun coût lu)', 'environ' not in OUT['mx'] and 'coût lu' not in OUT['mx'])
sys.exit(0 if ok else 1)
