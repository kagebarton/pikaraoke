"""Read-only probe: lines whose vocal is the same recording twice, and whether the .ass times them alike.

copies.py all    app-timed (unpinned) library songs, random order, stops after 150 s
copies.py hand   the app's versions of SexyBack and Bloodstream, for copies_truth.py

Writes copies_<mode>.json in the current folder. CPU only. Set OMP_NUM_THREADS=1.
Row: line, start, shift to the copy, match, other line, per-word difference (None: no line with
the same words within 4 s), share of the copy covered by some line.
"""
import re,subprocess,sys,json,unicodedata
from pathlib import Path
from multiprocessing import Pool
import time, numpy as np, scipy.signal as ss, scipy.fft as sf
SR=4000; LIB=Path.home()/"pikaraoke-songs"
def lines(p):
    out=[]
    for l in open(p,encoding="utf-8-sig"):
        if not l.startswith("Dialogue"): continue
        f=l.rstrip("\r\n").split(",",9); h,m,s=f[1].split(":"); t=int(h)*3600+int(m)*60+float(s); ws=[]
        for k,n,w in re.findall(r"\{\\(kf?|ko)(\d+)\}([^{]*)",f[9]):
            d=int(n)/100
            if k!="k" and w.strip(): ws.append((re.sub(r"[^\w']","",unicodedata.normalize("NFKC",w).lower()),t,t+d))
            t+=d
        if ws: out.append(ws)
    return sorted(out,key=lambda w:w[0][1])
def load(stem):
    r=subprocess.run(["ffmpeg","-v","error","-i",str(LIB/"vocal"/f"{stem}---vocal.m4a"),"-ac","1","-ar",str(SR),"-f","f32le","-"],capture_output=True)
    x=np.frombuffer(r.stdout,"float32"); return ss.sosfilt(ss.butter(4,120,"high",fs=SR,output="sos"),x).astype("float32")
def ncc(F,N,m,cs,seg):
    n=len(seg); c=sf.irfft(F*np.conj(sf.rfft(seg,N)),N)[:m-n+1]; e=(cs[n:]-cs[:-n]).astype("float32"); q=float(np.sum(seg**2))
    return c/np.sqrt(np.maximum(e,q*0.02)*q+1e-12)
def run(a):
    stem,ass=a
    try:
        L=lines(ass); x=load(stem)
        if len(x)<SR*20: return stem,None,"short"
        cs=np.concatenate([[0],np.cumsum(x.astype("float64")**2)]); rows=[]; N=sf.next_fast_len(len(x)+SR*9,real=True); F=sf.rfft(x,N); keys=[[w[0] for w in ws] for ws in L]
        for i,ws in enumerate(L):
            s,e=ws[0][1],ws[-1][2]
            if len(ws)<3 or e-s<1.2: continue
            a0=max(0,int((s-.1)*SR)); seg=x[a0:int(min(e+.1,s+8)*SR)]
            if len(seg)<SR or np.sqrt(np.mean(seg**2))<1e-3: continue
            r=ncc(F,N,len(x),cs,seg); txt=[w[0] for w in ws]
            pk,_=ss.find_peaks(r,height=.4,distance=int(.4*SR));
            for p in pk:
                d=(p-a0)/SR
                if abs(d)<1: continue
                cand=[(abs(w[0][1]-(s+d)),j) for j,w in enumerate(L) if j!=i and keys[j]==txt]
                near=min(cand) if cand else (99,-1)
                cover=max([min(e+d,w[-1][2])-max(s+d,w[0][1]) for j,w in enumerate(L)]+[0])/(e-s)
                wd=None
                if near[0]<4: wd=[round(b[1]-(a_[1]+d),3) for a_,b in zip(ws,L[near[1]])]
                rows.append((i,round(s,2),round(d,3),round(float(r[p]),3),near[1],None if near[0]>=4 else wd,round(cover,2)))
        return stem,len(L),rows
    except Exception as ex: return stem,None,repr(ex)
if __name__=="__main__":
    pinned={p.name[:-9] for p in (LIB/"alignment_debug").glob("*.restored")}
    if sys.argv[1]=="hand": jobs=[(p.stem,str(p)) for p in (Path.home()/"pikaraoke-handmade/app-versions").glob("*.ass") if "3gOHvDP" in p.name or "Orq_75" in p.name]
    else: jobs=[(p.stem,str(p)) for p in sorted((LIB/"karaoke").glob("*.ass")) if p.stem not in pinned and (LIB/"vocal"/f"{p.stem}---vocal.m4a").exists()]
    import random; random.Random(1).shuffle(jobs); t=time.time(); res=[]
    with Pool(8) as P:
        for r in P.imap_unordered(run,jobs):
            res.append(r)
            if time.time()-t>150: print("STOPPED EARLY"); P.terminate(); break
    json.dump(res,Path(f"copies_{sys.argv[1]}.json").open("w"),ensure_ascii=False)
    print(len(res),"of",len(jobs),"songs",round(time.time()-t),"s; errors",[r for r in res if isinstance(r[2],str)])
