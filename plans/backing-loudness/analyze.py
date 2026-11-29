import csv, math, os, statistics as st, sys
S = sys.argv[1]
off = {}
for path, o in csv.reader(open(f"{S}/offsets.tsv"), delimiter="\t"):
    off[os.path.splitext(os.path.basename(path))[0]] = float(o) if o else None
rows = []
for r in csv.reader(open(f"{S}/loudness.tsv"), delimiter="\t"):
    name, full, mix, nv, vo = r[0], *map(float, r[1:])
    rows.append((name, full, mix, nv, vo, off.get(name)))
T = -24.0
def spread(label, vals):
    vals = sorted(vals)
    p10, p90 = vals[len(vals)//10], vals[len(vals)*9//10]
    print(f"{label:48s} min {vals[0]:6.1f}  p10 {p10:6.1f}  median {st.median(vals):6.1f}  p90 {p90:6.1f}  max {vals[-1]:6.1f}  (p10-p90 {p90-p10:4.1f} dB, sd {st.pstdev(vals):.1f})")
print("n =", len(rows), " with stored offset:", sum(r[5] is not None for r in rows))
spread("full mix as downloaded", [r[1] for r in rows])
spread("TODAY: stem remix @50% + stored offset", [r[2] + (r[5] or 0) for r in rows])
spread("A: correct gain from full-mix measure", [r[2] + T - r[1] for r in rows])
# power-sum prediction of remix loudness from separate stem measures
def pred(nv, vo, g):
    return 10*math.log10(10**(nv/10) + g*g*10**(vo/10))
err = [pred(r[3], r[4], 0.5) - r[2] for r in rows]
spread("  (power-sum prediction error vs measured mix)", err)
spread("B: gain from predicted remix @ singer's level", [r[2] + T - pred(r[3], r[4], 0.5) for r in rows])
spread("C: gain from backing stem only", [r[2] + T - r[3] for r in rows])
spread("how much quieter remix@50% is than full mix", [r[2] - r[1] for r in rows])
spread("vocal minus backing loudness", [r[4] - r[3] for r in rows])
# correlation: vocal dominance vs remix drop
xs=[r[4]-r[3] for r in rows]; ys=[r[2]-r[1] for r in rows]
mx,my=st.mean(xs),st.mean(ys)
c=sum((a-mx)*(b-my) for a,b in zip(xs,ys))/math.sqrt(sum((a-mx)**2 for a in xs)*sum((b-my)**2 for b in ys))
print(f"correlation vocal-dominance vs remix drop: {c:.2f}")
print("\nloudest 5 as played today:")
for r in sorted(rows, key=lambda r: -(r[2]+(r[5] or 0)))[:5]: print(f"  {r[2]+(r[5] or 0):6.1f}  {r[0][:60]}")
print("quietest 5 as played today:")
for r in sorted(rows, key=lambda r: (r[2]+(r[5] or 0)))[:5]: print(f"  {r[2]+(r[5] or 0):6.1f}  {r[0][:60]}")
