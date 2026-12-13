"""Tests du balayage « toutes les aubaines » : fenêtres, cellules soleil, Explorer, grille, veille, capture.

Hors ligne, données factices. Toutes les dates sont en 2099 et l'heure est figée au 20 nov. 2099 : ces tests ne vieillissent jamais.
Cas fondateurs (constat de l'utilisateur, 7 déc. 2026) : Punta Cana les 24 → 29 déc. à 525 $ (Flair, direct) et Liberia les 24 → 31 déc. à 787 $
(2 escales) étaient introuvables sur le site. Ici, ils DOIVENT ressortir, même quand des dates moins chères existent le même mois.
Lancement : python scripts/test_balayage.py (code de sortie 1 au moindre échec ; appelé par smoke_test.py).
"""
import os, sys, json, tempfile, datetime, shutil, urllib.parse, time

T = tempfile.mkdtemp()
os.environ['DATA_DIR'] = T
os.environ.pop('EVENT', None)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fenetres as F, balayage as B, couverture, build_auto as BA

D, H, UTC = datetime.date, datetime.timedelta, datetime.timezone.utc
NOW = datetime.datetime(2099, 11, 20, 12, 0, tzinfo=UTC)
AUJ = NOW.date().isoformat()
SEARCH_DATE = NOW.strftime('%d%m%Y')
ok = True


def check(nom, cond, detail=''):
    global ok
    print(('OK     ' if cond else 'ÉCHEC  ') + nom + ('' if cond else f' : {detail}'))
    ok &= bool(cond)


def reset(**fichiers):
    for n in os.listdir(T):
        p = os.path.join(T, n)
        shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    for n, obj in fichiers.items():
        json.dump(obj, open(os.path.join(T, n + '.json'), 'w'), ensure_ascii=False)


def lire(n, defaut=None):
    try:
        return json.load(open(os.path.join(T, n + '.json')))
    except Exception:
        return defaut


BA.NOW, BA.TODAY = NOW, NOW.date()

# ------------------------------------------------------------------ 1. fenêtres
check('Pâques 2027 = 28 mars', F.paques(2027) == D(2027, 3, 28))
check('Pâques 2026 = 5 avril', F.paques(2026) == D(2026, 4, 5))
check('24 → 29 déc. loge dans les Fêtes', (F.fenetre_de('2099-12-24', '2099-12-29') or {}).get('id') == 'fetes-2099')
check('24 → 31 déc. (7 nuits) loge dans les Fêtes', (F.fenetre_de('2099-12-24', '2099-12-31') or {}).get('id') == 'fetes-2099')
check('3 → 10 déc. ne loge dans aucune fenêtre', F.fenetre_de('2099-12-03', '2099-12-10') is None)
check('retour avant le départ : aucune fenêtre', F.fenetre_de('2099-12-29', '2099-12-24') is None)
check('Fêtes chevauchant le Nouvel An (27 déc. → 3 janv.)', (F.fenetre_de('2099-12-27', '2100-01-03') or {}).get('id') == 'fetes-2099')
ids = [w['id'] for w in F.fenetres(NOW.date(), 130)]
check('fenêtres à venir depuis le 20 nov. : Fêtes puis relâche', ids[:2] == ['fetes-2099', 'relache-2100'], ids)
check('libellé des dates', F.libelle('2099-12-24', '2099-12-30') == '24 déc. → 30 déc.')

# ------------------------------------------------------------------ 2. cas fondateurs à travers build_auto (Punta Cana 525 $, Liberia 787 $)
def t(route, dep, ret, prix, cie='F8', esc=0):
    return {'route': route, 'month': dep[:7], 'price_cad': prix, 'depart': dep, 'retour': ret, 'airline': cie, 'stops': esc, 'found': AUJ,
            'link': 'https://www.aviasales.com/search/x?search_date=' + SEARCH_DATE}


