"""Lecture directe de Google Flights (page publique, client HTTP ordinaire).

Aucun contournement : pas d'imitation d'empreinte TLS, pas de proxy, pas de résolution de CAPTCHA.
Si Google renvoie une page de vérification ou refuse (403, 429, 503), search() lève Refused et
l'appelant met la lecture directe en pause.

Étalonnage du 4 décembre 2026 : trois allers-retours relus ainsi donnent les mêmes prix CAD,
compagnies et escales que SerpApi (1966 $ Qatar, 1772 $ Qatar, 1829 $ contre 1830 $ Air Canada).
Format des données (bloc « ds:1 ») d'après le projet libre fast-flights.
"""
import datetime, json, re, urllib.error, urllib.request

import gflink

UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')


class Refused(Exception):
    pass


DERNIER_ECHANTILLON = None   # heures de segment BRUTES du dernier appel réussi (voir echantillon) ; interne, jamais publié, jamais interprété


def echantillon(p, n=3):
    """Les n premiers vols de chaque bloc : prix, compagnies et, pour chaque segment, les cases s[6] (aéroport), s[8], s[10], s[20], s[21] TELLES QUE LUES,
    sans aucune interprétation. Sert seulement à confirmer, avec l'horaire affiché par Google Flights, où se trouvent l'heure et la date d'arrivée
    (BACKLOG « Arrivée de nuit »). Rend None si rien de lisible ou si l'ensemble dépasse 4 000 caractères."""
    out = []
    for blk in (p[2], p[3]):
        if not blk or not blk[0]:
            continue
        for k in blk[0][:n]:
            try:
                segs = k[0][2]
                out.append({'prix': k[1][0][1], 'cies': k[0][1],
                            'segs': [[s[i] if len(s) > i else None for i in (6, 8, 10, 20, 21)] for s in segs]})
            except (IndexError, TypeError):
                continue
    return out if out and len(json.dumps(out, ensure_ascii=False)) <= 4000 else None


DERNIERS_AUTRES = None   # forme compacte des blocs de ds:1 AUTRES que les vols, du dernier appel réussi (voir autres_blocs) ; interne, jamais publié, jamais interprété


def forme(v, prof=5):
    """Forme compacte d'une valeur JSON : nombres, null et textes courts (16 caractères au plus) gardés tels quels ; textes plus longs remplacés par « <texte N> »
    (jamais de jeton ni d'adresse recopiés) ; listes coupées à 12 éléments et à `prof` niveaux ; objets réduits à « <objet N> »."""
    if v is None or isinstance(v, (bool, int, float)):
        return v
    if isinstance(v, str):
        return v if len(v) <= 16 else f'<texte {len(v)}>'
    if isinstance(v, list):
        if prof <= 0:
            return f'<liste {len(v)}>'
        out = [forme(x, prof - 1) for x in v[:12]]
        return out + [f'<+{len(v) - 12}>'] if len(v) > 12 else out
    return f'<objet {len(v)}>' if isinstance(v, dict) else None


def autres_blocs(p):
    """Forme compacte des blocs de `p` autres que p[2] et p[3] (les vols), pour trouver où Google Flights place la fourchette de « prix habituels » et le niveau
    (bas, habituel, élevé) : BACKLOG « Lecture directe Google Flights : extraire la fourchette… ». Rend {indice: forme} ; un bloc trop gros est réduit à moins de
    niveaux (5, 3, puis 2) puis à « <trop gros N> » ; None si rien de lisible. AUCUNE interprétation : on regarde, on ne lit pas encore."""
    out = {}
    for i, b in enumerate(p):
        if i in (2, 3) or b is None:
            continue
        for prof in (5, 3, 2):
            f = forme(b, prof)
            if len(json.dumps(f, ensure_ascii=False)) <= 700:
                break
        else:
            f = f'<trop gros {len(json.dumps(b, ensure_ascii=False))}>'
        out[str(i)] = f
    return out or None


