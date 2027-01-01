"""Words the hand timing moved, and whether the transcriber had them right. Prints counts only, never words.

App version vs hand master vs the bundle's transcribe_words, for the 72 songs re-timed on
2026-12-30/31 ("run") and the six hand-timed songs Ken passed ("passed"). CPU only, a few seconds.
"""
import json, re, sys
from pathlib import Path
import numpy as np
import copies as c
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from pikaraoke.lib.held_note_onsets import heard_first_words
H = Path.home() / "pikaraoke-handmade"
NOT_RUN = ("-7jWt3JvJto", "tt2k8PGm-TI", "kQDw88hEr2c", "vGfJeW_CcFY", "D_dOXTpwV5s", "A Miracle Would", "Nobody Needs",  # text only
           "tLVK83HWNAk", "8nNujr378EA", "NSYNC - Paradise")  # other sessions
EARLIER = ("Will I", "Orq_75kFi8I", "3gOHvDP_vCs", "TZ0pXUb5jVU")  # other sessions, passed
PASSED = EARLIER + ("uuZE_IRwLNI", "fPgf2meEX1w")
def flat(p):
    return sorted(({"word": w, "start": a, "end": b, "first": k == 0} for l in c.lines(str(p)) for k, (w, a, b) in enumerate(l)), key=lambda w: w["start"])
def match(ws, ref):  # each word's start in ref, paired in song order
    return heard_first_words([{"words": [w]} for w in ws], ref)
def rows(stem):
    A, M = flat(H / "app-versions" / f"{stem}.ass"), flat(H / f"{stem}.ass")
    T = json.load(open(c.LIB / "alignment_debug" / f"{stem}.json")).get("transcribe_words") or []
    hand, heard = match(A, M), match(M, T); at = {}
    for j, w in enumerate(M): at.setdefault(w["start"], j)
    for i, w in enumerate(A):
        if i in hand:
            t = hand[i]; j = at[t]; p = M[j - 1] if j else None
            yield w["first"], w["start"], t, heard.get(j), bool(p and p["end"] - p["start"] >= 1 and t - p["end"] < 0.5)
def report(name, R):
    R = [list(r) for r in R]; allr = [x for r in R for x in r]; mv = [x for x in allr if abs(x[2] - x[1]) >= .3]
    late = [sum(x[0] and x[2] - x[1] >= .5 for x in r) for r in R]; early = [sum(x[0] and x[1] - x[2] >= .5 for x in r) for r in R]
    print(f"{name}: {len(R)} songs, {len(allr)} words paired, {len(mv)} moved 0.3 s or more")
    print(f"  line's first word moved 0.5 s or more: later {sum(late)} in {sum(n > 0 for n in late)} songs, earlier {sum(early)} in {sum(n > 0 for n in early)}")
    for lab, S in (("all moved", mv), ("after a note of 1 s or more", [x for x in mv if x[4]]), ("the rest", [x for x in mv if not x[4]])):
        h = [x for x in S if x[3] is not None]; e = np.array([x[3] - x[2] for x in h]); a = np.array([abs(x[1] - x[2]) for x in h])
        if len(h): print(f"  {lab}: {len(S)}, heard {len(h)}; within 0.2 s {np.mean(abs(e) <= .2):.0%}, 0.3 s {np.mean(abs(e) <= .3):.0%}; 0.5 s or more early {np.mean(e <= -.5):.0%}, late {np.mean(e >= .5):.0%}; nearer than the app {np.mean(abs(e) < a):.0%}; median {np.median(e):+.2f} s")
if __name__ == "__main__":
    stems = [p.stem for p in sorted(H.glob("*.ass")) if not re.search(r"[\u3040-\u9fff]", p.stem)]  # the run left these out
    stems = [s for s in stems if (H / "app-versions" / f"{s}.ass").exists() and (c.LIB / "alignment_debug" / f"{s}.json").exists() and not any(k in s for k in NOT_RUN)]
    data = {s: list(rows(s)) for s in stems}
    report("run", [r for s, r in data.items() if not any(k in s for k in EARLIER)])
    report("passed", [r for s, r in data.items() if any(k in s for k in PASSED)])
    report("passed, from the run", [r for s, r in data.items() if any(k in s for k in PASSED[len(EARLIER):])])
