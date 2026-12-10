#!/usr/bin/env python3
"""Flux RSS, agenda ICS et alertes Telegram facultatives (bibliothèque standard seulement)."""
import json, os, sys, urllib.parse, urllib.request
from datetime import datetime, timezone, date, timedelta
from email.utils import format_datetime
from xml.sax.saxutils import escape
try:
    from zoneinfo import ZoneInfo
except Exception:                                   # pragma: no cover
    ZoneInfo = None

SITE = "https://impeccasper-rgb.github.io/departs-montreal/"
SOLID = {"démontré", "croisé", "historique", "demontre", "croise"}
SOLID_NORM = {"démontré", "croisé", "historique"}


def load(path, key="deals"):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        v = d.get(key, []) if isinstance(d, dict) else d
        return v if isinstance(v, list) else []
    except Exception:
        return []


def num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def discount(d):
    p, b = num(d.get("price_cad")), num(d.get("baseline_cad"))
    if p is None or not b or b <= 0:
        return None
    return round((1 - p / b) * 100)


def solid(d):
    return str(d.get("baseline_kind", "")).lower() in SOLID_NORM


def tags(d):
    t = d.get("tags") or []
    return {str(x).lower() for x in t} if isinstance(t, list) else set()


def is_fare(d):
    return bool(tags(d) & {"error-fare", "flash"})


def is_best(d):
    r = discount(d)
    return (solid(d) and r is not None and r >= 30) or is_fare(d)


def is_remarkable(d):
    r = discount(d)
    return (solid(d) and r is not None and r >= 35) or "error-fare" in tags(d)


def _dt(s):
    """Date ISO (avec ou sans heure) en datetime UTC, ou None si illisible (jamais « maintenant » par défaut)."""
    try:
        x = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return x if x.tzinfo else x.replace(tzinfo=timezone.utc)
    except Exception:
        return None


def _jour(s):
    try:
        return date.fromisoformat(str(s)[:10])
    except Exception:
        return None


def actuelle(d, now=None):
    """Même règle que life() et live() de la page : une offre expirée, au départ passé ou dont le prix est trop vieux
    (« metamoteur-live » : 7 jours, « marché » : 7 jours) ne sort ni dans le flux RSS, ni dans l'agenda, ni en alerte.
    Une piste de la veille tierce (« publicateur ») n'a aucune limite d'âge sur la page, mais un flux annonce du frais : au-delà de 7 jours, elle en sort aussi."""
    now = now or datetime.now(timezone.utc)
    try:
        today = now.astimezone(ZoneInfo("America/Toronto")).date()
    except Exception:
        today = now.date()
    if d.get("life") in ("disparu", "expiré"):
        return False
    ex = _dt(d.get("expires_at")) if d.get("expires_at") else None
    if ex and ex < now:
        return False
    a = _jour(d.get("date_start"))
    b = _jour(d.get("date_end")) or a
    if b and b < today:
        return False
    if d.get("dates_kind") == "itinéraire" and a and b and a < today and (b - a).days <= 21:
        return False
    v = _dt(d.get("verified_at") or d.get("first_seen"))
    tier = d.get("confidence_tier")
    if v and ((tier == "metamoteur-live" and now - v > timedelta(hours=168)) or (tier in ("marche", "publicateur") and now - v > timedelta(days=7))):
        return False
    return True


def collect(data_dir, now=None):
    seen, out = set(), []
    for fn in ("public.json", "auto.json"):
        for d in load(os.path.join(data_dir, fn)):
            if not isinstance(d, dict) or not d.get("id") or d["id"] in seen:
                continue
            if not actuelle(d, now):
                continue
            seen.add(d["id"])
            out.append(d)
    return out


