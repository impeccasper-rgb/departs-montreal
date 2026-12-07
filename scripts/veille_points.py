#!/usr/bin/env python3
"""Veille légère du tableau des points Aéroplan (PDF public d'Air Canada).

Une seule requête HEAD (jamais le PDF en entier, jamais une autre page) par passage, lancée une fois
par semaine par .github/workflows/veille-points.yml. On compare la signature de l'en-tête (date de dernière
modification + taille) à celle retenue à la dernière lecture du tableau (`base`). Si elle diffère :
  - data/points_veille.json garde `ecart_depuis` (date du premier écart vu) ; la page affiche
    « Points à relire » sur la ligne « En points » quand l'écart dure plus de 14 jours ;
  - un élément « Points à relire (veille automatique) » est ajouté en tête de la liste « À faire » de BACKLOG.md.
Si le site refuse la requête (403, 429, panne), on note « inaccessible » et on s'arrête : aucun contournement.

Usage : python3 scripts/veille_points.py             contrôle (réseau)
        python3 scripts/veille_points.py --accepter  après avoir relu le tableau et mis à jour data/points.json
        python3 scripts/veille_points.py --test      essais hors ligne
"""
import datetime
import json
import os
import re
import sys
import urllib.error
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VEILLE = os.path.join(ROOT, 'data', 'points_veille.json')
POINTS = os.path.join(ROOT, 'data', 'points.json')
CARNET = os.path.join(ROOT, 'BACKLOG.md')
MARQUE = 'Points à relire (veille automatique)'
UA = 'departs-montreal-veille/1.0 (+https://github.com/impeccasper-rgb/departs-montreal)'


def signature(h):
    """Signature de l'en-tête (clés en minuscules) : « date de modification | taille », ou None si aucune des deux."""
    lm = (h.get('last-modified') or '').strip()
    n = (h.get('content-length') or '').strip()
    if lm and not re.match(r'^[A-Za-z0-9, :+-]{10,40}$', lm):
        lm = ''
    if not n.isdigit():
        n = ''
    return None if not lm and not n else (lm or '?') + ' | ' + (n or '?')


def lire_entetes(url):
    """('ok', en-têtes) ou ('inaccessible', {code|erreur}). HEAD d'abord ; GET d'un seul octet si HEAD n'est pas permis."""
    for methode, extra in (('HEAD', {}), ('GET', {'Range': 'bytes=0-0'})):
        req = urllib.request.Request(url, method=methode, headers=dict({'User-Agent': UA}, **extra))
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                h = {k.lower(): v for k, v in r.headers.items()}
                m = re.match(r'bytes \d+-\d+/(\d+)$', h.get('content-range', ''))
                if m:
                    h['content-length'] = m.group(1)
                return 'ok', h
        except urllib.error.HTTPError as e:
            if methode == 'HEAD' and e.code in (405, 501):
                continue
            return 'inaccessible', {'code': e.code}
        except Exception as e:
            return 'inaccessible', {'erreur': type(e).__name__}
    return 'inaccessible', {}


def etat_suivant(v, statut, sig, today, src):
    """Nouvel état de la veille (fonction pure). `base` = signature à la dernière lecture du tableau."""
    v = dict(v or {})
    v['src'] = src
    v['essai'] = today
    if statut != 'ok' or sig is None:
        v['statut'] = 'inaccessible' if statut != 'ok' else 'indetermine'
        return v
    v['vu'] = today
    v['signature'] = sig
    if not v.get('base'):
        v.update(base=sig, base_date=today, ecart_depuis=None, statut='ok')
    elif sig == v['base']:
        v.update(ecart_depuis=None, statut='ok')
    else:
        v.update(ecart_depuis=v.get('ecart_depuis') or today, statut='ecart')
    return v


