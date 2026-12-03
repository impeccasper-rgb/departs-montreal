import json, os, sys, tempfile, xml.etree.ElementTree as ET
sys.path.insert(0, os.path.dirname(__file__))
import alerts

deals = [
    {"id": "a1", "title": "Vol <Paris> & retour", "destination_city": "Paris", "country": "France",
     "price_cad": 400, "baseline_cad": 900, "baseline_kind": "démontré", "date_start": "2027-03-01",
     "date_end": "2027-03-10", "nights": 9, "verified_at": "2026-12-01T10:00:00Z", "tags": []},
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
    assert ics.startswith("BEGIN:VCALENDAR") and "DTSTART;VALUE=DATE:20270301" in ics
    assert not os.path.exists(os.path.join(d, "alerts_sent.json"))
    calls = []
    n = alerts.alerts(d, alerts.collect(d), "T", "C", sender=lambda *a: calls.append(a) or True)
    assert n == 2 and len(calls) == 2
    assert alerts.alerts(d, alerts.collect(d), "T", "C", sender=lambda *a: calls.append(a) or True) == 0
print("OK")
