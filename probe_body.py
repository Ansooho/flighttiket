import re, naver_flights_japan as nf
s = nf.create_session()
h = s.get(nf.BOOTSTRAP_URL, timeout=20).text
srcs = re.findall(r'<script[^>]+src="([^"]+\.js)"', h)
print("scripts", len(srcs))
hits = set()
for u in srcs[:40]:
    if u.startswith("/"): u = "https://flight.naver.com" + u
    try:
        t = s.get(u, timeout=20).text
    except Exception as e:
        continue
    for m in re.findall(r'["\'`](/?[a-zA-Z/_-]*search[A-Za-z]*Flights?[A-Za-z/_-]*)["\'`]', t):
        hits.add(m)
    for m in re.findall(r'flight-api[a-z.]*naver\.com[^"\'`]{0,60}', t):
        hits.add(m)
print(sorted(hits)[:40])
