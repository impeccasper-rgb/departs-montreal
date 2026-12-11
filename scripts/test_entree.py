"""Test de la ligne « Autorisation d'entrée » (index.html : enHtml), partie ETIAS : hors ligne, sans réseau.

Le code testé est celui de la page, extrait puis exécuté par node. Cas : un pays de la liste lue affiche l'ETIAS (statut, frais, source, date de lecture) ;
un pays hors liste, le Canada, un territoire d'outre-mer, un fichier absent ou mal formé affichent seulement « à vérifier » ; la fiche d'un pays prime sur l'ETIAS ;
rien n'est ajouté au prix ; texte échappé.
Lancement : python scripts/test_entree.py (code de sortie 1 au moindre échec ; sauté sans échec si node est absent ; appelé par smoke_test.py).
"""
import json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else ' : ' + str(detail)[:300]))
    ok &= bool(cond)


if not shutil.which('node'):
    print('SAUTÉ  node absent : test de la ligne « autorisation d\'entrée » non exécuté')
    sys.exit(0)
h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
a, b, c = h.find('const EN={'), h.find('function enHtml('), h.find('/* prix pour plusieurs voyageurs')
if min(a, b, c) < 0 or not a < b < c:
    print('ÉCHEC  enHtml() introuvable dans index.html'); sys.exit(1)
une = lambda m: re.search(m, h, re.M).group(0)
SRC = '\n'.join([une(r'^const esc=.*$'), une(r'^const url=.*$'), une(r'^const pd=.*$'), "const PTF=new Intl.NumberFormat('fr-CA');",
                 "const fmtD=new Intl.DateTimeFormat('fr-CA',{day:'numeric',month:'short'});", "function enDw(){}",
                 h[a:h.find('\n', h.find('\n', a) + 1)], h[b:c]])
UE = {'nom': 'ETIAS (espace Schengen)', 'statut': "pas encore en service", 'montant': 20, 'devise': 'EUR', 'validite': '3 ans',
      'src': 'https://exemple.test/etias', 'lu': '2099-12-20', 'pays': ['Espagne', 'Portugal', 'France']}
