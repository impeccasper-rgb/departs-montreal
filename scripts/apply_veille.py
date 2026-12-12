"""Applique le compte rendu d'une veille (patch JSON) au fichier public data/public.json.

Usage : python3 scripts/apply_veille.py chemin/patch.json
patch = {"upserts": [offre complète avec "id"], "life": [{"id","life"}], "deletes": ["id"],
         "levers": [levier avec "id"], "alerts": [...] (remplace), "run": {...}, "observations": {"YUL-LIS": [{d,r,p,s,t}]}}
Toute donnée de profil est retirée (filtre générique + termes privés fournis par PRIVATE_TERMS).
"""
import json, re, sys, datetime, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUB = os.path.join(ROOT, 'data', 'public.json')
# Filtre générique (courriels, téléphones). Les termes propres au voyageur ne sont JAMAIS écrits ici :
# la veille privée les passe par la variable d'environnement PRIVATE_TERMS (expression régulière).
PRIV1 = re.compile(r'[\w.+-]+@[\w-]+\.[\w.]+|\(?\b\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b|matricule|num[ée]ro de dossier|jour de libert[ée]|plage [^.]{0,20}demand[ée]e|fen[êe]tre libre|mes cong[ée]s|mon cong[ée]|cong[ée] du voyageur|dates demand[ée]es|16 d[ée]c\.? au 4 janv', re.I)
PRIV2 = re.compile(os.environ['PRIVATE_TERMS'], re.I) if os.environ.get('PRIVATE_TERMS') else None
PRIVATE_RUN_FIELDS = {'learned', 'critique', 'feedback', 'traveler'}


def private(obj):
    s = json.dumps(obj, ensure_ascii=False)
    return bool(PRIV1.search(s) or (PRIV2 and PRIV2.search(s)))


MOIS = {'janv': 1, 'janvier': 1, 'févr': 2, 'fevr': 2, 'février': 2, 'mars': 3, 'avr': 4, 'avril': 4, 'mai': 5, 'juin': 6,
        'juill': 7, 'juil': 7, 'juillet': 7, 'août': 8, 'aout': 8, 'sept': 9, 'oct': 10, 'nov': 11, 'déc': 12, 'dec': 12, 'décembre': 12}


def expires_at_depuis_texte(text, today=None):
    """Déduit `expires_at` (fin de journée à Montréal) d'un texte d'échéance : « Expire dans 7 jours (≈ 10 déc.) » (la date écrite entre
    parenthèses) ou « à saisir aujourd'hui » (le jour même). Toute autre formulation (« Prix dynamique », « Places limitées »…) : None.
    Jamais d'échéance inventée : sans date lisible dans le texte, on ne calcule rien."""
    if not isinstance(text, str):
        return None
    today = today or aujourdhui()
    if re.search(r"à saisir aujourd.hui", text, re.I):
        jour = today
    else:
        m = re.match(r"\s*Expire dans\s+\d+\s+jours?\s*\(\s*≈?\s*(\d{1,2})(?:er)?\s+([A-Za-zéûôàèç]+)\.?\s*\)", text, re.I)
        mois = MOIS.get(m.group(2).lower()) if m else None
        if not mois:
            return None
        try:
            jour = datetime.date(today.year, mois, int(m.group(1)))
            if (today - jour).days > 180:          # « ≈ 3 janv. » lu en décembre : l'année suivante
                jour = datetime.date(today.year + 1, mois, int(m.group(1)))
            elif (jour - today).days > 180:        # « ≈ 10 déc. » lu en janvier : l'année précédente (offre déjà finie)
                jour = datetime.date(today.year - 1, mois, int(m.group(1)))
        except ValueError:
            return None
    try:
        import zoneinfo
        fin = datetime.datetime(jour.year, jour.month, jour.day, 23, 59, tzinfo=zoneinfo.ZoneInfo('America/Toronto'))
        return fin.isoformat(timespec='minutes')
    except Exception:
        return None


def titre_sans_prix_perime(title, price):
    """Retire d'un titre de vol tout montant « à N $ » / « dès N $ » qui ne correspond plus à price_cad (±1,5 %),
    avec le qualificatif « (prix bas / moyen / élevé / habituel) » qui se rapportait à l'ancien prix.
    Un titre dont les montants sont à jour reste inchangé."""
    if not isinstance(title, str) or not price:
        return title
    amt = r'(\d{1,3}(?:\s\d{3})*|\d+)(?:[,.]\d+)?\s*\$'
    stale = [m for m in re.finditer(r'\s+(?:à|dès)\s+' + amt, title)
             if abs(int(re.sub(r'\D', '', m.group(1))) - price) / price > 0.015]
    if not stale:
        return title
    out = title
    for m in reversed(stale):
        out = out[:m.start()] + out[m.end():]
    out = re.sub(r'\s*\(prix [^)]*\)', '', out)
    return re.sub(r'\s{2,}', ' ', out).strip()


def aujourdhui():
    """Date du jour à Montréal (America/Toronto) ; la date locale si le fuseau est introuvable."""
    try:
        import zoneinfo
        return datetime.datetime.now(zoneinfo.ZoneInfo('America/Toronto')).date()
    except Exception:
        return datetime.date.today()