def pts(prix, dep='2099-12-24'):
    jours = ['2099-11-10', '2099-11-12', '2099-11-15']
    return [[jours[i % 3], p, dep] for i, p in enumerate(prix)]


ref = {'updated': NOW.isoformat(), 'cities': {'PUJ': ['Punta Cana', 'DO', 18.5, -68.4], 'LIR': ['Liberia', 'CR', 10.6, -85.5], 'LIS': ['Lisbonne', 'PT', 38.7, -9.1],
                                              'SJO': ['San José', 'CR', 9.9, -84.2]},
       'countries': {'DO': 'République dominicaine', 'CR': 'Costa Rica', 'PT': 'Portugal'}, 'airlines': {'F8': 'Flair', 'UA': 'United', 'TP': 'TAP'}}
items = [
    t('YUL-PUJ', '2099-12-24', '2099-12-29', 525),                       # Flair, direct, les Fêtes : le cas de l'utilisateur
    t('YUL-PUJ', '2099-12-03', '2099-12-10', 480),                       # moins cher le même mois, hors fenêtre : écrasait le précédent
    t('YUL-PUJ', '2100-01-12', '2100-01-19', 380), t('YUL-PUJ', '2100-02-10', '2100-02-17', 390), t('YUL-PUJ', '2100-04-10', '2100-04-17', 400),
    t('YUL-LIR', '2099-12-24', '2099-12-31', 787, 'UA', 2),              # 2 escales : le second cas de l'utilisateur
    t('YUL-LIR', '2100-01-12', '2100-01-19', 600), t('YUL-LIR', '2100-02-10', '2100-02-17', 610), t('YUL-LIR', '2100-04-10', '2100-04-17', 620),
    t('YUL-LIS', '2099-12-23', '2099-12-30', 1300, 'TP', 1),             # hors soleil, plus cher que la norme : ne doit PAS apparaître
    t('YUL-LIS', '2100-01-12', '2100-01-19', 500), t('YUL-LIS', '2100-02-10', '2100-02-17', 510), t('YUL-LIS', '2100-04-10', '2100-04-17', 520),
]
histf = {'YUL-PUJ|fetes-2099': pts([700, 750, 800, 820, 850, 900]), 'YUL-LIS|fetes-2099': pts([1200, 1250, 1260, 1240, 1270, 1230])}
veille = [{'t': NOW.isoformat(), 'src': 'Secret Flying', 'titre': 'Montreal, Canada to Punta Cana for only $525 CAD roundtrip', 'lien': 'https://exemple.test/a',
           'codes': ['PUJ'], 'prix': 525, 'as': False},
          {'t': NOW.isoformat(), 'src': 'Flytrippers', 'titre': 'Montréal à San José à 300 $', 'lien': 'https://exemple.test/b', 'codes': ['SJO'], 'prix': 300, 'as': False}]
reset(ref=ref, tp_latest={'updated': NOW.isoformat(), 'items': items}, tp_fen=histf, balayage={'veille': veille})
BA.main()
a = lire('auto')
par_id = {d['id']: d for d in a['deals']}
puj, lir = par_id.get('tp-yul-puj-2099-12-24-2099-12-29'), par_id.get('tp-yul-lir-2099-12-24-2099-12-31')
check('Punta Cana 24 → 29 déc. à 525 $ est publié (malgré 480 $ le 3 déc. et trois mois moins chers)', bool(puj) and puj['price_cad'] == 525, list(par_id)[:6])
check('  … jugé contre la norme de la saison (médiane des Fêtes ≈ 810 $), pas contre le mois', bool(puj) and puj.get('baseline_kind') == 'historique'
      and 800 <= puj.get('baseline_cad', 0) <= 820 and puj.get('fenetre') == 'fetes-2099', puj and {k: puj.get(k) for k in ('baseline_kind', 'baseline_cad', 'fenetre')})
