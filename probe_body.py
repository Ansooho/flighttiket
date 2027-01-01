import re, naver_flights_japan as nf
s = nf.create_session()
h = s.get(nf.BOOTSTRAP_URL, timeout=20).text
srcs = re.findall(r'src="([^"]+\.js)"', h)
print("scripts", len(srcs))
seen = set()
for u in srcs:
    if u.startswith("/"): u = "https://flight.naver.com" + u
    try:
        t = s.get(u, timeout=20).text
    except Exception:
        continue
    for m in re.finditer(r'international/[A-Za-z/]{3,40}', t):
        seen.add(m.group(0))
    for m in re.finditer(r'.{0,120}searchFlights.{0,200}', t):
        print("CTX", m.group(0)[:320]); break
print(sorted(seen)[:50])
