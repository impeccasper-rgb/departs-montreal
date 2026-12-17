"""Fenêtres de voyage du Québec (Fêtes, relâche, Pâques, longs congés) et destinations soleil.

Module pur : aucun réseau, aucune date en dur (tout est recalculé pour n'importe quelle année).

Une « fenêtre » est une période où l'on voyage vraiment. Un billet y « entre » quand son départ, son retour et sa durée s'y logent.
Trois usages :
  - fetch_signals : quelles dates interroger en priorité (un jour de départ à la fois, pas seulement « le mois ») ;
  - build_auto    : quoi garder (le meilleur billet de CHAQUE fenêtre) et face à quelle norme le juger (les prix de la même saison) ;
  - couverture    : ce qu'on mesure pour savoir si « toutes » les aubaines sont vues.
"""
import datetime, statistics

D = datetime.date
H = datetime.timedelta

# Destinations soleil (codes Travelpayouts / IATA). A : relevé jour par jour dans les fenêtres ; B : relevé par mois seulement.
SOLEIL_A = ('CUN PVR SJD ZIH MZT HUX ACA CZM MID GDL MEX PXM TQO '                       # Mexique
            'PUJ SDQ POP STI AZS LRM '                                                   # République dominicaine
            'VRA HAV HOG CCC CYO SNU CMW '                                               # Cuba
            'MBJ KIN OCJ NAS FPO PLS GCM BGI AUA CUR BON SXM UVF ANU GND SVD POS TAB FDF PTP SJU STT SKB DOM '   # autres Caraïbes
            'SJO LIR PTY BZE GUA SAL RTB TGU '                                           # Amérique centrale
            'CTG SMR ADZ FOR REC SSA NAT GYE '                                           # côtes d'Amérique du Sud
            'MCO MIA FLL TPA RSW PBI SRQ HNL OGG KOA LIH LAS PHX LAX SAN PSP').split()   # Floride, Hawaï, sud-ouest américain
SOLEIL_B = 'TFS LPA ACE FUE FNC SID AGA RAK HRG SSH AGP FAO'.split()                     # Canaries, Madère, Cap-Vert, Maroc, Égypte, Andalousie, Algarve
SOLEIL = frozenset(SOLEIL_A + SOLEIL_B)

MOIS_ABR = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juill.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']