check('  … avec la raison lisible « norme de la saison »', bool(puj) and 'norme de la saison' in puj.get('why', ''), puj and puj.get('why'))
check('Liberia 24 → 31 déc. à 787 $ (2 escales) est publié', bool(lir) and lir['price_cad'] == 787 and lir.get('stops') == 2)
check('Lisbonne des Fêtes (hors soleil, au-dessus de la norme) n\'est PAS publié', 'tp-yul-lis-2099-12-23-2099-12-30' not in par_id)
check('les deux mois les moins chers de Punta Cana restent publiés (comportement d\'avant)', 'tp-yul-puj-2100-01-12-2100-01-19' in par_id and 'tp-yul-puj-2100-02-10-2100-02-17' in par_id)
check('« signalé aussi par Secret Flying » sur l\'offre de Punta Cana', bool(puj) and puj.get('signale_par') == 'Secret Flying' and 'Signalé aussi par Secret Flying' in puj.get('verification_notes', ''))
cv = lire('couverture', {})
check('couverture.json écrit', bool(cv.get('fenetres')) and cv['fenetres'][0]['id'] == 'fetes-2099', cv and list(cv))
check('  … 2 destinations soleil couvertes dans les Fêtes (Punta Cana, Liberia)', cv['fenetres'][0]['couvertes'] == 2, cv['fenetres'][0]['couvertes'])
an = cv.get('annonces', {})
check('  … capture : l\'annonce à 525 $ est captée, celle de San José (300 $, rien chez nous) est un manque',
      an.get('comparables') == 2 and an.get('captees') == 1 and an['manques'][0]['destination'] == ['SJO'], an)

# sans norme (historique trop mince) : une destination soleil est quand même gardée ; une autre, non
reset(ref=ref, tp_latest={'updated': NOW.isoformat(), 'items': items})
BA.main()
ids2 = {d['id'] for d in lire('auto')['deals']}
check('sans norme : Punta Cana (soleil) gardé, Lisbonne (hors soleil) écarté', 'tp-yul-puj-2099-12-24-2099-12-29' in ids2 and 'tp-yul-lis-2099-12-23-2099-12-30' not in ids2)

# ------------------------------------------------------------------ 3. un seul billet par destination et par fenêtre
dd = BA.dedupe([{'destination': 'PUJ', 'date_start': '2099-12-24', 'date_end': '2099-12-29', 'price_cad': 560, 'confidence_tier': 'marche', 'id': 'a'},
                {'destination': 'PUJ', 'date_start': '2099-12-24', 'date_end': '2099-12-30', 'price_cad': 549, 'confidence_tier': 'metamoteur-live', 'id': 'b'},
                {'destination': 'PUJ', 'date_start': '2100-01-12', 'date_end': '2100-01-19', 'price_cad': 380, 'confidence_tier': 'marche', 'id': 'c'}])
check('déduplication : le billet Google (549 $) l\'emporte sur le cache (560 $) dans la même fenêtre ; les autres dates restent', sorted(d['id'] for d in dd) == ['b', 'c'], dd)

# ------------------------------------------------------------------ 4. cellules Travelpayouts : ordre, rotation, quotas
st = {}
c1 = B.cellules_tp(NOW, st, 100)
check('100 cellules demandées, 100 rendues', len(c1) == 100)
check('d\'abord le centre des Fêtes (24 déc.) pour toutes les destinations soleil', c1[0]['val'] == '2099-12-24' and c1[0]['g'] == 'fetes-2099', c1[0])
check('quotas : la fenêtre la plus proche ne prend pas tout', sum(c['g'] == 'fetes-2099' for c in c1) <= 60 and any(c['g'] == 'mois' for c in c1))
for c in c1:
    st.setdefault('tp', {})[c['k']] = B.heure(NOW)