def titre_sans_mot_relatif(title, date_start, today=None):
    """Retire d'un titre les mots relatifs devenus faux : « demain » ne vaut que la veille du départ,
    « ce soir » / « aujourd'hui » que le jour du départ, « cette fin de semaine » que pour un départ de vendredi à
    dimanche dans les 7 jours. Sans date de départ valide, on les retire aussi. Le reste du titre ne change pas."""
    if not isinstance(title, str):
        return title
    today = today or aujourdhui()
    try:
        d0 = datetime.date.fromisoformat(str(date_start)[:10])
    except ValueError:
        d0 = None
    jour = d0 == today
    regles = [(r"aujourd['\u2019]hui|ce soir|ce matin|cet apr[èe]s-midi|cette nuit", jour),
              (r'demain', d0 == today + datetime.timedelta(days=1)),
              (r'cette fin de semaine|ce week-?end', bool(d0) and 0 <= (d0 - today).days <= 7 and d0.weekday() >= 4)]
    out = title
    for motif, vrai in regles:
        if not vrai:
            out = re.sub(r'(?:\s*[,;:]\s*)?\s*\b(?:' + motif + r')\b(?=\W|$)', '', out, flags=re.I)
    if out == title:
        return title
    out = re.sub(r'^[\s,;:\u2013-]+', '', re.sub(r'\s{2,}', ' ', out)).strip()
    return out[:1].upper() + out[1:] if out else title


def main(patch_path):
    pub = json.load(open(PUB))
    patch = json.load(open(patch_path))
    deals = {d['id']: d for d in pub.get('deals', [])}
    for d in patch.get('upserts', []):
        if d.get('id') and not private(d) and 'congres' not in (d.get('tags') or []):
            deals[d['id']] = {k: v for k, v in d.items() if v not in (None, '', [])}
            if not deals[d['id']].get('expires_at'):       # échéance écrite dans le texte, sans date machine : la déduire (sinon l'offre reste affichée après sa fin)
                ea = expires_at_depuis_texte(deals[d['id']].get('expires_text'))
                if ea:
                    deals[d['id']]['expires_at'] = ea
    for x in patch.get('life', []):
        if x.get('id') in deals:
            deals[x['id']]['life'] = x.get('life')
    for i in patch.get('deletes', []):
        deals.pop(i, None)
    pub['deals'] = list(deals.values())
    levers = {l.get('id') or l.get('title'): l for l in pub.get('levers', [])}
    for l in patch.get('levers', []):
        if not private(l) and l.get('kind') != 'congres':
            levers[l.get('id') or l.get('title')] = l
    pub['levers'] = list(levers.values())
    if isinstance(patch.get('alerts'), list):
        pub['alerts'] = patch['alerts']
    obs = pub.setdefault('observations', {})
    for route, pts in (patch.get('observations') or {}).items():
        r = obs.setdefault(route, {'route': route, 'points': []})
        r['points'] = (r['points'] + pts)[-120:]
    if patch.get('run'):
        run = {k: v for k, v in patch['run'].items() if k not in PRIVATE_RUN_FIELDS}
        if not private(run):
            pub['runs'] = ([r for r in pub.get('runs', []) if r.get('id') != run.get('id')] + [run])[-30:]
    for d in pub.get('deals', []):                 # décision du 3 déc. : le trajet jusqu'à l'aéroport n'est jamais traité
        d.pop('ground_access', None)
        if d.get('category') == 'vol':             # une revérification change price_cad : jamais de prix périmé dans le titre
            d['title'] = titre_sans_prix_perime(d.get('title'), d.get('price_cad'))
        d['title'] = titre_sans_mot_relatif(d.get('title'), d.get('date_start'))   # « demain », « ce soir » : faux dès que la date change
        AIR = r'(joignable|accessible|aller|se rendre)[^.]{0,30}sans voiture|navette 747|bus 747|vers l.a[ée]roport sans voiture'
        for k in ('why', 'verification_notes', 'title', 'extra_costs_notes'):
            if isinstance(d.get(k), str) and re.search(AIR, d[k], re.I):
                kept = [x for x in re.split(r'(?<=[.!?])\s+', d[k]) if not re.search(AIR, x, re.I)]
                d[k] = ' '.join(kept)
        if isinstance(d.get('risks'), list):
            d['risks'] = [r for r in d['risks'] if not re.search(AIR, str(r), re.I)]
    pub['levers'] = [l for l in pub.get('levers', []) if not re.search(r'(aller|se rendre) à YUL|navette 747|bus 747|sans voiture', str(l.get('title', '')) + ' ' + str(l.get('summary', '')), re.I)]
    for w in (pub.get('config') or {}).get('windows') or []:   # aucune fenêtre de congé personnelle publiée
        if w.get('id') == 'fetes':
            w.update({'label': 'Temps des Fêtes', 'start': '2026-12-20', 'end': '2027-01-03'})
    pub['generated_at'] = datetime.datetime.now().astimezone().isoformat(timespec='minutes')
    json.dump(pub, open(PUB, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(f"{len(pub['deals'])} offres, {len(pub['levers'])} leviers, {len(pub.get('runs', []))} veilles")


if __name__ == '__main__':
    main(sys.argv[1])