def arrivee(segs):
    """Heure d'arrivée LOCALE de l'itinéraire aller (dernier segment) sous la forme « HH:MM », ou None.
    Cases lues : s[10] = [heure, minute] et s[21] = [année, mois, jour] (départ : s[8] et s[20]). Position confirmée le 13 déc. 2026 sur l'échantillon réel de 3 vols
    (4 segments, YUL-LIS direct et via Bruxelles) : ce sont les heures de chaque aéroport (durées de bloc de 6 h 30, 6 h 40, 7 h 00 et 2 h 55 une fois le décalage horaire
    appliqué ; l'escale de Bruxelles s'enchaîne dans le même fuseau). Strict : deux entiers (0 ≤ h < 24, 0 ≤ m < 60) et deux dates valides, l'arrivée au plus 2 jours après le départ,
    sinon None (une heure pile peut être écrite autrement par Google : non vérifié, donc non lue)."""
    def ent(v, lo, hi):
        return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi
    try:
        h, m = segs[-1][10]
        da, dd = list(segs[-1][21]), list(segs[0][20])
        if not (ent(h, 0, 23) and ent(m, 0, 59) and len(da) == 3 and len(dd) == 3 and all(ent(v, 1, 2100) for v in da + dd)):
            return None
        return f'{h:02d}:{m:02d}' if 0 <= (datetime.date(*da) - datetime.date(*dd)).days <= 2 else None
    except (IndexError, TypeError, ValueError):
        return None


def search(legs, timeout=40, adults=1):
    """legs = [(date, origine, destination), ...] ; adults = nombre d'adultes (1 par défaut : prix par personne pour un siège). Renvoie la liste des vols triés par prix :
    {prix, cies, escales, via, duree_min, arr} (arr = heure locale d'arrivée « HH:MM » ou None) ; [] si Google répond explicitement « aucun résultat » ;
    None si la page est arrivée sans résultats calculés (fréquent : à redemander, jamais à lire comme « aucun vol »)."""
    global DERNIER_ECHANTILLON, DERNIERS_AUTRES
    DERNIER_ECHANTILLON = DERNIERS_AUTRES = None
    req = urllib.request.Request(gflink.url(legs, adults=adults), headers={'User-Agent': UA, 'Accept-Language': 'fr-CA,fr;q=0.9,en;q=0.8'})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as h:
            html, final = h.read().decode('utf-8', 'replace'), h.geturl()
    except urllib.error.HTTPError as e:
        if e.code in (403, 429, 503):
            raise Refused(f'HTTP {e.code}')
        raise
    m = re.search(r'<script class="ds:1"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        if '/sorry/' in final or 'consent.google' in final or re.search(r'unusual traffic|trafic inhabituel', html, re.I):
            raise Refused('page de vérification')
        # signature courte de la page (blocs « ds:N » présents, taille, titre) pour distinguer un refus discret d'un changement de mise en page ;
        # le motif compté (20 premiers caractères) reste « bloc de données abse »
        ids = ','.join(re.findall(r'class="(ds:\d+)"', html)[:3]) or 'aucun'
        titre = re.sub(r'\s+', ' ', (re.search(r'<title[^>]*>(.*?)</title>', html, re.S | re.I) or [0, ''])[1]).strip()[:25]
        # page intermédiaire de vérification (titre « Verifying... », constatée le 11 déc. : 4 fois, sans bloc ds:N) = un refus, pas une erreur de mise en page :
        # l'appelant fait la pause de 12 h et baisse le palier ; aucun contournement
        if re.search(r'verifying|verification|v[ée]rification|just a moment|un instant|checking your browser|are you a (human|robot)', titre, re.I):
            raise Refused(f'page de vérification (titre « {titre} »)')
        raise ValueError(f'bloc de données absent (ds {ids}; {len(html) // 1000} ko; titre « {titre} »)')
    cad = html.count('CAD')
    autres = max(html.count('USD'), html.count('EUR'), html.count('GBP'), html.count('\u20ac'), html.count('\u00a3'))
    if cad < 3 or autres * 2 >= cad:                       # page qui n'est pas clairement en dollars canadiens : on ne lit rien
        raise ValueError(f'devise inattendue (CAD {cad}, autres {autres})')
    data = m.group(1).split('data:', 1)[1].rsplit(',', 1)[0]
    if data.endswith('errorHasStatus: true'):
        return []
    p = json.loads(data)
    if len(p) < 4 or (not p[2] and not p[3]):
        return None
    try:
        DERNIER_ECHANTILLON = echantillon(p)
    except Exception:
        DERNIER_ECHANTILLON = None
    try:
        DERNIERS_AUTRES = autres_blocs(p)
    except Exception:
        DERNIERS_AUTRES = None
    out = []
    for blk in (p[2], p[3]):
        if not blk or not blk[0]:
            continue
        for k in blk[0]:
            try:
                f, segs = k[0], k[0][2]
                price = k[1][0][1]
                if not isinstance(price, (int, float)):
                    continue
                out.append({'prix': price, 'cies': f[1], 'escales': len(segs) - 1,
                            'via': [s[6] for s in segs[:-1]], 'duree_min': f[9] if len(f) > 9 and isinstance(f[9], int) else None, 'arr': arrivee(segs)})
            except (IndexError, TypeError):
                continue
    return sorted(out, key=lambda v: v['prix'])
