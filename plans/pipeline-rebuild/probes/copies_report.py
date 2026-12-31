"""Counts by match strength, then the per-song table at 0.6. usage: copies_report.py copies_all.json"""
import json,sys,numpy as np
R=json.load(open(sys.argv[1]))
allr=[(s,)+tuple(r) for s,n,rs in R if n for r in rs]
sc=np.array([r[4] for r in allr]); same=np.array([r[6] is not None for r in allr])
for lo in np.arange(.4,1,.1):
    m=(sc>=lo)&(sc<lo+.1); print(f"{lo:.1f} n={m.sum()} same text within 4s={same[m].mean() if m.any() else 0:.2f}")
for T in (.5,.6,.7,.8):
    pairs={}; blank=set()
    for s,i,st,d,sco,j,wd,cov in allr:
        if sco<T: continue
        if wd:
            k=(s,min(i,j),max(i,j))
            if k not in pairs or sco>pairs[k][0]: pairs[k]=(sco,wd,st,d)
        elif cov<.1: blank.add((s,round((st+d)/2)))
    print(f"T={T}: {len(pairs)} pairs in {len({k[0] for k in pairs})} songs; blank copies {len(blank)} in {len({b[0] for b in blank})}")
    for lim in (.2,.3,.5,1):
        b=[k for k in pairs if abs(pairs[k][1][0])>lim]; w=[k for k in pairs if max(map(abs,pairs[k][1]))>lim]
        print(f"   >{lim}s: line start {len(b)} pairs/{len({k[0] for k in b})} songs; any word {len(w)}/{len({k[0] for k in w})}")

songs = {}
for s, i, st, d, sco, j, wd, cov in allr:
    if sco >= .6 and wd:
        k = (min(i, j), max(i, j))
        if k not in songs.setdefault(s, {}) or sco > songs[s][k][0]: songs[s][k] = (sco, abs(wd[0]), st, st + d)
clock = lambda t: f"{int(t // 60)}:{int(t % 60):02d}"
for s in sorted(songs, key=lambda s: (-sum(v[1] > .3 for v in songs[s].values()), s)):
    v = list(songs[s].values()); w = max(v, key=lambda x: x[1]); a, b = sorted(w[2:])
    print(f"| {s} | {len(v)} | {sum(x[1] > .3 for x in v)} | {sum(x[1] > .5 for x in v)} | {sum(x[1] > 1 for x in v)} | {w[1]:.2f} s, {clock(a)} and {clock(b)} |")
