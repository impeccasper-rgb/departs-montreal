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
    ('Paris code PAR', {'villes': {'CDG': dict(V, nom='Paris', station='Paris-Montsouris', tmax=TM)}}, dict(D, destination='PAR', destination_city='Paris')),
    ('PAR sans fiche CDG', F, dict(D, destination='PAR', destination_city='Paris')),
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

# ---------- option « Chaleur » : clDeal / clT / chOk / chNote (mêmes fonctions que la page) ----------
FR = [-3.0, -2.0, 2.0, 8.0, 14.0, 18.0, 21.0, 20.0, 15.0, 9.0, 3.0, -1.0]
VF = dict(V, nom='Oslo', tmax=FR)
FC = {'villes': {'CUN': V, 'OSL': VF}}
DC = dict(D, destination='OSL', destination_city='Oslo', date_start='2099-01-10', date_end='2099-01-17')
CH = [  # (nom, données du fichier, offre, température attendue ; None = pas de valeur lue)
    ('chaude', FC, D, 29.3),
    ('froide', FC, DC, -3.0),
    ('froide en été', FC, dict(DC, date_start='2099-07-10', date_end='2099-07-17'), 21.0),
    ('sans donnée : ville non listée', FC, dict(D, destination='LIS'), None),
    ('mois non lu', {'villes': {'CUN': dict(V, tmax=TM[:1] + [None] + TM[2:])}}, D, None),
    ('validité (pas un itinéraire exact)', FC, dict(D, date_end='2099-05-01'), None),
    ('trajet à étapes', FC, dict(D, destination_city='Lisbonne → Madrid'), None),
    ('fichier absent', {'err': 1}, D, None),
    ('fichier pas encore lu', None, D, None),
    ('source non https', {'villes': {'CUN': dict(V, src='http://exemple.test/cun')}}, D, None),
    ('valeur texte', {'villes': {'CUN': dict(V, tmax=TM[:1] + ['29.3'] + TM[2:])}}, D, None),
    ('clé héritée', {'villes': {}}, dict(D, destination='constructor'), None),
]
NOTES = [(c, n, u) for c in ('', '25') for n in (0, 1, 3) for u in (0, 1)] + [('<b>', 2, 0)]
JS2 = SRC + '\nconst CH=' + json.dumps([[c[0], c[1], c[2]] for c in CH]) + ';\nconst out={t:CH.map(([n,f,d])=>{CL.d=f;return clDeal(d)}),'
JS2 += 'k:[]};CL.d=FC_;out.k=[clT("CUN",0),clT("CUN",11),clT("CUN",12),clT("CUN",-1),clT("cun",0),clT("CUN",0.5),clT("XXX",0),clT(null,0)];'
JS2 += 'CL.d={villes:{CDG:Object.assign({},V_,{nom:"Paris"})}};out.p=[clT("PAR",0),clT("CDG",0),clT("par",0),clT("ORY",0),clT("PAR",12)];CL.d=FC_;out.p.push(clT("PAR",0));'
JS2 += 'CL.d={villes:{FCO:V_,HND:V_,MCO:V_}};out.v=[clT("ROM",0),clT("TYO",0),clT("ORL",0),clT("NRT",0),clT("FCO",0)];CL.d={villes:{}};out.v.push(clT("ROM",0),clT("TYO",0));CL.d=FC_;'
JS2 += 'out.o=[chOk("15"),chOk(20),chOk("25"),chOk("30"),chOk("22"),chOk(null),chOk("x"),chOk("")];'
JS2 += 'out.n={};const NT=' + json.dumps(NOTES) + ';CL.d=null;out.n.encours=chNote("25",0);CL.d={err:1};out.n.err=chNote("25",0);CL.d=FC_;out.n.liste=NT.map(([c,n,u])=>chNote(c,n,u));CL.d={villes:{CUN:V_}};out.n.une=chNote("25",1);console.log(JSON.stringify(out));\n'
JS2 = 'const FC_=' + json.dumps(FC) + ',V_=' + json.dumps(V) + ';\n' + JS2
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 't2.js'); open(f, 'w', encoding='utf-8').write(JS2)
    r2 = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if r2.returncode != 0:
    print('ÉCHEC  node (chaleur) : ' + r2.stderr.strip()[-300:]); sys.exit(1)
O = json.loads(r2.stdout)
T = dict(zip([c[0] for c in CH], O['t']))
check('chaude : la température du mois d\'arrivée est lue et garde l\'offre à 25 °C', T['chaude'] == 29.3 and T['chaude'] >= 25, T['chaude'])
check('froide : lue (donc écartée par seuil, pas « sans donnée ») ; même ville en été : valeur d\'été',
      T['froide'] == -3.0 and T['froide'] < 15 and T['froide en été'] == 21.0 and T['froide en été'] >= 20)
