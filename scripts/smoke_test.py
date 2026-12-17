"""Test rapide avant toute publication : JavaScript de la page valide, JSON valides, construction des offres sans erreur.
Usage : python3 scripts/smoke_test.py   (nécessite node pour la vérification JavaScript ; sinon l'étape est sautée)"""
import datetime, json, os, re, shutil, subprocess, sys, tempfile
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ok = True
h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
m = re.search(r'<script>\n(\{.*\})\s*</script>', h, re.S)
if not m:
    print('ÉCHEC : script principal introuvable dans index.html'); ok = False
elif shutil.which('node'):
    with tempfile.NamedTemporaryFile('w', suffix='.js', delete=False) as f:
        f.write(m.group(1))
    r = subprocess.run(['node', '--check', f.name], capture_output=True, text=True)
    print('JavaScript :', 'OK' if r.returncode == 0 else 'ÉCHEC ' + r.stderr[:400]); ok &= r.returncode == 0
for name in ('public.json', 'watch_routes.json', 'exclusions.json'):
    p = os.path.join(ROOT, 'data', name)
    if os.path.exists(p):
        try:
            json.load(open(p)); print(name, ': OK')
        except Exception as e:
            print(name, ': ÉCHEC', e); ok = False
# Autorisations d'entrée : une exigence ou un coût seulement avec source officielle (https) et date de lecture ; sinon rien (la page dit « à vérifier »).
try:
    en = json.load(open(os.path.join(ROOT, 'data', 'entree.json'), encoding='utf-8'))
    bad = []
    if not str(en.get('avis', '')).startswith('https://'):
        bad.append('avis')
    ue = en.get('ue') or {}
    for f in ('statut', 'entree_en_vigueur', 'montant'):
        if ue.get(f) is not None and not (str(ue.get('src', '')).startswith('https://') and re.match(r'^\d{4}-\d{2}-\d{2}$', str(ue.get('lu')))):
            bad.append('ue.' + f)
    for k, e in en['pays'].items():
        if not (isinstance(e.get('exigence'), str) and e['exigence'] and str(e.get('src', '')).startswith('https://') and re.match(r'^\d{4}-\d{2}-\d{2}$', str(e.get('lu')))):
            bad.append(k)
        if e.get('cout') is not None and not (isinstance(e['cout'], (int, float)) and e['cout'] >= 0 and e.get('devise')):
            bad.append(k + '.cout')
    if ue.get('pays') is not None and not (isinstance(ue['pays'], list) and ue['pays'] and all(isinstance(x, str) and x for x in ue['pays'])
                                           and str(ue.get('src', '')).startswith('https://') and re.match(r'^\d{4}-\d{2}-\d{2}$', str(ue.get('lu')))):
        bad.append('ue.pays')
    if ue.get('montant') is not None and not (isinstance(ue['montant'], (int, float)) and ue['montant'] > 0 and re.match(r'^[A-Z]{3}$', str(ue.get('devise')))):
        bad.append('ue.devise')
    print('entree.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
    rr = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_entree.py')], capture_output=True, text=True, timeout=120)
    lignes = rr.stdout.strip().splitlines()
    print('ligne autorisation d\'entrée (ETIAS) :', ('SAUTÉ (node absent)' if any(l.startswith('SAUTÉ') for l in lignes) else 'OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if rr.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:500] + ' ' + rr.stderr.strip()[-300:])
    ok &= rr.returncode == 0
except Exception as e:
    print('entree.json : ÉCHEC', e); ok = False
# Frais de change : un taux seulement avec source publique (https) et date de lecture ; sinon null (la page dit seulement « à vérifier »).
try:
    fx = json.load(open(os.path.join(ROOT, 'data', 'frais_change.json'), encoding='utf-8'))
    bad = []
    if fx.get('taux_pct') is not None and not (isinstance(fx['taux_pct'], (int, float)) and 0 < fx['taux_pct'] < 20 and str(fx.get('src', '')).startswith('https://') and re.match(r'^\d{4}-\d{2}-\d{2}$', str(fx.get('lu')))):
        bad.append('taux_pct')
    fr = fx.get('fourchette_pct')
    if fr is not None and not (isinstance(fr, list) and len(fr) == 2 and all(isinstance(n, (int, float)) and 0 < n < 20 for n in fr) and fr[0] <= fr[1]
                               and str(fx.get('fourchette_src', '')).startswith('https://') and re.match(r'^\d{4}-\d{2}-\d{2}$', str(fx.get('fourchette_lu')))):
        bad.append('fourchette_pct')
    print('frais_change.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
    rr = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_fx.py')], capture_output=True, text=True, timeout=120)
    lignes = rr.stdout.strip().splitlines()
    print('ligne devise de facturation (fourchette lue) :', ('SAUTÉ (node absent)' if any(l.startswith('SAUTÉ') for l in lignes) else 'OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if rr.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:500] + ' ' + rr.stderr.strip()[-300:])
    ok &= rr.returncode == 0
except Exception as e:
    print('frais_change.json : ÉCHEC', e); ok = False
# Taux de change de la Banque du Canada (data/taux_change.json) : conversion indicative d'un coût lu, seulement frais ; test_taux.py (page + scripts/fetch_taux.py).
try:
    rr = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_taux.py')], capture_output=True, text=True, timeout=120)
    lignes = rr.stdout.strip().splitlines()
    print('conversion indicative du coût lu (taux Banque du Canada) :', ('OK (%d contrôles%s)' % (sum(l.startswith('OK') for l in lignes), ', partie page SAUTÉE : node absent' if any(l.startswith('SAUTÉ') for l in lignes) else '')) if rr.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:500] + ' ' + rr.stderr.strip()[-300:])
    ok &= rr.returncode == 0
except Exception as e:
    print('taux_change.json : ÉCHEC', e); ok = False
# Taxes d'entrée ou de sortie hors billet : un pays seulement une fois lu ; un montant seulement avec devise, source https et date de lecture. Ligne de la page : test_taxes.py.
try:
    tx = json.load(open(os.path.join(ROOT, 'data', 'taxes_destination.json'), encoding='utf-8'))
    bad = []
    if not isinstance(tx.get('pays'), dict):
        bad.append('pays')
    for k, e in (tx.get('pays') or {}).items():
        if not isinstance(e, dict):
            bad.append(k); continue
        if e.get('montant') is not None and not (isinstance(e['montant'], (int, float)) and e['montant'] > 0 and re.match(r'^[A-Z]{3}$', str(e.get('devise')))
                                                 and str(e.get('src', '')).startswith('https://') and re.match(r'^\d{4}-\d{2}-\d{2}$', str(e.get('lu')))):
            bad.append(k + '.montant')
    hh = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    if not ('id="dwtx"' in hh and 'txHtml(d)' in hh):
        bad.append('page')
    print('taxes_destination.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
    rr = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_taxes.py')], capture_output=True, text=True, timeout=120)
    lignes = rr.stdout.strip().splitlines()
    print('ligne taxe d\'entrée ou de sortie :', ('SAUTÉ (node absent)' if any(l.startswith('SAUTÉ') for l in lignes) else 'OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if rr.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:500] + ' ' + rr.stderr.strip()[-300:])
    ok &= rr.returncode == 0
except Exception as ex:
    print('taxes_destination.json : ÉCHEC', ex); ok = False
# Climat du voyage : une ville seulement une fois sa page lue ; 12 températures en °C, source https et date de lecture. Ligne de la page : test_climat.py.
try:
    cl = json.load(open(os.path.join(ROOT, 'data', 'climat.json'), encoding='utf-8'))
    bad = []
    if not isinstance(cl.get('villes'), dict):
        bad.append('villes')
    for k, e in (cl.get('villes') or {}).items():
        if not (isinstance(e, dict) and re.match(r'^[A-Z]{3}$', k) and isinstance(e.get('tmax'), list) and len(e['tmax']) == 12
                and all(t is None or (isinstance(t, (int, float)) and -60 <= t <= 60) for t in e['tmax'])
                and str(e.get('src', '')).startswith('https://') and re.match(r'^\d{4}-\d{2}-\d{2}$', str(e.get('lu'))) and e.get('nom')):
            bad.append(k)
    hh = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    if not ('id="dwcl"' in hh and 'clHtml(d)' in hh):
        bad.append('page')
    print('climat.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
    rr = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_climat.py')], capture_output=True, text=True, timeout=120)
    lignes = rr.stdout.strip().splitlines()
    print('ligne climat du voyage :', ('SAUTÉ (node absent)' if any(l.startswith('SAUTÉ') for l in lignes) else 'OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if rr.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:500] + ' ' + rr.stderr.strip()[-300:])
    ok &= rr.returncode == 0
except Exception as ex:
    print('climat.json : ÉCHEC', ex); ok = False
# Recherche ponctuelle des Fêtes (scripts/fetes.py) : une page Google vide n'est jamais notée « aucun résultat » (faux Google, hors ligne).
try:
    rr = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_fetes.py')], capture_output=True, text=True, timeout=120)
    lignes = rr.stdout.strip().splitlines()
    print('recherche des Fêtes : page vide ≠ aucun vol :', 'OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes) if rr.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:400] + ' ' + rr.stderr.strip()[-300:])
    ok &= rr.returncode == 0
except Exception as ex:
    print('recherche des Fêtes : ÉCHEC', ex); ok = False
# Annulation sous 24 h : une règle seulement lue (statut « lu » + phrase + source https + date) ; sinon « à lire » et rien d'affirmé.
try:
    an = json.load(open(os.path.join(ROOT, 'data', 'annulation.json'), encoding='utf-8'))
    bad = []
    for k, e in an['transporteurs'].items():
        if e.get('statut') == 'lu':
            if not (isinstance(e.get('regle'), str) and e['regle'] and str(e.get('src', '')).startswith('https://') and re.match(r'^\d{4}-\d{2}-\d{2}$', str(e.get('lu')))):
                bad.append(k)
        elif e.get('statut') != 'à lire' or e.get('regle') is not None:
            bad.append(k)
    print('annulation.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
except Exception as e:
    print('annulation.json : ÉCHEC', e); ok = False
# Droits du passager (retard, annulation) : une règle seulement lue (statut « lu » + phrase + source https + date) ; sinon « à lire » sans règle ni montant, avec un lien https officiel.
try:
    dr = json.load(open(os.path.join(ROOT, 'data', 'droits.json'), encoding='utf-8'))
    bad = []
    for k, e in (dr.get('regimes') or {}).items():
        if e.get('statut') == 'lu':
            if not (isinstance(e.get('regle'), str) and e['regle'] and str(e.get('src', '')).startswith('https://') and re.match(r'^\d{4}-\d{2}-\d{2}$', str(e.get('lu')))):
                bad.append(k)
        elif e.get('statut') != 'à lire' or e.get('regle') is not None or e.get('src') is not None or e.get('lu') is not None:
            bad.append(k)
        if e.get('page') is not None and not str(e['page']).startswith('https://'):
            bad.append(k + ' (lien)')
    if not (dr.get('regimes') or {}).get('Canada'):
        bad.append('Canada manquant')
    print('droits.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
except Exception as e:
    print('droits.json : ÉCHEC', e); ok = False
# Assurance maladie en voyage : une règle seulement lue (texte + source https + date) ; sinon null et la page dit « à vérifier ». Ligne de la page : test_assurance.py.
try:
    asu = json.load(open(os.path.join(ROOT, 'data', 'assurance.json'), encoding='utf-8'))
    bad = []
    r = asu.get('regle') or {}
    if not (isinstance(asu.get('seuil_nuits'), int) and 1 <= asu['seuil_nuits'] <= 60):
        bad.append('seuil_nuits')
    if not str(asu.get('ramq', '')).startswith('https://'):
        bad.append('ramq')
    if any(r.get(k) is not None for k in ('texte', 'jours_absence')) and not (isinstance(r.get('texte'), str) and r['texte'] and str(r.get('src', '')).startswith('https://') and re.match(r'^\d{4}-\d{2}-\d{2}$', str(r.get('lu')))):
        bad.append('regle')
    hh = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    if not ('id="dwas"' in hh and 'asHtml(d)' in hh):
        bad.append('page')
    print('assurance.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
    rr = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_assurance.py')], capture_output=True, text=True, timeout=120)
    lignes = rr.stdout.strip().splitlines()
    print('ligne assurance (14 nuits, hors Canada) :', ('SAUTÉ (node absent)' if any(l.startswith('SAUTÉ') for l in lignes) else 'OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if rr.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:500] + ' ' + rr.stderr.strip()[-300:])
    ok &= rr.returncode == 0
except Exception as ex:
    print('assurance.json : ÉCHEC', ex); ok = False
# Grèves annoncées : un avis seulement lu (aéroports, dates, résumé, source https, date de lecture) ; sinon la liste reste vide et la page n'affiche rien. Ligne de la page : test_greves.py.
try:
    gv = json.load(open(os.path.join(ROOT, 'data', 'greves.json'), encoding='utf-8'))
    bad = []
    dre = r'^\d{4}-\d{2}-\d{2}$'
    if not isinstance(gv.get('avis'), list):
        bad.append('avis')
    for i, a in enumerate(gv.get('avis') or []):
        if not (isinstance(a, dict) and isinstance(a.get('resume'), str) and a['resume'] and str(a.get('src', '')).startswith('https://')
                and re.match(dre, str(a.get('lu'))) and re.match(dre, str(a.get('du'))) and re.match(dre, str(a.get('au'))) and a['du'] <= a['au']
                and isinstance(a.get('aeroports'), list) and a['aeroports'] and all(re.match(r'^[A-Z]{3}$', str(x)) for x in a['aeroports'])):
            bad.append('avis[%d]' % i)
    hh = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    if not ('id="dwgr"' in hh and 'grHtml(d)' in hh):
        bad.append('page')
    print('greves.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
    rr = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_greves.py')], capture_output=True, text=True, timeout=120)
    lignes = rr.stdout.strip().splitlines()
    print('ligne grève (dates et aéroport du vol) :', ('SAUTÉ (node absent)' if any(l.startswith('SAUTÉ') for l in lignes) else 'OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if rr.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:500] + ' ' + rr.stderr.strip()[-300:])
    ok &= rr.returncode == 0
except Exception as ex:
    print('greves.json : ÉCHEC', ex); ok = False
# Heure creuse de la lecture directe (fetch_signals.heure_creuse, extraite sans importer le module) : 30 recherches et moins de 10 % de fiches, ou 16 sans aucune fiche.
try:
    import ast
    src = open(os.path.join(ROOT, 'scripts', 'fetch_signals.py'), encoding='utf-8').read()
    fn = next(n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name == 'heure_creuse')
    ns = {}
    exec(compile(ast.Module([fn], []), 'heure_creuse', 'exec'), ns)
    hc = ns['heure_creuse']
    cas = [({'ok': 0, 'vide': 16, 'err': 0}, True), ({'ok': 0, 'vide': 8, 'err': 7}, False), ({'ok': 1, 'vide': 15, 'err': 0}, False),
           ({'ok': 5, 'vide': 22, 'err': 0}, False), ({'ok': 2, 'vide': 28, 'err': 0}, True), ({'ok': 3, 'vide': 27, 'err': 0}, False),
           ({'ok': 24, 'vide': 13, 'err': 0}, False), ({'ok': 0, 'vide': 0, 'err': 16}, True), ({'ok': 0, 'vide': 0, 'err': 0}, False)]
    bad = [str(h) for h, att in cas if hc(h) is not att]
    print('heure creuse (lecture directe) :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
except Exception as ex:
    print('heure creuse : ÉCHEC', ex); ok = False
# Frais de bagages : seulement des nombres lus sur une page officielle (https) avec une date, sinon null ; jamais de valeur inventée.
try:
    bg = json.load(open(os.path.join(ROOT, 'data', 'bagages.json'), encoding='utf-8'))
    bad = []
    for k, c in bg['cies'].items():
        for f in ('b1', 'b2', 'cab'):
            if c[f] is not None and not (isinstance(c[f], (int, float)) and c[f] >= 0):
                bad.append(k + '.' + f)
        if not str(c['src']).startswith('https://') or not re.match(r'^\d{4}-\d{2}-\d{2}$', str(c['lu'])) or not c['al'] or not set(c['z']) <= {'ca-eu', 'eu-ca'}:
            bad.append(k)
    print('bagages.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
except Exception as e:
    print('bagages.json : ÉCHEC', e); ok = False
# Points Aéroplan : minimums lus sur le tableau officiel (https, daté), bandes croissantes ; jamais de valeur inventée.
try:
    pt = json.load(open(os.path.join(ROOT, 'data', 'points.json'), encoding='utf-8'))
    bad = []
    if not str(pt['src']).startswith('https://') or not re.match(r'^\d{4}-\d{2}-\d{2}$', str(pt['lu'])):
        bad.append('src/lu')
    for z in ('na_atl', 'na_na', 'na_pac', 'na_sa'):
        mx = [b['max'] for b in pt[z][:-1]]
        if pt[z][-1]['max'] is not None or mx != sorted(mx) or any(not isinstance(b['ac'], int) or b['ac'] <= 0 for b in pt[z]):
            bad.append(z)
    if 'YUL' not in pt['ap'] or any(not isinstance(v, list) or len(v) != 2 or not (-90 <= v[0] <= 90 and -180 <= v[1] <= 180) for k, v in pt['ap'].items() if not k.startswith('_')):
        bad.append('ap')
    # chaque code de zone a ses coordonnées et une zone connue (na, atl, pac, sa)
    if any(z not in ('na', 'atl', 'pac', 'sa') or c not in pt['ap'] for c, z in pt['zn'].items()):
        bad.append('zn')
    # frais de partenaire : montant lu sur la politique officielle (https, daté) ou null
    fp = pt.get('frais_partenaire')
    if fp is not None and (not isinstance(fp.get('montant'), (int, float)) or fp['montant'] <= 0 or fp.get('devise') != 'CAD' or not str(fp.get('src', '')).startswith('https://') or not re.match(r'^\d{4}-\d{2}-\d{2}$', str(fp.get('lu', '')))):
        bad.append('frais_partenaire')
    # partenaires : 26 membres Star Alliance + partenaires choisis lus sur les pages officielles (https, daté), alias en minuscules vers un nom de la liste, colonne « autres » numérique
    pa = pt.get('partenaires') or {}
    sa, sel, ex = pa.get('star_alliance'), pa.get('select'), pa.get('ac_inclut')
    noms = (sa or []) + (sel or []) + (ex or [])
    if (not (isinstance(sa, list) and len(sa) == 26 and isinstance(sel, list) and sel and isinstance(ex, list)) or any(not isinstance(x, str) or not x for x in noms)
            or any(not str(pa.get(k, '')).startswith('https://') for k in ('src', 'src_echange', 'src_membres')) or not re.match(r'^\d{4}-\d{2}-\d{2}$', str(pa.get('lu')))
            or any(k != k.lower() or v not in noms for k, v in (pa.get('alias') or {}).items())
            or any(not isinstance(b.get('autres'), int) or b['autres'] <= 0 for z in ('na_atl', 'na_na', 'na_pac', 'na_sa') for b in pt[z])):
        bad.append('partenaires')
    # frais de changement/annulation : montants CAD ≥ 0 ou null, source https, date lue
    fc = pt.get('frais_changement')
    if fc is not None and (fc.get('devise') != 'CAD' or not str(fc.get('src', '')).startswith('https://') or not re.match(r'^\d{4}-\d{2}-\d{2}$', str(fc.get('lu')))
            or any(v is not None and (not isinstance(v, int) or v < 0) for f in fc['economie'].values() for v in f.values()) or fc['economie']['standard']['chg_ligne'] is None):
        bad.append('frais_changement')
    print('points.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
except Exception as e:
    print('points.json : ÉCHEC', e); ok = False
# Veille des points : état lisible (statut connu, dates, source https) et essais hors ligne du script
try:
    vp = json.load(open(os.path.join(ROOT, 'data', 'points_veille.json'), encoding='utf-8'))
    bad = []
    if vp.get('statut') not in ('en_attente', 'ok', 'ecart', 'inaccessible', 'indetermine') or not str(vp.get('src', '')).startswith('https://'):
        bad.append('statut/src')
    if any(vp.get(k) and not re.match(r'^\d{4}-\d{2}-\d{2}$', str(vp[k])) for k in ('vu', 'essai', 'base_date', 'ecart_depuis')):
        bad.append('dates')
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'veille_points.py'), '--test'], capture_output=True, text=True)
    if r.returncode != 0:
        bad.append('essais ' + r.stderr[-200:])
    print('points_veille.json :', 'OK' if not bad else 'ÉCHEC ' + ', '.join(bad)); ok &= not bad
except Exception as e:
    print('points_veille.json : ÉCHEC', e); ok = False
# le site publié doit contenir chaque fichier de data/ que la page lit (sinon 404 en production)
try:
    wf = open(os.path.join(ROOT, '.github', 'workflows', 'releve.yml'), encoding='utf-8').read()
    lus = set(re.findall(r"fetch\('data/([a-z_]+\.json)", open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()))
    manq = sorted(n for n in lus if os.path.exists(os.path.join(ROOT, 'data', n)) and 'data/' + n not in wf)
    print('déploiement des données :', 'OK' if not manq else 'ÉCHEC, absents de releve.yml : ' + ', '.join(manq)); ok &= not manq
except Exception as e:
    print('déploiement des données : ÉCHEC', e); ok = False
for s in ('fetch_signals.py', 'build_auto.py', 'alerts.py', 'apply_veille.py', 'fetch_legs.py', 'fetch_live.py', 'gflink.py', 'build_pages.py', 'fetch_packages.py', 'gfdirect.py', 'veille_points.py', 'fenetres.py', 'balayage.py', 'couverture.py', 'test_balayage.py', 'multi_pax.py'):
    r = subprocess.run([sys.executable, '-m', 'py_compile', os.path.join(ROOT, 'scripts', s)], capture_output=True, text=True)
    print(s, ':', 'OK' if r.returncode == 0 else 'ÉCHEC ' + r.stderr[:300]); ok &= r.returncode == 0
t = tempfile.mkdtemp()
json.dump({'updated': '2099-01-01', 'cities': {'LIS': ['Lisbonne', 'PT', 38.7, -9.1]}, 'countries': {'PT': 'Portugal'}, 'airlines': {'TP': 'TAP'}}, open(os.path.join(t, 'ref.json'), 'w'))
json.dump({'updated': '2026-12-03T00:00:00Z', 'items': [{'route': 'YUL-LIS', 'month': '2099-02', 'price_cad': 500, 'depart': '2099-02-01', 'retour': '2099-02-09', 'airline': 'TP', 'stops': 0, 'link': 'https://www.aviasales.com/x'}]}, open(os.path.join(t, 'tp_latest.json'), 'w'))
r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'build_auto.py')], env=dict(os.environ, DATA_DIR=t), capture_output=True, text=True)
a = json.load(open(os.path.join(t, 'auto.json'))) if os.path.exists(os.path.join(t, 'auto.json')) else {}
print('build_auto :', 'OK' if r.returncode == 0 and a.get('count') == 1 else 'ÉCHEC ' + r.stderr[:300]); ok &= r.returncode == 0 and a.get('count') == 1
# Balayage « toutes les aubaines » (hors ligne, dates de 2099) : cas fondateurs Punta Cana 24 → 29 déc. à 525 $ et Liberia 24 → 31 déc. à 787 $,
# fenêtres, cellules soleil, Explorer, grille de lectures, veille humaine, mesure de capture. Un échec bloque la publication.
try:
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_balayage.py')], capture_output=True, text=True, timeout=420)
    lignes = r.stdout.strip().splitlines()
    echecs = [l for l in lignes if l.startswith('ÉCHEC')]
    print('balayage (tests hors ligne) :', ('OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if r.returncode == 0
          else 'ÉCHEC ' + ' | '.join(echecs)[:500] + ' ' + r.stderr.strip()[-300:])
    ok &= r.returncode == 0
except Exception as ex:
    print('balayage (tests hors ligne) : ÉCHEC', ex); ok = False
# Calendrier des prix : alt_dates() de build_auto (autres dates du cache pour la même route), hors ligne.
try:
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_alt_dates.py')], capture_output=True, text=True, timeout=120)
    lignes = r.stdout.strip().splitlines()
    print('alt_dates (tests hors ligne) :', ('OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if r.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:500] + ' ' + r.stderr.strip()[-300:])
    ok &= r.returncode == 0
except Exception as ex:
    print('alt_dates (tests hors ligne) : ÉCHEC', ex); ok = False
# Historique par offre : la courbe `history` ne compare que des séjours de même durée (relevés [jour, prix, départ, retour]), hors ligne.
try:
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_historique.py')], capture_output=True, text=True, timeout=120)
    lignes = r.stdout.strip().splitlines()
    print('historique par offre (tests hors ligne) :', ('OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if r.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:500] + ' ' + r.stderr.strip()[-300:])
    ok &= r.returncode == 0
except Exception as ex:
    print('historique par offre (tests hors ligne) : ÉCHEC', ex); ok = False
# Forfait SerpApi : plafond du jour = reste du mois ÷ jours restants (billets + Explorer), hors ligne.
try:
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_budget.py')], capture_output=True, text=True, timeout=120)
    lignes = r.stdout.strip().splitlines()
    print('plafond du jour SerpApi (tests hors ligne) :', ('OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if r.returncode == 0
          else 'ÉCHEC ' + ' | '.join(l for l in lignes if l.startswith('ÉCHEC'))[:500] + ' ' + r.stderr.strip()[-300:])
    ok &= r.returncode == 0
except Exception as ex:
    print('plafond du jour SerpApi (tests hors ligne) : ÉCHEC', ex); ok = False
# Planificateur : plan() extrait de index.html, exécuté par node sur un jeu de tronçons fixe et comparé à une recherche exhaustive (ordre fixe ou libre,
# durée, budget, fenêtre dans le passé, aller-retour simple avec « vol avec escale »). Sauté sans échec si node est absent.
try:
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_plan.py')], capture_output=True, text=True, timeout=180)
    lignes = r.stdout.strip().splitlines()
    echecs = [l for l in lignes if l.startswith('ÉCHEC')]
    print('plan() (recherche exhaustive) :', ('SAUTÉ (node absent)' if any(l.startswith('SAUTÉ') for l in lignes) else 'OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if r.returncode == 0
          else 'ÉCHEC ' + ' | '.join(echecs)[:500] + ' ' + r.stderr.strip()[-300:])
    ok &= r.returncode == 0
except Exception as ex:
    print('plan() (recherche exhaustive) : ÉCHEC', ex); ok = False
# « Jours de congé à poser » : calcul des fenêtres extrait de index.html, exécuté par node sur des jours fériés fictifs de 2099 ; sauté sans échec si node est absent.
try:
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_conges.py')], capture_output=True, text=True, timeout=120)
    lignes = r.stdout.strip().splitlines()
    echecs = [l for l in lignes if l.startswith('ÉCHEC')]
    print('jours à poser (fenêtres de congé) :', ('SAUTÉ (node absent)' if any(l.startswith('SAUTÉ') for l in lignes) else 'OK (%d contrôles)' % sum(l.startswith('OK') for l in lignes)) if r.returncode == 0
          else 'ÉCHEC ' + ' | '.join(echecs)[:500] + ' ' + r.stderr.strip()[-300:])
    ok &= r.returncode == 0
except Exception as ex:
    print('jours à poser : ÉCHEC', ex); ok = False
# Flux RSS, agenda et alertes : une offre expirée, au départ passé ou au prix trop vieux n'en sort pas (même règle que la page) ; test_alerts.py, dates fixes.
try:
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_alerts.py')], capture_output=True, text=True, timeout=120)
    print('flux RSS, agenda, alertes (offres périmées exclues) :', 'OK' if r.returncode == 0 and r.stdout.strip().endswith('OK') else 'ÉCHEC ' + (r.stderr.strip()[-300:] or r.stdout.strip()[-300:]))
    ok &= r.returncode == 0 and r.stdout.strip().endswith('OK')
except Exception as ex:
    print('flux RSS, agenda, alertes : ÉCHEC', ex); ok = False
# Lecture des flux de veille : 30 s d'attente pour un flux sain, 10 s après un échec, aucun essai pour un flux muet essayé il y a moins de 24 h ; test_flux.py (flux fictifs, hors ligne).
try:
    r = subprocess.run([sys.executable, os.path.join(ROOT, 'scripts', 'test_flux.py')], capture_output=True, text=True, timeout=120)
    print('lecture des flux de veille (flux muets) :', ('SAUTÉ (feedparser absent)' if 'ignoré' in r.stdout else 'OK') if r.returncode == 0 else 'ÉCHEC ' + (r.stderr.strip()[-300:] or r.stdout.strip()[-300:]))
    ok &= r.returncode == 0
except Exception as ex:
    print('lecture des flux de veille : ÉCHEC', ex); ok = False
# data/feries.json : une année portant des jours doit avoir une adresse https et une date de lecture (jamais de date de mémoire)
try:
    fe = json.load(open(os.path.join(ROOT, 'data', 'feries.json'), encoding='utf-8'))
    bad = [an for an, a in (fe.get('annees') or {}).items() if a.get('jours') and not (str(a.get('src') or '').startswith('https://') and a.get('lu'))]
    print('feries.json :', 'OK' if not bad else 'ÉCHEC jours sans source ou sans date de lecture : ' + ', '.join(bad)); ok &= not bad
except Exception as ex:
    print('feries.json : ÉCHEC', ex); ok = False
# calendriers aller simple : lecture d'un billet type et publication compacte (hors ligne, données factices)
try:
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))
    os.environ['DATA_DIR'] = t
    import importlib, fetch_legs as fl
    importlib.reload(fl)
    day, e = fl.entry({'price': 612.4, 'airline': 'QR', 'transfers': 1, 'duration_to': 1000, 'departure_at': '2099-05-07T21:20:00+02:00',
                       'origin_airport': 'CDG', 'destination_airport': 'HKT', 'origin': 'PAR', 'destination': 'HKT'}, {'tz': {'HKT': 'Asia/Bangkok'}})
    good = day == '2099-05-07' and e[0] == 612 and e[5] == 1 and e[6] == 19 * 60 and e[7] == 'CDG'
    fl.publish({'pairs': {'PAR-HKT': {'2099-05': {'t': fl.NOW.isoformat(), 'd': {day: e}}}}})
    L = json.load(open(os.path.join(t, 'legs.json')))
    good &= L['p']['PAR-HKT']['ap'] == ['CDG', 'HKT'] and len(G := fl.graph()) > 1000
    print('fetch_legs :', 'OK' if good else f'ÉCHEC {day} {e}'); ok &= bool(good)
except Exception as ex:
    print('fetch_legs : ÉCHEC', ex); ok = False
try:
    import gflink, importlib
    importlib.reload(gflink)
    u = gflink.url([('2027-01-14', 'YUL', 'PAR'), ('2027-01-19', 'PAR', 'BKK'), ('2027-01-26', 'BKK', 'PAR'), ('2027-01-29', 'PAR', 'YUL')])
    good = 'GhoSCjIwMjctMDEtMTRqBRIDWVVMcgUSA0NERxoaEgoyMDI3LTAxLTE5agUSA0NER3IFEgNCS0saGhIKMjAyNy0wMS0yNmoFEgNCS0tyBRIDQ0RHGhoSCjIwMjctMDEtMjlqBRIDQ0RHcgUSA1lVTEABSAGYAQM%3D' in u
    import fetch_live
    good &= fetch_live.price_of({'price': '1 234 $CA'}) == (1234.0, 'CAD') and fetch_live.price_of({'price': 'CA$1,234'}) == (1234.0, 'CAD')
    print('gflink / fetch_live :', 'OK' if good else 'ÉCHEC'); ok &= bool(good)
    # N voyageurs : le champ passagers (8) se répète une fois par adulte ; 1 adulte reste identique à l'ancien lien ; la page fait de même (gfx)
    import base64, urllib.parse as up
    tfs = lambda a: base64.b64decode(up.unquote(up.parse_qs(up.urlparse(gflink.url([('2027-01-14', 'YUL', 'PAR')], adults=a)).query)['tfs'][0]))
    good = tfs(1).endswith(b'\x40\x01\x48\x01\x98\x01\x02') and tfs(2).endswith(b'\x40\x01\x40\x01\x48\x01\x98\x01\x02') and tfs(4).count(b'\x40\x01') == 4 and tfs(99).count(b'\x40\x01') == 9 and gflink.url([('2027-01-14', 'YUL', 'PAR')]) == gflink.url([('2027-01-14', 'YUL', 'PAR')], adults=1)
    good &= 'function gfx(legs,trip,n)' in h and 'gfx(lg,null,n)' in h and 'pxHtml(d)' in h
    print('Prix pour plusieurs voyageurs (liens à N adultes) :', 'OK' if good else 'ÉCHEC'); ok &= bool(good)
except Exception as ex:
    print('gflink / fetch_live : ÉCHEC', ex); ok = False
# Relais SerpApi exécuté hors ligne (Google simulé) : une variable non définie (NameError le 7 déc., relevés de 9 h 53 et 13 h 53 UTC en échec) doit bloquer la publication, pas casser le relevé.
try:
    d_rel = tempfile.mkdtemp()
    json.dump({'gfd': {'vk': {}}, 'items': {}}, open(os.path.join(d_rel, 'insights.json'), 'w'))
    code = ("import sys; sys.path.insert(0, %r)\nimport fetch_signals as f\nf.get = lambda *a, **k: '{\"error\": \"no results\"}'\nr = f.serpapi()\nsys.exit(0 if isinstance(r, str) else 1)"
            % os.path.join(ROOT, 'scripts'))
    r = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, env={**os.environ, 'DATA_DIR': d_rel, 'SERPAPI_KEY': 'essai', 'EVENT': 'schedule'})
    if r.returncode != 0 and 'No module named' in r.stderr:
        print('relais SerpApi hors ligne : ignoré (module absent :', r.stderr.strip().splitlines()[-1][:80] + ')')
    else:
        print('relais SerpApi hors ligne :', 'OK' if r.returncode == 0 else 'ÉCHEC ' + r.stderr.strip()[-200:]); ok &= r.returncode == 0
except Exception as ex:
    print('relais SerpApi hors ligne : ÉCHEC', ex); ok = False
# Lecture directe Google : compteur d'erreurs par motif (fetch_signals.compter_motif_erreur) et garde de devise inchangée (28 CAD + 28 USD reste refusée).
try:
    code = ("import sys; sys.path.insert(0, %r)\nimport fetch_signals as f, gfdirect, urllib.request\n"
            "st = {}\nm1 = 'devise inattendue (CAD 28, autres 28)'\nf.compter_motif_erreur(st, m1); f.compter_motif_erreur(st, 'devise inattendue (CAD 30, autres 31)'); f.compter_motif_erreur(st, 'bloc de données absent')\n"
            "ok = st['erreurs_motif'] == {m1[:20]: 2, 'bloc de données absent'[:20]: 1}\n"
            "for i in range(15): f.compter_motif_erreur(st, 'motif %%02d xxxxxxxxxxxxxxx' %% i)\n"
            "ok = ok and len(st['erreurs_motif']) == 13 and st['erreurs_motif']['autres'] == 5 and sum(st['erreurs_motif'].values()) == 18\n"
            "class R:\n    def __init__(s, h): s.h = h\n    def __enter__(s): return s\n    def __exit__(s, *a): return False\n    def read(s): return s.h.encode()\n    def geturl(s): return 'https://exemple.test/'\n"
            "def page(cad, usd): return '<script class=\"ds:1\">AF({data:[[]], errorHasStatus: true});</script>' + ' CAD' * cad + ' USD' * usd\n"
            "msgs = []\nfor cad, usd in ((28, 28), (28, 13), (2, 0)):\n    urllib.request.urlopen = lambda req, timeout=0, h=page(cad, usd): R(h)\n"
            "    try: gfdirect.search([('2099-01-01', 'YUL', 'CDG')]); msgs.append('')\n    except Exception as e: msgs.append(str(e))\n"
            "ok = ok and 'devise inattendue (CAD 28, autres 28)' in msgs[0] and 'devise' not in msgs[1] and 'devise inattendue (CAD 2, autres 0)' in msgs[2]\n"
            "urllib.request.urlopen = lambda req, timeout=0: R('<html><title>Avant de continuer</title><script class=\"ds:0\">x</script></html>')\n"
            "try: gfdirect.search([('2099-01-01', 'YUL', 'CDG')]); m3 = ''\nexcept Exception as e: m3 = str(e)\n"
            "ok = ok and m3.startswith('bloc de données absent') and 'ds ds:0' in m3 and 'Avant de continuer' in m3 and f.compter_motif_erreur(st, m3) is None and st['erreurs_motif']['bloc de données abse'] == 2 and list(st['erreurs_forme'].values()) == [1] and 'ds:0' in list(st['erreurs_forme'])[0]\n"
            "sys.exit(0 if ok else 1)" % os.path.join(ROOT, 'scripts'))
    r = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True)
    if r.returncode != 0 and 'No module named' in r.stderr:
        print('erreurs de lecture Google par motif : ignoré (module absent :', r.stderr.strip().splitlines()[-1][:80] + ')')
    else:
        print('erreurs de lecture Google par motif + garde de devise :', 'OK' if r.returncode == 0 else 'ÉCHEC ' + r.stderr.strip()[-300:]); ok &= r.returncode == 0
except Exception as ex:
    print('erreurs de lecture Google par motif : ÉCHEC', ex); ok = False
# Lecture directe Google : une page intermédiaire « Verifying... » (sans bloc ds:N) est un REFUS (pause de 12 h), pas une erreur de mise en page ; une vraie page de résultats et « Avant de continuer » restent inchangées.
try:
    code = ("import sys; sys.path.insert(0, %r)\nimport gfdirect, urllib.request\n"
            "class R:\n    def __init__(s, h): s.h = h\n    def __enter__(s): return s\n    def __exit__(s, *a): return False\n    def read(s): return s.h.encode()\n    def geturl(s): return 'https://exemple.test/'\n"
            "res = []\nfor t in ('Verifying...', 'Vérification en cours', 'Just a moment...', 'Avant de continuer'):\n"
            "    urllib.request.urlopen = lambda req, timeout=0, h='<html><title>' + t + '</title></html>': R(h)\n"
            "    try: gfdirect.search([('2099-01-01', 'YUL', 'CDG')]); res.append('rien')\n    except gfdirect.Refused: res.append('refus')\n    except ValueError: res.append('erreur')\n"
            "sys.exit(0 if res == ['refus', 'refus', 'refus', 'erreur'] else 1)" % os.path.join(ROOT, 'scripts'))
    r = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True)
    print('page « Verifying... » de Google = refus :', 'OK' if r.returncode == 0 else 'ÉCHEC ' + r.stderr.strip()[-300:]); ok &= r.returncode == 0
except Exception as ex:
    print('page « Verifying... » de Google = refus : ÉCHEC', ex); ok = False
# Flux muet : un flux en échec depuis 7 passages ou plus est signalé « flux muet depuis N jours » dans le verdict du relevé (flux fictif, hors ligne).
try:
    d_fl = tempfile.mkdtemp()
    _il = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=8)).isoformat()
    json.dump({'items': [], 'status': [{'source': 'Faux flux', 'ok': False, 'error': 'timed out', 'fails': 6, 't': _il, 'depuis': _il}]}, open(os.path.join(d_fl, 'signals.json'), 'w'))
    code = ("import sys; sys.path.insert(0, %r)\nimport fetch_signals as f\nf.time.sleep = lambda s: None\nf.FEEDS = [('Faux flux', 'https://exemple.invalid/feed')]\n"
            "def boom(*a, **k): raise OSError('The read operation timed out')\nf.get = boom\n"
            "st = f.feeds()\nm = f.flux_muets(st)\nok = len(m) == 1 and m[0] == 'flux muet depuis 8 jours : Faux flux' and st[0]['fails'] == 7 and st[0]['depuis'].startswith(%r)\n"
            "st[0]['fails'] = 6\nok = ok and f.flux_muets(st) == [] and f.flux_muets([{'source': 'A', 'ok': True}]) == []\n"
            "ok = ok and f.flux_muets([{'source': 'B', 'ok': False, 'fails': 7, 't': 'x'}]) == [\"flux muet : 7 échecs d'affilée : B\"]\n"
            "import json as _j\n_j.dump({'items': [], 'status': [{'source': 'Faux flux', 'ok': False, 'error': 'x', 'fails': 6, 't': %r}]}, open(f.os.path.join(f.DATA, 'signals.json'), 'w'))\n"
            "st = f.feeds()\nok = ok and st[0]['fails'] == 7 and 'depuis' not in st[0] and f.flux_muets(st) == [\"flux muet : 7 échecs d'affilée : Faux flux\"]\nsys.exit(0 if ok else 1)" % (os.path.join(ROOT, 'scripts'), _il[:19], _il))
    r = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, env={**os.environ, 'DATA_DIR': d_fl})
    if r.returncode != 0 and 'No module named' in r.stderr:
        print('flux muet hors ligne : ignoré (module absent :', r.stderr.strip().splitlines()[-1][:80] + ')')
    else:
        print('flux muet hors ligne :', 'OK' if r.returncode == 0 else 'ÉCHEC ' + r.stderr.strip()[-200:]); ok &= r.returncode == 0
except Exception as ex:
    print('flux muet hors ligne : ÉCHEC', ex); ok = False
# Noms de villes d'europe.json (`names`, tirés de ref.json) : la page ne connaît que 70 codes (PN) et affichait « VCE → WAW » pour le reste (hors ligne).
try:
    d_nm = tempfile.mkdtemp()
    json.dump({'cities': {'WAW': ['Varsovie', 'PL', 52.2, 21.0], 'BUD': ['Buda', 'HU', 47.5, 19.0], 'TCI': ['Teneriffe', 'ES', 28.3, -16.6],
                          'XXX': ['XXX', 'ZZ', 0, 0], 'PAR': ['Paris', 'FR', 48.9, 2.3]}}, open(os.path.join(d_nm, 'ref.json'), 'w'))
    code = ("import sys, json; sys.path.insert(0, %r)\nimport fetch_signals as f\n"
            "it = [{'o': 'PAR', 'd': 'WAW'}, {'o': 'PAR', 'd': 'BUD'}, {'o': 'LON', 'd': 'TCI'}, {'o': 'LON', 'd': 'XXX'}, {'o': 'LON', 'd': 'QQQ'}, {'o': None, 'd': 5}]\n"
            "ok = f.eu_names(it) == {'BUD': 'Budapest', 'PAR': 'Paris', 'TCI': 'Tenerife', 'WAW': 'Varsovie'}\n"
            "json.dump({'updated': f.NOW.isoformat(), 'items': it}, open(f.os.path.join(f.DATA, 'europe.json'), 'w'))\n"
            "r = f.europe()\nd = json.load(open(f.os.path.join(f.DATA, 'europe.json')))\n"
            "ok = ok and r.startswith('relevé il y a moins de 6 h ; noms') and d['names']['WAW'] == 'Varsovie' and len(d['items']) == 6 and f.europe() == 'relevé il y a moins de 6 h'\n"
            "sys.exit(0 if ok else 1)" % os.path.join(ROOT, 'scripts'))
    r = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, env={**os.environ, 'DATA_DIR': d_nm, 'TRAVELPAYOUTS_TOKEN': 'essai'})
    if r.returncode != 0 and 'No module named' in r.stderr:
        print('noms de villes d\'Europe hors ligne : ignoré (module absent :', r.stderr.strip().splitlines()[-1][:80] + ')')
    else:
        print('noms de villes d\'Europe hors ligne :', 'OK' if r.returncode == 0 else 'ÉCHEC ' + r.stderr.strip()[-200:]); ok &= r.returncode == 0
    _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    _o = 'euNm=c=>PN[c]||(EUD&&EUD.names' in _h and 'function euCard(x){const nm=euNm;' in _h and 'function europeView(){loadEU();const nm=euNm,' in _h
    print('page : noms d\'Europe (euNm) branchés sur la carte et la vue :', 'OK' if _o else 'ÉCHEC'); ok &= _o
except Exception as ex:
    print('noms de villes d\'Europe : ÉCHEC', ex); ok = False
# Long-courrier au départ de l'Europe (rotation de paires, un prix par route et par mois, état eu_lh.json, arrêt après 3 échecs, péremption 72 h) : test_eu_lh.py, hors ligne.
try:
    r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'scripts', 'test_eu_lh.py')], capture_output=True, text=True, timeout=120)
    if r.returncode != 0 and 'No module named' in r.stderr:
        print('long-courrier d\'Europe hors ligne : ignoré (module absent :', r.stderr.strip().splitlines()[-1][:80] + ')')
    else:
        print('long-courrier d\'Europe hors ligne :', 'OK (%d contrôles)' % r.stdout.count('OK ') if r.returncode == 0 else 'ÉCHEC ' + (r.stdout + r.stderr).strip()[-300:]); ok &= r.returncode == 0
except Exception as ex:
    print('long-courrier d\'Europe : ÉCHEC', ex); ok = False
# Échantillon brut des heures de segment de Google Flights (gfdirect.echantillon, fetch_signals.noter_echantillon ; 3 au plus, interne) : test_gf_echantillon.py, hors ligne.
try:
    r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'scripts', 'test_gf_echantillon.py')], capture_output=True, text=True, timeout=120)
    if r.returncode != 0 and 'No module named' in r.stderr:
        print('échantillon des heures de segment : ignoré (module absent :', r.stderr.strip().splitlines()[-1][:80] + ')')
    else:
        print('échantillon des heures de segment :', 'OK (%d contrôles)' % r.stdout.count('OK ') if r.returncode == 0 else 'ÉCHEC ' + (r.stdout + r.stderr).strip()[-300:]); ok &= r.returncode == 0
except Exception as ex:
    print('échantillon des heures de segment : ÉCHEC', ex); ok = False
# Heure d'arrivée locale (gfdirect.arrivee, fetch_signals.arr_champ, build_auto -> arr_loc) : test_arrivee.py, hors ligne.
try:
    r = subprocess.run([sys.executable, '-I', os.path.join(ROOT, 'scripts', 'test_arrivee.py')], capture_output=True, text=True, timeout=120)
    if r.returncode != 0 and 'No module named' in r.stderr:
        print('heure d\'arrivée locale : ignoré (module absent :', r.stderr.strip().splitlines()[-1][:80] + ')')
    else:
        print('heure d\'arrivée locale :', 'OK (%d contrôles)' % r.stdout.count('OK ') if r.returncode == 0 else 'ÉCHEC ' + (r.stdout + r.stderr).strip()[-300:]); ok &= r.returncode == 0
except Exception as ex:
    print('heure d\'arrivée locale : ÉCHEC', ex); ok = False

# Arrivée de nuit (index.html) : étiquette fixe dans le tiroir seulement si l'heure locale lue est entre 0 h et 4 h 59 ; heure absente, mal formée ou hors plage = rien ; filtre de l'Explorer ; exécuté par node.
try:
    if not shutil.which('node'):
        print('arrivée de nuit : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _fn = '\n'.join(re.search(r'^const ' + n + r'=.*$', _h, re.M).group(0) for n in ('esc', 'nuitMin', 'isNuit', 'nuitHtml'))
        _js = (_fn + '\nconst v=a=>({arr_loc:a});const h=nuitHtml(v("01:20"));'
               'console.log(JSON.stringify([isNuit(v("01:20")),isNuit(v("00:00")),isNuit(v("04:59")),isNuit(v("05:00")),isNuit(v("14:00")),isNuit(v("7:45")),isNuit(v("24:00")),isNuit(v("07:60")),isNuit({}),isNuit(null),'
               'h.includes("Arrivée de nuit (entre 0 h et 5 h) : vérifier le transport et l\'hôtel")&&h.includes("1 h 20")&&h.includes("aucun coût"),nuitHtml(v("14:00")),nuitHtml({}),nuitHtml(v("<b>"))]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _exp = '[true,true,true,false,false,false,false,false,false,false,true,"","",""]'
        _ok = (_r.returncode == 0 and _r.stdout.strip() == _exp and "if(X.nonuit&&isNuit(d))return false;" in _h and 'id="xnn"' in _h and "xnn:'nonuit'" in _h
               and all(t in _h for t in ('id="snonuit"', "u:g('snonuit')", "set('snonuit',s.u,1)", "nonuit:v('snonuit')==='1'", "nonuit:UQ.nonuit", "UQ.nopre,UQ.nonuit,UQ.chaud", "p.nonuit=v('snonuit')==='1'")))  # « Mon meilleur voyage » : même option que l'Explorer, mémorisée avec la recherche
        print('arrivée de nuit (étiquette et filtre) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-300:]); ok &= _ok
except Exception as ex:
    print('arrivée de nuit : ÉCHEC', ex); ok = False
# En-tête de l'accueil (index.html, headTxt) : type de billet + dates exactes + « prix à confirmer » quand l'offre n'est pas relue < 48 h ou sans référence mesurée ; exécuté par node.
try:
    if not shutil.which('node'):
        print('en-tête de l\'accueil : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _fn = '\n'.join(re.search(r'^const ' + n + r'=.*$', _h, re.M).group(0) for n in ('pd', 'pt', 'fmtD', 'span', 'dk', 'BK', 'relu48', 'headTxt'))
        _js = ('const $$=n=>n+" $";const now=new Date("2026-12-13T12:00:00Z");\n' + _fn + '\n'
               'const o=(t,s,e,k,C,v,extra)=>Object.assign({destination_city:"Phoenix",trip_type:t,date_start:s,date_end:e,confidence_tier:"metamoteur-live",verified_at:v,_s:{tot:669,kind:k,C:C,sav:0}},extra||{});'
               'const r=(d,sav)=>{d._s.sav=sav||0;return headTxt(d,d._s)};'
               'console.log(JSON.stringify(['
               'r(o("aller-retour","2026-12-20","2026-12-26","démontré",.9,"2026-12-12T20:00:00Z"),.2),'
               'r(o("aller-retour","2026-12-20","2026-12-26","estimé",.76,"2026-12-12T00:00:00Z")),'
               'r(o("aller simple","2026-12-20","2026-12-20","démontré",.9,"2026-12-12T20:00:00Z")),'
               'r(o("aller-retour","2026-12-20","2026-12-26","démontré",.9,"2026-12-10T20:00:00Z")),'
               'r(o("aller-retour","2027-01-10","2027-03-30","démontré",.9,"2026-12-12T20:00:00Z")),'
               'r(o(undefined,null,null,"démontré",.9,"2026-12-12T20:00:00Z",{category:"forfait"}))]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _got = _r.stdout.strip()
        _ok = (_r.returncode == 0 and 'headTxt(top,sc)' in _h and "textContent=`${top.destination_city" not in _h
               and _got.startswith('["Phoenix à 669 $ aller-retour, 20 déc. → 26 déc., 20 % sous le prix habituel",'
                                   '"Phoenix à 669 $ aller-retour, 20 déc. → 26 déc. · prix à confirmer",'
                                   '"Phoenix à 669 $ aller simple, 20 déc.",'
                                   '"Phoenix à 669 $ aller-retour, 20 déc. → 26 déc. · prix à confirmer",'
                                   '"Phoenix à 669 $ aller-retour",'
                                   '"Phoenix à 669 $"]'))
        print('en-tête de l\'accueil (type de billet, dates, prix à confirmer) :', 'OK' if _ok else 'ÉCHEC ' + (_got + _r.stderr).strip()[-400:]); ok &= _ok
except Exception as ex:
    print('en-tête de l\'accueil : ÉCHEC', ex); ok = False

# Titre de l'onglet à l'ouverture d'une offre (index.html, docTitle) : « Ville à N $ · Départs Montréal » ; sans nom de ville ou sans prix lu, jamais de « undefined » ni de prix inventé ; fermeture du tiroir = titre d'origine ; exécuté par node.
try:
    if not shutil.which('node'):
        print('titre de l\'onglet : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _fn = re.search(r'^const docTitle=.*$', _h, re.M).group(0)
        _js = ('const $$=n=>n==null||isNaN(n)?"—":n+" $";const T0="Départs Montréal : aubaines";\n' + _fn + '\n'
               'console.log(JSON.stringify([docTitle({destination_city:"Lisbonne"},{tot:669}),docTitle({title:"Sunwing Cancún"},{tot:1299}),'
               'docTitle({destination_city:"Lisbonne"},{tot:0}),docTitle({destination_city:"Lisbonne"},null),docTitle({},{tot:500}),docTitle(null,null)]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _got = _r.stdout.strip()
        _ok = (_r.returncode == 0 and 'document.title=docTitle(d,sc)' in _h and 'document.title=T0' in _h
               and _got == '["Lisbonne à 669 $ · Départs Montréal","Sunwing Cancún à 1299 $ · Départs Montréal","Lisbonne · Départs Montréal","Lisbonne · Départs Montréal",'
                           '"Départs Montréal : aubaines","Départs Montréal : aubaines"]')
        print('titre de l\'onglet (ville, prix lu, repli sur le titre d\'origine) :', 'OK' if _ok else 'ÉCHEC ' + (_got + _r.stderr).strip()[-400:]); ok &= _ok
except Exception as ex:
    print('titre de l\'onglet : ÉCHEC', ex); ok = False

# Trajet très long (index.html, longTrip) : plus de 24 h dans un sens ou balise « trajet-long » = pénalité de qualité dans score() (avant : la durée n'entrait pas dans le score) ; sans durée lue (forfait, tout-inclus), aucune pénalité ; exécuté par node.
try:
    if not shutil.which('node'):
        print('pénalité trajet très long : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _fn = re.search(r'^const longTrip=.*$', _h, re.M).group(0)
        _js = (_fn + '\nconsole.log(JSON.stringify([longTrip({dur_to:2750,dur_back:4570}),longTrip({dur_to:600,dur_back:1500}),longTrip({dur_to:600,dur_back:700}),'
               'longTrip({dur_to:1440,dur_back:1440}),longTrip({tags:["trajet-long"]}),longTrip({category:"forfait"}),longTrip({}),longTrip(null)]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _got = _r.stdout.strip()
        _ok = (_r.returncode == 0 and 'if(longTrip(d))q-=3;' in _h and _got == '[true,true,false,false,true,false,false,false]')
        print('pénalité trajet très long (> 24 h, balise, sans durée = rien) :', 'OK' if _ok else 'ÉCHEC ' + (_got + _r.stderr).strip()[-400:]); ok &= _ok
except Exception as ex:
    print('pénalité trajet très long : ÉCHEC', ex); ok = False

# « Voir tous les forfaits chez le voyagiste » (index.html, vgLinks/vgNote) : un lien par voyagiste connu, tiré des adresses https des forfaits affichés (la plus fréquente) ; vols, croisières, adresses non https, sites inconnus ou qui imitent un voyagiste ne donnent rien ; adresse échappée ; exécuté par node
try:
    if not shutil.which('node'):
        print('liens vers les voyagistes : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _fn = '\n'.join(re.search(r'^const %s=.*$' % n, _h, re.M).group(0) for n in ('esc', 'url', 'vgLinks', 'vgNote'))
        _js = (_fn + '\nconst A="https://www.sunwing.ca/fr/promotion/packages/a",B="https://www.sunwing.ca/fr/promotion/packages/b",T="https://www.transat.com/fr-CA/x";'
               'const L=[{category:"forfait",source_url:A},{category:"tout-inclus",source_url:A},{category:"forfait",source_url:A},{category:"forfait",source_url:B},'
               '{category:"tout-inclus",source_url:T},{category:"forfait",booking_url:T},{category:"forfait",source_url:"https://www.itravel2000.com/last-minute-deals"},'
               '{category:"vol",source_url:A},{category:"croisiere",source_url:A},{category:"forfait",source_url:"http://www.sunwing.ca/x"},'
               '{category:"forfait",source_url:"https://exemple.org/x"},{category:"forfait",source_url:"https://sunwing.ca.evil.org/x"},{category:"forfait"},null];'
               'const v=vgLinks(L),x=vgNote([{category:"forfait",source_url:"https://www.sunwing.ca/x\\"onmouseover=\\"y"}]);'
               'console.log(JSON.stringify([v.map(o=>o.n+":"+o.k),v[0].u===A,v[1].u===T,vgLinks([]).length,vgLinks(null).length,vgNote([]),x.includes("&quot;onmouseover=&quot;")&&!x.includes("\\"onmouseover="),vgNote(L).includes("Sunwing ↗")]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _got = _r.stdout.strip()
        _ok = (_r.returncode == 0 and "${X.mode==='forfaits'?vgNote(res):''}" in _h and "${UT==='forfaits'?vgNote(" in _h
               and _got == '[["Sunwing:4","Transat:2","itravel2000:1"],true,true,0,0,"",true,true]')
        print('liens vers les voyagistes (adresses des offres, https seulement, échappées) :', 'OK' if _ok else 'ÉCHEC ' + (_got + _r.stderr).strip()[-400:]); ok &= _ok
except Exception as ex:
    print('liens vers les voyagistes : ÉCHEC', ex); ok = False

# Filtre « durée par sens » de la barre de filtres (index.html, overMax) : une offre de plus de N h dans un sens est masquée ; une durée non lue, un forfait ou un tout-inclus ne le sont jamais ; sans réglage, rien ne change
try:
    if not shutil.which('node'):
        print('filtre durée par sens : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _fn = re.search(r'^const overMax=.*$', _h, re.M).group(0)
        _js = (_fn + '\nconst o=(a,b,c)=>({category:c||"vol",dur_to:a,dur_back:b});'
               'console.log(JSON.stringify([overMax(o(2750,4570),24),overMax(o(600,1500),24),overMax(o(600,1440),24),overMax(o(600,1440),16),'
               'overMax(o(undefined,undefined),16),overMax(o(0,0),16),overMax(o(2750,4570,"forfait"),16),overMax(o(2750,0,"tout-inclus"),16),'
               'overMax(o(2750,4570),0),overMax(null,16)]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _got = _r.stdout.strip()
        _ok = (_r.returncode == 0 and _got == '[true,true,false,true,false,false,false,false,false,false]'
               and "a.filter(d=>!overMax(d,mx))" in _h and "'#maxd'" in _h and 'id="maxd"' in _h and "maxd:+$('#maxd').value||0" in _h)
        print('filtre durée par sens (45 h masqué sous 24 h ; durée non lue, forfait, 24 h pile et sans réglage gardés ; câblage) :', 'OK' if _ok else 'ÉCHEC ' + (_got + _r.stderr).strip()[-400:]); ok &= _ok
except Exception as ex:
    print('filtre durée par sens : ÉCHEC', ex); ok = False

# Vue « Destination » (index.html, #d-CODE) : points « prix par date de départ » (offres + autres dates relevées, une par date, la moins chère, une date passée ou un prix nul écartés, un autre départ exclu, l'offre préférée à une autre date de même prix) ; câblage de la route et du lien du tiroir ; exécuté par node
try:
    if not shutil.which('node'):
        print('vue Destination : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _pd = re.search(r'^const pd=.*$', _h, re.M).group(0)
        _fn = re.search(r'^const destPts=.*$', _h, re.M).group(0)
        _js = (_pd + '\n' + _fn + '\nconst t0=new Date(2026,11,16);'
               'const rt=[{id:"a",origin:"YUL",date_start:"2027-01-21",date_end:"2027-01-28",price_cad:409,alt_dates:[{ds:"2027-01-26",de:"2027-01-30",p:447},{ds:"2027-01-21",de:"2027-01-28",p:500},{ds:"2027-03-01",de:"2027-03-08",p:300}]},'
               '{id:"b",origin:"YUL",date_start:"2026-12-24",date_end:"2026-12-28",price_cad:470,alt_dates:[{ds:"2026-12-01",de:"2026-12-05",p:100},{ds:"2027-02-02",de:"2027-02-09",p:0}]},'
               '{id:"c",origin:"CDG",date_start:"2027-02-01",date_end:"2027-02-08",price_cad:250},'
               '{id:"e",origin:"YUL",date_start:"2027-03-01",date_end:"2027-03-08",price_cad:300},{id:"f",date_start:"2027-04-01",date_end:"2027-04-08",price_cad:"x"}];'
               'const f=a=>a.map(x=>[x.ds,x.p,x.alt,x.id]);'
               'console.log(JSON.stringify([f(destPts(rt,"YUL",t0)),f(destPts(rt,"CDG",t0)),destPts([],"YUL",t0),f(destPts([{id:"z",date_start:"2027-05-01",price_cad:200},{id:"y",date_start:"2027-05-01",price_cad:150}],"YUL",t0))]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _want = [[["2026-12-24",470,False,"b"],["2027-01-21",409,False,"a"],["2027-01-26",447,True,"a"],["2027-03-01",300,False,"e"]],
                 [["2027-02-01",250,False,"c"]], [], [["2027-05-01",150,False,"y"]]]
        try:
            _got = json.loads(_r.stdout.strip())
        except Exception:
            _got = None
        _ok = (_r.returncode == 0 and _got == _want
               and "else if(v==='destination'){const r=destView(location.hash.slice(3).toUpperCase())" in _h
               and "/^d-[A-Za-z]{3}$/.test(h)?'destination'" in _h and 'data-gohash="d-${esc(d.destination)}"' in _h
               and "if(!$('#drawer').hidden)closeD();location.hash='#'+gr.dataset.gohash" in _h
               and "!/^[A-Z]{3}$/.test(code)" in _h)
        print('vue Destination (une date = un point, passé et prix nul écartés, autre départ exclu, offre préférée à l\'autre date ; route #d-CODE et lien du tiroir) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-500:]); ok &= _ok
except Exception as ex:
    print('vue Destination : ÉCHEC', ex); ok = False

# Vue « Destination » : la courbe ne garde que les séjours à ±3 nuits de celui du point le moins cher (Punta Cana : 19 nuits et 3 nuits le même mois) ; exécuté par node.
try:
    if not shutil.which('node'):
        print('vue Destination (durées de la courbe) : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _l = [re.search(r'^const ' + n + r'=.*$', _h, re.M).group(0) for n in ('pd', 'destSej')]
        _js = ('\n'.join(_l) + '\n'
               'const P=(ds,de,p)=>({ds,de,p,id:"x"});const g=r=>JSON.stringify([r.p.map(x=>x.p),r.lo,r.hi,r.ref]);\n'
               'console.log(JSON.stringify([g(destSej([P("2027-01-05","2027-01-24",800),P("2027-01-12","2027-01-15",300),P("2027-01-19","2027-01-22",450),P("2027-02-01","2027-02-20",900)])),'
               'g(destSej([P("2027-01-05","2027-01-08",400),P("2027-01-09","2027-01-13",520),P("2027-01-20","2027-01-28",500)])),'
               'g(destSej([P("2027-01-05",null,500),P("2027-01-09","2027-01-13",520)])),g(destSej([P("2027-01-05",null,500)])),g(destSej([]))]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _want = ['[[300,450],3,3,3]', '[[400,520],3,4,3]', '[[520],4,4,4]', '[[500],null,null,null]', '[[],null,null,null]']
        try:
            _got = json.loads(_r.stdout.strip())
        except Exception:
            _got = None
        _ok = (_r.returncode == 0 and _got == _want and 'const ptsT=destPts(rt,org,today),sj=destSej(ptsT),pts=sj.p;' in _h
               and 'const rows=[...ptsT].sort(' in _h and 'Courbe : séjours de ' in _h)
        print('vue Destination (courbe : séjours à ±3 nuits du moins cher ; les autres durées restent dans « Meilleures dates » ; légende) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-500:]); ok &= _ok
except Exception as ex:
    print('vue Destination (durées de la courbe) : ÉCHEC', ex); ok = False

# Fin de vie d'une offre (index.html, life) : un itinéraire explicite dont le départ est passé est expiré, quelle que soit sa durée (avant : seulement jusqu'à 21 jours) ; une « validité » commencée hier reste active ; exécuté par node.
try:
    if not shutil.which('node'):
        print('fin de vie des itinéraires : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _l = [re.search(r'^const ' + n + r'=.*$', _h, re.M).group(0) for n in ('pd', 'pt', 'span', 'life')]
        _js = ('const now=new Date();const today=new Date(now.getFullYear(),now.getMonth(),now.getDate());\n' + '\n'.join(_l) + '\n'
               'const iso=n=>{const x=new Date(today.getFullYear(),today.getMonth(),today.getDate()+n);return x.getFullYear()+"-"+String(x.getMonth()+1).padStart(2,"0")+"-"+String(x.getDate()).padStart(2,"0")};\n'
               'const D=(k,a,b)=>({dates_kind:k,date_start:iso(a),date_end:iso(b)});\n'
               'console.log(JSON.stringify([life(D("itinéraire",-1,29)),life(D("itinéraire",-1,9)),life(D("validité",-1,59)),life(D("itinéraire",1,31)),life(D("itinéraire",0,14)),life({dates_kind:"itinéraire"})]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _got = _r.stdout.strip()
        _ok = _r.returncode == 0 and _got == '["expiré","expiré","actif","actif","actif","actif"]'
        print('fin de vie des itinéraires (30 jours parti hier = expiré, validité de 60 jours = active) :', 'OK' if _ok else 'ÉCHEC ' + (_got + _r.stderr).strip()[-400:]); ok &= _ok
except Exception as ex:
    print('fin de vie des itinéraires : ÉCHEC', ex); ok = False

# Flux de veille hors service (index.html, fluxHs) : la page « Santé du système » nomme un flux en échec depuis 6 passages ou plus (statut de data/signals.json) ; un flux qui répond, un échec récent, une entrée vide ou sans nom = rien ; noms échappés ; exécuté par node.
try:
    if not shutil.which('node'):
        print('flux hors service : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _e = re.search(r'^const esc=.*$', _h, re.M).group(0)
        _f = re.search(r'^const fluxHs=.*$', _h, re.M).group(0)
        _js = (_e + '\n' + _f + '\n'
               'console.log(JSON.stringify([fluxHs([{source:"Travelzoo Canada",ok:false,fails:13},{source:"Bon",ok:true,new:2},{source:"Récent",ok:false,fails:2},{source:"<b>x</b>",ok:false,fails:6},null,{ok:false,fails:9}]),fluxHs(undefined),fluxHs("x"),fluxHs([])]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _got = _r.stdout.strip()
        _ok = (_r.returncode == 0 and 'S.sigSt=g.status' in _h and 'fluxHs(S.sigSt)' in _h
               and _got == '[["Travelzoo Canada (13 échecs de suite)","&lt;b&gt;x&lt;/b&gt; (6 échecs de suite)"],[],[],[]]')
        print('flux de veille hors service (page Santé du système) :', 'OK' if _ok else 'ÉCHEC ' + (_got + _r.stderr).strip()[-400:]); ok &= _ok
except Exception as ex:
    print('flux hors service : ÉCHEC', ex); ok = False

# Contraste des couleurs de texte (index.html, jetons de :root) : chaque texte de couleur d'accent ou « discret » garde au moins 4,5:1 (WCAG AA) sur ses fonds, en clair et en sombre.
try:
    _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    _tok = {}
    for _n, _v in re.findall(r'--([a-z0-9-]+):(light-dark\(#[0-9a-fA-F]{6},#[0-9a-fA-F]{6}\)|#[0-9a-fA-F]{6})[;}]', _h):
        _m = re.match(r'light-dark\((#[0-9a-fA-F]{6}),(#[0-9a-fA-F]{6})\)', _v)
        _tok.setdefault(_n, (_m.group(1), _m.group(2)) if _m else (_v, _v))
    def _lum(c):
        _f = lambda x: x / 12.92 if x <= .03928 else ((x + .055) / 1.055) ** 2.4
        _r, _g, _b = [_f(int(c[i:i + 2], 16) / 255) for i in (1, 3, 5)]
        return .2126 * _r + .7152 * _g + .0722 * _b
    def _cr(a, b):
        _x, _y = sorted((_lum(a), _lum(b)), reverse=True); return (_x + .05) / (_y + .05)
    _fonds = ['bg', 'card', 'soft']
    _paires = [(f, g) for f in ('mute', 'coral-ink', 'sun-ink', 'sky-ink', 'ok') for g in _fonds] + [('onsea', 'sea'), ('onsea', 'ocean'), ('onsea2', 'sea'), ('onsea2', 'ocean'), ('blanc', 'coral-deep')]
    _mal = []
    for _a, _b in _paires:
        _a2 = ('#ffffff', '#ffffff') if _b == 'coral-deep' else _tok.get(_a)  # texte blanc des boutons et étiquettes sur fond corail foncé
        if not _a2 or _b not in _tok:
            _mal.append(_a + '/' + _b + ' : jeton introuvable'); continue
        for _i, _mode in enumerate(('clair', 'sombre')):
            _c = _cr(_a2[_i], _tok[_b][_i])
            if _c < 4.5: _mal.append('%s sur %s (%s) : %.2f' % (_a, _b, _mode, _c))
    _ok = not _mal
    print('contraste du texte (≥ 4,5:1, clair et sombre, %d paires) :' % len(_paires), 'OK' if _ok else 'ÉCHEC ' + ' ; '.join(_mal)[:400]); ok &= _ok
except Exception as ex:
    print('contraste du texte : ÉCHEC', ex); ok = False

# Grandes grilles (index.html, grid) : au-delà de 80 cartes, 60 s'affichent puis un bouton « Voir N offres de plus (M restantes) » révèle la suite par tranches de 60 ; 80 cartes ou moins = tout affiché, sans bouton ; grille vide = message ; exécuté par node.
try:
    if not shutil.which('node'):
        print('grandes grilles : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _g1 = re.search(r'^const GMAX=.*$', _h, re.M).group(0)
        _g2 = re.search(r'^const grid=.*$', _h, re.M).group(0)
        _js = ('const card=d=>"<i></i>";const ldEmpty=a=>"VIDE:"+a;const ldBtn=()=>"";\n' + _g1 + '\n' + _g2 + '\n'
               'const n=(s,x)=>(s.match(x)||[]).length,A=k=>Array.from({length:k},(_,i)=>i);\n'
               'const a=grid(A(5)),b=grid(A(80)),c=grid(A(130)),d=grid(A(200)),e=grid([],"x");\n'
               'console.log(JSON.stringify([n(a,/<i>/g),n(a,/data-more/g),n(b,/<i>/g),n(b,/data-more/g),n(c,/<i>/g),(c.match(/data-more="(\\d+)"/)||[])[1],'
               '(c.match(/>(Voir[^<]*)</)||[])[1],(d.match(/data-more="(\\d+)"/)||[])[1],GREST.length,GREST[0].length,GREST[1].length,e.slice(0,5)]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _got = _r.stdout.strip()
        _ok = (_r.returncode == 0 and 'GREST.length=0;syncDyn();' in _h and "closest('[data-more]')" in _h
               and _got == '[5,0,80,0,60,"0","Voir 60 offres de plus (70 restantes)","1",2,70,140,"VIDE:"]')
        print('grandes grilles (60 cartes puis « Voir plus » au-delà de 80) :', 'OK' if _ok else 'ÉCHEC ' + (_got + _r.stderr).strip()[-400:]); ok &= _ok
except Exception as ex:
    print('grandes grilles : ÉCHEC', ex); ok = False

# live() (index.html) : une offre « metamoteur-live » ou « marché » sans verified_at vieillit d'après first_seen (7 jours), au lieu de rester affichée indéfiniment.
try:
    if not shutil.which('node'):
        print('live() sans verified_at : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _pt = re.search(r'^const pt=.*$', _h, re.M).group(0)
        _lv = re.search(r'^const live=.*$', _h, re.M).group(0)
        _js = (_pt + '\nconst now=new Date("2026-12-08T12:00:00Z");const life=d=>d.vie||"ok";\n' + _lv + '\n'
               'const R=[live({confidence_tier:"metamoteur-live",first_seen:"2026-11-30T12:00:00Z"}),live({confidence_tier:"metamoteur-live",first_seen:"2026-12-05T12:00:00Z"}),'
               'live({confidence_tier:"marche",first_seen:"2026-11-30T12:00:00Z"}),live({confidence_tier:"marche",verified_at:"2026-12-07T12:00:00Z",first_seen:"2026-11-01T12:00:00Z"}),'
               'live({confidence_tier:"metamoteur-live"}),live({confidence_tier:"metamoteur-live",first_seen:"2026-12-05T12:00:00Z",vie:"expiré"})];'
               'console.log(JSON.stringify(R));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _ok = _r.returncode == 0 and _r.stdout.strip() == '[false,true,false,true,true,false]' and 'd.verified_at||d.first_seen' in _lv
        print('live() sans verified_at (first_seen, 7 jours) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-200:]); ok &= _ok
except Exception as ex:
    print('live() sans verified_at : ÉCHEC', ex); ok = False
# Compteur « prix vérifiés » de l'accueil (relu48, index.html) : un prix « metamoteur-live » relu il y a moins de 48 h compte même à confiance .76 (frais de bagages inconnus) ; trop ancien, seul ou sans date : non.
try:
    if not shutil.which('node'):
        print('compteur prix vérifiés : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _pt = re.search(r'^const pt=.*$', _h, re.M).group(0)
        _rv = re.search(r'^const relu48=.*$', _h, re.M).group(0)
        _js = (_pt + '\nconst now=new Date("2026-12-09T12:00:00Z");\n' + _rv + '\n'
               'const o=(t,C,v,solo)=>({confidence_tier:t,verified_at:v,_s:{C:C,solo:solo}});'
               'console.log(JSON.stringify([relu48(o("metamoteur-live",.76,"2026-12-08T10:00:00Z")),relu48(o("metamoteur-live",.76,"2026-12-06T10:00:00Z")),'
               'relu48(o("vendeur",.9,"2026-12-09T08:00:00Z")),relu48(o("marche",.5,"2026-12-09T08:00:00Z")),relu48(o("metamoteur-live",.76,"2026-12-09T08:00:00Z",true)),'
               'relu48(o("metamoteur-live",.76,null))]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _ok = _r.returncode == 0 and _r.stdout.strip() == '[true,false,true,false,false,false]' and 'ver=L.filter(relu48)' in _h
        print('compteur prix vérifiés (relu < 48 h) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-200:]); ok &= _ok
except Exception as ex:
    print('compteur prix vérifiés : ÉCHEC', ex); ok = False

# Valeur du temps (Explorer, index.html) : « une heure de trajet en plus vaut N $ » (saisie facultative, aucun défaut) ; classement = prix + N × heures au-delà du trajet le plus court connu de la même route ; sans saisie (vide ou 0), durée inconnue ou forfait : aucun ajustement.
try:
    if not shutil.which('node'):
        print('valeur du temps : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _fn = '\n'.join(re.search(r'^const ' + n + r'=.*$', _h, re.M).group(0) for n in ('tripMin', 'timeKey', 'timeBase', 'timeAdj', 'setVt'))
        _js = (_fn + '\nlet X={vt:"",sort:"price"};'
               'const o=(a,b,t,c)=>({origin:"YUL",destination:"LIS",category:c||"vol",trip_type:t||"aller-retour",dur_to:a,dur_back:b});'
               'const A=o(480,500),B=o(540,600),C=o(500,null),D=o(480,500,null,"forfait"),E=o(600,null,"aller simple");'
               'const m=timeBase([A,B,C,D,E]);const r=x=>x&&{h:Math.round(x.h*60),c:Math.round(x.cost)};'
               'const s=(v,so)=>{X={vt:"",sort:so||"price"};setVt(v);return X.vt+"/"+X.sort};'
               'console.log(JSON.stringify([m["YUL>LIS|2"],m["YUL>LIS|1"],r(timeAdj(A,m,20)),r(timeAdj(B,m,20)),timeAdj(C,m,20),timeAdj(B,m,0),timeAdj(B,m,""),timeAdj(D,m,20),r(timeAdj(E,m,20)),'
               's("20"),s(""),s("0"),s("5000"),s("15","date"),s("","vt")]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _exp = '[980,600,{"h":0,"c":0},{"h":160,"c":53},null,null,null,null,{"h":0,"c":0},"20/vt","/price","/price","1000/vt","15/date","/price"]'
        _ok = (_r.returncode == 0 and _r.stdout.strip() == _exp and 'Prix + valeur de mon temps' in _h and 'id="xvt"' in _h
               and 'vt:(x,y)=>x._s.tot+(x._vt?x._vt.cost:0)-y._s.tot-(y._vt?y._vt.cost:0)' in _h and "vt:''" in _h)
        print('valeur du temps (prix + N × heures de trajet en plus) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-300:]); ok &= _ok
except Exception as ex:
    print('valeur du temps : ÉCHEC', ex); ok = False

# Escapades de week-end (accueil, index.html) : vol aller-retour de 2 à 4 nuits, départ jeudi, vendredi ou samedi, pas encore parti ; dates fixes (le 12 déc. 2026 est un samedi), exécuté par node.
try:
    if not shutil.which('node'):
        print('escapades de week-end : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _fn = '\n'.join(re.search(r'^const ' + n + r'=.*$', _h, re.M).group(0) for n in ('pd', 'weekendTrip'))
        _js = (_fn + '\nconst t0=new Date(2026,11,12);'
               'const v=(a,b,c,t)=>({category:c||"vol",trip_type:t||"aller-retour",date_start:a,date_end:b});'
               'console.log(JSON.stringify([v("2026-12-17","2026-12-20"),v("2026-12-18","2026-12-20"),v("2026-12-19","2026-12-23"),v("2026-12-19","2026-12-24"),v("2026-12-18","2026-12-19"),'
               'v("2026-12-16","2026-12-19"),v("2026-12-20","2026-12-23"),v("2026-12-10","2026-12-13"),v("2026-12-18","2026-12-20","tout-inclus"),v("2026-12-18","2026-12-20","vol","aller simple"),'
               'v("2026-12-18",null),v("2026-12-12","2026-12-15")].map(d=>weekendTrip(d,t0))));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _exp = '[true,true,true,false,false,false,false,false,false,false,false,true]'
        _ok = _r.returncode == 0 and _r.stdout.strip() == _exp and 'Escapades de week-end' in _h and '${weH}${euStrip()}' in _h
        print('escapades de week-end (2 à 4 nuits, départ jeudi à samedi) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-300:]); ok &= _ok
except Exception as ex:
    print('escapades de week-end : ÉCHEC', ex); ok = False

# Lien de partage du planificateur (index.html : planPick / planLink / planFromShare), exécuté par node : un plan fait l'aller-retour sans perte, un lien illisible donne null,
# un lien hostile est ramené aux valeurs permises (lieux connus, nombres bornés, dates réelles et à venir), jamais de HTML conservé.
try:
    if not shutil.which('node'):
        print('lien de partage du planificateur : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _fn = '\n'.join(re.search(r'^const ' + n + r'=.*$', _h, re.M).group(0) for n in ('pd', 'iso', 'planPick', 'planLink', 'planFromShare'))
        _js = (_fn + '\nconst PLACE={"c:TH":1,"a:PAR":1,"c:JP":1,"r:europe":1},MODES=[["simple"],["arret"],["multi"],["flex"]],CONN=[[90],[150],[-1],[-2]];'
               'const d={mode:"simple",dest:{p:"c:TH",mn:7,mx:14},stop:{p:"a:PAR",when:"aller",mn:0,mx:3},stayN:4,smax:1,other:true,agency:false,steps:[{p:"c:JP",mn:6,mx:10}],free:false,open:true,maxh:24,apchg:false,conn:150,from:"2027-01-05",to:"2027-05-30",dmin:"",dmax:"",bud:""},t0="2026-12-12";'
               'const P1={mode:"multi",dest:{p:"c:TH",mn:5,mx:9},stop:{p:"a:PAR",when:"both",mn:1,mx:2},stayN:6,smax:2,other:false,agency:true,steps:[{p:"c:JP",mn:6,mx:10,opt:false},{p:"r:europe",mn:2,mx:5,opt:true}],free:true,open:false,maxh:20,apchg:true,conn:-1,from:"2027-02-01",to:"2027-03-15",dmin:10,dmax:30,bud:2500};'
               'const q=l=>l.split("?plan=")[1].split("#")[0],e=o=>btoa(JSON.stringify(o)).replace(/\\+/g,"-").replace(/\\//g,"_").replace(/=+$/,"");'
               'const L=planLink(P1,"https://x.test/"),R=planFromShare(q(L),d,t0);'
               'const H=planFromShare(e({mode:"evil",dest:{p:"<img src=x onerror=alert(1)>",mn:9999,mx:-5},steps:[{p:"<script>",mn:9}],from:"2027-02-31",to:"2027-01-01",conn:5,maxh:7,bud:-50,stayN:"abc",smax:9}),d,t0);'
               'const P=planFromShare(e({from:"2026-11-01",to:"2026-12-01"}),d,t0),S=planFromShare(e({steps:[1,2,3,4,5,6,7].map(i=>({p:i===3?"zz:nope":"c:JP",mn:1,mx:2}))}),d,t0);'
               'console.log(JSON.stringify([L.startsWith("https://x.test/?plan=")&&L.endsWith("#circuit")&&!/[+/=]/.test(q(L)),JSON.stringify(planPick(R))===JSON.stringify(planPick(P1)),'
               'planFromShare("!!!",d,t0)===null,planFromShare(e(5),d,t0)===null,'
               'H.mode==="simple"&&H.dest.p==="c:TH"&&H.dest.mn===60&&H.dest.mx===0&&H.steps===d.steps&&H.from===d.from&&H.to===d.to&&H.conn===150&&H.maxh===24&&H.bud===""&&H.stayN===4&&H.smax===2,'
               '!JSON.stringify(H).includes("<"),P.from===d.from&&P.to===d.to,S.steps.length===4&&S.steps.every(x=>x.p==="c:JP")]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _ok = (_r.returncode == 0 and _r.stdout.strip() == '[true,true,true,true,true,true,true,true]'
               and 'id="pshare"' in _h and 'PS.autorun' in _h and "history.replaceState(null,'',location.pathname+'#circuit')" in _h)
        print('lien de partage du planificateur (aller-retour, lien hostile, dates passées) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-300:]); ok &= _ok
except Exception as ex:
    print('lien de partage du planificateur : ÉCHEC', ex); ok = False

# Suivi d'itinéraires du planificateur (index.html : svQ / svNorm / svPush / svNote), exécuté par node : le plan suivi est le même que celui du lien de partage,
# une liste stockée abîmée ou hostile est nettoyée (3 plans au plus, dates réelles, prix positifs arrondis, 30 jours au plus), un prix par jour, comparaison à la dernière visite.
try:
    if not shutil.which('node'):
        print('suivi d\'itinéraires : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _fn = '\n'.join(re.search(r'^const ' + n + r'=.*$', _h, re.M).group(0) for n in ('pd', 'iso', 'planPick', 'planLink', 'planFromShare', 'SV_MAX', 'svQ', 'svD', 'svNorm', 'svPush', 'svNote'))
        _js = (_fn + '\nconst PLACE={"c:TH":1,"c:JP":1},MODES=[["simple"],["multi"]],CONN=[[150]];'
               'const d={mode:"simple",dest:{p:"c:TH",mn:7,mx:14},stop:{p:"c:TH",when:"aller",mn:0,mx:3},stayN:4,smax:1,other:true,agency:false,steps:[{p:"c:JP",mn:6,mx:10}],free:false,open:true,maxh:24,apchg:false,conn:150,from:"2027-01-05",to:"2027-05-30",dmin:"",dmax:"",bud:""};'
               'const P1=Object.assign({},d,{mode:"multi",steps:[{p:"c:JP",mn:6,mx:10,opt:false},{p:"c:TH",mn:2,mx:5,opt:true}],bud:2500});'
               'const Q=svQ(P1),R=planFromShare(Q,d,"2026-12-12");'
               'const ok1=[["2027-01-01",900.4]],bad=[null,5,"x",{q:"<script>",at:"2027-01-01",h:[]},{q:"abc",at:"2027-02-31",h:[]}];'
               'const many=[1,2,3,4,5].map(i=>({q:"q"+i,at:"2027-01-0"+i,h:[]})),N=svNorm([{q:"abc-_9",at:"2027-01-01",g:7,h:[["2027-01-01",900.4],["2027-01-02",-5],["2027-01-03","x"],["2027-13-01",5],["2027-01-04",1000],"zz"]}]);'
               'const big=Array.from({length:40},(_,i)=>["2027-01-"+String(i%28+1).padStart(2,"0"),100+i]),H=[["2027-01-01",900],["2027-01-02",1000],["2027-01-03",950]];'
               'let P=svPush(H,"2027-01-03",800);const Z=svPush(H,"2027-01-03",null),F=svPush([],"2027-01-09",NaN);'
               'let T=[];for(let i=1;i<=40;i++)T=svPush(T,"2027-02-"+String(i%28+1).padStart(2,"0"),500+i);'
               'const A=svNote(H,"2027-01-03"),B=svNote(H,"2027-01-05"),C=svNote([],"2027-01-05");'
               'console.log(JSON.stringify([Q===planLink(P1,"https://x.test/").split("?plan=")[1].split("#")[0]&&!/[+/=?#]/.test(Q),JSON.stringify(planPick(R))===JSON.stringify(planPick(P1)),'
               'svNorm("x").length===0&&svNorm(bad).length===0&&JSON.stringify(svNorm([{q:"abc",at:"2027-01-01",h:"x"}])[0].h)==="[]",svNorm(many).length===SV_MAX,'
               'N.length===1&&N[0].q==="abc-_9"&&N[0].g===""&&JSON.stringify(N[0].h)==="[[\\"2027-01-01\\",900],[\\"2027-01-04\\",1000]]",'
               'JSON.stringify(P)==="[[\\"2027-01-01\\",900],[\\"2027-01-02\\",1000],[\\"2027-01-03\\",800]]"&&P.length===3,JSON.stringify(Z)==="[[\\"2027-01-01\\",900],[\\"2027-01-02\\",1000]]"&&F.length===0,'
               'svNorm([{q:"a",at:"2027-01-01",h:big}])[0].h.length===30,T.length<=30&&T.every((e,i)=>i===0||T[i-1][0]<e[0]),'
               'A.now===950&&A.prev[1]===1000&&A.low[1]===900,B.now===null&&B.prev[1]===950&&B.low[1]===900,C.now===null&&C.prev===null&&C.low===null]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _ok = (_r.returncode == 0 and _r.stdout.strip() == '[true,true,true,true,true,true,true,true,true,true,true,true]'
               and 'id="pfollow"' in _h and 'data-svdel' in _h and 'data-svopen' in _h and "LS('tdi-suivi'" in _h and 'id="psuivi"' in _h and 'svKick();if(cur()===\'circuit\')' in _h)
        print('suivi d\'itinéraires (plan du lien, liste abîmée ou hostile, un prix par jour, dernière visite) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-300:]); ok &= _ok
except Exception as ex:
    print('suivi d\'itinéraires : ÉCHEC', ex); ok = False

# Vérification en direct des tronçons du planificateur (fetch_signals.legs_candidates / annotate_legs, hors ligne, données factices) : les 2 moins chers de chaque paire,
# départ dans 3 à 120 jours, rien de revérifié avant 48 h ; legs_live.json ne garde que le vérifié de moins de 48 h, au prix vraisemblable, au départ futur.
try:
    d_lg = tempfile.mkdtemp()
    _t = datetime.date.today()
    _iso = lambda n: (_t + datetime.timedelta(days=n)).isoformat()
    _now = datetime.datetime.now(datetime.timezone.utc)
    _e = lambda off, p: [off, p, 'TS', 0, 420, 600, 0, 700, 0, 1, 0, None, 0]
    json.dump({'b': _t.isoformat(), 'p': {'YUL-LIS': {'h': 5, 'ap': ['YUL', 'LIS'], 'd': [_e(10, 300), _e(12, 250), _e(14, 500), _e(2, 100), _e(200, 90)]},
                                          'LIS-PAR': {'h': 5, 'ap': ['LIS', 'ORY'], 'd': [_e(20, 60)]}}}, open(os.path.join(d_lg, 'legs.json'), 'w'))
    _g = lambda day, p, hrs, kind='leg': {'checked': (_now - datetime.timedelta(hours=hrs)).isoformat(), 'src': 'google-direct', 'cache_price': 250, 'gf_min': p, 'n': 3,
                                          'airline': 'Air Transat', 'stops': 0, 'kind': kind, 'o': 'YUL', 'd': 'LIS', 'day': day}
    json.dump({'items': {'a': _g(_iso(12), 262, 3), 'b': _g(_iso(13), 1000, 3), 'c': _g(_iso(14), 262, 60), 'd': _g(_iso(15), 262, 3, 'rt'), 'e': _g(_iso(-1), 262, 3),
                         'leg-lis-par-' + _iso(20): {'checked': _now.isoformat()}}}, open(os.path.join(d_lg, 'insights.json'), 'w'))
    code = ("import sys, json; sys.path.insert(0, %r)\nimport fetch_signals as f\nitems = json.load(open(%r))['items']\nold = (f.NOW - f.datetime.timedelta(hours=48)).isoformat()\n"
            "c = [x['id'] for x in f.legs_candidates({}, set(), old, 10)]\nc1 = [x['id'] for x in f.legs_candidates(items, set(), old, 10)]\nc2 = len(f.legs_candidates({}, set(), old, 1))\n"
            "r = f.annotate_legs()\nv = json.load(open(%r))\nprint(json.dumps([c, c1, c2, sorted(v['legs']), [x['p'] for x in v['legs'].values()], r]))"
            % (os.path.join(ROOT, 'scripts'), os.path.join(d_lg, 'insights.json'), os.path.join(d_lg, 'legs_live.json')))
    r = subprocess.run([sys.executable, '-I', '-c', code], capture_output=True, text=True, env={**os.environ, 'DATA_DIR': d_lg})
    if r.returncode != 0 and 'No module named' in r.stderr:
        print('tronçons vérifiés en direct : ignoré (module absent :', r.stderr.strip().splitlines()[-1][:80] + ')')
    else:
        _exp = [['leg-yul-lis-' + _iso(12), 'leg-lis-par-' + _iso(20), 'leg-yul-lis-' + _iso(10)], ['leg-yul-lis-' + _iso(12), 'leg-yul-lis-' + _iso(10)], 1,
                ['YUL-LIS-' + _iso(12)], [262], '1 tronçon(s) vérifié(s) sur Google Flights']
        _ok = r.returncode == 0 and json.loads(r.stdout.strip().splitlines()[-1]) == _exp
        print('tronçons vérifiés en direct (file et legs_live.json) :', 'OK' if _ok else 'ÉCHEC ' + (r.stdout + r.stderr).strip()[-300:]); ok &= _ok
    _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    if not shutil.which('node'):
        print('ligne « ◐ Google Flights » d\'un tronçon : SAUTÉ (node absent)')
    else:
        _fn = '\n'.join(re.search(r'^const ' + re.escape(n) + r'=.*$', _h, re.M).group(0) for n in ('esc', '$$'))
        _fl = re.search(r'^function liveLeg\(.*?^  return`.*?\n', _h, re.M | re.S).group(0)
        _js = ('const money={format:n=>Math.round(n)+" $"};\n' + _fn + '\nconst ago=t=>"vu il y a 5 h";\nlet PS={live:{}};\n' + _fl + '\n'
               'const f0=new Date(Date.now()-5*36e5).toISOString(),k="YUL-LIS-2099-01-05",u={ds:"2099-01-05",gf:"https://x/?a=1&b=2"},l={o:"YUL",d:"LIS",e:[0,250]};\n'
               'const t=(v,x)=>{PS.live=v?{[k]:v}:null;return liveLeg(x||l,u)};\n'
               'console.log(JSON.stringify([t({t:f0,p:262,al:"Air Transat",st:0}),t({t:f0,p:240,al:"<b>X</b>",st:2}),t({t:f0,p:250,st:null}),t(null),t({t:f0,p:0}),'
               't({t:new Date(Date.now()-50*36e5).toISOString(),p:262}),t({t:f0,p:262},{o:"YUL",d:"LIS",e:[0,250],rt:{}}),t({t:"pas une date",p:262}),t({t:f0,p:262},{o:"YUL",d:"PAR",e:[0,250]})]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _o = json.loads(_r.stdout.strip()) if _r.returncode == 0 and _r.stdout.strip() else []
        _ok = (len(_o) == 9 and 'vérifié il y a 5 h' in _o[0] and '262 $' in _o[0] and '(Air Transat, direct)' in _o[0] and '12 $ de plus que le cache' in _o[0]
               and 'href="https://x/?a=1&amp;b=2"' in _o[0] and '10 $ de moins que le cache' in _o[1] and '&lt;b&gt;X&lt;/b&gt;, 2 escales' in _o[1] and '<b>X</b>' not in _o[1]
               and 'au même prix que le cache' in _o[2] and '(' not in _o[2].split('<b>')[1] and _o[3:] == [''] * 6
               and 'PS.live=j&&typeof j.legs===\'object\'' in _h and '${liveLeg(l,u)}${strip(l)}' in _h)
        print('ligne « ◐ Google Flights » d\'un tronçon (9 contrôles) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-400:]); ok &= _ok
except Exception as ex:
    print('tronçons vérifiés en direct : ÉCHEC', ex); ok = False

# Bandeau « Comment lire ce site » : présent dans l'en-tête, replié et mémorisé (LS) une fois fermé, sans chiffre inventé.
try:
    _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    _b = re.search(r'<details class="howto" id="howto" open>.*?</details>', _h, re.S)
    _ok = bool(_b) and "LS('tdi-howto'" in _h and "hw.open=false" in _h and not re.search(r'\d\s*\$', _b.group(0))
    print('bandeau « Comment lire ce site » :', 'OK' if _ok else 'ÉCHEC'); ok &= _ok
except Exception as ex:
    print('bandeau « Comment lire ce site » : ÉCHEC', ex); ok = False

# Données personnelles : le dépôt est PUBLIC. Motifs génériques ici (courriels, numéros de téléphone) ; les termes
# privés propres au voyageur ne sont JAMAIS écrits dans le dépôt : ils arrivent par la variable PRIVATE_TERMS.
try:
    # un titre de vol ne doit pas afficher un prix différent de price_cad (prix périmé resté dans le titre après revérification)
    _pj = json.load(open(os.path.join(ROOT, 'data', 'public.json'), encoding='utf-8'))
    _bad = []
    for _d in _pj.get('deals', []):
        if _d.get('category') != 'vol' or not _d.get('price_cad'):
            continue
        _vals = [int(re.sub(r'\D', '', _m.group(1))) for _m in re.finditer(r'(\d{1,3}(?:[\s  ]\d{3})*|\d+)\s*\$', _d.get('title') or '')]
        if _vals and not any(abs(_v - _d['price_cad']) / _d['price_cad'] <= 0.015 for _v in _vals):
            _bad.append(_d.get('id'))     # aucun prix du titre ne correspond à price_cad
    print('titres sans prix périmé :', 'OK' if not _bad else 'ÉCHEC ' + ', '.join(_bad[:5])); ok &= not _bad
except Exception as ex:
    print('titres sans prix périmé : ÉCHEC', ex); ok = False
try:
    # apply_veille retire d'un titre de vol tout montant périmé (revérification qui change price_cad)
    sys.path.insert(0, os.path.join(ROOT, 'scripts'))
    import apply_veille as _av
    _f = _av.titre_sans_prix_perime
    _a = _f('Vancouver à 434 $ pendant les Fêtes (prix bas)', 627)
    _ok = ('$' not in _a and 'prix' not in _a and _a.startswith('Vancouver') and 'Fêtes' in _a and '  ' not in _a)
    _ok &= _f('Fort Lauderdale à 1 090 $ (prix élevé)', 1090) == 'Fort Lauderdale à 1 090 $ (prix élevé)'
    _ok &= _f('Cancún à 834 $', 840) == 'Cancún à 834 $'
    _ok &= _f('Paris', 500) == 'Paris' and _f(None, 500) is None
    print('titres périmés retirés (apply_veille) :', 'OK' if _ok else 'ÉCHEC ' + repr(_a)); ok &= _ok
except Exception as ex:
    print('titres périmés retirés (apply_veille) : ÉCHEC', ex); ok = False
try:
    # apply_veille : « demain », « ce soir », « cette fin de semaine » retirés quand la date a changé ; aucune fenêtre de validité étiquetée « itinéraire »
    import datetime as _dt
    _f, _t = _av.titre_sans_mot_relatif, _dt.date
    _ok = (_f('Paris demain : 611 $ A/R (4→10 déc.)', '2026-12-04', _t(2026, 12, 7)) == 'Paris : 611 $ A/R (4→10 déc.)'
           and _f('Paris demain : 611 $', '2026-12-08', _t(2026, 12, 7)) == 'Paris demain : 611 $'
           and _f('Ce soir : Paris à 400 $', '2026-12-07', _t(2026, 12, 9)) == 'Paris à 400 $'
           and _f('Ce soir : Paris à 400 $', '2026-12-07', _t(2026, 12, 7)) == 'Ce soir : Paris à 400 $'
           and _f('Escapade cette fin de semaine à Boston', '2026-12-12', _t(2026, 12, 7)) == 'Escapade cette fin de semaine à Boston'
           and _f('Escapade cette fin de semaine à Boston', '2026-12-12', _t(2026, 12, 14)) == 'Escapade à Boston'
           and _f('Boston demain', None, _t(2026, 12, 7)) == 'Boston' and _f('Paris', '2026-12-04', _t(2026, 12, 7)) == 'Paris' and _f(None, None) is None)
    _pub = json.load(open(os.path.join(ROOT, 'data', 'public.json'), encoding='utf-8')).get('deals', [])
    _long = [d.get('id') for d in _pub if d.get('dates_kind') == 'itinéraire' and d.get('date_start') and d.get('date_end')
             and (_dt.date.fromisoformat(d['date_end'][:10]) - _dt.date.fromisoformat(d['date_start'][:10])).days > 45]
    _ok &= not _long
    print('mots relatifs des titres + dates_kind cohérent :', 'OK' if _ok else 'ÉCHEC ' + repr(_long)); ok &= _ok
except Exception as ex:
    print('mots relatifs des titres + dates_kind cohérent : ÉCHEC', ex); ok = False
try:
    # build_auto : les noms de ville bruts du fournisseur (« Ville de Madrid », « Mahe Ile ») sont corrigés pour les titres
    import build_auto as _bn
    _c = _bn.noms_naturels({'MAD': ['Ville de Madrid', 'ES', 40.4, -3.7], 'SEZ': ['Mahe Ile', 'SC', -4.6, 55.5], 'LIS': ['Lisbonne', 'PT', 38.7, -9.1]})
    _ok = _c['MAD'][0] == 'Madrid' and _c['SEZ'][0] == 'Mahé (Seychelles)' and _c['LIS'] == ['Lisbonne', 'PT', 38.7, -9.1] and _c['MAD'][1:] == ['ES', 40.4, -3.7]
    print('noms de ville naturels (build_auto) :', 'OK' if _ok else 'ÉCHEC ' + repr(_c)); ok &= _ok
except Exception as ex:
    print('noms de ville naturels (build_auto) : ÉCHEC', ex); ok = False
try:
    # build_auto : le titre d'un vol suit le prix vérifié sur Google Flights (jamais celui du cache)
    import build_auto as _ba
    _t = _ba.titre_au_prix
    _ok = (_t('Phuket en janvier : 1547 $ aller-retour', 2550) == 'Phuket en janvier : 2\u202f550 $ aller-retour'
           and _t('Rome en février : 763 $ aller-retour', 746.4) == 'Rome en février : 746 $ aller-retour'
           and _t('Paris en février : 1 090 $ aller-retour', 736) == 'Paris en février : 736 $ aller-retour'
           and _t('Paris', 500) == 'Paris' and _t(None, 500) == ''
           and _ba.fmt_cad(1559.4) == '1\u202f559' and _ba.fmt_cad(746.4) == '746' and _ba.fmt_cad(12345) == '12\u202f345')
    print('titre = prix vérifié (build_auto) :', 'OK' if _ok else 'ÉCHEC ' + repr(_t('Phuket en janvier : 1547 $ aller-retour', 2550))); ok &= _ok
except Exception as ex:
    print('titre = prix vérifié (build_auto) : ÉCHEC', ex); ok = False
try:
    # historique : un billet du cache revu plusieurs jours de suite (même search_date) ne donne qu'un relevé
    import datetime as _dt
    import fetch_signals as _fs
    _lk = '/search/YUL1812LIS21121?t=x&search_date=01122026&expected_price_uuid=u'
    _pts = []
    for _j in range(3, 8):
        _now = _dt.datetime(2026, 12, _j, 12, tzinfo=_dt.timezone.utc)
        _pt = [_fs.jour_releve(_lk, _now), 300, '2026-12-18']
        if _pt not in _pts:
            _pts.append(_pt)
    _ok = len(_pts) == 1 and _pts[0][0] == '2026-12-01'
    _ok &= _fs.jour_releve('', _dt.datetime(2026, 12, 7, 5, tzinfo=_dt.timezone.utc)) == '2026-12-07'
    _ok &= _fs.jour_releve('?search_date=09122026', _dt.datetime(2026, 12, 7, 5, tzinfo=_dt.timezone.utc)) == '2026-12-07'   # date future : jour du passage
    print('historique : un relevé par date de découverte :', 'OK' if _ok else 'ÉCHEC ' + repr(_pts)); ok &= _ok
except ModuleNotFoundError as ex:
    print('historique : un relevé par date de découverte : ignoré (module absent :', ex, ')')
except Exception as ex:
    print('historique : un relevé par date de découverte : ÉCHEC', ex); ok = False
try:
    # multi_pax : relecture à 1, 2 et 4 adultes ; prix lus seulement (null si la lecture échoue), arrêt au refus, un passage par jour
    import datetime as _d2, multi_pax as _mp
    _aj = _d2.date(2026, 12, 8)
    _deals = [{'id': f'x{i}', 'category': 'vol', 'confidence_tier': 'metamoteur-live', 'dates_kind': 'itinéraire', 'origin': 'YUL', 'destination': 'CDG',
               'price_cad': 700, 'date_start': '2026-12-20', 'date_end': '2027-01-03'} for i in range(3)]
    _deals += [dict(_deals[0], id='passe', date_start='2026-12-09'), dict(_deals[0], id='cache', confidence_tier='marche'), dict(_deals[0], id='fenetre', dates_kind='validité')]
    _c = _mp.candidats(_deals, _aj)
    class _Ref(Exception):
        pass
    _lus = []
    def _fake(legs, adults=1):
        _lus.append(adults)
        if adults == 4:
            raise ValueError('page vide')
        return [{'prix': 400.0 * adults, 'cies': ['AC']}]
    _b, _arret = _mp.mesurer(_c[:1], _fake, pause=0, sleep=lambda s: None, Refused=_Ref)
    def _refus(legs, adults=1):
        raise _Ref('HTTP 429')
    _b2, _arret2 = _mp.mesurer(_c, _refus, pause=0, sleep=lambda s: None, Refused=_Ref)
    _r = _mp.resume([{'billets': _b}])
    _ok = (sorted(x['id'] for x in _c) == ['x0', 'x1', 'x2'] and _lus == [1, 2, 4] and _arret is None
           and _b[0]['rapport_2'] == 2.0 and _b[0]['rapport_4'] is None and _b[0]['lu'][2]['prix'] is None and 'erreur' in _b[0]['lu'][2]
           and _b2 == [] and _arret2 and _r['2']['comparaisons'] == 1 and _r['4']['comparaisons'] == 0
           and _mp.a_relire({}, _d2.datetime(2026, 12, 8, tzinfo=_d2.timezone.utc))
           and not _mp.a_relire({'lu_le': '2026-12-08T01:00:00+00:00'}, _d2.datetime(2026, 12, 8, 20, tzinfo=_d2.timezone.utc))
           and _mp.candidats([], _aj) == [])
    print('prix à plusieurs voyageurs relus (multi_pax) :', 'OK' if _ok else 'ÉCHEC ' + repr((_c, _b, _arret, _b2, _arret2)))
    ok &= _ok
except Exception as ex:
    print('prix à plusieurs voyageurs relus (multi_pax) : ÉCHEC', ex); ok = False
try:
    _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
    _ok = ('(ancienne : les offres vérifiées à la main sont à confirmer' in _h and '(ancien : prix à confirmer avant de réserver)' in _h
           and "lr&&lr.verdict&&lt&&(now-lt)<=72*36e5" in _h)   # le verdict de la veille (prix, conseils) disparaît quand elle a plus de 72 h
    print("mise en garde « veille ancienne » (accueil et pied de page) :", 'OK' if _ok else 'ÉCHEC : texte absent de index.html'); ok &= _ok
except Exception as ex:
    print('mise en garde « veille ancienne » : ÉCHEC', ex); ok = False
try:
    import re as _re2
    _pj = json.load(open(os.path.join(ROOT, 'data/public.json'), encoding='utf-8'))
    _ecarts = []
    for _d in (_pj.get('deals') if isinstance(_pj, dict) else _pj):                 # le prix du titre = le prix relu (un titre gardé après une revérification dit faux)
        _m = _re2.search(r'(\d[\d\s\u202f\u00a0]*(?:[,.]\d+)?)\s*\$', _d.get('title') or '')
        if _m and _d.get('price_cad'):
            _tv = float(_re2.sub(r'[\s\u202f\u00a0]', '', _m.group(1)).replace(',', '.'))
            if abs(_tv - float(_d['price_cad'])) >= 1:
                _ecarts.append(f"{_d.get('id')}: titre {_tv:g} / prix {_d['price_cad']}")
    print('titre = prix (data/public.json) :', 'OK' if not _ecarts else 'ÉCHEC ' + '; '.join(_ecarts[:4])); ok &= not _ecarts
except Exception as ex:
    print('titre = prix (data/public.json) : ÉCHEC', ex); ok = False
try:
    import re as _re
    pats = [_re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", _re.I), _re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b")]
    if os.environ.get('PRIVATE_TERMS'):
        pats.append(_re.compile(os.environ['PRIVATE_TERMS'], _re.I))
    hits = []
    for f in ('data/public.json', 'index.html', 'README.md', 'BACKLOG.md', 'CHANGELOG.md'):
        fp = os.path.join(ROOT, f)
        if os.path.exists(fp):
            txt = open(fp, encoding='utf-8').read()
            hits += [f for pt in pats if pt.search(txt)]
    print('données personnelles :', 'OK' if not hits else 'ÉCHEC dans ' + ', '.join(sorted(set(hits)))); ok &= not hits
except Exception as ex:
    print('données personnelles : ÉCHEC', ex); ok = False
try:
    # garde « 6 pages vides de suite » : le compteur repart de zéro à chaque passage (sinon des pages vides d'heures creuses s'additionnent d'un passage à l'autre)
    _src = open(os.path.join(ROOT, 'scripts', 'fetch_signals.py'), encoding='utf-8').read()
    _a = _src.index("def direct(")
    _b = _src.index("for i, d in enumerate(queue):", _a)
    _r = _src.find("st['vides_suite'] = 0", _a)
    _ok = 0 <= _r < _b and "st['vides_suite'] >= 6 and done == 0" in _src[_a:]
    print('pages vides en série : compteur remis à zéro à chaque passage :', 'OK' if _ok else 'ÉCHEC'); ok &= _ok
except Exception as ex:
    print('pages vides en série : ÉCHEC', ex); ok = False
# Étiquette « Nouveau » (index.html, lifeTag) : `life` est figé à « nouveau » dans public.json (110 offres du 3 déc.) ; elle ne s'affiche que si la première observation a moins de 72 h.
try:
    if not shutil.which('node'):
        print('étiquette Nouveau : SAUTÉ (node absent)')
    else:
        _h = open(os.path.join(ROOT, 'index.html'), encoding='utf-8').read()
        _pt = re.search(r'^const pt=.*$', _h, re.M).group(0)
        _np = re.search(r'^const nouveauPerime=.*$', _h, re.M).group(0)
        _js = (_pt + '\nconst now=new Date("2026-12-11T12:00:00Z");\n' + _np + '\n'
               'console.log(JSON.stringify([nouveauPerime({first_seen:"2026-12-03T12:00:00Z"}),nouveauPerime({first_seen:"2026-12-10T12:00:00Z"}),'
               'nouveauPerime({verified_at:"2026-12-03T12:00:00Z"}),nouveauPerime({}),nouveauPerime({first_seen:"2026-12-08T11:00:00Z"})]));')
        _r = subprocess.run(['node', '-e', _js], capture_output=True, text=True)
        _ok = (_r.returncode == 0 and _r.stdout.strip() == '[true,false,true,false,true]'
               and "if(l==='nouveau'&&!nouveauPerime(d))return" in _h)
        print('étiquette Nouveau (première observation < 72 h) :', 'OK' if _ok else 'ÉCHEC ' + (_r.stdout + _r.stderr).strip()[-200:]); ok &= _ok
except Exception as ex:
    print('étiquette Nouveau : ÉCHEC', ex); ok = False

# Échéance annoncée sans `expires_at` (supervision du 11 déc.) : AVERTIT seulement (releve.yml exécute ce test) ; la veille (apply_veille.py) déduit la date du texte.
try:
    import importlib.util
    def _sans_echeance(deals):
        return [d.get('id') for d in deals if not d.get('expires_at') and isinstance(d.get('expires_text'), str)
                and (d['expires_text'].lstrip().lower().startswith('expire dans') or re.search(r"à saisir aujourd.hui", d['expires_text'], re.I))]
    _auj = datetime.date.today().isoformat()    # une offre dont le voyage est fini est déjà masquée par ses dates (life()) : pas d'avertissement
    _real = _sans_echeance([d for d in json.load(open(os.path.join(ROOT, 'data', 'public.json'), encoding='utf-8')).get('deals', []) if str(d.get('date_end') or '9999') >= _auj])
    if _real:
        print('AVERTISSEMENT : %d offre(s) de public.json annoncent une échéance sans expires_at : %s' % (len(_real), ', '.join(map(str, _real[:5]))))
    _fake = [dict(id='a', expires_text='Expire dans 7 jours (≈ 10 déc.)'), dict(id='b', expires_text="À saisir aujourd'hui"),
             dict(id='c', expires_text='Expire dans 7 jours (≈ 10 déc.)', expires_at='2026-12-10T23:59-05:00'), dict(id='d', expires_text='Prix dynamique'), dict(id='e')]
    _spec = importlib.util.spec_from_file_location('apply_veille', os.path.join(ROOT, 'scripts', 'apply_veille.py'))
    _av = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(_av)
    _d = datetime.date(2026, 12, 12)
    _tmp = tempfile.mkdtemp()
    _av.PUB = os.path.join(_tmp, 'public.json'); json.dump({'deals': [], 'levers': [], 'runs': []}, open(_av.PUB, 'w'))
    _patch = os.path.join(_tmp, 'patch.json')
    json.dump({'upserts': [dict(id='t1', category='vol', title='Test', expires_text='Expire dans 2 jours (≈ 14 déc.)'), dict(id='t2', category='vol', title='Test 2', expires_text='Prix dynamique')]}, open(_patch, 'w'))
    import contextlib, io
    with contextlib.redirect_stdout(io.StringIO()):
        _av.main(_patch)
    _got = {x['id']: x for x in json.load(open(_av.PUB))['deals']}
    shutil.rmtree(_tmp, ignore_errors=True)
    _ok = (_sans_echeance(_fake) == ['a', 'b']
           and _av.expires_at_depuis_texte('Expire dans 7 jours (≈ 10 déc.)', _d) == '2026-12-10T23:59-05:00'
           and _av.expires_at_depuis_texte("Offre à saisir aujourd'hui", _d) == '2026-12-12T23:59-05:00'
           and _av.expires_at_depuis_texte('Expire dans 1 jour (≈ 3 janv.)', _d) == '2027-01-03T23:59-05:00'
           and _av.expires_at_depuis_texte('Expire dans 7 jours (≈ 10 déc.)', datetime.date(2027, 1, 5)) == '2026-12-10T23:59-05:00'
           and _av.expires_at_depuis_texte('Expire dans 1 jour (≈ 1er janv.)', _d) == '2027-01-01T23:59-05:00'
           and _av.expires_at_depuis_texte('Prix dynamique', _d) is None and _av.expires_at_depuis_texte(None, _d) is None
           and _av.expires_at_depuis_texte('Expire dans 3 jours (≈ 31 févr.)', _d) is None
           and re.match(r'^\d{4}-\d{2}-\d{2}T23:59-0[45]:00$', str(_got['t1'].get('expires_at'))) and 'expires_at' not in _got['t2'])
    print('échéance sans expires_at : avertissement et déduction par la veille :', 'OK' if _ok else 'ÉCHEC'); ok &= bool(_ok)
except Exception as ex:
    print('échéance sans expires_at : ÉCHEC', ex); ok = False

print('RÉSULTAT :', 'TOUT VA BIEN' if ok else 'NE PAS PUBLIER')
sys.exit(0 if ok else 1)
