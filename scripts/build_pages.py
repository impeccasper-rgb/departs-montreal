#!/usr/bin/env python3
"""Pages statiques indexables pour Départs Montréal (référencement naturel).

Génère, à partir des données publiées, des pages HTML sans JavaScript :
  vols/index.html                       toutes les destinations, par région
  vols/montreal-<ville>/index.html      une page par destination (prix récents, meilleur mois, historique, liens)
  vols/region/<region>/index.html       une page par région
  vols/mois/<aaaa-mm>/index.html        vols pas chers au départ de Montréal, par mois de départ
  vols/pays/<pays>/index.html           un pays avec au moins 2 villes desservies (ex. « vol Montréal Thaïlande »)
  tout-inclus/index.html                tout-inclus repérés (si public.json en contient)
  sitemap.xml                           pages indexables seulement

Règles : aucun prix inventé. Chaque prix affiché vient d'un fichier d'entrée, avec sa source,
la date où il a été vu, l'heure du relevé et la mention « à confirmer chez le vendeur ».
Une page sans données suffisantes est générée en noindex et reste hors du sitemap.

Usage (dans GitHub Actions, étape « Assembler le site ») :
  python scripts/build_pages.py --auto etat/auto.json --history etat/tp_history.json \
      --baselines etat/tp_baselines.json --public data/public.json --ref etat/ref.json --out _site

Dépendances : bibliothèque standard seulement (Python 3.9+).
"""
import argparse, html, json, os, re, sys, unicodedata, urllib.parse
from collections import defaultdict
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from alerts import actuelle      # règle de fraîcheur unique (flux RSS, agenda, pages de destination)

try:
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo('America/Toronto')  # même fuseau que Montréal
except Exception:  # pragma: no cover
    TZ = timezone.utc

BASE = 'https://impeccasper-rgb.github.io/departs-montreal/'
SITE = 'Départs Montréal'
MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']
MOIS_C = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin', 'juill.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']
# Noms de ville plus naturels pour les titres (les données gardent leur nom d'origine).
NOMS = {'Ville de Madrid': 'Madrid', 'Mahe Ile': 'Mahé (Seychelles)', 'Teneriffe': 'Tenerife', 'Los Ángeles': 'Los Angeles',
        'Fort De France': 'Fort-de-France', 'Île Grand Cayman': 'Grand Caïman', 'Bombay': 'Mumbai'}
MIN_DAYS_INDEX = 3  # une page sans offre en cours n'est indexée que si l'historique couvre au moins 3 jours de relevés

E = lambda s: html.escape('' if s is None else str(s), quote=True)