c2 = B.cellules_tp(NOW + H(hours=2), st, 100)
check('rotation : 2 h plus tard, aucune cellule déjà faite n\'est redemandée', not ({c['k'] for c in c1} & {c['k'] for c in c2}))
N2 = NOW + H(days=15)                                    # la fenêtre commence dans 15 jours : une cellule « jour » se refait après 16 h
d1 = B.cellules_tp(N2, {}, 100)
st2 = {'tp': {c['k']: B.heure(N2) for c in d1}}
check('moins de 16 h plus tard, aucune cellule des Fêtes n\'est redemandée', not ({c['k'] for c in B.cellules_tp(N2 + H(hours=15), st2, 100)} & {c['k'] for c in d1}))
check('au-delà de 16 h, les cellules des Fêtes redeviennent à refaire', bool({c['k'] for c in B.cellules_tp(N2 + H(hours=17), st2, 100)} & {c['k'] for c in d1}))
c4 = B.cellules_tp(NOW, {}, 5, hints=['PVR'])
check('la veille humaine passe en tête (Puerto Vallarta)', all(c['dest'] == 'PVR' for c in c4[:4]), [c['k'] for c in c4])

# ------------------------------------------------------------------ 5. Explorer : lecture, fusion, offres
rep_ex = {'search_parameters': {'currency': 'CAD'}, 'destinations': [
    {'destination_airport': {'code': 'SJO'}, 'start_date': '2099-12-24', 'end_date': '2099-12-30', 'flight_price': 420, 'flight_duration': 330, 'number_of_stops': 1, 'airline': 'UA'},
    {'destination_airport': {'code': 'LIS'}, 'start_date': '2099-12-24', 'end_date': '2099-12-30', 'flight_price': 1500, 'flight_duration': 400, 'number_of_stops': 0, 'airline': 'TP'},
    {'destination_airport': {'code': 'XXX'}, 'start_date': '2099-12-24', 'end_date': '2099-12-30'},
    'pas un dictionnaire']}
lignes = B.lire_explorer(rep_ex, {'k': 'x|fetes-2099|0|plage'}, NOW)
check('lecture de l\'Explorer : 2 lignes valides sur 4 entrées', len(lignes) == 2 and lignes[0]['d'] == 'SJO' and lignes[0]['p'] == 420, lignes)
vieux = [{'d': 'SJO', 'a': '2099-12-24', 'b': '2099-12-30', 'p': 999, 'vu': (NOW - H(days=2)).isoformat()}, {'d': 'AAA', 'a': 'x', 'b': 'y', 'p': 1, 'vu': (NOW - H(days=30)).isoformat()}]
fus = B.fusionner_explorer(vieux, lignes, NOW)
check('fusion : la ligne revue remplace l\'ancienne, les lignes de plus de 10 jours disparaissent',
      len(fus) == 2 and {x['d']: x['p'] for x in fus}['SJO'] == 420, fus)
ce = B.cellules_explorer(NOW, {}, 4)
check('cellules d\'Explorer : itinéraire type 24 → 30 déc., « plages » d\'abord', ce[0]['outbound'] == '2099-12-24' and ce[0]['return'] == '2099-12-30' and ce[0]['interest'] == '/m/0b3yr', ce[0])
check('cellule déjà demandée il y a moins de 24 h : sautée', B.cellules_explorer(NOW, {'ex': {ce[0]['k']: NOW.isoformat()}}, 4)[0]['k'] != ce[0]['k'])
reset(ref=ref, tp_latest={'updated': NOW.isoformat(), 'items': items}, tp_fen=dict(histf, **{'YUL-SJO|fetes-2099': pts([650, 700, 720, 730, 740, 760])}),
      explorer={'updated': NOW.isoformat(), 'items': fus})
BA.main()
ex = {d['id']: d for d in lire('auto')['deals']}.get('ex-yul-sjo-2099-12-24-2099-12-30')
check('offre de l\'Explorer publiée (San José 420 $, norme ≈ 725 $)', bool(ex) and ex['price_cad'] == 420 and ex.get('baseline_kind') == 'historique'
      and ex['source_name'] == 'Google Flights (Explorer)', ex and {k: ex.get(k) for k in ('price_cad', 'baseline_kind', 'source_name')})