def signaler_carnet(texte, date, sig):
    """Ajoute (une seule fois) l'élément « à relire » en tête de la liste « À faire »."""
    if re.search(r'^- \[ \] ' + re.escape(MARQUE), texte, re.M):
        return texte
    m = re.search(r'^## À faire[^\n]*\n', texte, re.M)
    if not m:
        return texte
    ligne = ('- [ ] %s : le PDF public du tableau des vols-primes d\'Air Canada a changé (en-tête vu le %s : %s). '
             'Relire le tableau (bandes, colonnes, partenaires), mettre à jour `data/points.json` (version, lu, copie_du), '
             'puis lancer `python3 scripts/veille_points.py --accepter`.\n') % (MARQUE, date, sig)
    return texte[:m.end()] + ligne + texte[m.end():]


def ecrire(v):
    with open(VEILLE, 'w', encoding='utf-8') as f:
        json.dump(v, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write('\n')


def test():
    s1, s2 = 'Mon, 01 Jun 2026 10:00:00 GMT | 120000', 'Tue, 01 Dec 2026 10:00:00 GMT | 130000'
    assert signature({'last-modified': 'Mon, 01 Jun 2026 10:00:00 GMT', 'content-length': '120000'}) == s1
    assert signature({'content-length': '5'}) == '? | 5' and signature({'etag': '"x"'}) is None
    assert signature({'last-modified': '<script>alert(1)</script>', 'content-length': 'x'}) is None
    v = etat_suivant({}, 'ok', s1, '2026-12-07', 'https://x')
    assert v['base'] == s1 and v['statut'] == 'ok' and v['ecart_depuis'] is None
    v = etat_suivant(v, 'ok', s1, '2026-12-14', 'https://x')
    assert v['statut'] == 'ok' and v['vu'] == '2026-12-14'
    v = etat_suivant(v, 'ok', s2, '2026-12-21', 'https://x')
    assert v['statut'] == 'ecart' and v['ecart_depuis'] == '2026-12-21' and v['base'] == s1
    v = etat_suivant(v, 'ok', s2, '2026-12-28', 'https://x')
    assert v['ecart_depuis'] == '2026-12-21'                      # la date du premier écart est conservée
    v = etat_suivant(v, 'inaccessible', None, '2027-01-04', 'https://x')
    assert v['statut'] == 'inaccessible' and v['ecart_depuis'] == '2026-12-21' and v['base'] == s1
    v = etat_suivant(v, 'ok', s1, '2027-01-11', 'https://x')
    assert v['statut'] == 'ok' and v['ecart_depuis'] is None      # retour à la signature de base
    assert etat_suivant({}, 'ok', None, '2026-12-07', 'https://x')['statut'] == 'indetermine'
    c = '# Carnet\n\n## À faire (ordre de priorité)\n- [x] a\n- [ ] b\n'
    c2 = signaler_carnet(c, '2026-12-21', s2)
    assert c2.index(MARQUE) < c2.index('- [x] a') and c2.count(MARQUE) == 1
    assert signaler_carnet(c2, '2026-12-28', s2) == c2            # une seule fois
    assert signaler_carnet('sans titre', '2026-12-21', s2) == 'sans titre'
    print('veille_points : essais OK')


def main(argv):
    if '--test' in argv:
        test()
        return 0
    v = json.load(open(VEILLE, encoding='utf-8')) if os.path.exists(VEILLE) else {}
    if '--accepter' in argv:
        if not v.get('signature'):
            print('Aucune signature vue : lance d\'abord le contrôle (réseau).')
            return 1
        v.update(base=v['signature'], base_date=datetime.date.today().isoformat(), ecart_depuis=None, statut='ok')
        ecrire(v)
        print('Base mise à jour :', v['base'])
        return 0
    src = json.load(open(POINTS, encoding='utf-8'))['src']
    statut, h = lire_entetes(src)
    sig = signature(h) if statut == 'ok' else None
    today = datetime.date.today().isoformat()
    neuf = etat_suivant(v, statut, sig, today, src)
    ecrire(neuf)
    if neuf['statut'] == 'ecart':
        t = open(CARNET, encoding='utf-8').read()
        t2 = signaler_carnet(t, neuf['ecart_depuis'], sig)
        if t2 != t:
            open(CARNET, 'w', encoding='utf-8').write(t2)
    print('Veille des points :', neuf['statut'], '| signature :', sig, '| base :', neuf.get('base'), '|', h if statut != 'ok' else '')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
