#!/usr/bin/env python3
"""Lit le wikitexte brut d'une page de en.wikipedia.org (action=raw) et en extrait les tableaux « Weather box » :
température maximale quotidienne moyenne (« high ») par mois, en °C, pour `data/climat.json`.

Pourquoi : le shell atteint en.wikipedia.org (HTTP 200 le 15 déc. 2026), donc une page se lit et se recoupe par script,
sans agent web-fetch (31 à 72 k jetons par ville le 14 déc.). Le wikitexte est recopié tel quel : aucune valeur de mémoire.

Usage : python3 scripts/wp_climat.py "Titre de page" [...]          liste les tableaux de chaque page et leurs contrôles
        python3 scripts/wp_climat.py "Titre de page" --boite N      affiche en plus l'entrée JSON de la boîte N (à compléter : nom, station)

Contrôles : moyenne des 12 mois ↔ valeur « Year » (écart ≤ 0,1 °C) ; sans valeur « Year », écart max entre la moyenne mensuelle du
tableau et (max + min) / 2 (à garder sous 1 °C) et plus grand saut entre mois voisins. Un tableau en °F est converti en °C (1 décimale).
Politesse : User-Agent explicite, 3 s entre deux pages, attente (Retry-After) sur HTTP 429 ; cache dans le dossier temporaire.
Les pages qui transcrivent un modèle (« {{Boston, MA weatherbox}} ») sont suivies automatiquement."""
import json, os, re, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

MOIS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
UA = 'departs-montreal-climat/1.0 (https://github.com/impeccasper-rgb/departs-montreal; lecture ponctuelle de tableaux climatiques)'
CACHE = os.path.join(tempfile.gettempdir(), 'wp_climat_cache')


def fetch(title, depth=0):
    os.makedirs(CACHE, exist_ok=True)
    f = os.path.join(CACHE, re.sub(r'[^\w.-]', '_', title) + '.wt')
    if os.path.exists(f):
        t = open(f, encoding='utf-8').read()
    else:
        u = 'https://en.wikipedia.org/w/index.php?title=' + urllib.parse.quote(title.replace(' ', '_')) + '&action=raw'
        req, t = urllib.request.Request(u, headers={'User-Agent': UA}), None
        for essai in range(4):
            try:
                t = urllib.request.urlopen(req, timeout=30).read().decode('utf-8')
                break
            except urllib.error.HTTPError as e:
                if e.code == 429 and essai < 3:
                    time.sleep(min(int(e.headers.get('Retry-After', '20') or 20), 90)); continue
                return None, 'ERREUR HTTP %s' % e.code
            except Exception as e:
                return None, 'ERREUR ' + str(e)[:80]
        open(f, 'w', encoding='utf-8').write(t)
        time.sleep(3.0)
    m = re.match(r'\s*#REDIRECT\s*\[\[([^\]#|]+)', t, re.I)
    if m and depth < 3:
        return fetch(m.group(1).strip(), depth + 1)
    return t, title


def boxes(t):
    out = []
    for m in re.finditer(r'\{\{\s*Weather box', t, re.I):
        i, d, j = m.start(), 0, m.start()
        while j < len(t):
            if t.startswith('{{', j):
                d += 1; j += 2
            elif t.startswith('}}', j):
                d -= 1; j += 2
                if d == 0:
                    break
            else:
                j += 1
        out.append(t[i + 2:j - 2])
    return out


def toutes_les_boites(t):
    bs = boxes(t)
    for m in re.finditer(r'\{\{\s*([^|{}\n]*?(?:weather ?box|climate data)[^|{}\n]*?)\s*(?:\||\}\})', t, re.I):
        nm = m.group(1).strip()
        if not nm.lower().startswith('weather box'):
            tt, _ = fetch('Template:' + nm)
            if tt:
                bs += boxes(tt) or [tt]
    return bs


def params(b):
    parts, cur, d, i = [], '', 0, 0
    while i < len(b):
        two = b[i:i + 2]
        if two in ('{{', '[['):
            d += 1; cur += two; i += 2
        elif two in ('}}', ']]'):
            d -= 1; cur += two; i += 2
        elif b[i] == '|' and d == 0:
            parts.append(cur); cur = ''; i += 1
        else:
            cur += b[i]; i += 1
    parts.append(cur)
    P = {}
    for p in parts[1:]:
        if '=' in p:
            k, v = p.split('=', 1)
            P[re.sub(r'\s+', ' ', k.strip())] = v.strip()
    return P


