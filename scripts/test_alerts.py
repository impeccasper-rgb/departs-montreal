import json, os, sys, tempfile, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(__file__))
import alerts

deals = [
    {"id": "a1", "title": "Vol <Paris> & retour", "destination_city": "Paris", "country": "France",
     "price_cad": 400, "baseline_cad": 900, "baseline_kind": "démontré", "date_start": "2099-03-01",
     "date_end": "2099-03-10", "nights": 9, "verified_at": "2026-12-01T10:00:00Z", "tags": []},
    {"id": "b2", "destination_city": "Lisbonne", "price_cad": 300, "baseline_cad": 320,
     "baseline_kind": "estimé", "tags": ["error-fare"], "verified_at": "2026-12-02T10:00:00Z"},
]
with tempfile.TemporaryDirectory() as d:
    json.dump({"deals": deals[:1]}, open(os.path.join(d, "auto.json"), "w"))
    json.dump({"deals": deals[1:]}, open(os.path.join(d, "public.json"), "w"))
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID"):
        os.environ.pop(k, None)
    os.environ["DATA_DIR"] = d
    alerts.main()
    root = ET.parse(os.path.join(d, "feed.xml")).getroot()
    assert len(root.findall("./channel/item")) == 2
    ics = open(os.path.join(d, "calendar.ics"), encoding="utf-8").read()
    assert ics.startswith("BEGIN:VCALENDAR") and "DTSTART;VALUE=DATE:20990301" in ics
    assert not os.path.exists(os.path.join(d, "alerts_sent.json"))
    calls = []
    n = alerts.alerts(d, alerts.collect(d), "T", "C", sender=lambda *a: calls.append(a) or True)
    assert n == 2 and len(calls) == 2
    assert alerts.alerts(d, alerts.collect(d), "T", "C", sender=lambda *a: calls.append(a) or True) == 0
# offres périmées : ni flux, ni agenda, ni alerte (même règle que la page) ; vieux prix : mise en garde
from datetime import datetime, timezone
NOW = datetime(2026, 12, 9, 13, 0, tzinfo=timezone.utc)
base = {"price_cad": 300, "baseline_cad": 900, "baseline_kind": "démontré", "tags": [], "verified_at": "2026-12-08T10:00:00Z"}
cas = {
    "ok": dict(base, id="ok", date_start="2027-01-10", date_end="2027-01-17"),
    "depart_passe": dict(base, id="p1", date_start="2026-12-04", date_end="2026-12-11", dates_kind="itinéraire"),
    "fin_passee": dict(base, id="p2", date_start="2026-11-20", date_end="2026-12-08"),
    "sans_fin_passe": dict(base, id="p3", date_start="2026-12-08"),
    "expire": dict(base, id="p4", expires_at="2026-12-09T08:00:00Z"),
    "disparu": dict(base, id="p5", life="disparu"),
    "live_8j": dict(base, id="p6", confidence_tier="metamoteur-live", verified_at="2026-12-01T10:00:00Z"),
    "marche_8j": dict(base, id="p7", confidence_tier="marche", verified_at="2026-12-01T10:00:00Z"),
    "marche_3j": dict(base, id="p8", confidence_tier="marche", verified_at="2026-12-06T10:00:00Z", date_start="2027-02-01", date_end="2027-02-08"),
    "validite_commencee": dict(base, id="p9", date_start="2026-12-01", date_end="2027-03-31", dates_kind="validité"),
}
gardes = {k for k, v in cas.items() if alerts.actuelle(v, NOW)}
assert gardes == {"ok", "marche_3j", "validite_commencee"}, gardes
assert alerts.actuelle(dict(base, id="x", date_start="2026-12-09", date_end="2026-12-16", dates_kind="itinéraire"), NOW)   # part aujourd'hui
assert "8 nuits" in alerts.desc_of(dict(cas["ok"], nights=8.0), NOW) and "8.0" not in alerts.desc_of(dict(cas["ok"], nights=8.0), NOW)   # pas de « 8.0 nuits »
assert alerts.title_of(dict(cas["ok"], destination_city="Phuket", price_cad=1547, baseline_cad=None)).startswith("Phuket à 1 547 $")   # espace des milliers comme le site
assert alerts.title_of(dict(cas["ok"], destination_city="Lima", price_cad=621.4, baseline_cad=None)).startswith("Lima à 621 $")
assert "plus de 72 h" not in alerts.desc_of(cas["ok"], NOW)
assert "prix à confirmer" in alerts.desc_of(dict(cas["ok"], verified_at="2026-12-03T10:00:00Z"), NOW)
with tempfile.TemporaryDirectory() as d:
    json.dump({"deals": [cas["ok"], cas["depart_passe"], cas["live_8j"]]}, open(os.path.join(d, "auto.json"), "w"))
    assert [x["id"] for x in alerts.collect(d, NOW)] == ["ok"]