check('l\'Explorer ne publie pas Lisbonne à 1 500 $ (hors soleil, sans aubaine)', not any(d['id'].startswith('ex-yul-lis') for d in lire('auto')['deals']))

# ------------------------------------------------------------------ 6. veille : lecture des titres
noms = B.index_noms({'LIS': ['Lisbonne', 'PT', 0, 0]}, ['LIS'])
cas = [("Montreal, Canada to Punta Cana, Dominican Republic for only $525 CAD roundtrip", ['PUJ'], 525),
       ("Montréal à Cancún dès 489 $ aller-retour", ['CUN'], 489),
       ("Montréal vers Lisbonne à 1 099 $", ['LIS'], 1099),
       ("Paris, France to Montreal, Canada for only $480 CAD roundtrip", [], 480),
       ("Non-stop from Montreal to London for only £333 roundtrip", ['LON'], None)]
mal = [(t_, B.indice(t_, noms)) for t_, c_, p_ in cas if B.indice(t_, noms) != (c_, p_)]
check('lecture destination et prix dans les titres (5 cas, dont vol vers Montréal ignoré et livres sterling sans prix)', not mal, mal)

# ------------------------------------------------------------------ 7. grille de lectures directes
g = B.grille(NOW, [], 6, cov={'fetes-2099': {'CUN', 'PUJ'}})
check('grille : angles morts d\'abord (Cancún et Punta Cana, qui ont un prix du cache, passent après)', all(c['destination'] not in ('CUN', 'PUJ') for c in g), [c['destination'] for c in g])
check('grille : itinéraire type 24 → 30 déc., fenêtre indiquée', g[0]['date_start'] == '2099-12-24' and g[0]['date_end'] == '2099-12-30' and g[0]['fen'] == 'fetes-2099', g[0])
lec = [{'destination': g[0]['destination'], 'fen': 'fetes-2099', 'vu': NOW.isoformat()}]
check('grille : une destination lue il y a moins de 36 h est sautée', g[0]['destination'] not in [c['destination'] for c in B.grille(NOW, lec, 200)])
lec2 = [{'destination': 'ACA', 'fen': 'fetes-2099', 'vu': (NOW - H(hours=40)).isoformat()}]
aca = [c for c in B.grille(NOW, lec2, 200) if c['destination'] == 'ACA']
check('grille : à la lecture suivante d\'une destination, on passe à l\'itinéraire suivant (23 → 30 déc.)', aca and aca[0]['date_start'] == '2099-12-23', aca)

# ------------------------------------------------------------------ 8. relevé complet hors ligne (réseau simulé) : cellules, fenêtres, historique, grille, Explorer
try:
    import fetch_signals as FS
except ImportError as e:
    print('SAUTÉ  relevé hors ligne : module absent (' + str(e) + ')')
    FS = None
