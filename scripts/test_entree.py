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
]
REEL = json.load(open(os.path.join(ROOT, 'data', 'entree.json'), encoding='utf-8'))  # fichier réel : fiches des pays lues sur voyage.gc.ca
PAYS = ['Mexique', 'Thaïlande', 'Japon', 'États-Unis', 'Royaume-Uni', 'République dominicaine', 'Cuba', 'Maroc', 'Turquie', 'Émirats arabes unis']
JS = (SRC + '\nconst CAS=' + json.dumps(CAS) + ';\nconst REEL=' + json.dumps(REEL) + ';\nconst PAYS=' + json.dumps(PAYS) + ';\n'
      "console.log(JSON.stringify({c:CAS.map(([n,f,d])=>{EN.d=f;return enHtml(d)}),r:PAYS.concat(['Indonésie','Canada']).map(p=>{EN.d=REEL;return enHtml({country:p,price_cad:1200})})}));\n")
with tempfile.TemporaryDirectory() as td:
    f = os.path.join(td, 't.js'); open(f, 'w', encoding='utf-8').write(JS)
    r = subprocess.run(['node', f], capture_output=True, text=True, timeout=60, cwd=td)
if r.returncode != 0:
    print('ÉCHEC  node : ' + r.stderr.strip()[:500]); sys.exit(1)
OUT = json.loads(r.stdout)
S = dict(zip([x[0] for x in CAS], OUT['c']))
R = dict(zip(PAYS + ['Indonésie', 'Canada'], OUT['r']))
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
check('fichier réel : un pays sans fiche ni ETIAS (Indonésie) reste « à vérifier », le Canada rien', GEN(R['Indonésie']) and R['Canada'] == '')
check('fichier réel : le prix du billet n\'est jamais affiché', not any('1 200' in v or '1200' in v for v in R.values()))
sys.exit(0 if ok else 1)
