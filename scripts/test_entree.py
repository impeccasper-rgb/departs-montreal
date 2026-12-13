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
FC = lambda **k: dict(F, pays={'Espagne': dict({'exigence': 'Rien', 'src': 'https://exemple.test/es', 'lu': '2099-12-21'}, **k)})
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
    ('coût lu, source https', FC(cout=20, devise='GBP', cout_src='https://exemple.test/c', cout_lu='2099-12-21', cout_validite='2 ans'), D),
    ('coût lu, source non https', FC(cout=20, devise='GBP', cout_src='http://exemple.test/c', cout_lu='2099-12-21', cout_validite='<b>x</b>', cout_note='<i>n</i>'), D),
    ('coût lu, sans date', FC(cout=20, devise='GBP', cout_src='https://exemple.test/c'), D),
    ('coût absent', FC(), D),
    ('aller simple, fiche continuation', FC(exigence='Visa non exigé ; un billet de retour ou de continuation peut être demandé'), dict(D, trip_type='aller simple')),
    ('aller simple, fiche billet de sortie', FC(exigence='Un Billet de sortie est exigé'), dict(D, trip_type='aller simple')),
    ('aller-retour, fiche continuation', FC(exigence='Visa non exigé ; un billet de retour ou de continuation peut être demandé'), dict(D, trip_type='aller-retour')),
    ('2 allers simples, fiche continuation', FC(exigence='Visa non exigé ; un billet de retour ou de continuation peut être demandé'), dict(D, trip_type='2 allers simples')),
    ('type absent, fiche continuation', FC(exigence='Visa non exigé ; un billet de retour ou de continuation peut être demandé'), D),
    ('aller simple, fiche sans continuation', FC(exigence='Visa non exigé ; passeport valide'), dict(D, trip_type='aller simple')),
    ('aller simple, pays sans fiche', F, dict(D, country='Mexique', trip_type='aller simple')),
    ('aller simple, clé composée, une fiche continuation', dict(F, pays={'Panama': {'exigence': 'Billet de retour ou de continuation', 'src': 'https://exemple.test/pa', 'lu': '2099-12-21'}, 'Colombie': {'exigence': 'Formulaire en ligne B', 'src': 'https://exemple.test/co', 'lu': '2099-12-21'}}), dict(D, country='Panama / Colombie', trip_type='aller simple')),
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
CONT_ATT = ['Îles Turques-et-Caïques', 'Porto Rico (É.-U.)', 'Porto Rico (États-Unis)', 'Martinique (France)']  # fiches lues le 11-12 déc. qui nomment « billet de retour ou de continuation »
ASP = CONT_ATT + ['Mexique', 'Thaïlande', 'Madagascar']  # + deux fiches sans continuation et un pays sans fiche
JS = (SRC + '\nconst CAS=' + json.dumps(CAS) + ';\nconst REEL=' + json.dumps(REEL) + ';\nconst PAYS=' + json.dumps(PAYS) + ';\nconst FIL=' + json.dumps(FIL) + ';\nconst ASP=' + json.dumps(ASP) + ';\n'
      "console.log(JSON.stringify({c:CAS.map(([n,f,d])=>{EN.d=f;return enHtml(d)}),r:PAYS.concat(['Madagascar','Canada','Panama / Colombie','Panama / Madagascar','Porto Rico (É.-U.)','Porto Rico (États-Unis)','Martinique (France)']).map(p=>{EN.d=REEL;return enHtml({country:p,price_cad:1200})}),"
      "a:ASP.map(p=>{EN.d=REEL;return[enHtml({country:p,trip_type:'aller simple',price_cad:1200}),enHtml({country:p,trip_type:'aller-retour',price_cad:1200})]}),"
      "f:FIL.map(([n,f,c])=>{EN.d=f;return sansDemarche(c)}),g:PAYS.concat(['Madagascar','Canada','Canada / Mexique','Mexique / Royaume-Uni','Espagne','constructor','Martinique (France)',null]).map(p=>{EN.d=REEL;return sansDemarche(p===null?{price_cad:900}:{country:p})}),n:(()=>{EN.d=null;EN.l=true;return sansDemarche({country:'Mexique'})})()}));\n")
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 't.js'); open(f, 'w', encoding='utf-8').write(JS)
    r = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if r.returncode != 0:
    print('ÉCHEC  node : ' + ' | '.join(l[:160] for l in r.stderr.splitlines() if l.strip() and not l.lstrip().startswith(('at ', 'console.log')))[:500]); sys.exit(1)