def vieille(d, now=None):
    """Prix relevé ou vérifié il y a plus de 72 h (« metamoteur-live », « marché », « vendeur ») : même seuil que la mise en garde de la page.
    Il reste dans le flux et l'agenda, étiqueté (desc_of), mais passe après les prix frais et ne déclenche aucune alerte Telegram."""
    if d.get("confidence_tier") not in ("metamoteur-live", "marche", "vendeur"):
        return False
    v = _dt(d.get("verified_at") or d.get("first_seen"))
    return bool(v) and (now or datetime.now(timezone.utc)) - v > timedelta(hours=72)


def rank(deals, now=None):
    # d'abord les prix frais (≤ 72 h), puis les meilleures aubaines à référence solide, les autres références solides, enfin les rabais non vérifiés (prix barré, estimation)
    return sorted(deals, key=lambda d: (vieille(d, now), not is_best(d), not solid(d), -(discount(d) if discount(d) is not None else -1000)))


def parse_dt(s):
    """Date ISO en datetime UTC, ou None si absente ou illisible (jamais « maintenant » : une offre sans date de lecture n'a pas de pubDate)."""
    return _dt(s)


def aujourdhui(now=None):
    """Date du jour à Montréal (fuseau de la page)."""
    now = now or datetime.now(timezone.utc)
    try:
        return now.astimezone(ZoneInfo("America/Toronto")).date()
    except Exception:
        return now.date()


def title_of(d):
    city = d.get("destination_city") or d.get("title") or "Destination"
    p = num(d.get("price_cad"))
    s = f"{city} à {int(round(p)):,} $".replace(",", " ") if p is not None else str(city)   # même format que le site : « 1 547 $ » (espace fine insécable)
    r = discount(d)
    if r is not None and r > 0:
        # même honnêteté que la page : « habituel » seulement pour une référence relevée ; prix barré du vendeur ou estimation = dit comme tel
        k = str(d.get("baseline_kind", "")).lower()
        if solid(d):
            s += f" (−{r} % vs habituel)"
        elif k == "marketing":
            s += f" (rabais affiché −{r} %, non vérifié)"
        elif k in ("estimé", "estime"):
            s += f" (−{r} % vs habituel estimé)"
    return s


def link_of(d):
    return f"{SITE}#o-{urllib.parse.quote(str(d['id']), safe='')}"


def desc_of(d, now=None):
    parts = [d.get("title") or ""]
    if d.get("country"):
        parts.append(str(d["country"]))
    if d.get("date_start"):
        parts.append(f"{d['date_start']} → {d.get('date_end') or '?'}")
    nn = num(d.get("nights"))
    if nn:
        parts.append(f"{int(nn) if nn == int(nn) else nn} nuits")     # « 8 nuits », pas « 8.0 nuits » (nombre lu en JSON flottant)
    if d.get("source_name"):
        parts.append(f"Source : {d['source_name']}")
    if d.get("why"):
        parts.append(str(d["why"]))
    v = _dt(d.get("verified_at"))
    if v and (now or datetime.now(timezone.utc)) - v > timedelta(hours=72):     # même mise en garde que la page (plus de 72 h)
        parts.append("Vérifié le %s, il y a plus de 72 h : prix à confirmer avant de réserver" % v.strftime("%Y-%m-%d"))
    return " · ".join(str(p) for p in parts if p)


def build_feed(deals):
    items = []
    for d in rank(deals)[:40]:
        dt = parse_dt(d.get("verified_at")) or parse_dt(d.get("first_seen"))     # sans aucune date : pas de pubDate (jamais l'heure du passage)
        pub = "<pubDate>%s</pubDate>" % format_datetime(dt) if dt else ""
        items.append(
            "<item><title>%s</title><link>%s</link><guid isPermaLink=\"true\">%s</guid>"
            "%s<description>%s</description></item>"
            % (escape(title_of(d)), escape(link_of(d)), escape(link_of(d)), pub, escape(desc_of(d))))
    now = format_datetime(datetime.now(timezone.utc))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
            "<title>Départs Montréal — aubaines</title><link>%s</link>"
            "<description>Meilleures aubaines de voyage au départ de Montréal</description>"
            "<language>fr-CA</language><lastBuildDate>%s</lastBuildDate>%s</channel></rss>\n"
            % (escape(SITE), now, "".join(items)))


