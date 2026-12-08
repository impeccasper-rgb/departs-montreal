#!/usr/bin/env python3
"""Prix pour plusieurs voyageurs : relit un échantillon de billets vérifiés de data/public.json à 1, 2 puis 4 adultes
sur Google Flights (gfdirect.search(..., adults=n)) et écrit ce que Google RENVOIE dans <DATA_DIR>/multi_pax.json.

Règles : aucun prix estimé (une lecture qui échoue vaut null) ; une lecture à la fois, espacée ; arrêt à la première
`Refused` (aucun contournement) ; au plus un passage par 24 h (le relevé tourne toutes les 2 h) ; les prix sont gardés
TELS QUE LUS, avec le rapport prix à N adultes / prix à 1 adulte : c'est lui qui dira si Google affiche un prix par
personne (rapport proche de 1) ou le total du groupe (proche de N). Le cheapest à N adultes peut être un autre vol
que celui à 1 adulte : c'est précisément ce que la page doit pouvoir montrer.

Usage : python3 scripts/multi_pax.py [--force] ; DATA_DIR = dossier de l'état (par défaut data/)."""
import datetime, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
ROOT = os.path.dirname(HERE)
DATA = os.environ.get('DATA_DIR') or os.path.join(ROOT, 'data')
PUBLIC = os.path.join(ROOT, 'data', 'public.json')
OUT = os.path.join(DATA, 'multi_pax.json')
ADULTES = (1, 2, 4)
TAILLE = 5          # billets relus par passage
PAUSE = 6           # secondes entre deux lectures
HEURES_MIN = 24     # un passage par jour au plus
GARDER = 30         # passages gardés dans le fichier


def candidats(deals, today, n=TAILLE):
    """Billets vérifiés à dates précises, départ dans 3 jours ou plus ; on tourne d'un jour à l'autre dans la liste triée."""
    ok = []
    for d in deals or []:
        try:
            if (d.get('category') == 'vol' and d.get('confidence_tier') == 'metamoteur-live' and d.get('dates_kind') == 'itinéraire'
                    and re.fullmatch(r'[A-Z]{3}', d.get('origin') or '') and re.fullmatch(r'[A-Z]{3}', d.get('destination') or '')
                    and isinstance(d.get('price_cad'), (int, float))
                    and datetime.date.fromisoformat(d['date_start'][:10]) >= today + datetime.timedelta(days=3)
                    and datetime.date.fromisoformat(d['date_end'][:10]) > datetime.date.fromisoformat(d['date_start'][:10])):
                ok.append(d)
        except (KeyError, TypeError, ValueError):
            continue
    ok.sort(key=lambda d: d.get('id') or '')
    if not ok:
        return []
    debut = (today.toordinal() * n) % len(ok)
    return [ok[(debut + i) % len(ok)] for i in range(min(n, len(ok)))]


def rapport(p, p1):
    return round(p / p1, 3) if isinstance(p, (int, float)) and isinstance(p1, (int, float)) and p1 > 0 else None


def mesurer(cands, search, pause=PAUSE, sleep=time.sleep, Refused=Exception):
    """Une lecture à la fois ; renvoie (billets, motif d'arrêt ou None). `Refused` : exception qui arrête tout."""
    billets, arret, echecs, premiere = [], None, 0, True
    for d in cands:
        o, a = d['origin'], d['destination']
        legs = [(d['date_start'][:10], o, a), (d['date_end'][:10], a, o)]
        lu = []
        for n in ADULTES:
            if not premiere:
                sleep(pause)
            premiere = False
            prix, cies, err = None, None, None
            try:
                r = search(legs, adults=n)
                if r:
                    prix, cies = r[0].get('prix'), r[0].get('cies')
            except Refused as ex:
                arret = f'refus de Google : {ex}'
                break
            except Exception as ex:                        # page sans résultats, réseau, devise inattendue : null, jamais estimé
                err = f'{type(ex).__name__}: {str(ex)[:60]}'
            echecs = echecs + 1 if prix is None else 0
            lu.append({'adultes': n, 'prix': prix, 'cies': cies, **({'erreur': err} if err else {})})
            if echecs >= 4:
                arret = 'quatre lectures de suite sans prix'
                break
        if lu:
            p = {x['adultes']: x['prix'] for x in lu}
            billets.append({'id': d.get('id'), 'origine': o, 'destination': a, 'depart': d['date_start'][:10], 'retour': d['date_end'][:10],
                            'lu': lu, 'rapport_2': rapport(p.get(2), p.get(1)), 'rapport_4': rapport(p.get(4), p.get(1))})
        if arret:
            break
    return billets, arret


def resume(passages):
    """Pour chaque N : nombre de comparaisons et rapport minimal, médian, maximal (prix à N adultes / prix à 1 adulte)."""
    out = {}
    for n in (2, 4):
        v = sorted(b[f'rapport_{n}'] for p in passages for b in p.get('billets', []) if b.get(f'rapport_{n}') is not None)
        out[str(n)] = {'comparaisons': len(v), 'min': v[0], 'mediane': v[len(v) // 2], 'max': v[-1]} if v else {'comparaisons': 0}
    return out


def a_relire(prec, maintenant):
    try:
        t = datetime.datetime.fromisoformat(prec['lu_le'])
        return (maintenant - t).total_seconds() >= HEURES_MIN * 3600
    except (KeyError, TypeError, ValueError):
        return True


def main():
    now = datetime.datetime.now(datetime.timezone.utc)
    try:
        prec = json.load(open(OUT, encoding='utf-8'))
    except (OSError, ValueError):
        prec = {}
    if '--force' not in sys.argv and not a_relire(prec, now):
        print('multi_pax : déjà relu il y a moins de 24 h')
        return 0
    try:
        deals = json.load(open(PUBLIC, encoding='utf-8')).get('deals', [])
    except (OSError, ValueError):
        deals = []
    import gfdirect
    cands = candidats(deals, now.date())
    if not cands:
        print('multi_pax : aucun billet vérifié à relire')
        return 0
    billets, arret = mesurer(cands, gfdirect.search, Refused=gfdirect.Refused)
    passages = (prec.get('passages') or [])[-(GARDER - 1):] + [{'lu_le': now.isoformat(timespec='seconds'), 'arret': arret, 'billets': billets}]
    os.makedirs(DATA, exist_ok=True)
    json.dump({'lu_le': now.isoformat(timespec='seconds'), 'note': "Prix tels que lus sur Google Flights à 1, 2 et 4 adultes (le moins cher de chaque lecture) ; jamais estimés ; null = lecture sans résultat.",
               'resume': resume(passages), 'passages': passages}, open(OUT, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(f"multi_pax : {len(billets)} billet(s) relu(s)" + (f" ; arrêt : {arret}" if arret else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
