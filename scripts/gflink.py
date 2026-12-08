"""Liens Google Flights exacts (paramètre tfs) : aller simple, aller-retour ou multi-destination.

Le paramètre tfs de Google Flights est un message protobuf encodé en base64 (format décrit par
le projet libre « fast-flights ») : Info { data = 3 (FlightData), passengers = 8, seat = 9, trip = 19 },
FlightData { date = 2, from_flight = 13 (Airport), to_flight = 14 (Airport) }, Airport { airport = 2 }.
"""
import base64, urllib.parse

# codes de ville -> aéroport principal (Google Flights attend un aéroport)
MAIN = {'YEA': 'YEG', 'PAR': 'CDG', 'LON': 'LHR', 'NYC': 'JFK', 'ROM': 'FCO', 'MIL': 'MXP', 'TYO': 'HND', 'OSA': 'KIX', 'SEL': 'ICN',
        'BUH': 'OTP', 'STO': 'ARN', 'MOW': 'SVO', 'RIO': 'GIG', 'SAO': 'GRU', 'BUE': 'EZE', 'CHI': 'ORD', 'WAS': 'IAD',
        'YMQ': 'YUL', 'YTO': 'YYZ', 'BJS': 'PEK', 'SHA': 'PVG', 'JKT': 'CGK', 'IST': 'IST', 'TCI': 'TFS', 'REK': 'KEF'}


def _v(n):
    out = bytearray()
    while n > 127:
        out.append((n & 127) | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def _s(f, s):
    b = s.encode()
    return _v(f << 3 | 2) + _v(len(b)) + b


def _m(f, b):
    return _v(f << 3 | 2) + _v(len(b)) + b


def _i(f, n):
    return _v(f << 3) + _v(n)


CITY = {'PAR': 'CDG,ORY', 'LON': 'LHR,LGW,STN,LTN,LCY', 'NYC': 'JFK,EWR,LGA', 'YTO': 'YYZ,YTZ', 'ROM': 'FCO,CIA', 'MIL': 'MXP,LIN,BGY',
        'TYO': 'HND,NRT', 'OSA': 'KIX,ITM', 'SEL': 'ICN,GMP', 'YEA': 'YEG', 'YMQ': 'YUL,YHU', 'WAS': 'IAD,DCA,BWI', 'CHI': 'ORD,MDW',
        'BUE': 'EZE,AEP', 'SAO': 'GRU,CGH,VCP', 'RIO': 'GIG,SDU', 'STO': 'ARN,BMA', 'BJS': 'PEK,PKX', 'SHA': 'PVG,SHA',
        'BKK': 'BKK,DMK', 'IST': 'IST,SAW', 'MOW': 'SVO,DME,VKO', 'TCI': 'TFS,TFN'}


def airports(code):
    """Aéroports d'un code de ville (ou le code lui-même)."""
    return CITY.get(code, code).split(',')


def ap(code):
    return MAIN.get(code, code)


def url(legs, trip=None, adults=1):
    """legs = [(date 'AAAA-MM-JJ', origine, destination), ...] ; trip 1 = aller-retour, 2 = aller simple, 3 = multi ;
    adults = nombre d'adultes (1 à 9) : le champ passagers (8) se répète une fois par adulte."""
    adults = max(1, min(9, int(adults or 1)))
    if trip is None:
        trip = 2 if len(legs) == 1 else 1 if len(legs) == 2 and legs[0][1] == legs[1][2] and legs[0][2] == legs[1][1] else 3
    b = b''
    for d, o, a in legs:
        b += _m(3, _s(2, d) + _m(13, _s(2, ap(o))) + _m(14, _s(2, ap(a))))
    b += _i(8, 1) * adults + _i(9, 1) + _i(19, trip)
    return 'https://www.google.com/travel/flights?' + urllib.parse.urlencode({'tfs': base64.b64encode(b).decode(), 'tfu': 'EgQIABABIgA', 'hl': 'fr', 'gl': 'ca', 'curr': 'CAD'})


def search_url(legs, trip=None, params=None):
    """Même recherche, au format de l'exemple officiel de Bright Data (page /search, aéroports typés,
    base64 « url-safe » sans remplissage). params : paramètres d'adresse en plus (ex. {'curr': 'CAD'})."""
    if trip is None:
        trip = 2 if len(legs) == 1 else 1 if len(legs) == 2 and legs[0][1] == legs[1][2] and legs[0][2] == legs[1][1] else 3
    b = _i(1, 28) + _i(2, 2)
    for d, o, a in legs:
        b += _m(3, _s(2, d) + _m(13, _i(1, 1) + _s(2, ap(o))) + _m(14, _i(1, 1) + _s(2, ap(a))))
    b += _i(8, 1) + _i(9, 1) + _i(14, 1) + _m(16, _i(1, 2 ** 64 - 1)) + _i(19, trip)
    q = {'tfs': base64.urlsafe_b64encode(b).decode().rstrip('='), 'tfu': 'EgYIABABGAA'}
    q.update(params or {})
    return 'https://www.google.com/travel/flights/search?' + urllib.parse.urlencode(q)


if __name__ == '__main__':
    print(url([('2027-01-14', 'YUL', 'PAR'), ('2027-01-19', 'PAR', 'BKK'), ('2027-01-26', 'BKK', 'PAR'), ('2027-01-29', 'PAR', 'YUL')]))
    print(url([('2027-01-10', 'YUL', 'LIS'), ('2027-01-19', 'LIS', 'YUL')]))