F = {'avis': 'https://voyage.gc.ca/destinations', 'ue': UE, 'pays': {}}
D = {'country': 'Espagne', 'price_cad': 1200}
CAS = [  # (nom, données du fichier, offre)
    ('pays listé', F, D),
    ('deux pays listés', F, dict(D, country='Portugal / Espagne')),
    ('un des deux hors liste', F, dict(D, country='Portugal / Maroc')),
    ('pays hors liste', F, dict(D, country='Mexique')),
    ('outre-mer', F, dict(D, country='Martinique (France)')),
    ('Canada', F, dict(D, country='Canada')),
    ('sans pays', F, {'price_cad': 900}),
    ('fichier absent', {'pays': {}, 'err': 1}, D),
    ('ue absent', {'avis': F['avis'], 'pays': {}}, D),
    ('liste absente', dict(F, ue=dict(UE, pays=None)), D),
    ('liste vide', dict(F, ue=dict(UE, pays=[])), D),
    ('source non https', dict(F, ue=dict(UE, src='http://exemple.test/etias')), D),
    ('sans date de lecture', dict(F, ue=dict(UE, lu=None)), D),
    ('statut vide', dict(F, ue=dict(UE, statut='')), D),
    ('frais nul', dict(F, ue=dict(UE, montant=0)), D),
    ('devise invalide', dict(F, ue=dict(UE, devise='euro')), D),
    ('frais texte', dict(F, ue=dict(UE, montant='20')), D),
    ('balise', dict(F, ue=dict(UE, statut='<script>x</script>')), D),
    ('fiche du pays prime', dict(F, pays={'Espagne': {'exigence': 'Rien à faire', 'src': 'https://exemple.test/es', 'lu': '2099-12-21'}}), D),
    ('clé héritée', F, dict(D, country='constructor')),
    ('clé composée, deux fiches lues', dict(F, pays={'Panama': {'exigence': 'Rien à demander A', 'src': 'https://exemple.test/pa', 'lu': '2099-12-21'}, 'Colombie': {'exigence': 'Formulaire en ligne B', 'src': 'https://exemple.test/co', 'lu': '2099-12-21'}}), dict(D, country='Panama / Colombie')),
    ('clé composée, une fiche sur deux', dict(F, pays={'Panama': {'exigence': 'Rien à demander A', 'src': 'https://exemple.test/pa', 'lu': '2099-12-21'}}), dict(D, country='Panama / Colombie')),
    ('clé composée, une fiche sans source https', dict(F, pays={'Panama': {'exigence': 'Rien à demander A', 'src': 'https://exemple.test/pa', 'lu': '2099-12-21'}, 'Colombie': {'exigence': 'B', 'src': 'http://exemple.test/co', 'lu': '2099-12-21'}}), dict(D, country='Panama / Colombie')),
    ('clé composée, balise dans le pays', dict(F, pays={'<i>x</i>': {'exigence': 'A', 'src': 'https://exemple.test/x', 'lu': '2099-12-21'}, 'Colombie': {'exigence': 'B', 'src': 'https://exemple.test/co', 'lu': '2099-12-21'}}), dict(D, country='<i>x</i> / Colombie')),
]
FICHE = {'exigence': 'Visa non exigé', 'src': 'https://exemple.test/mx', 'lu': '2099-12-20', 'avant_depart': False}
FIL = [  # (nom, fichier, offre) : filtre « sans visa ni autorisation à demander d'avance »
    ('fiche false', {'pays': {'Mexique': FICHE}}, {'country': 'Mexique'}),
    ('fiche true', {'pays': {'Mexique': dict(FICHE, avant_depart=True)}}, {'country': 'Mexique'}),
    ('champ absent', {'pays': {'Mexique': {k: v for k, v in FICHE.items() if k != 'avant_depart'}}}, {'country': 'Mexique'}),
    ('false en texte', {'pays': {'Mexique': dict(FICHE, avant_depart='false')}}, {'country': 'Mexique'}),
    ('sans source https', {'pays': {'Mexique': dict(FICHE, src='http://exemple.test/mx')}}, {'country': 'Mexique'}),
    ('sans date', {'pays': {'Mexique': dict(FICHE, lu=None)}}, {'country': 'Mexique'}),
    ('exigence vide', {'pays': {'Mexique': dict(FICHE, exigence='')}}, {'country': 'Mexique'}),
    ('fichier absent', {'pays': {}, 'err': 1}, {'country': 'Mexique'}),
    ('Canada sans fichier', {'pays': {}, 'err': 1}, {'country': 'Canada'}),
    ('deux pays dont un true', {'pays': {'Mexique': FICHE, 'Cuba': dict(FICHE, avant_depart=True)}}, {'country': 'Mexique / Cuba'}),
]
REEL = json.load(open(os.path.join(ROOT, 'data', 'entree.json'), encoding='utf-8'))  # fichier réel : fiches des pays lues sur voyage.gc.ca
PAYS = ['Mexique', 'Thaïlande', 'Japon', 'États-Unis', 'Royaume-Uni', 'République dominicaine', 'Cuba', 'Maroc', 'Turquie', 'Émirats arabes unis']
JS = (SRC + '\nconst CAS=' + json.dumps(CAS) + ';\nconst REEL=' + json.dumps(REEL) + ';\nconst PAYS=' + json.dumps(PAYS) + ';\nconst FIL=' + json.dumps(FIL) + ';\n'
      "console.log(JSON.stringify({c:CAS.map(([n,f,d])=>{EN.d=f;return enHtml(d)}),r:PAYS.concat(['Madagascar','Canada','Panama / Colombie','Panama / Madagascar']).map(p=>{EN.d=REEL;return enHtml({country:p,price_cad:1200})}),"
      "f:FIL.map(([n,f,c])=>{EN.d=f;return sansDemarche(c)}),g:PAYS.concat(['Madagascar','Canada','Canada / Mexique','Mexique / Royaume-Uni','Espagne','constructor','Martinique (France)',null]).map(p=>{EN.d=REEL;return sansDemarche(p===null?{price_cad:900}:{country:p})}),n:(()=>{EN.d=null;EN.l=true;return sansDemarche({country:'Mexique'})})()}));\n")
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 't.js'); open(f, 'w', encoding='utf-8').write(JS)
    r = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if r.returncode != 0:
    print('ÉCHEC  node : ' + ' | '.join(l[:160] for l in r.stderr.splitlines() if l.strip() and not l.lstrip().startswith(('at ', 'console.log')))[:500]); sys.exit(1)