OUT = json.loads(r.stdout)
S = dict(zip([x[0] for x in CAS], OUT['c']))
R = dict(zip(PAYS + ['Madagascar', 'Canada', 'Panama / Colombie', 'Panama / Madagascar', 'Porto Rico (É.-U.)', 'Porto Rico (États-Unis)', 'Martinique (France)'], OUT['r']))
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
check('fichier réel : le filtre laisse passer les 7 pays lus sans visa ni autorisation d\'avance, le Canada et « Canada / Mexique » ; jamais Royaume-Uni, Cuba, Émirats, un pays sans fiche, pays de l\'ETIAS, clé héritée, offre sans pays ; « Martinique (France) » passe depuis que sa fiche est lue (11 déc.)',
      dict(zip(PAYS + ['Madagascar', 'Canada', 'Canada / Mexique', 'Mexique / Royaume-Uni', 'Espagne', 'constructor', 'Martinique (France)', 'sans pays'], OUT['g']))
      == dict(zip(PAYS + ['Madagascar', 'Canada', 'Canada / Mexique', 'Mexique / Royaume-Uni', 'Espagne', 'constructor', 'Martinique (France)', 'sans pays'], [p in SANS for p in PAYS] + [False, True, True, False, False, False, True, False])),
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
check('fichier réel : Porto Rico (deux clés) et Martinique affichent leur fiche voyage.gc.ca (source, date de lecture), sans prix ni balise ; rien d\'ajouté au prix',
      all('source officielle, lue le' in R[k] and '<script' not in R[k] and 'à vérifier avant de réserver' not in R[k] for k in ('Porto Rico (É.-U.)', 'Porto Rico (États-Unis)', 'Martinique (France)'))
      and 'https://voyage.gc.ca/destinations/porto-rico' in R['Porto Rico (É.-U.)'] and R['Porto Rico (É.-U.)'].split('source officielle')[0] == R['Porto Rico (États-Unis)'].split('source officielle')[0]
      and 'https://voyage.gc.ca/destinations/martinique' in R['Martinique (France)'] and '90 jours' in R['Martinique (France)'] and '3 mois' in R['Martinique (France)'], {k: R[k][:160] for k in ('Porto Rico (É.-U.)', 'Martinique (France)')})
check('fichier réel : Porto Rico et Martinique sont lus, à avant_depart false, sans prix ni AVE dans le texte, et datés',
      all(REEL['pays'][k].get('avant_depart') is False and re.match(r'^https://voyage\.gc\.ca/destinations/[a-z-]+$', REEL['pays'][k]['src']) and re.match(r'^\d{4}-\d{2}-\d{2}$', REEL['pays'][k]['lu']) and 'cout' not in REEL['pays'][k]
          and not re.search(r'\bAVE\b|visa (de touriste )?exigé|\$', REEL['pays'][k]['exigence']) for k in ('Porto Rico (É.-U.)', 'Porto Rico (États-Unis)', 'Martinique (France)')))
UK = REEL['pays']['Royaume-Uni']
check('fichier réel : Royaume-Uni affiche le coût lu de l\'AVE (20 GBP, lu sur gov.uk, avec sa propre source, sa date, sa validité et la note « le Canada n\'y est pas nommé »), jamais ajouté au prix',
      UK.get('cout') == 20 and UK.get('devise') == 'GBP' and UK.get('cout_src') == 'https://www.gov.uk/eta/apply' and re.match(r'^\d{4}-\d{2}-\d{2}$', UK.get('cout_lu', ''))
      and all(x in R['Royaume-Uni'] for x in ('coût lu : 20 GBP', 'valable 2 ans', "le Canada n&#39;y est pas nommé", 'https://www.gov.uk/eta/apply', 'source du coût, lue le', "pas ajouté au prix affiché", 'https://voyage.gc.ca/destinations/royaume-uni')), R['Royaume-Uni'][-420:])
check('fichier réel : seul le Royaume-Uni porte un coût lu (aucun autre montant inventé)', [k for k, v in REEL['pays'].items() if 'cout' in v] == ['Royaume-Uni'])
check('coût lu : source du coût https = lien et date de lecture ; non https ou sans date = montant seul, sans lien ; validité et note échappées ; jamais ajouté au prix',
      all(x in S['coût lu, source https'] for x in ('coût lu : 20 GBP', 'https://exemple.test/c', 'source du coût, lue le', 'valable 2 ans', "pas ajouté au prix affiché"))
      and all('coût lu : 20 GBP' in S[k] and 'source du coût' not in S[k] and 'exemple.test/c' not in S[k] for k in ('coût lu, source non https', 'coût lu, sans date'))
      and '<b>x</b>' not in S['coût lu, source non https'] and '<i>n</i>' not in S['coût lu, source non https'] and '&lt;b&gt;x&lt;/b&gt;' in S['coût lu, source non https'] and '&lt;i&gt;n&lt;/i&gt;' in S['coût lu, source non https']
      and 'coût lu' not in S['coût absent'] and '1200' not in S['coût lu, source https'] and '1 200' not in S['coût lu, source https'], (S['coût lu, source https'][-300:], S['coût lu, source non https'][-300:]))
XS = 'Preuve de voyage de sortie possible au comptoir'
check('aller simple vers une fiche « billet de retour ou de continuation » (ou « billet de sortie ») : la ligne 🛂 ajoute « Preuve de voyage de sortie possible au comptoir », texte fixe, sans prix ni conseil de faux billet',
      all(XS in S[k] and '🛂' in S[k] and "ne la fournit pas" in S[k] and not re.search(r'1\s?200|faux billet|réserv\w+ un billet', S[k]) for k in ('aller simple, fiche continuation', 'aller simple, fiche billet de sortie')),
      (S['aller simple, fiche continuation'][-300:], S['aller simple, fiche billet de sortie'][-300:]))
check('aller-retour, 2 allers simples, type absent, fiche sans continuation, pays sans fiche : jamais l\'avertissement ; un pays sans fiche reste « à vérifier » seulement',
      all(XS not in S[k] for k in ('aller-retour, fiche continuation', '2 allers simples, fiche continuation', 'type absent, fiche continuation', 'aller simple, fiche sans continuation', 'aller simple, pays sans fiche')) and GEN(S['aller simple, pays sans fiche']))
KC = S['aller simple, clé composée, une fiche continuation']
check('clé composée en aller simple : seul le pays dont la fiche parle de continuation porte l\'avertissement (une seule fois)', KC.count(XS) == 1 and KC.count('🛂') == 2 and KC.index(XS) < KC.index('Colombie'), KC)
AS = dict(zip(ASP, OUT['a']))
check('fichier réel : ' + ', '.join(CONT_ATT) + ' (fiches voyage.gc.ca « billet de retour ou de continuation ») : l\'aller simple porte l\'avertissement, l\'aller-retour jamais',
      sorted(k for k, v in REEL['pays'].items() if re.search(r'billet de (retour ou de continuation|retour ou de sortie|continuation|sortie)', v['exigence'], re.I)) == sorted(CONT_ATT)
      and all(XS in AS[k][0] and XS not in AS[k][1] for k in CONT_ATT), {k: (XS in v[0], XS in v[1]) for k, v in AS.items()})
check('fichier réel : Mexique, Thaïlande (fiche sans continuation) et Madagascar (sans fiche) : aucun avertissement, même en aller simple',
      all(XS not in AS[k][0] and XS not in AS[k][1] for k in ('Mexique', 'Thaïlande', 'Madagascar')))
check('fiches pas encore chargées : rien ne passe', OUT['n'] is False)
# ---------- ligne 🛂 par étape du planificateur (exitLine) : fiche lue + aucun vol du plan ne quitte le pays ----------
CONT = 'Visa non exigé ; un billet de retour ou de continuation peut être demandé'
FT = lambda **k: {'pays': {'Thaïlande': dict({'exigence': CONT, 'src': 'https://exemple.test/th', 'lu': '2099-12-21'}, **k),
                           'Japon': {'exigence': 'Visa non exigé', 'src': 'https://exemple.test/jp', 'lu': '2099-12-21'}}}
LG = lambda *p: [dict(o=a, d=b) for a, b in p]
XL = [  # (nom, fichier, étapes, rang de l'étape testée)
    ('sortie par un vol du pays', FT(), LG(('YUL', 'BKK'), ('BKK', 'HKT'), ('HKT', 'YUL')), 0),
    ('sortie vers un autre pays', FT(), LG(('YUL', 'BKK'), ('BKK', 'SGN'), ('SGN', 'YUL')), 0),
    ('arrivée par la terre, aucun vol de sortie', FT(), LG(('YUL', 'BKK'), ('SGN', 'YUL')), 0),
    ('vol interne seulement, plan sans sortie', FT(), LG(('YUL', 'BKK'), ('BKK', 'HKT')), 0),
    ('fiche sans continuation', FT(), LG(('YUL', 'TYO'), ('SEL', 'YUL')), 0),
    ('pays sans fiche', FT(), LG(('YUL', 'SGN'), ('BKK', 'YUL')), 0),
    ('ville hors table', FT(), LG(('YUL', 'PAR'), ('LIS', 'YUL')), 0),
    ('source non https', FT(src='http://exemple.test/th'), LG(('YUL', 'BKK'), ('SGN', 'YUL')), 0),
    ('sans date de lecture', FT(lu=None), LG(('YUL', 'BKK'), ('SGN', 'YUL')), 0),
    ('billet de sortie (autre formule)', FT(exigence='Un Billet de sortie est exigé'), LG(('YUL', 'BKK'), ('SGN', 'YUL')), 0),
    ('aller-retour unique', FT(), [{'o': 'YUL', 'd': 'BKK', 'rt': {'route': 'YUL-BKK'}}], 0),
    ('clé héritée', FT(), LG(('YUL', 'constructor'), ('SGN', 'YUL')), 0),
    ('fichier absent', {'pays': {}, 'err': 1}, LG(('YUL', 'BKK'), ('SGN', 'YUL')), 0),
    ('étape suivante dans le même pays', FT(), LG(('YUL', 'SGN'), ('HAN', 'BKK'), ('CNX', 'YUL')), 1),
]
JSX = (SRC + '\nconst XL=' + json.dumps(XL) + ';\nconst REEL=' + json.dumps(REEL) + ';\n'
       "const o={l:XL.map(([n,f,g,k])=>{EN.d=f;return exitLine(g,k,'<b>Ville</b>')}),"
       "r:(()=>{EN.d=REEL;return[['YUL','BKK'],['BKK','HKT'],['SGN','YUL']].length&&exitLine([{o:'YUL',d:'BKK'},{o:'SGN',d:'YUL'}],0,'Bangkok')})(),"
       "n:(()=>{EN.d=null;EN.l=true;EN.need=0;const x=exitLine([{o:'YUL',d:'BKK'},{o:'SGN',d:'YUL'}],0,'Bangkok');return[x,EN.need]})(),"
       "v:Object.values(PCN),pre:Object.keys(PCN).filter(k=>typeof PCN[k]!=='string'||!PCN[k])};console.log(JSON.stringify(o))")
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 'x.js'); open(f, 'w', encoding='utf-8').write(JSX)
    rx = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if rx.returncode != 0:
    print('ÉCHEC  node (étapes) : ' + ' | '.join(l[:160] for l in rx.stderr.splitlines() if l.strip() and not l.lstrip().startswith(('at ', 'console.log')))[:500]); sys.exit(1)