# ---------- utilitaires ----------
def load(path, default=None):
    if not path or not os.path.exists(path):
        return default
    try:
        with open(path, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        print(f'[build_pages] {path} illisible ({e}) : ignoré', file=sys.stderr)
        return default


def slug(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-') or 'x'


def parse_dt(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace('Z', '+00:00'))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        try:
            return datetime.strptime(str(s)[:10], '%Y-%m-%d').replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def jour(s):
    d = parse_dt(s)
    return f'{d.day}{"er" if d.day == 1 else ""} {MOIS_C[d.month - 1]} {d.year}' if d else '—'


def heure(dt):
    d = dt.astimezone(TZ)
    return f'{jour(d.isoformat())} à {d.hour} h {d.minute:02d} (heure de Montréal)'


def mois_txt(ym):
    y, m = ym.split('-')
    return f'{MOIS[int(m) - 1]} {y}'


def prix(p):
    return f'{int(round(float(p))):,}'.replace(',', ' ') + ' $'


def safe_url(u):
    return u if isinstance(u, str) and u.startswith('https://') else ''


def depart_txt(o):
    """« le 26 janv. 2027 » ou, sans date précise, le texte de dates de la source."""
    if o.get('date_start'):
        return 'le ' + jour(o['date_start'])
    return f"aux dates indiquées par la source ({o['dates_text']})" if o.get('dates_text') else 'aux dates indiquées par la source'


def gf_link(o, d, d1, d2, repo_scripts):
    """Lien Google Flights pré-rempli (réutilise scripts/gflink.py du dépôt s'il est trouvable)."""
    if repo_scripts:
        sys.path.insert(0, repo_scripts)
        try:
            import gflink  # noqa
            legs = [(d1, o, d)] + ([(d2, d, o)] if d2 else [])
            return gflink.url(legs)
        except Exception:
            pass
        finally:
            sys.path.pop(0)
    q = f'Vols de {o} à {d} le {d1}' + (f' retour le {d2}' if d2 else '')
    return 'https://www.google.com/travel/flights?' + urllib.parse.urlencode({'q': q, 'hl': 'fr', 'gl': 'ca', 'curr': 'CAD'})


# ---------- gabarit ----------
CSS = """:root{color-scheme:light dark;--bg:light-dark(#fff,#06161d);--ink:light-dark(#0c2630,#e8f2f4);--mute:light-dark(#566b73,#93abb3);--line:light-dark(#e1e8eb,#16323d);--soft:light-dark(#f2f6f7,#0d2731);--sea:#0b4f6c;--coral:#ff5b3a}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
a{color:inherit}main,header,footer{max-width:960px;margin:0 auto;padding:16px max(4vw,16px)}
header{background:var(--sea);color:#eef8fb;max-width:none}header .in{max-width:960px;margin:0 auto}header a{text-decoration:none;font-weight:700}
nav.bc{font-size:14px;color:var(--mute)}h1{font-size:clamp(28px,4vw,42px);line-height:1.1;margin:.4em 0}h2{margin-top:1.6em}
.warn{background:var(--soft);border-left:4px solid var(--coral);padding:10px 14px;border-radius:6px}
table{width:100%;border-collapse:collapse;font-size:15px}th,td{text-align:left;padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top}
th{font-size:13px;color:var(--mute);font-weight:600}.p{font-weight:700;white-space:nowrap}.m{color:var(--mute);font-size:14px}
.btn{display:inline-block;background:var(--coral);color:#fff;padding:10px 16px;border-radius:8px;text-decoration:none;font-weight:700;margin:6px 6px 6px 0}
ul.cols{columns:3 200px;padding-left:18px}.bars{display:flex;gap:6px;align-items:flex-end;height:140px;margin:10px 0}
.bars div{flex:1;background:var(--sea);border-radius:4px 4px 0 0;min-height:4px;position:relative}.bars span{position:absolute;bottom:-22px;left:0;right:0;text-align:center;font-size:12px;color:var(--mute)}
.bars b{position:absolute;top:-20px;left:0;right:0;text-align:center;font-size:12px}
.wrapt{overflow-x:auto}footer{color:var(--mute);font-size:14px;border-top:1px solid var(--line)}"""


def page(rel, title, desc, h1, body, crumbs, gen, index=True, jsonld=None):
    """rel = chemin relatif de la page (ex. 'vols/montreal-lisbonne/'). Renvoie le HTML complet."""
    url = BASE + rel
    depth = rel.count('/')
    root = '../' * depth or './'
    bc_html = ' › '.join(f'<a href="{E(root + r)}">{E(n)}</a>' if r is not None else E(n) for n, r in crumbs)
    bc_ld = {'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
        {'@type': 'ListItem', 'position': i + 1, 'name': n, **({'item': BASE + r} if r is not None else {})}
        for i, (n, r) in enumerate(crumbs)]}
    lds = [bc_ld] + (jsonld or [])
    ld = '\n'.join('<script type="application/ld+json">' + json.dumps(x, ensure_ascii=False).replace('</', '<\\/') + '</script>' for x in lds)
    return f"""<!DOCTYPE html>
<html lang="fr-CA">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)}</title>
<meta name="description" content="{E(desc)}">
<link rel="canonical" href="{E(url)}">
<meta name="robots" content="{'index,follow' if index else 'noindex,follow'}">
<meta property="og:type" content="website">
<meta property="og:site_name" content="{SITE}">
<meta property="og:locale" content="fr_CA">
<meta property="og:title" content="{E(title)}">
<meta property="og:description" content="{E(desc)}">
<meta property="og:url" content="{E(url)}">
<meta property="og:image" content="{BASE}og-image.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="alternate" type="application/rss+xml" title="{SITE} — aubaines" href="{BASE}data/feed.xml">
<meta name="theme-color" content="#0b4f6c">
<style>{CSS}</style>
{ld}
</head>
<body>
<header><div class="in"><a href="{root}">✈ {SITE}</a> · <a href="{root}vols/">Toutes les destinations</a> · <a href="{root}data/feed.xml">Flux RSS</a></div></header>
<main>
<nav class="bc" aria-label="Fil d'Ariane">{bc_html}</nav>
<h1>{E(h1)}</h1>
{body}
</main>
<footer><p><b>{SITE}</b> : outil libre et gratuit, sans publicité ni compte. Prix repris de sources publiques, avec lien vers l'original ;
ils changent vite et sont <b>à confirmer chez le vendeur avant de réserver</b>. Page générée le {E(heure(gen))}.</p>
<p><a href="{root}">Outil complet (filtres, planificateur multi-destination)</a> · <a href="{root}data/feed.xml">S'abonner au flux RSS</a> · <a href="{root}data/calendar.ics">Agenda</a> · <a href="https://github.com/impeccasper-rgb/departs-montreal">Code source</a></p></footer>
</body>
</html>
"""


# ---------- données ----------
def collect(args):
    auto = load(args.auto, {}) or {}
    gen = parse_dt(auto.get('generated_at')) or datetime.now(timezone.utc)
    hist = load(args.history, {}) or {}
    base = (load(args.baselines, {}) or {}).get('routes', {})
    pub = load(args.public, {}) or {}
    ref = load(args.ref, {}) or {}
    cities, countries = ref.get('cities', {}), ref.get('countries', {})

    offers = []
    for d in auto.get('deals', []):
        if d.get('category') == 'vol' and d.get('origin') == 'YUL' and d.get('price_cad'):
            offers.append(dict(d, _src='auto'))
    pub_ti = []
    for d in pub.get('deals', []):
        if not d.get('price_cad') or d.get('origin') not in ('YUL', 'YMQ'):
            continue
        if d.get('category') == 'vol':
            offers.append(dict(d, _src='public'))
        elif d.get('category') in ('tout-inclus', 'forfait'):
            pub_ti.append(d)

    dests = {}
    for o in offers:
        c = o['destination']
        x = dests.setdefault(c, {'code': c, 'city': o.get('destination_city') or c, 'country': o.get('country', ''),
                                 'region': o.get('region') or 'Autres', 'offers': []})
        x['offers'].append(o)
    # routes connues seulement par l'historique (la page survit quand l'offre disparaît : pas de 404)
    for key in hist:
        route = key.split('|')[0]
        if not route.startswith('YUL-'):
            continue
        c = route[4:]
        if c not in dests:
            ci = cities.get(c)
            if not ci:
                continue  # sans nom de ville fiable, pas de page
            dests[c] = {'code': c, 'city': ci[0], 'country': countries.get(ci[1], ''), 'region': 'Autres', 'offers': []}

    for c, x in dests.items():
        x['name'] = NOMS.get(x['city'], x['city'])
        # historique : prix minimal par jour de relevé, et par mois de départ
        by_day, by_month, n = defaultdict(lambda: 10 ** 9), {}, 0
        for key, pts in hist.items():
            r, _, ym = key.partition('|')
            if r != f'YUL-{c}' or not isinstance(pts, list):
                continue
            for pt in pts:
                try:
                    day, p = pt[0], float(pt[1])
                except (TypeError, ValueError, IndexError):
                    continue
                n += 1
                by_day[day] = min(by_day[day], p)
                if ym:
                    m = by_month.setdefault(ym, [10 ** 9, 0])
                    m[0], m[1] = min(m[0], p), m[1] + 1
        x['hist_days'] = sorted(by_day.items())
        x['hist_months'] = dict(sorted(by_month.items()))
        x['hist_n'] = n
        bl = [v for k, v in base.items() if k.split('|')[0] == f'YUL-{c}' and isinstance(v, dict) and v.get('median')]
        x['baselines'] = {k.split('|')[1]: v for k, v in base.items() if k.split('|')[0] == f'YUL-{c}' and isinstance(v, dict)} if bl else {}
        today = gen.astimezone(TZ).strftime('%Y-%m-%d')
        x['offers'] = [o for o in x['offers'] if (not o.get('date_start') or o['date_start'] >= today) and actuelle(o)]  # départs passés, offres expirées et vieux prix retirés (même règle que la page)
        x['offers'].sort(key=lambda o: (not o.get('date_start'), float(o['price_cad'])))  # offres datées d'abord
        x['index'] = bool(x['offers']) or len(x['hist_days']) >= MIN_DAYS_INDEX

    # slugs uniques
    seen = {}
    for c in sorted(dests, key=lambda k: (-len(dests[k]['offers']), k)):
        s = 'montreal-' + slug(dests[c]['name'])
        if s in seen:
            s += '-' + c.lower()
        seen[s] = c
        dests[c]['slug'] = s
    return gen, auto, dests, pub_ti


# ---------- rendu ----------
def offer_rows(offers, gen, repo_scripts, root, dests=None, show_dest=False):
    rows = []
    for o in offers:
        d1, d2 = o.get('date_start'), o.get('date_end') if o.get('trip_type') == 'aller-retour' else None
        dates = (jour(d1) + (f' → {jour(d2)}' if d2 else ' (aller simple)')) if d1 else (o.get('dates_text') or 'dates variables (voir la source)')
        nuits = f"{int(o['nights'])} nuits" if o.get('nights') else ''
        esc = o.get('stops')
        esc = 'direct' if esc == 0 else (f'{int(esc)} escale{"s" if esc and esc > 1 else ""}' if esc is not None else '')
        src = safe_url(o.get('source_url'))
        seen = jour(o.get('verified_at'))
        statut = 'vérifié chez le vendeur' if o.get('status') == 'vérifié' else 'à confirmer'
        gf = gf_link('YUL', o['destination'], d1, d2, repo_scripts) if d1 else ''
        dest_cell = ''
        if show_dest and dests and o['destination'] in dests:
            x = dests[o['destination']]
            dest_cell = f'<td><a href="{root}vols/{x["slug"]}/">{E(x["name"])}</a><div class="m">{E(x["country"])}</div></td>'
        rows.append(
            f'<tr>{dest_cell}<td>{E(dates)}<div class="m">{E(nuits)}</div></td>'
            f'<td class="p">{prix(o["price_cad"])}<div class="m">{E(o.get("price_basis", ""))}</div></td>'
            f'<td>{E(o.get("airline", ""))}<div class="m">{E(esc)}</div></td>'
            f'<td>{"<a href=" + chr(34) + E(src) + chr(34) + " rel=" + chr(34) + "nofollow noopener" + chr(34) + ">" + E(o.get("source_name", "source")) + "</a>" if src else E(o.get("source_name", ""))}'
            f'<div class="m">prix vu le {E(seen)} · {E(statut)}</div></td>'
            f'<td>{"<a href=" + chr(34) + E(gf) + chr(34) + " rel=" + chr(34) + "nofollow noopener" + chr(34) + ">Vérifier sur Google Flights</a>" if gf else ""}</td></tr>')
    head = ('<th>Destination</th>' if show_dest else '') + '<th>Dates</th><th>Prix relevé</th><th>Vol</th><th>Source</th><th>Vérifier</th>'
    return f'<div class="wrapt"><table><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def bars(months):
    if not months:
        return ''
    hi = max(v[0] for v in months.values()) or 1
    out = ''.join(f'<div style="height:{max(4, int(100 * v[0] / hi))}%" title="{E(mois_txt(k))} : {prix(v[0])} ({v[1]} prix relevés)">'
                  f'<b>{prix(v[0])}</b><span>{E(MOIS_C[int(k[5:]) - 1])}</span></div>' for k, v in months.items())
    return f'<div class="bars" role="img" aria-label="Prix le plus bas relevé par mois de départ">{out}</div><p class="m" style="margin-top:28px">Prix le plus bas relevé pour chaque mois de départ (aller-retour, en $ CA).</p>'


def dest_page(x, gen, src_name, dests, repo_scripts):
    rel = f'vols/{x["slug"]}/'
    root = '../../'
    name, offs = x['name'], x['offers']
    low = offs[0] if offs else None
    best = min(x['hist_months'].items(), key=lambda kv: kv[1][0]) if x['hist_months'] else None
    gen_txt = heure(gen)
    title = f'Vol Montréal {name} pas cher : prix relevés' + (f' dès {prix(low["price_cad"])}' if low else '') + f' | {SITE}'
    if low:
        desc = (f'Vols Montréal–{name} : {len(offs)} prix relevés, le plus bas {prix(low["price_cad"])} {low.get("trip_type") or ""} '
                f'(départ {depart_txt(low)}). Mis à jour automatiquement, source citée, à confirmer chez le vendeur.')
    else:
        desc = f'Historique des prix relevés pour les vols Montréal–{name}, mis à jour automatiquement. Aucune offre en cours : revenez ou abonnez-vous au flux.'
    srcs = src_name + (' ; veille quotidienne Départs Montréal (source indiquée sur chaque ligne)' if any(o.get('_src') == 'public' for o in offs) else '')
    b = [f'<p class="warn">Prix relevés le <b>{E(gen_txt)}</b>, sources : {E(srcs)}. Ce sont des prix vus récemment, '
         f'pas des prix garantis : <b>à confirmer</b> chez la compagnie ou sur Google Flights avant de réserver.</p>']
    if low:
        b.append(f'<p>Le prix le plus bas relevé au départ de Montréal (YUL) vers {E(name)} ({E(x["country"])}) est de '
                 f'<b>{prix(low["price_cad"])}</b> pour un départ {E(depart_txt(low))}'
                 f'{", " + E(low.get("airline")) if low.get("airline") else ""}.</p>')
        gfl = gf_link("YUL", x["code"], low["date_start"], low.get("date_end"), repo_scripts) if low.get("date_start") else ''
        b.append((f'<a class="btn" href="{E(gfl)}" rel="nofollow noopener">Vérifier ce prix sur Google Flights</a>' if gfl else '') +
                 f'<a class="btn" style="background:#0b4f6c" href="{root}#explorer">Explorer toutes les offres</a>')
        b.append('<h2>Prix récents</h2>' + offer_rows(offs, gen, repo_scripts, root))
    else:
        b.append(f'<p>Aucune offre en cours pour {E(name)} au dernier relevé. L\'historique ci-dessous reste disponible.</p>')
    if x['hist_months']:
        b.append('<h2>Meilleur mois pour partir</h2>')
        if best:
            b.append(f'<p>Selon le relevé automatique (historique depuis le premier relevé), le mois de départ le moins cher est <b>{E(mois_txt(best[0]))}</b> '
                     f'({prix(best[1][0])}, sur {best[1][1]} prix relevés pour ce mois). L\'échantillon grandit à chaque relevé ; '
                     f'ce n\'est pas une prévision.</p>')
        b.append(bars(x['hist_months']))
    if x['baselines']:
        rows = ''.join(f'<tr><td>{E(mois_txt(k))}</td><td class="p">{prix(v["median"])}</td><td>{prix(v["min"]) if v.get("min") else "—"}</td>'
                       f'<td>{E(v.get("n", ""))} prix, {E(v.get("days", ""))} jour(s)</td></tr>'
                       for k, v in sorted(x['baselines'].items()) if v.get('median'))
        if rows:
            b.append('<h2>Prix habituels relevés</h2><p class="m">Médiane des prix relevés par mois de départ : sert de référence pour juger une offre.</p>'
                     f'<div class="wrapt"><table><thead><tr><th>Mois de départ</th><th>Médiane</th><th>Minimum</th><th>Base</th></tr></thead><tbody>{rows}</tbody></table></div>')
    if x['hist_days']:
        last = x['hist_days'][-30:]
        rows = ''.join(f'<tr><td>{E(jour(d))}</td><td class="p">{prix(p)}</td></tr>' for d, p in reversed(last))
        b.append(f'<h2>Historique des relevés</h2><p class="m">Prix le plus bas relevé chaque jour, tous mois de départ confondus ({len(x["hist_days"])} jour(s) de relevés).</p>'
                 f'<div class="wrapt"><table><thead><tr><th>Jour du relevé</th><th>Prix le plus bas</th></tr></thead><tbody>{rows}</tbody></table></div>')
    # FAQ visible, construite seulement à partir des données ci-dessus
    faq = []
    if low:
        faq.append((f'Quel est le prix le plus bas relevé pour un vol Montréal–{name} ?',
                    f'{prix(low["price_cad"])} par personne ({low.get("trip_type") or "vol"}), pour un départ {depart_txt(low)}, prix vu le {jour(low.get("verified_at"))} (relevé du {gen_txt}). Prix à confirmer chez le vendeur.'))
    if best:
        faq.append((f'Quel est le mois le moins cher pour aller à {name} depuis Montréal ?',
                    f'Parmi les prix relevés jusqu\'ici : {mois_txt(best[0])} ({prix(best[1][0])}). L\'échantillon est encore petit et grandit plusieurs fois par jour.'))
    faq.append(('Ces prix sont-ils garantis ?',
                'Non. Ce sont des prix vus récemment par des voyageurs, repris avec leur source. Ils changent vite : vérifiez toujours chez la compagnie ou sur Google Flights avant de réserver.'))
    b.append('<h2>Questions fréquentes</h2>' + ''.join(f'<h3>{E(q)}</h3><p>{E(a)}</p>' for q, a in faq))
    # maillage interne
    same = sorted((y for y in dests.values() if y['region'] == x['region'] and y['code'] != x['code'] and y['index'] and y['offers']),
                  key=lambda y: float(y['offers'][0]['price_cad']))[:10]
    if same:
        b.append(f'<h2>Autres destinations — {E(x["region"])}</h2><ul class="cols">' +
                 ''.join(f'<li><a href="../{y["slug"]}/">{E(y["name"])}</a> dès {prix(y["offers"][0]["price_cad"])}</li>' for y in same) + '</ul>')
    months = sorted({o['date_start'][:7] for o in offs if o.get('date_start')})
    if months:
        b.append('<p>Voir aussi : ' + ' · '.join(f'<a href="../mois/{m}/">vols pas chers en {E(mois_txt(m))}</a>' for m in months) +
                 f' · <a href="../region/{slug(x["region"])}/">{E(x["region"])}</a>'
                 + (f' · <a href="../pays/{slug(x["country"])}/">vols vers {E(x["country"])}</a>' if x.get('_multi_country') else '') + '</p>')
    ld = [{'@context': 'https://schema.org', '@type': 'WebPage', 'name': title, 'description': desc, 'inLanguage': 'fr-CA',
           'dateModified': gen.isoformat(), 'url': BASE + rel},
          {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [
              {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in faq]}]
    if offs:
        ld.append({'@context': 'https://schema.org', '@type': 'ItemList', 'name': f'Vols Montréal–{name} relevés', 'itemListElement': [
            {'@type': 'ListItem', 'position': i + 1, 'item': {
                '@type': 'Flight', 'departureAirport': {'@type': 'Airport', 'iataCode': 'YUL'},
                'arrivalAirport': {'@type': 'Airport', 'iataCode': o['destination'], 'name': name},
                **({'departureTime': o['date_start']} if o.get('date_start') else {}),
                **({'provider': {'@type': 'Airline', 'name': o['airline']}} if o.get('airline') else {}),
                'offers': {'@type': 'Offer', 'price': round(float(o['price_cad'])), 'priceCurrency': 'CAD',
                           **({'url': safe_url(o.get('source_url'))} if safe_url(o.get('source_url')) else {}),
                           'description': 'Prix relevé, à confirmer chez le vendeur'}}} for i, o in enumerate(offs[:10])]})
    crumbs = [('Accueil', ''), ('Vols au départ de Montréal', 'vols/'), (x['region'], f'vols/region/{slug(x["region"])}/'), (name, None)]
    h1 = f'Vols Montréal → {name} : prix récents'
    return rel, page(rel, title, desc, h1, '\n'.join(b), crumbs, gen, index=x['index'], jsonld=ld)


def list_page(rel, title, desc, h1, intro, offers, gen, src_name, dests, repo_scripts, crumbs):
    root = '../' * rel.count('/')
    body = (f'<p class="warn">Prix relevés le <b>{E(heure(gen))}</b>, source : {E(src_name)}. <b>À confirmer</b> chez le vendeur avant de réserver.</p>'
            f'<p>{intro}</p>' + offer_rows(offers, gen, repo_scripts, root, dests, show_dest=True))
    ld = [{'@context': 'https://schema.org', '@type': 'CollectionPage', 'name': title, 'description': desc, 'inLanguage': 'fr-CA',
           'dateModified': gen.isoformat(), 'url': BASE + rel}]
    return rel, page(rel, title, desc, h1, body, crumbs, gen, index=bool(offers), jsonld=ld)


def build(args):
    gen, auto, dests, pub_ti = collect(args)
    src_name = auto.get('source', 'Travelpayouts (Aviasales)') + ', prix en cache de 2 à 7 jours'
    repo_scripts = args.repo_scripts if args.repo_scripts and os.path.isdir(args.repo_scripts) else None
    pages = []

    nb_pays = defaultdict(int)
    for x in dests.values():
        if x['offers'] and x['country']:
            nb_pays[x['country']] += 1
    for x in dests.values():
        x['_multi_country'] = nb_pays.get(x['country'], 0) >= 2
        pages.append(dest_page(x, gen, src_name, dests, repo_scripts) + (x['index'],))

    # régions
    regions = defaultdict(list)
    for x in dests.values():
        regions[x['region']].append(x)
    for reg, xs in regions.items():
        offs = sorted((y['offers'][0] for y in xs if y['offers']), key=lambda o: (not o.get('date_start'), float(o['price_cad'])))
        rel = f'vols/region/{slug(reg)}/'
        r = list_page(rel, f'Vols pas chers Montréal → {reg} : prix relevés | {SITE}',
                      f'Le vol le moins cher relevé pour chaque destination ({reg}) au départ de Montréal, mis à jour automatiquement. Prix à confirmer.',
                      f'Vols pas chers au départ de Montréal : {reg}',
                      f'Le prix le plus bas relevé pour chacune des {len(offs)} destinations de cette région.', offs, gen, src_name, dests, repo_scripts,
                      [('Accueil', ''), ('Vols au départ de Montréal', 'vols/'), (reg, None)])
        pages.append(r + (bool(offs),))

    # pays (seulement ceux qui ont au moins 2 destinations avec offres : sinon la page ville suffit)
    by_c = defaultdict(list)
    for x in dests.values():
        if x['offers'] and x['country']:
            by_c[x['country']].append(x)
    for pays, xs in by_c.items():
        if len(xs) < 2:
            continue
        offs = sorted((y['offers'][0] for y in xs), key=lambda o: (not o.get('date_start'), float(o['price_cad'])))
        rel = f'vols/pays/{slug(pays)}/'
        r = list_page(rel, f'Vol Montréal {pays} pas cher : prix relevés par ville | {SITE}',
                      f'Vols au départ de Montréal vers {len(xs)} villes ({pays}) : le prix le plus bas relevé pour chacune, mis à jour automatiquement. À confirmer.',
                      f'Vols Montréal → {pays} : prix relevés par ville',
                      f'Le prix le plus bas relevé vers chacune des {len(xs)} villes de ce pays.', offs, gen, src_name, dests, repo_scripts,
                      [('Accueil', ''), ('Vols au départ de Montréal', 'vols/'), (pays, None)])
        pages.append(r + (True,))

    # mois de départ
    by_m = defaultdict(list)
    for x in dests.values():
        for o in x['offers']:
            if o.get('date_start'):
                by_m[o['date_start'][:7]].append(o)
    for ym, offs in sorted(by_m.items()):
        best = {}
        for o in sorted(offs, key=lambda o: float(o['price_cad'])):
            best.setdefault(o['destination'], o)  # une ligne par destination
        offs = sorted(best.values(), key=lambda o: float(o['price_cad']))[:60]
        rel = f'vols/mois/{ym}/'
        mt = mois_txt(ym)
        r = list_page(rel, f'Vols pas chers en {mt} au départ de Montréal | {SITE}',
                      f'{len(offs)} destinations avec un vol relevé au départ de Montréal en {mt}, du moins cher au plus cher. Mis à jour automatiquement, prix à confirmer.',
                      f'Vols pas chers en {mt} au départ de Montréal',
                      f'Le vol le moins cher relevé vers chaque destination pour un départ en {E(mt)}.', offs, gen, src_name, dests, repo_scripts,
                      [('Accueil', ''), ('Vols au départ de Montréal', 'vols/'), (mt, None)])
        pages.append(r + (bool(offs),))

    # tout-inclus (seulement si public.json en contient)
    if pub_ti:
        ti = sorted(pub_ti, key=lambda o: float(o['price_cad']))
        rows = ''.join(
            f'<tr><td>{E(o.get("title", ""))}<div class="m">{E(o.get("destination_city", ""))}</div></td><td>{E(jour(o.get("date_start")))} → {E(jour(o.get("date_end")))}</td>'
            f'<td class="p">{prix(o["price_cad"])}<div class="m">{E(o.get("price_basis", ""))}</div></td>'
            f'<td>{"<a href=" + chr(34) + E(safe_url(o.get("source_url"))) + chr(34) + " rel=" + chr(34) + "nofollow noopener" + chr(34) + ">" + E(o.get("source_name", "")) + "</a>" if safe_url(o.get("source_url")) else E(o.get("source_name", ""))}'
            f'<div class="m">vu le {E(jour(o.get("verified_at")))} · {"vérifié chez le vendeur" if o.get("status") == "vérifié" else "à confirmer"}</div></td></tr>' for o in ti)
        rel = 'tout-inclus/'
        body = (f'<p class="warn">Offres repérées par la veille quotidienne ; chaque ligne indique sa source et la date où le prix a été vu. '
                f'<b>À confirmer</b> chez le voyagiste avant de réserver.</p>'
                f'<div class="wrapt"><table><thead><tr><th>Forfait</th><th>Dates</th><th>Prix</th><th>Source</th></tr></thead><tbody>{rows}</tbody></table></div>')
        pages.append((rel, page(rel, f'Tout-inclus pas chers au départ de Montréal : offres repérées | {SITE}',
                                f'{len(ti)} forfaits tout-inclus au départ de Montréal repérés chez les voyagistes, avec source et date. Prix à confirmer.',
                                'Tout-inclus pas chers au départ de Montréal', body, [('Accueil', ''), ('Tout-inclus', None)], gen), True))

    # hub /vols/
    li = []
    for reg in sorted(regions):
        xs = sorted((y for y in regions[reg] if y['index']), key=lambda y: y['name'])
        if xs:
            li.append(f'<h2><a href="region/{slug(reg)}/">{E(reg)}</a></h2><ul class="cols">' + ''.join(
                f'<li><a href="{y["slug"]}/">{E(y["name"])}</a>' + (f' dès {prix(y["offers"][0]["price_cad"])}' if y['offers'] else '') + '</li>' for y in xs) + '</ul>')
    mlinks = ' · '.join(f'<a href="mois/{m}/">{E(mois_txt(m))}</a>' for m in sorted(by_m))
    plinks = ' · '.join(f'<a href="pays/{slug(c)}/">{E(c)}</a>' for c in sorted(by_c) if len(by_c[c]) >= 2)
    body = (f'<p class="warn">Prix relevés le <b>{E(heure(gen))}</b> ({E(src_name)}), à confirmer chez le vendeur.</p>'
            f'<p>Par mois de départ : {mlinks}</p>' + (f'<p>Par pays : {plinks}</p>' if plinks else '') + ''.join(li))
    pages.append(('vols/', page('vols/', f'Vols pas chers au départ de Montréal : toutes les destinations | {SITE}',
                                f'{sum(1 for y in dests.values() if y["index"])} destinations au départ de Montréal avec prix relevés plusieurs fois par jour, meilleur mois et historique. Gratuit, sans pub.',
                                'Vols pas chers au départ de Montréal', body, [('Accueil', ''), ('Vols au départ de Montréal', None)], gen,
                                jsonld=[{'@context': 'https://schema.org', '@type': 'CollectionPage', 'inLanguage': 'fr-CA', 'url': BASE + 'vols/',
                                         'dateModified': gen.isoformat()}]), True))

    # écriture
    out = args.out
    for rel, doc, _ in pages:
        p = os.path.join(out, rel, 'index.html')
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'w', encoding='utf-8') as f:
            f.write(doc)
    lm = gen.strftime('%Y-%m-%d')
    urls = [BASE] + [BASE + rel for rel, _, idx in pages if idx]
    sm = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + ''.join(
        f'<url><loc>{E(u)}</loc><lastmod>{lm}</lastmod></url>\n' for u in urls) + '</urlset>\n'
    with open(os.path.join(out, 'sitemap.xml'), 'w', encoding='utf-8') as f:
        f.write(sm)
    n_idx = sum(1 for *_, i in pages if i)
    print(f'[build_pages] {len(pages)} pages écrites ({n_idx} indexables, {len(pages) - n_idx} en noindex), sitemap : {len(urls)} URL')
    return pages


def main():
    global BASE
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--auto', required=True, help='auto.json (offres « prix du marché »)')
    ap.add_argument('--history', help='tp_history.json (historique des relevés, facultatif)')
    ap.add_argument('--baselines', help='tp_baselines.json (médianes par route et mois, facultatif)')
    ap.add_argument('--public', help='public.json (offres vérifiées par la veille, facultatif)')
    ap.add_argument('--ref', help='ref.json (noms de villes pour les routes sans offre en cours, facultatif)')
    ap.add_argument('--repo-scripts', default=os.path.join(os.path.dirname(os.path.abspath(__file__))),
                    help='dossier contenant gflink.py (liens Google Flights exacts)')
    ap.add_argument('--out', required=True, help='dossier de sortie (ex. _site)')
    ap.add_argument('--base-url', default=BASE)
    a = ap.parse_args()
    BASE = a.base_url.rstrip('/') + '/'
    if not os.path.exists(a.auto):
        print(f'[build_pages] {a.auto} introuvable : aucune page générée', file=sys.stderr)
        return 0
    build(a)
    return 0


if __name__ == '__main__':
    sys.exit(main())