OUT = json.loads(r.stdout)
S = dict(zip([x[0] for x in CAS], OUT['c']))
R = dict(zip(PAYS + ['Madagascar', 'Canada', 'Panama / Colombie', 'Panama / Madagascar'], OUT['r']))
GEN = lambda s: 'à vérifier avant de réserver' in s and 'ETIAS' not in s and 'voyage.gc.ca' in s
check('pays listé : ETIAS, statut, frais, validité, source et date de lecture affichés',
      all(x in S['pays listé'] for x in ('🛂', 'ETIAS (espace Schengen)', 'pas encore en service', '20 EUR', 'valable 3 ans', 'https://exemple.test/etias', 'source officielle, lue le', "rien n'est ajouté")), S['pays listé'])
check('deux pays tous listés : ETIAS', 'ETIAS' in S['deux pays listés'])
check('un pays sur deux hors liste, pays hors liste, outre-mer, liste absente ou vide, fichier absent, ue absent, clé héritée : « à vérifier » seulement',
      all(GEN(S[k]) for k in ('un des deux hors liste', 'pays hors liste', 'outre-mer', 'liste absente', 'liste vide', 'fichier absent', 'ue absent', 'clé héritée')))
check('Canada, offre sans pays : rien', S['Canada'] == '' and S['sans pays'] == '')
check('source non https, sans date de lecture, statut vide : jamais l\'ETIAS', all(GEN(S[k]) for k in ('source non https', 'sans date de lecture', 'statut vide')))
check('frais nul, devise invalide, frais texte : ETIAS sans montant', all('ETIAS' in S[k] and 'frais annoncés' not in S[k] for k in ('frais nul', 'devise invalide', 'frais texte')))
check('texte avec balise : échappé', '<script>' not in S['balise'] and '&lt;script&gt;' in S['balise'], S['balise'])
check('la fiche du pays prime sur l\'ETIAS', 'Rien à faire' in S['fiche du pays prime'] and 'ETIAS' not in S['fiche du pays prime'])
check('jamais le prix du billet ni une date d\'entrée en vigueur inventée', not any(re.search(r'1\s?200|entrée en vigueur|2027', v) for v in S.values()))
check('fichier réel : les 10 pays lus affichent leur exigence, la source voyage.gc.ca et la date de lecture',
      all(p in REEL['pays'] and '🛂' in R[p] and 'source officielle, lue le' in R[p] and 'https://voyage.gc.ca/destinations/' in R[p] and REEL['pays'][p]['exigence'].split(' ')[0] in R[p] for p in PAYS),
      {p: R[p][:120] for p in PAYS if p not in REEL['pays'] or 'source officielle' not in R[p]})
check('fichier réel : chaque fiche est sur voyage.gc.ca, datée, sans balise et sans prix', all(re.match(r'^https://voyage\.gc\.ca/destinations/[a-z-]+$', v['src']) and re.match(r'^\d{4}-\d{2}-\d{2}$', v['lu']) and '<' not in v['exigence'] and '$' not in v['exigence'] for v in REEL['pays'].values()))
check('fichier réel : un pays sans fiche ni ETIAS (Madagascar) reste « à vérifier », le Canada rien', GEN(R['Madagascar']) and R['Canada'] == '')
check('fichier réel : le prix du billet n\'est jamais affiché', not any('1 200' in v or '1200' in v for v in R.values()))
FIL_ATT = [True, False, False, False, False, False, False, False, True, False]
check('filtre « sans démarche » : fiche false passe ; true, champ absent, texte, source non https, sans date, exigence vide, fichier absent, pays à fiche true : non ; Canada : oui',
      OUT['f'] == FIL_ATT, dict(zip([x[0] for x in FIL], OUT['f'])))
SANS = [p for p in PAYS if REEL['pays'][p].get('avant_depart') is False]
check('fichier réel : le filtre laisse passer les 7 pays lus sans visa ni autorisation d\'avance, le Canada et « Canada / Mexique » ; jamais Royaume-Uni, Cuba, Émirats, un pays sans fiche, pays de l\'ETIAS, outre-mer, clé héritée, offre sans pays',
      dict(zip(PAYS + ['Madagascar', 'Canada', 'Canada / Mexique', 'Mexique / Royaume-Uni', 'Espagne', 'constructor', 'Martinique (France)', 'sans pays'], OUT['g']))
      == dict(zip(PAYS + ['Madagascar', 'Canada', 'Canada / Mexique', 'Mexique / Royaume-Uni', 'Espagne', 'constructor', 'Martinique (France)', 'sans pays'], [p in SANS for p in PAYS] + [False, True, True, False, False, False, False, False])),
      OUT['g'])