# agenda : une fenêtre de validité déjà ouverte commence aujourd'hui (pas le 1er déc.) ; un itinéraire garde ses dates
ics = alerts.build_ics([cas["validite_commencee"], cas["ok"]], NOW)
assert "DTSTART;VALUE=DATE:20261209" in ics and "DTSTART;VALUE=DATE:20261201" not in ics and "DTEND;VALUE=DATE:20270401" in ics
assert "DTSTART;VALUE=DATE:20270110" in ics
# flux : sans date de lecture ni première date, pas de pubDate ; avec first_seen, c'est elle qui sert
sans = dict(cas["ok"], id="s1"); sans.pop("verified_at")
assert "<pubDate>" not in alerts.build_feed([sans])
assert "<pubDate>Tue, 08 Dec 2026" in alerts.build_feed([dict(sans, first_seen="2026-12-08T09:00:00Z")])
assert "<pubDate>Tue, 08 Dec 2026" in alerts.build_feed([cas["ok"]])
# « vs habituel » seulement pour une référence relevée ; prix barré du vendeur ou estimation dits comme tels (comme la page) ; autre référence : aucun rabais écrit
t_sol = alerts.title_of(dict(cas["ok"], baseline_kind="historique"))
assert t_sol.endswith("(−67 % vs habituel)"), t_sol
t_mk = alerts.title_of(dict(cas["ok"], baseline_kind="marketing"))
assert "rabais affiché −67 %, non vérifié" in t_mk and "habituel" not in t_mk, t_mk
t_es = alerts.title_of(dict(cas["ok"], baseline_kind="estimé"))
assert t_es.endswith("vs habituel estimé)"), t_es
for k in ("inconnu", "modèle", "", None):
    assert "%" not in alerts.title_of(dict(cas["ok"], baseline_kind=k)), k
# classement : une référence solide passe avant un rabais non vérifié, même plus gros
r_ = alerts.rank([dict(cas["ok"], id="mk", baseline_kind="marketing", baseline_cad=2000),
                  dict(cas["ok"], id="so", baseline_kind="historique", baseline_cad=380),
                  dict(cas["ok"], id="ds", baseline_kind="démontré", baseline_cad=1500)])
assert [x["id"] for x in r_] == ["ds", "so", "mk"], [x["id"] for x in r_]
print("OK")

# prix de plus de 72 h (verified_at du 3 déc., relu le 10 déc.) : après les prix frais dans le flux, jamais d'alerte Telegram
from datetime import timedelta
N10 = datetime(2026, 12, 10, 15, 0, tzinfo=timezone.utc)
vx = dict(cas["ok"], id="vx", confidence_tier="metamoteur-live", verified_at="2026-12-03T18:23:00Z", baseline_kind="historique", baseline_cad=2000, price_cad=300)
fr = dict(cas["ok"], id="fr", confidence_tier="metamoteur-live", verified_at="2026-12-10T10:00:00Z", baseline_kind="historique", baseline_cad=380, price_cad=339)
assert alerts.vieille(vx, N10) and not alerts.vieille(fr, N10) and not alerts.vieille(dict(vx, confidence_tier="publicateur"), N10)
assert [x["id"] for x in alerts.rank([vx, fr], N10)] == ["fr", "vx"]
with tempfile.TemporaryDirectory() as d2:
    sent = []
    n2 = alerts.alerts(d2, [vx, dict(fr, tags=["error-fare"])], "T", "C", sender=lambda *a: sent.append(a) or True, now=N10)
    assert n2 == 1 and "339" in sent[0][2] and "300" not in sent[0][2], sent
print("OK")

# pistes de la veille tierce (« publicateur ») : 8 jours = hors du flux, de l'agenda et des alertes ; 2 jours = reste ; autres paliers inchangés
pv = dict(cas["ok"], id="pv", confidence_tier="publicateur", status="piste")
assert not alerts.actuelle(dict(pv, verified_at="2026-12-02T10:00:00Z"), N10)
assert alerts.actuelle(dict(pv, verified_at="2026-12-08T10:00:00Z"), N10)
assert not alerts.actuelle(dict(pv, verified_at=None, first_seen="2026-12-02T10:00:00Z"), N10)
assert alerts.actuelle(dict(pv, confidence_tier="vendeur", verified_at="2026-12-02T10:00:00Z"), N10)
with tempfile.TemporaryDirectory() as d3:
    json.dump({"deals": [dict(pv, verified_at="2026-12-02T10:00:00Z"), dict(pv, id="pv2", verified_at="2026-12-08T10:00:00Z")]}, open(os.path.join(d3, "public.json"), "w"))
    assert [q["id"] for q in alerts.collect(d3, N10)] == ["pv2"]
print("OK")
