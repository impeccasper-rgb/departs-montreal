"""Sonde : Google Flights répond-il à une simple requête depuis GitHub Actions ?

Trois recherches espacées, client HTTP ordinaire (pas d'imitation d'empreinte TLS, pas de proxy,
pas de résolution de CAPTCHA). Si Google renvoie une page de vérification, on le note et on s'arrête.
Rien n'est publié : la sonde écrit seulement un résumé dans le journal du passage.
"""
import json, re, sys, time, urllib.request, urllib.error, os

sys.path.insert(0, os.path.dirname(__file__))
import gflink

UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')

# étalonnage : mêmes recherches que trois vérifications SerpApi (CAD certifié) de la nuit du 3 au 4 décembre
CASES = [
    ('YUL-PAR 03/03-10/03 (vide au relevé)', [('2027-03-03', 'YUL', 'PAR'), ('2027-03-10', 'PAR', 'YUL')]),
    ('YUL-TAS 15/12-06/01 (vide au relevé)', [('2026-12-15', 'YUL', 'TAS'), ('2027-01-06', 'TAS', 'YUL')]),
    ('YUL-NOS 02/01-16/01 (vide au relevé)', [('2027-01-02', 'YUL', 'NOS'), ('2027-01-16', 'NOS', 'YUL')]),
]


def parse(html):
    m = re.search(r'<script class="ds:1"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        return None, 'pas de bloc ds:1'
    js = m.group(1)
    try:
        data = js.split('data:', 1)[1].rsplit(',', 1)[0]
        if data.endswith('errorHasStatus: true'):
            return [], 'Google : aucun vol'
        p = json.loads(data)
    except Exception as e:
        return None, f'lecture impossible : {e.__class__.__name__}'
    out = []
    for blk in (p[2], p[3]):
        if not blk or not blk[0]:
            continue
        for k in blk[0]:
            try:
                f = k[0]
                segs = f[2]
                out.append({'prix': k[1][0][1], 'cies': f[1], 'escales': len(segs) - 1,
                            'trajet': '-'.join([segs[0][3]] + [s[6] for s in segs]),
                            'duree_min': f[9] if len(f) > 9 else None})
            except Exception:
                pass
    return out, 'ok'


def main():
    res = []
    for i, (nom, legs) in enumerate(CASES):
        if i:
            time.sleep(8)
        url = gflink.url(legs)
        r = {'cas': nom}
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept-Language': 'fr-CA,fr;q=0.9,en;q=0.8'})
            with urllib.request.urlopen(req, timeout=30) as h:
                html = h.read().decode('utf-8', 'replace')
                r['http'] = h.status
                r['url_finale'] = h.geturl()[:80]
        except urllib.error.HTTPError as e:
            r['http'] = e.code
            html = e.read().decode('utf-8', 'replace')
        except Exception as e:
            r['erreur'] = repr(e)[:200]
            res.append(r)
            continue
        r['taille'] = len(html)
        low = html.lower()
        vols, statut = parse(html)
        r['blocs_ds'] = re.findall(r'<script class="(ds:\d+)"', html)
        mm = re.search(r'<script class="ds:1"[^>]*>(.*?)</script>', html, re.S)
        if mm:
            try:
                dd = mm.group(1).split('data:', 1)[1].rsplit(',', 1)[0]
                r['erreur_google'] = dd.endswith('errorHasStatus: true')
                pp = json.loads(dd) if not r['erreur_google'] else []
                r['forme'] = [None if x is None else (type(x).__name__, len(x) if isinstance(x, list) else '') for x in pp[:8]]
                r['p2_p3'] = [str(pp[2])[:150], str(pp[3])[:150]] if len(pp) > 3 else None
            except Exception as e:
                r['forme'] = 'illisible ' + e.__class__.__name__
        r['verification'] = not vols and ('/sorry/' in r.get('url_finale', '') or 'unusual traffic' in low
                                          or 'trafic inhabituel' in low or 'consent.google' in r.get('url_finale', ''))
        m = re.search(r'<script class="ds:1"[^>]*>(.*?)</script>', html, re.S)
        js = m.group(1) if m else ''
        r['devise'] = {c: html.count(c) for c in ('CAD', 'USD', 'CA$', 'US$', '$ CA', '$ US', '\u00a0$')}
        r['statut'] = statut
        if vols:
            vols.sort(key=lambda v: v['prix'] or 1e9)
            r['nb_vols'] = len(vols)
            r['moins_cher'] = vols[:3]
        res.append(r)
        if r.get('verification') or r.get('http') in (403, 429, 503):
            r['arret'] = 'Google demande une vérification : on arrête la sonde'
            break
    print(json.dumps(res, ensure_ascii=False, indent=1))
    s = os.environ.get('GITHUB_STEP_SUMMARY')
    if s:
        with open(s, 'a') as f:
            f.write('```json\n' + json.dumps(res, ensure_ascii=False, indent=1) + '\n```\n')


if __name__ == '__main__':
    main()