def paques(y):
    """Dimanche de Pâques (calendrier grégorien, algorithme de Meeus/Jones/Butcher)."""
    a = y % 19
    b, c = divmod(y, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    n = h + l - 7 * m + 114
    return D(y, n // 31, n % 31 + 1)


def _lundi(y, m, n):
    """n-ième lundi du mois (n = 1 : le premier)."""
    d = D(y, m, 1)
    return d + H(days=(0 - d.weekday()) % 7 + 7 * (n - 1))


def _fen(cle, label, y, start, end, dep, ret, nuits, prio, typ):
    return {'id': f'{cle}-{y}', 'cle': cle, 'label': label, 'start': start, 'end': end, 'dep': dep, 'ret': ret, 'nuits': nuits, 'prio': prio, 'typ': typ}


def _annee(y):
    """Les fenêtres dont la date centrale tombe dans l'année y (les Fêtes de y finissent en janvier de y+1)."""
    e = paques(y)
    lm = _lundi(y, 3, 1)                                                   # relâche : semaine du premier lundi de mars
    m25 = D(y, 5, 25)
    pat = m25 - H(days=(m25.weekday() - 0) % 7 or 7)                       # congé des Patriotes : le lundi qui précède le 25 mai
    tr, ag = _lundi(y, 9, 1), _lundi(y, 10, 2)                             # fête du Travail ; Action de grâces
    j, c = D(y, 6, 24), D(y, 7, 1)
    return [
        _fen('fetes', f'Temps des Fêtes {y}-{y + 1}', y, D(y, 12, 20), D(y + 1, 1, 3), (D(y, 12, 18), D(y, 12, 31)), (D(y, 12, 26), D(y + 1, 1, 10)), (4, 16), 1,
             [(D(y, 12, 24), D(y, 12, 30)), (D(y, 12, 23), D(y, 12, 30)), (D(y, 12, 26), D(y + 1, 1, 2)), (D(y, 12, 27), D(y + 1, 1, 3))]),
        _fen('relache', f'Relâche {y}', y, lm - H(days=2), lm + H(days=6), (lm - H(days=3), lm + H(days=6)), (lm + H(days=4), lm + H(days=13)), (4, 10), 1,
             [(lm - H(days=2), lm + H(days=5)), (lm - H(days=3), lm + H(days=6)), (lm + H(days=5), lm + H(days=12))]),
        _fen('paques', f'Pâques {y}', y, e - H(days=3), e + H(days=1), (e - H(days=9), e - H(days=1)), (e + H(days=1), e + H(days=8)), (3, 10), 1,
             [(e - H(days=3), e + H(days=1)), (e - H(days=8), e), (e - H(days=2), e + H(days=5))]),
        _fen('patriotes', f'Congé des Patriotes {y}', y, pat - H(days=3), pat, (pat - H(days=4), pat - H(days=2)), (pat, pat + H(days=2)), (2, 5), 2,
             [(pat - H(days=3), pat)]),
        _fen('stjean', f'Fête nationale {y}', y, j - H(days=1), j + H(days=3), (j - H(days=2), j + H(days=1)), (j, j + H(days=5)), (2, 7), 2,
             [(j - H(days=1), j + H(days=2))]),
        _fen('canada', f'Fête du Canada {y}', y, c - H(days=1), c + H(days=3), (c - H(days=2), c + H(days=1)), (c, c + H(days=5)), (2, 7), 2,
             [(c - H(days=1), c + H(days=2))]),
        _fen('travail', f'Fête du Travail {y}', y, tr - H(days=3), tr, (tr - H(days=5), tr - H(days=2)), (tr, tr + H(days=3)), (2, 7), 2,
             [(tr - H(days=4), tr)]),
        _fen('action', f'Action de grâces {y}', y, ag - H(days=3), ag, (ag - H(days=5), ag - H(days=2)), (ag, ag + H(days=3)), (2, 7), 2,
             [(ag - H(days=4), ag)]),
    ]


def fenetres(today, jours=420):
    """Fenêtres pas encore terminées et qui commencent dans les `jours` prochains jours, de la plus proche à la plus lointaine."""
    out = [w for y in (today.year - 1, today.year, today.year + 1) for w in _annee(y)
           if w['ret'][1] >= today and w['dep'][0] <= today + H(days=jours)]
    return sorted(out, key=lambda w: (w['dep'][0], w['prio']))


def avant(w, today):
    """Jours qui restent avant le début de la fenêtre (0 si elle a commencé)."""
    return max(0, (w['start'] - today).days)


def _date(x):
    if isinstance(x, D):
        return x
    try:
        return D.fromisoformat(str(x)[:10])
    except ValueError:
        return None


def fenetre_de(depart, retour):
    """Fenêtre où un aller-retour logeait (départ, retour et nombre de nuits), ou None. Si plusieurs conviennent, la plus prioritaire."""
    a, b = _date(depart), _date(retour)
    if not a or not b or b < a:
        return None
    n = (b - a).days
    best = None
    for y in (a.year - 1, a.year, a.year + 1):
        for w in _annee(y):
            if w['dep'][0] <= a <= w['dep'][1] and w['ret'][0] <= b <= w['ret'][1] and w['nuits'][0] <= n <= w['nuits'][1]:
                if best is None or w['prio'] < best['prio']:
                    best = w
    return best


def libelle(a, b):
    """« 24 déc. → 30 déc. »"""
    a, b = _date(a), _date(b)
    return f"{a.day} {MOIS_ABR[a.month - 1]} → {b.day} {MOIS_ABR[b.month - 1]}"


def itineraires(w, today, plus_tot=3):
    """Itinéraires types de la fenêtre dont le départ est à `plus_tot` jours ou plus d'aujourd'hui."""
    lim = today + H(days=plus_tot)
    return [(a, b) for a, b in w['typ'] if a >= lim]


def norme(hist, dest, w, orig='YUL', histf=None):
    """Norme de PRIX DE LA SAISON pour une fenêtre : médiane des prix que NOUS avons relevés pour des départs situés dans la fenêtre
    (historique maison, jamais un prix barré). Sources : histf (relevés par fenêtre, tp_fen.json, clé « YUL-DEST|id de fenêtre ») et hist
    (relevés par mois, tp_history.json, filtrés sur les départs de la fenêtre) ; un même relevé n'est compté qu'une fois.
    Il faut au moins 6 relevés répartis sur 3 jours de relevé ; sinon None. Retourne (médiane, nombre de relevés) ou None."""
    pts = set()
    for e in (histf or {}).get(f"{orig}-{dest}|{w['id']}", []):
        if len(e) >= 3 and e[1] and e[2]:
            pts.add((e[0], e[2], e[1]))
    for m in {w['dep'][0].strftime('%Y-%m'), w['dep'][1].strftime('%Y-%m')}:
        for e in (hist or {}).get(f'{orig}-{dest}|{m}', []):
            if len(e) >= 3 and e[1] and e[2]:
                dd = _date(e[2])
                if dd and w['dep'][0] <= dd <= w['dep'][1]:
                    pts.add((e[0], e[2], e[1]))
    if len(pts) < 6 or len({p[0] for p in pts}) < 3:
        return None
    return statistics.median([p[2] for p in pts]), len(pts)


def ajoute_releve(lst, pt):
    """Ajoute un relevé [jour, prix, départ, retour?] à `lst` sans doublon. Un ancien relevé [jour, prix, départ] (sans retour) identique
    reçoit le retour au lieu d'être doublé ; deux billets de même jour, prix et départ mais de retours différents restent distincts.
    Retourne True si un relevé a été ajouté."""
    for q in lst:
        if q[:3] == pt[:3] and (len(q) < 4 or len(pt) < 4 or q[3] == pt[3]):
            if len(q) < 4 and len(pt) >= 4:
                q.append(pt[3])
            return False
    lst.append(pt)
    return True


def meme_sejour(e, nuits, ecart=1):
    """Le relevé e = [jour, prix, départ, retour?] a-t-il un séjour de `nuits` nuits, à `ecart` nuit près ? Un ancien relevé sans date de retour
    n'a pas de durée connue : False (il ne sert pas à la courbe de l'offre, qui ne doit comparer que des séjours semblables)."""
    if len(e) < 4:
        return False
    a, b = _date(e[2]) if e[2] else None, _date(e[3]) if e[3] else None
    return bool(a and b and abs((b - a).days - nuits) <= ecart)