OX = json.loads(rx.stdout)
LX = dict(zip([x[0] for x in XL], OX['l']))
XT = 'Preuve de voyage de sortie possible au comptoir'
check('étape sans vol de sortie du pays (arrivée par la terre, plan qui s\'arrête, vol vers un autre pays qui ne part pas de ce pays) : ligne 🛂 avec la fiche lue, le pays, la source et la date, texte fixe sans prix',
      all(XT in LX[k] and '🛂' in LX[k] and 'Thaïlande' in LX[k] and 'https://exemple.test/th' in LX[k] and 'source officielle, lue le' in LX[k] and "rien n'est ajouté au prix affiché" in LX[k]
          and not re.search(r'1\s?200|faux billet|réserv\w+ un billet', LX[k]) for k in ('arrivée par la terre, aucun vol de sortie', 'vol interne seulement, plan sans sortie', 'billet de sortie (autre formule)')), {k: LX[k][:120] for k in LX})
check('un vol ultérieur du plan quitte le pays (même vers un autre pays, ou après un vol interne) : aucune ligne', all(LX[k] == '' for k in ('sortie par un vol du pays', 'sortie vers un autre pays', 'étape suivante dans le même pays')), LX)
check('fiche sans continuation, pays sans fiche, ville hors table, source non https, sans date, aller-retour unique, clé héritée, fichier absent : jamais de ligne',
      all(LX[k] == '' for k in ('fiche sans continuation', 'pays sans fiche', 'ville hors table', 'source non https', 'sans date de lecture', 'aller-retour unique', 'clé héritée', 'fichier absent')), LX)
check('nom de ville déjà échappé par l\'appelant : repris tel quel ; aucune balise ajoutée par la ligne', '<b>Ville</b>' in LX['arrivée par la terre, aucun vol de sortie'] and LX['arrivée par la terre, aucun vol de sortie'].count('<b>') == 2)
check('fichier réel : un plan sans vol de sortie de Thaïlande affiche la ligne si et seulement si la fiche lue parle de continuation (rien d\'inventé)', (XT in OX['r']) == bool(re.search(r'billet de (retour ou de continuation|retour ou de sortie|continuation|sortie)', REEL['pays']['Thaïlande']['exigence'], re.I)), OX['r'])
check('table des villes : chaque pays nommé existe dans data/entree.json (pas de faute de frappe) et chaque valeur est un texte', all(v in REEL['pays'] for v in OX['v']) and not OX['pre'], [v for v in OX['v'] if v not in REEL['pays']])
check('fiches pas encore chargées : rien d\'affiché, rechargement demandé une fois les fiches arrivées', OX['n'][0] == '' and OX['n'][1] == 1, OX['n'])
sys.exit(0 if ok else 1)