check('sans donnée, mois non lu, validité, trajet à étapes, fichier absent ou pas encore lu, source non https, valeur texte, clé héritée : aucune température (jamais supposée)',
      all(T[c[0]] is None for c in CH if c[3] is None), {c[0]: T[c[0]] for c in CH if c[3] is not None and False} or [c[0] for c in CH if T[c[0]] is not None and c[3] is None])
check('clT : mois 0 à 11 seulement, code en 3 majuscules, ville lue seulement', O['k'] == [28.5, 28.9, None, None, None, None, None, None], O['k'])
check('Paris : le code « toute la ville » PAR des billets du marché lit la fiche CDG (même ville) ; sans fiche CDG, ou code ORY/minuscules/mois 12 : rien',
      O['p'] == [28.5, 28.5, None, None, None, None], O['p'])
check('ligne du tiroir : une offre PAR affiche la normale de Paris ; sans fiche CDG, rien',
      'En février à Paris' in S['Paris code PAR'] and 'environ 29 °C' in S['Paris code PAR'] and S['PAR sans fiche CDG'] == '', (S['Paris code PAR'][:80], S['PAR sans fiche CDG']))
check('autres codes « toute la ville » : ROM lit FCO, TYO lit HND, ORL lit MCO (même ville) ; NRT (autre aéroport, autre station) et fiches absentes : rien',
      O['v'] == [28.5, 28.5, 28.5, None, 28.5, None, None], O['v'])
check('chOk : 15, 20, 25 ou 30 seulement', O['o'] == ['15', '20', '25', '30', '', '', '', ''], O['o'])
N = O['n']
check('note : « lecture en cours » avant le chargement, « ignoré » si le fichier manque', 'en cours' in N['encours'] and 'indisponibles' in N['err'] and 'ignoré' in N['err'], (N['encours'], N['err']))
LST = dict(zip(NOTES, N['liste']))
check('note : aucun critère = rien', all(v == '' for k, v in LST.items() if k[0] == '') and sum(1 for k in LST if k[0] == '') == 6, LST)
check('note : compte et accord (0 offre écartée, 1 offre écartée, 3 offres écartées) et villes lues', '0 offre écartée' in LST[('25', 0, 0)] and '1 offre écartée' in LST[('25', 1, 0)] and '3 offres écartées' in LST[('25', 3, 0)] and '2 villes lues' in LST[('25', 3, 0)] and '1 ville lue' in N['une'], (LST[('25', 3, 0)], N['une']))
check('note : « normale climatique, pas une prévision » et « faute de température lue » toujours dits', all('pas une prévision' in v and 'faute de température lue' in v for v in N['liste'] if v), N['liste'][:2])
check('note : les combinaisons du planificateur ne sont mentionnées que dans le formulaire (3e argument)', 'combinaisons' in LST[('25', 1, 1)] and 'combinaisons' not in LST[('25', 1, 0)])
check('note : critère échappé', all('<b>' not in v for v in N['liste']) and '&lt;b&gt;' in N['liste'][-1], N['liste'][-1])
# garde-fous de structure : le filtre n'est branché qu'avec des températures lues et compte ce qu'il écarte ; la mémorisation et le formulaire suivent
check('explore() : filtre seulement si le fichier est lu ; compte les offres sans température', "if(X.chaud!==''&&clOk()){const t=clDeal(d);if(t===null){explore.nd++;return false}if(t<+X.chaud)return false}" in h)
check('billets du marché : même règle avec le mois de départ et le code d\'arrivée ; combinaisons écartées', "const t=clT(H,a.getMonth());if(t===null){uRt.nd++;continue}" in h and "cb=UQ.chaud!==''&&clOk()?[]:uCombos" in h)
check('mémorisation : état de l\'Explorer assaini, recherche enregistrée, clé de calcul', "X.chaud=chOk(X.chaud)" in h and "c:g('schaud')" in h and "set('schaud',s.c,1)" in h and 'UQ.chaud,clOk()?1:0' in h)
check('formulaire et Explorer : mêmes seuils que chOk', all(('value="%s"' % v) in h for v in ('15', '20', '25', '30')) and 'id="schaud"' in h and 'id="xch"' in h and "xch:'chaud'" in h)
check('aucune température écrite dans le code de la page (valeurs seulement dans data/climat.json)', not re.search(r"\btmax\s*:\s*\[", h))
sys.exit(0 if ok else 1)