if FS:
    FS.NOW = NOW
    time.sleep = lambda s: None
    os.environ.update({'TRAVELPAYOUTS_TOKEN': 'essai', 'SERPAPI_KEY': 'essai', 'TP_CELLS_PER_RUN': '60'})

    def faux_get(url, timeout=30):
        p = urllib.parse.urlparse(url)
        q = dict(urllib.parse.parse_qsl(p.query))
        if 'serpapi.com' in p.netloc:
            return json.dumps(rep_ex)
        dest, dep = q.get('destination'), q.get('departure_at', '')
        data = []
        if dest and len(dep) == 10:                                  # cellule « jour » : 4 aller-retour de 5 à 8 nuits
            d0 = D.fromisoformat(dep)
            for n in (5, 6, 7, 8):
                data.append({'destination': dest, 'price': 500 + 20 * n, 'departure_at': dep + 'T10:00:00-05:00', 'return_at': (d0 + H(days=n)).isoformat() + 'T10:00:00-05:00',
                             'airline': 'F8', 'transfers': 0, 'link': '/search/YUL?search_date=' + SEARCH_DATE})
        elif dest and len(dep) == 7:                                 # cellule « mois »
            data.append({'destination': dest, 'price': 450, 'departure_at': dep + '-15T10:00:00-05:00', 'return_at': dep + '-22T10:00:00-05:00', 'airline': 'F8',
                         'transfers': 0, 'link': '/search/YUL?search_date=' + SEARCH_DATE})
        return json.dumps({'data': data})

    FS.get = faux_get
    reset(ref=ref)
    r = FS.travelpayouts()
    check('relevé Travelpayouts hors ligne : cellules faites sans échec', 'cellules soleil : 60 faites, 0 en échec' in r, r)
    bal = lire('balayage', {})
    check('  … état de rotation écrit (60 cellules)', len(bal.get('tp', {})) == 60, len(bal.get('tp', {})))
    hf = lire('tp_fen', {})
    check('  … historique par fenêtre écrit pour les destinations soleil (clés YUL-XXX|fetes-2099)', any(k.endswith('|fetes-2099') for k in hf), list(hf)[:4])
    lat = lire('tp_latest', {}).get('items', [])
    fen_it = [x for x in lat if F.fenetre_de(x.get('depart'), x.get('retour'))]
    check('  … billets des Fêtes conservés dans tp_latest.json', len(fen_it) >= 20, len(fen_it))
    check('  … les billets de cellule n\'alimentent pas l\'historique par mois (pas de biais des médianes)', not any(len(v) > 8 for v in lire('tp_history', {}).values()))
    # panne de l'API : le relevé ne doit pas tomber
    def get_en_panne(url, timeout=30):
        raise OSError('panne simulée')
    FS.get = get_en_panne
    reset(ref=ref)
    r2 = FS.travelpayouts()
    check('relevé Travelpayouts en panne : retour propre (pas d\'exception)', isinstance(r2, str), r2)
    # Explorer
    FS.get = faux_get
    os.environ['EXPLORER_FORCE'] = '1'
    reset(ref=ref)
    r3 = FS.explorer()
    exj = lire('explorer', {})
    check('Explorer hors ligne : 1 requête, 2 lignes de prix, journal du nombre de destinations', '1 requête' in r3 and len(exj.get('items', [])) == 2
          and exj['dernieres_requetes'][0]['destinations'] == 4, (r3, exj.get('dernieres_requetes')))
    ins = lire('insights', {})
    check('  … le compteur mensuel SerpApi avance (partagé avec le relais)', ins.get('used') == 1 and ins['ex']['n'] == 1, ins.get('used'))
    reset(ref=ref, insights={'month': NOW.strftime('%Y-%m'), 'used': 205, 'items': {}})
    check('Explorer : quota du mois atteint (205 sur 235, 30 réservées au relais) -> aucun appel', 'budget atteint' in FS.explorer())
    os.environ['EVENT'] = 'push'
    check('Explorer : passage de mise à jour du code -> aucun appel', 'aucun appel' in FS.explorer())
    os.environ.pop('EVENT')
    # grille : lecture directe simulée -> sondes.json -> offre publiée
    import gfdirect
    gfdirect.search = lambda legs: [{'prix': 549, 'cies': ['F8'], 'escales': 0, 'via': [], 'duree_min': 270}]
    reset(ref=ref, tp_latest={'updated': NOW.isoformat(), 'items': []}, insights={'gfd': {'level': 20}, 'items': {}})
    os.environ['GF_PER_RUN'] = '20'
    msg = FS.direct()
    sd = lire('sondes', {})
    gr = [x for x in sd.get('items', []) if x.get('fen')]
    check('lecture directe : la grille prend sa part de la file (5 lectures sur 20)', len(gr) >= 4 and 'lecture(s) de la grille' in msg, (len(gr), msg))
    check('  … chaque lecture porte sa fenêtre et l\'itinéraire type', all(x['fen'] == 'fetes-2099' and x['date_start'] == '2099-12-24' for x in gr), gr[:1])
    ref2 = dict(ref, cities=dict(ref['cities'], **{x['destination']: [x['destination'], 'MX', 20.0, -100.0] for x in gr}), countries=dict(ref['countries'], MX='Mexique'))
    reset(ref=ref2, tp_latest={'updated': NOW.isoformat(), 'items': []}, sondes=sd)
    BA.main()
    gd = [d for d in lire('auto')['deals'] if d.get('source_name') == 'Google Flights (lecture de la grille des fenêtres)']
    check('  … les lectures de la grille deviennent des offres « vérifiées sur Google Flights » avec leur fenêtre', len(gd) >= 4 and all(d['fenetre'] == 'fetes-2099' for d in gd), len(gd))

