"""Lecture directe de Google Flights (page publique, client HTTP ordinaire).

Aucun contournement : pas d'imitation d'empreinte TLS, pas de proxy, pas de résolution de CAPTCHA.
Si Google renvoie une page de vérification ou refuse (403, 429, 503), search() lève Refused et
l'appelant met la lecture directe en pause.

Étalonnage du 4 décembre 2026 : trois allers-retours relus ainsi donnent les mêmes prix CAD,
compagnies et escales que SerpApi (1966 $ Qatar, 1772 $ Qatar, 1829 $ contre 1830 $ Air Canada).
Format des données (bloc « ds:1 ») d'après le projet libre fast-flights.
"""
import json, re, urllib.error, urllib.request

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


def search(legs, timeout=40, adults=1):
    """legs = [(date, origine, destination), ...] ; adults = nombre d'adultes (1 par défaut : prix par personne pour un siège). Renvoie la liste des vols triés par prix :
    {prix, cies, escales, via, duree_min} ; [] si Google répond explicitement « aucun résultat » ;
    None si la page est arrivée sans résultats calculés (fréquent : à redemander, jamais à lire comme « aucun vol »)."""
    global DERNIER_ECHANTILLON
    DERNIER_ECHANTILLON = None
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
                            'via': [s[6] for s in segs[:-1]], 'duree_min': f[9] if len(f) > 9 and isinstance(f[9], int) else None})
            except (IndexError, TypeError):
                continue
    return sorted(out, key=lambda v: v['prix'])
