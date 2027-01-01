"""Why the held-note move (c8a0f5ed) left these early first words. Prints times only. CPU, under a minute.

Key: part of the file name; value: {start in the app's version: start in the hand version}.
"""
import json, sys
from multiprocessing import Pool
from pathlib import Path
import copies as c
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from pikaraoke.lib import held_note_onsets as HN, onset_snap as O
H = Path.home() / "pikaraoke-handmade"
LINES = {
    "C5RrNaCfUXE": {21.38: 23.53}, "qGDF_QcsKVI": {21.63: 23.76}, "One Song Glory": {86.83: 89.07}, "6Whgn_iE5uc": {117.87: 119.89},
    "Out Tonight": {190.46: 192.63, 231.64: 233.08}, "GG7fLOmlhYg": {73.94: 76.24}, "LjhCEhWiKXk": {179.37: 182.02},
    "6M6samPEMpM": {160.08: 162.22, 227.63: 228.85}, "Foux du Fafa": {36.26: 37.80}, "3JWTaaS7LdU": {77.08: 78.57}, "Shiksa Goddess": {163.71: 165.72},
    "zqVejtQ2qCk": {163.23: 164.62}, "pj6FCKm8dhM": {38.44: 40.05}, "IyO-vdsgq1s": {113.05: 114.55}, "TSVHoHyErBQ": {259.62: 261.22},
    "Mzybwwf2HoQ": {96.25: 97.62}, "SXKlJuO07eM": {122.25: 123.44}, "GQMlWwIXg3M": {28.91: 30.17},
    "uuZE_IRwLNI": {127.73: None}, "Ug88HO2mg44": {52.11: None}, "ru0K8uYEZWw": {245.59: None},  # None: read off the hand version
}
def near(L, t): return min(range(len(L)), key=lambda i: abs(L[i][0][1] - t))
def check(key):
    p = next(p for p in (H / "app-versions").glob("*.ass") if key in p.name); b = json.load(open(c.LIB / "alignment_debug" / f"{p.stem}.json"))
    L = c.lines(str(p)); D = [{"words": [dict(zip(("word", "start", "end"), w)) for w in l]} for l in L]
    M = HN.heard_first_words(D, [dict(zip(("word", "start", "end"), w)) for l in c.lines(str(H / p.name)) for w in l]); heard = HN.heard_first_words(D, b["transcribe_words"])
    env = O.envelope_db(O.decode_samples(c.LIB / "vocal" / f"{p.stem}---vocal.m4a")); guessed = b["joint_stats"]["repace"]["guessed_word_line_ids"]; out = []
    for s, hand in LINES[key].items():
        i = near(L, s); w, pv = D[i]["words"], D[i - 1]["words"]; s = w[0]["start"]; h = heard.get(i); hand = hand or M.get(i); w2 = w[1]["start"] if len(w) > 1 else None
        why = ("one word" if w2 is None else "word 2 guessed" if i in guessed and key == "uuZE_IRwLNI" else
               "after a pause" if not O._starts_on_previous(env, pv, s, runs_on=True) else
               "heard too near word 2" if h is not None and h > w2 - HN.WORD2_MARGIN_S else
               "heard too far before word 2" if h is not None and w2 - h > HN.HEARD_REACH_S else "rule would move it")
        out.append(f"{p.stem[:44]:44s} app {s:7.2f} hand {hand or 0:7.2f} heard {h or 0:7.2f} word 2 {w2 or 0:7.2f} prev end {pv[-1]['end']:7.2f}  {why}")
    return out
if __name__ == "__main__":
    with Pool(4) as pool: print("\n".join(x for r in pool.map(check, LINES) for x in r))