# historique de la couverture (couverture.historique) : une valeur par jour, 30 jours au plus, relecture tolérante
D0 = NOW.date().isoformat()
cv0 = couverture.mesurer(NOW, [], [], [])
FID = cv0['fenetres'][0]['id']
H0 = {f['id']: f['couvertes'] for f in cv0['fenetres']}
check('historique : un fichier sans « hist » (ou mal formé) repart de zéro, sans erreur, avec la valeur du jour',
      all(list(couverture.mesurer(NOW, [], [], [], p).get('hist', {})) == [D0] for p in (None, {}, {'hist': 'x'}, {'hist': [1]}, 'x', 5)) and cv0['hist'][D0] == H0 and len(H0) >= 1, cv0.get('hist'))
jr = lambda n: (NOW.date() - datetime.timedelta(days=n)).isoformat()
gros = {'hist': {jr(n): {FID: n} for n in range(1, 46)}}
cv1 = couverture.mesurer(NOW, [], [], [], gros)
ks = sorted(cv1['hist'])
check('historique : borné à 30 jours (45 jours relus, 30 gardés, les plus anciens écartés, aujourd\'hui présent)',
      len(ks) == 30 and ks[-1] == D0 and ks[0] == jr(29) and jr(30) not in ks, (len(ks), ks[:2]))
cv2 = couverture.mesurer(NOW, [], [], [], {'hist': {D0: {FID: 99}, jr(1): {FID: 7}}})
check('historique : une seule valeur par jour (celle du dernier passage remplace l\'ancienne), les autres jours intacts',
      cv2['hist'][D0] == H0 and cv2['hist'][jr(1)] == {FID: 7} and len(cv2['hist']) == 2, cv2['hist'])
cv3 = couverture.mesurer(NOW, [], [], [], {'hist': {jr(1): {FID: True, 'neg': -1, 'txt': '5', 'ok': 3, 4: 2}, '2100-01-01': {FID: 1}, 'pas-une-date': {FID: 1}, jr(2): 'x'}})
check('historique : dates futures ou invalides, valeurs non entières, négatives ou booléennes écartées',
      cv3['hist'].get(jr(1)) == {'ok': 3} and '2100-01-01' not in cv3['hist'] and 'pas-une-date' not in cv3['hist'] and jr(2) not in cv3['hist'], cv3['hist'])
check('historique : le fichier écrit par build_auto porte « hist » (valeur du jour) et le reste du fichier est inchangé',
      list(cv.get('hist', {})) == [D0] and cv['hist'][D0].get(cv['fenetres'][0]['id']) == cv['fenetres'][0]['couvertes'] and all(k in cv for k in ('fenetres', 'annonces', 'sources', 'offres', 'note')), cv.get('hist'))

shutil.rmtree(T, ignore_errors=True)
print('\nBALAYAGE : ' + ('TOUS LES TESTS PASSENT' if ok else 'ÉCHEC'))
sys.exit(0 if ok else 1)
