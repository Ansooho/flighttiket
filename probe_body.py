import copy, json, naver_flights_japan as nf
from datetime import date, timedelta
d = date.today() + timedelta(days=30); b = d + timedelta(days=2)
base = nf.build_payload("ICN", "NRT", d, b)
def go(name, payload, ua=None, extra=None):
    s = nf.create_session()
    if ua: s.headers["User-Agent"] = ua
    if extra: s.headers.update(extra)
    try:
        s.get(nf.BOOTSTRAP_URL, timeout=20)
        r = s.post(nf.FLIGHT_API_URL, json=payload, headers={"Referer": nf.build_referer("ICN", "NRT", d, b)}, timeout=40, stream=True)
        body = b""
        for chunk in r.iter_content(2048):
            body += chunk
            if len(body) > 600: break
        print(name, r.status_code, body[:300])
    except Exception as e:
        print(name, "EXC", e)
go("base", base)
p = copy.deepcopy(base); p["isNonstop"] = False; go("nonstop_false", p)
p = copy.deepcopy(base); p["initialRequest"] = True; go("initial_true", p)
p = copy.deepcopy(base); p["tripType"] = "OW"; p["itineraries"] = p["itineraries"][:1]
p["flightFilter"]["filter"]["departureAirports"] = [["ICN"]]; p["flightFilter"]["filter"]["arrivalAirports"] = [[]]; go("oneway", p)
go("ua141", base, ua="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36",
   extra={"Sec-Ch-Ua": '"Google Chrome";v="141", "Not?A_Brand";v="8", "Chromium";v="141"'})
p = copy.deepcopy(base); p.pop("flightFilter"); go("no_filter", p)
print(json.dumps(base)[:600])
