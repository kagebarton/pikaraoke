"""Neighbouring lines with the same words that are on screen together, in app-timed songs."""
import re
import copies as c
pinned = {p.name[:-9] for p in (c.LIB / "alignment_debug").glob("*.restored")}
songs = hit = total = 0
for p in (c.LIB / "karaoke").glob("*.ass"):
    if p.stem in pinned or p.stem.endswith(".onsetfix"): continue
    songs += 1; ev = []
    for l in open(p, encoding="utf-8-sig"):
        if l.startswith("Dialogue"):
            f = l.rstrip().split(",", 9)
            a, b = (sum(float(x) * m for x, m in zip(q.split(":"), (3600, 60, 1))) for q in f[1:3])
            ev.append((a, b, re.sub(r"\{[^}]*\}|\W", "", f[9]).lower()))
    ev.sort()
    k = sum(a[2] == b[2] and b[0] < a[1] - 0.05 for a, b in zip(ev, ev[1:]))
    total += k; hit += k > 0
print(f"{total} in {hit} of {songs} songs")