def clean(v):
    v = re.sub(r'<!--.*?-->', '', v, flags=re.S)
    v = re.sub(r'<br\s*/?>', '; ', v)
    v = re.sub(r'<ref[^>]*/>', '', v)
    v = re.sub(r'<ref[^>]*>.*?</ref>', '', v, flags=re.S)
    v = re.sub(r'\{\{[^{}]*\}\}', '', v)
    v = re.sub(r'\[\[(?:[^\]|]*\|)?([^\]]*)\]\]', r'\1', v)
    return re.sub(r'\s+', ' ', v.replace('&minus;', '-').replace('−', '-').replace('&nbsp;', ' ')).strip()


def num(v):
    try:
        return float(clean(v))
    except ValueError:
        return None


def hauts(P):
    """(12 valeurs « high » en °C, valeur de l'année en °C, unité d'origine) ; (None, None, None) sans série."""
    for u in ('C', 'F'):
        vals = [num(P.get(m + ' high ' + u, '')) for m in MOIS]
        y = num(P.get('year high ' + u, P.get('Year high ' + u, '')))
        if any(v is not None for v in vals):
            if u == 'F':
                vals = [None if v is None else round((v - 32) * 5 / 9, 1) for v in vals]
                y = None if y is None else round((y - 32) * 5 / 9, 1)
            return vals, y, u
    return None, None, None


def faible(P):
    """Sans valeur d'année : (écart max entre la moyenne mensuelle du tableau et (max+min)/2, plus grand saut entre mois voisins)."""
    def serie(suf):
        for u in ('C', 'F'):
            v = [num(P.get(m + ' ' + suf + ' ' + u, '')) for m in MOIS]
            if all(x is not None for x in v):
                return [x if u == 'C' else (x - 32) * 5 / 9 for x in v]
    h, l, m = serie('high'), serie('low'), serie('mean')
    ecart = round(max(abs(m[i] - (h[i] + l[i]) / 2) for i in range(12)), 2) if h and l and m else None
    saut = round(max(abs(h[i] - h[(i + 1) % 12]) for i in range(12)), 1) if h else None
    return ecart, saut


def entree(page, P, vals, u):
    loc = clean(P.get('location', ''))
    pm = re.search(r'((?:19|20)\d\d)\s*[–—-]\s*((?:19|20)\d\d)', loc)
    src = ''
    for k in ('source', 'source 1', 'source1'):
        if P.get(k, '').strip():
            src = re.sub(r"''", '', clean(P[k])); break
    src = re.sub(r'\s*\(.*', '', src).strip(' ;,.')
    notes = (['Source du tableau : ' + src + '.'] if src else []) + (['Tableau en °F, converti ici en °C.'] if u == 'F' else [])
    e = {'nom': '', 'periode': (pm.group(1) + '–' + pm.group(2)) if pm else None, 'tmax': [round(v, 1) for v in vals],
         'src': 'https://en.wikipedia.org/wiki/' + urllib.parse.quote(page.replace(' ', '_'), safe='_(),:'),
         'source': 'Wikipédia, tableau « Climate data »', 'lu': time.strftime('%Y-%m-%d')}
    if notes:
        e['note'] = ' '.join(notes)[:260]
    return e


def analyse(title, choix=None):
    t, page = fetch(title)
    if t is None:
        print('###', title, page); return
    bs = toutes_les_boites(t)
    print('###', title, '→ page', page, '|', len(bs), 'tableau(x)')
    for n, b in enumerate(bs):
        P = params(b)
        vals, y, u = hauts(P)
        if vals is None or any(v is None for v in vals):
            continue
        ctl = ('année %+.2f' % (sum(vals) / 12 - y)) if y is not None else 'sans année, faible %s' % (faible(P),)
        print(' [%d] %s | °%s | %s' % (n, clean(P.get('location', ''))[:90], u, ctl))
        if choix == n:
            print(json.dumps(entree(page, P, vals, u), ensure_ascii=False, indent=1))


if __name__ == '__main__':
    a = sys.argv[1:]
    boite = int(a[a.index('--boite') + 1]) if '--boite' in a else None
    for x in [x for i, x in enumerate(a) if not x.startswith('--') and (i == 0 or a[i - 1] != '--boite')]:
        analyse(x, boite)
