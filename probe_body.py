import naver_flights_japan as nf
from datetime import date, timedelta
s = nf.create_session()
try:
    r0 = s.get(nf.BOOTSTRAP_URL, timeout=20); print("bootstrap", r0.status_code, len(r0.text))
except Exception as e:
    print("bootstrap fail", e)
for days in (30, 90):
    d = date.today() + timedelta(days=days); b = d + timedelta(days=2)
    p = nf.build_payload("ICN", "NRT", d, b)
    r = s.post(nf.FLIGHT_API_URL, json=p, headers={"Referer": nf.build_referer("ICN", "NRT", d, b)}, timeout=30)
    print(days, r.status_code, r.headers.get("content-type"), r.text[:400].replace("\n", " "))
print("payload keys", list(p.keys()))
