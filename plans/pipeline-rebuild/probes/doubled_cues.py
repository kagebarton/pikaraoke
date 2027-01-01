"""Two-line caption cues, each line with a dialogue dash, both with the same words: how many copies the hand version shows."""
import re, srt
import copies as c
from pathlib import Path
H = Path.home() / "pikaraoke-handmade"
norm = lambda s: re.sub(r"[^\w ]", "", re.sub(r"<[^>]+>", "", s).lower()).split()
def shown(L, ph, a, b):
    w = [y for l in L for x, s, _ in l if a - 1.5 <= s <= b + 1.5 for y in norm(x)]; n = i = 0
    while i <= len(w) - len(ph):
        hit = w[i : i + len(ph)] == ph; n += hit; i += len(ph) if hit else 1
    return n
for p in sorted((c.LIB / "subtitles").glob("*.srt")):
    hits = []
    for q in srt.parse(p.read_text(encoding="utf-8-sig", errors="replace"), ignore_errors=True):
        L = [l for l in q.content.splitlines() if l.strip()]
        if len(L) == 2 and all(re.match(r"\s*(<[^>]+>|[*♪\s])*-", l) for l in L) and norm(L[0]) and norm(L[0]) == norm(L[1]):
            hits.append((norm(L[0]), q.start.total_seconds(), q.end.total_seconds()))
    m = H / f"{p.stem}.ass"
    if hits: print(p.stem, len(hits), "cues; copies in the hand version:", [shown(c.lines(str(m)), *h) for h in hits] if m.exists() else "none", "; at", [round(h[1]) for h in hits])
