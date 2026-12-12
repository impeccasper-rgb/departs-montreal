"""Rafraîchit data/taux_change.json avec le taux quotidien de la Banque du Canada (API publique Valet, sans compte).

Usage : python scripts/fetch_taux.py data/taux_change.json _site/data/taux_change.json
Lit le fichier source (repli), tente de relire chaque devise (série FX<devise>CAD, dernière observation), et écrit le résultat dans le fichier de sortie.
En cas d'échec réseau ou de réponse invalide, la devise garde son ancien taux (le site cesse d'afficher la conversion passé `peremption_jours`).
Sort toujours avec le code 0 ; n'écrit que des valeurs lues (jamais de taux de mémoire).
"""
import datetime, json, re, sys, urllib.request

API = 'https://www.bankofcanada.ca/valet/observations/FX{c}CAD/json?recent=1'


def parse(obj, devise, aujourdhui):
    """Retourne (taux, date) ou None si la réponse n'est pas une observation plausible, récente et non future."""
    try:
        o = obj['observations'][-1]
        d = o['d']
        v = float(o['FX%sCAD' % devise]['v'])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if not re.match(r'^\d{4}-\d{2}-\d{2}$', d) or not 0 < v < 1000:
        return None
    try:
        age = (aujourdhui - datetime.date.fromisoformat(d)).days
    except ValueError:
        return None
    if age < -1 or age > 10:
        return None
    return round(v, 4), d


def main(src, dst):
    data = json.load(open(src, encoding='utf-8'))
    today = datetime.datetime.now(datetime.timezone.utc).date()
    for dev, t in list((data.get('taux') or {}).items()):
        if not re.match(r'^[A-Z]{3}$', dev) or dev == 'CAD' or not isinstance(t, dict):
            continue
        try:
            req = urllib.request.Request(API.format(c=dev), headers={'User-Agent': 'departs-montreal (site public gratuit)'})
            with urllib.request.urlopen(req, timeout=20) as r:
                res = parse(json.loads(r.read().decode('utf-8')), dev, today)
        except Exception as e:  # réseau, JSON, etc. : on garde l'ancien taux
            print('taux %s non relu : %s' % (dev, str(e)[:120]))
            continue
        if res:
            t['cad'], t['date'], t['lu'] = res[0], res[1], today.isoformat()
            t['src'] = 'https://www.bankofcanada.ca/valet/fx_rss/FX%sCAD' % dev
            data['maj'] = today.isoformat()
            print('taux %s : %s au %s' % (dev, res[0], res[1]))
        else:
            print('taux %s : réponse invalide, ancien taux conservé' % dev)
    json.dump(data, open(dst, 'w', encoding='utf-8'), ensure_ascii=False, indent=2)


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(__doc__); sys.exit(0)
    try:
        main(sys.argv[1], sys.argv[2])
    except Exception as e:
        print('fetch_taux : échec (%s), le fichier du dépôt est conservé' % str(e)[:160])
        sys.exit(1)