def ics_esc(s):
    return (str(s).replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r", "").replace("\n", "\\n"))


def fold(line):
    b, out = line.encode("utf-8"), []
    while len(b) > 74:
        cut = 74
        while (b[cut] & 0xC0) == 0x80:
            cut -= 1
        out.append(b[:cut].decode("utf-8")); b = b[cut:]
        b = b" " + b
    out.append(b.decode("utf-8"))
    return "\r\n".join(out)


def build_ics(deals, now=None):
    dated = []
    today = aujourdhui(now)
    for d in rank(deals):
        try:
            s = date.fromisoformat(str(d.get("date_start"))[:10])
            try:
                e = date.fromisoformat(str(d.get("date_end"))[:10])
            except Exception:
                e = s
            if d.get("dates_kind") == "validité" and s < today:
                s = today                       # fenêtre de validité déjà ouverte : l'événement commence aujourd'hui, pas dans le passé
            if e < s:
                e = s
            dated.append((d, s, e))
        except Exception:
            continue
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Departs Montreal//Aubaines//FR",
             "CALSCALE:GREGORIAN", "X-WR-CALNAME:Départs Montréal"]
    for d, s, e in dated[:20]:
        lines += ["BEGIN:VEVENT", "UID:%s@departs-montreal" % ics_esc(d["id"]),
                  "DTSTAMP:" + stamp,
                  "DTSTART;VALUE=DATE:" + s.strftime("%Y%m%d"),
                  "DTEND;VALUE=DATE:" + (e + timedelta(days=1)).strftime("%Y%m%d"),
                  "SUMMARY:" + ics_esc(title_of(d)),
                  "DESCRIPTION:" + ics_esc(desc_of(d) + "\n" + link_of(d)),
                  "URL:" + link_of(d), "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(l) for l in lines) + "\r\n"


def send_telegram(token, chat, text, opener=urllib.request.urlopen):
    data = urllib.parse.urlencode({"chat_id": chat, "text": text, "parse_mode": "HTML",
                                   "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with opener(req, timeout=20) as r:
        return r.status == 200


def alerts(data_dir, deals, token, chat, sender=send_telegram, now=None):
    if not token or not chat:
        return 0
    path = os.path.join(data_dir, "alerts_sent.json")
    sent = load(path, "ids") if os.path.exists(path) else []
    sentset, n = set(sent), 0
    for d in rank(deals, now):
        if n >= 5:
            break
        if d["id"] in sentset or not is_remarkable(d) or vieille(d, now):    # jamais d'alerte pour un prix de plus de 72 h
            continue
        msg = "<b>%s</b>\n%s\n<a href=\"%s\">Voir l'offre</a>" % (
            escape(title_of(d)), escape(desc_of(d)), escape(link_of(d), {'"': "&quot;"}))
        try:
            ok = sender(token, chat, msg)
        except Exception as ex:
            print("Telegram : échec (%s)" % ex, file=sys.stderr)
            break
        if ok:
            sent.append(d["id"]); sentset.add(d["id"]); n += 1
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"ids": sent[-2000:]}, f, ensure_ascii=False)
    return n


def main():
    data_dir = os.environ.get("DATA_DIR", "./data")
    os.makedirs(data_dir, exist_ok=True)
    deals = collect(data_dir)
    with open(os.path.join(data_dir, "feed.xml"), "w", encoding="utf-8") as f:
        f.write(build_feed(deals))
    with open(os.path.join(data_dir, "calendar.ics"), "w", encoding="utf-8", newline="") as f:
        f.write(build_ics(deals))
    n = alerts(data_dir, deals, os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID"))
    print(f"{len(deals)} offres ; flux et agenda écrits ; {n} alerte(s) envoyée(s)")


if __name__ == "__main__":
    main()
