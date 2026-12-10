"""Test de la lecture des flux de veille (fetch_signals.feeds) : hors ligne, flux fictifs.

Cas : un flux sans échec est lu avec 30 s d'attente ; un flux déjà en échec, avec 10 s ; un flux muet depuis 6 échecs ou plus,
essayé il y a moins de 24 h, n'est pas lu du tout ; après 24 h, un seul essai (10 s) ; un succès remet le compteur d'échecs à zéro.
Lancement : python scripts/test_flux.py (code de sortie 1 au moindre échec ; sauté sans échec si feedparser est absent ; appelé par smoke_test.py).
"""
import datetime, json, os, sys, tempfile

try:
    import feedparser  # noqa: F401
except ImportError:
    print('flux : ignoré (module feedparser absent)')
    sys.exit(0)
d = tempfile.mkdtemp()
os.environ['DATA_DIR'] = d
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_signals as f  # noqa: E402

f.time.sleep = lambda s: None
f.DATA = d
now = datetime.datetime.now(datetime.timezone.utc)
iso = lambda h: (now - datetime.timedelta(hours=h)).isoformat()
RSS = b'<?xml version="1.0"?><rss version="2.0"><channel><title>t</title></channel></rss>'
calls = []


def faux(url, timeout=30):
    calls.append((url, timeout))
    if 'muet' in url or 'bis' in url:
        raise OSError('The read operation timed out')
    return RSS


f.get = faux
f.FEEDS = [('Neuf', 'https://exemple.invalid/neuf'), ('Reprise', 'https://exemple.invalid/reprise'), ('Muet', 'https://exemple.invalid/muet'),
           ('Muet bis', 'https://exemple.invalid/bis'), ('Frais', 'https://exemple.invalid/frais')]
status = [
    {'source': 'Reprise', 'ok': False, 'fails': 2, 't': iso(3), 'depuis': iso(30)},        # en échec, mais pas muet : 10 s
    {'source': 'Muet', 'ok': False, 'fails': 8, 't': iso(3), 'depuis': iso(200)},          # muet, essayé il y a 3 h : sauté
    {'source': 'Muet bis', 'ok': False, 'fails': 8, 't': iso(30), 'depuis': iso(200)},     # muet, essayé il y a 30 h : un essai de 10 s
]
json.dump({'items': [], 'status': status}, open(os.path.join(d, 'signals.json'), 'w'))
st = {x['source']: x for x in f.feeds()}
ok = True
def verifie(cond, msg):
    global ok
    if not cond:
        print('ÉCHEC :', msg)
        ok = False
t = {u.rsplit('/', 1)[1]: to for u, to in calls}
verifie(t.get('neuf') == 30, 'flux sans échec : 30 s, reçu %r' % t.get('neuf'))
verifie(t.get('reprise') == 10, 'flux en échec : 10 s, reçu %r' % t.get('reprise'))
verifie('muet' not in t, 'flux muet essayé il y a 3 h : aucun essai, reçu %r' % t.get('muet'))
verifie(t.get('bis') == 10, 'flux muet après 24 h : un essai de 10 s, reçu %r' % t.get('bis'))
verifie(st['Muet']['fails'] == 8 and st['Muet']['ok'] is False, 'flux sauté : compteur conservé')
verifie(st['Muet bis']['fails'] == 9 and st['Muet bis']['depuis'] == iso(200), 'flux muet : un échec de plus, début de la série conservé')
verifie(st['Reprise']['ok'] is True and st['Reprise']['source'] == 'Reprise', 'un succès remet le flux en bon état')
verifie(st['Neuf']['ok'] is True and st['Frais']['ok'] is True, 'flux sans historique : lus')
print('flux de veille :', 'OK' if ok else 'ÉCHEC')
sys.exit(0 if ok else 1)