check('fichier réel : exactement Mexique, Thaïlande, Japon, États-Unis, République dominicaine, Maroc, Turquie sont « sans démarche » ; Royaume-Uni et Cuba « d\'avance » ; Émirats non tranchés',
      SANS == ['Mexique', 'Thaïlande', 'Japon', 'États-Unis', 'République dominicaine', 'Maroc', 'Turquie']
      and REEL['pays']['Royaume-Uni'].get('avant_depart') is True and REEL['pays']['Cuba'].get('avant_depart') is True and 'avant_depart' not in REEL['pays']['Émirats arabes unis'])
check('fichier réel : un pays à avant_depart false ne parle ni d\'AVE ni de visa exigé', not any(re.search(r'\bAVE\b|autorisation de voyage|visa (de touriste )?exigé|visa exigé', REEL['pays'][p]['exigence']) for p in SANS), [p for p in SANS if re.search(r'\bAVE\b|visa exigé', REEL['pays'][p]['exigence'])])
NOUV = {'Honduras': False, 'Panama': False, 'Chine': None, 'Chine (RAS de Hong Kong)': False, 'Algérie': True, 'Aruba': False,
        'Îles Turques-et-Caïques': False, 'Indonésie': None, 'Bahamas': False, 'Égypte': None, 'Viêt Nam': True}
check('fichier réel : 11 fiches de plus (Honduras, Panama, Chine, Hong Kong, Algérie, Aruba, Turques-et-Caïques, Indonésie, Bahamas, Égypte, Viêt Nam) : source voyage.gc.ca, date de lecture, exigence sans prix chiffré en $ ni balise',
      all(p in REEL['pays'] and REEL['pays'][p]['src'].startswith('https://voyage.gc.ca/destinations/') and re.match(r'^\d{4}-\d{2}-\d{2}$', REEL['pays'][p]['lu'])
          and 'cout' not in REEL['pays'][p] and 'page du Canada mise à jour le' in REEL['pays'][p]['exigence'] for p in NOUV), [p for p in NOUV if p not in REEL['pays']])
check('fichier réel : avant_depart des nouvelles fiches (Algérie et Viêt Nam : visa d\'avance ; Chine, Indonésie, Égypte : non tranché ; les autres : rien à demander d\'avance) et un « false » ne parle jamais de visa exigé ni d\'AVE',
      all(REEL['pays'][p].get('avant_depart', None) is v for p, v in NOUV.items())
      and not any(re.search(r'\bAVE\b|autorisation de voyage|visa (de touriste )?exigé|visa exigé', REEL['pays'][p]['exigence']) for p, v in NOUV.items() if v is False))
CP = S['clé composée, deux fiches lues']
check('clé composée « Panama / Colombie » avec une fiche lue par pays : une ligne par pays, nommée, avec sa propre source et sa date de lecture ; jamais « à vérifier »',
      CP.count('🛂') == 2 and 'passeport canadien, Panama)' in CP and 'passeport canadien, Colombie)' in CP and 'Rien à demander A' in CP and 'Formulaire en ligne B' in CP
      and 'https://exemple.test/pa' in CP and 'https://exemple.test/co' in CP and CP.count('source officielle, lue le') == 2 and 'à vérifier avant de réserver' not in CP, CP)
check('clé composée : un pays sans fiche valide (absent ou source non https) = « à vérifier » seulement, jamais une seule ligne qui laisse croire que tout est lu',
      GEN(S['clé composée, une fiche sur deux']) and GEN(S['clé composée, une fiche sans source https']), (S['clé composée, une fiche sur deux'], S['clé composée, une fiche sans source https']))
check('clé composée : nom du pays échappé', '<i>' not in S['clé composée, balise dans le pays'] and '&lt;i&gt;x&lt;/i&gt;' in S['clé composée, balise dans le pays'], S['clé composée, balise dans le pays'])
RC = R['Panama / Colombie']
check('fichier réel : « Panama / Colombie » affiche les deux fiches voyage.gc.ca (une ligne par pays) ; « Panama / Madagascar » (un pays sans fiche) reste « à vérifier »',
      RC.count('🛂') == 2 and 'https://voyage.gc.ca/destinations/panama' in RC and 'https://voyage.gc.ca/destinations/colombie' in RC and 'à vérifier avant de réserver' not in RC and GEN(R['Panama / Madagascar']), (RC[:200], R['Panama / Madagascar'][:200]))
check('fiches pas encore chargées : rien ne passe', OUT['n'] is False)
sys.exit(0 if ok else 1)
