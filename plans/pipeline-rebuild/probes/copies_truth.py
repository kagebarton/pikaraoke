"""Do copies that disagree point at lines the hand timing changed? App version vs hand master."""
import json,copies as c,numpy as np
from pathlib import Path
H=Path.home()/"pikaraoke-handmade"
for s,n,rows in json.load(open("copies_hand.json")):
    A=c.lines(str(H/"app-versions"/f"{s}.ass")); M=c.lines(str(H/f"{s}.ass"))
    key=lambda ws:tuple(w[0] for w in ws)
    err={}
    for i,w in enumerate(A):
        m=[x[0][1] for x in M if key(x)==key(w)]
        if m: err[i]=min((w[0][1]-t for t in m),key=abs)
    pair={}
    for i,st,d,sc,j,wd,cov in rows:
        if sc>=.6 and wd: pair[(min(i,j),max(i,j))]=abs(wd[0])
    bad=[k for k in pair if pair[k]>.3]; ok=[k for k in pair if pair[k]<=.3]
    w=lambda ks:sum(max(abs(err.get(a,0)),abs(err.get(b,0)))>.25 for a,b in ks)
    inpair={x for k in pair for x in k}; wrong=[i for i in err if abs(err[i])>.25]; hit={x for k in bad for x in k}
    print(s[-11:],"lines",len(A),"in a copy",len(inpair),"| disagree pairs",len(bad),"of which one side really wrong",w(bad),"| agree pairs",len(ok),"with a wrong side",w(ok),"| wrong lines",len(wrong),"in a copy",sum(i in inpair for i in wrong),"caught",sum(i in hit for i in wrong))
