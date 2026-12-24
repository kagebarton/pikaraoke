import subprocess,os,re,sys,json,concurrent.futures as cf,shutil
R='/home/ken/projects/pikaraoke';W=os.path.dirname(os.path.abspath(__file__))
def g(*a,env=None,ok=(0,),inp=None):
    p=subprocess.run(['git','-C',R,*a],capture_output=True,text=True,env={**os.environ,**(env or {})},input=inp)
    if p.returncode not in ok: raise SystemExit(f'{a}: {p.stderr[:400]}')
    return p
NOTES=re.compile(r'^(plans/|CLAUDE\.md|\.claude/)'); CAT=re.compile(r'^pikaraoke/(translations/|messages\.pot)')
EXC=['plans','CLAUDE.md','.claude','pikaraoke/translations','pikaraoke/messages.pot']
BASE='e7bc348a'
log=[l.split('\t',2) for l in g('log','--reverse','--format=%H%x09%ad%x09%s','--date=short',f'{BASE}..dev').stdout.splitlines()]
H=[x[0] for x in log]; idx={h:i for i,h in enumerate(H)}; subj={x[0]:x[2] for x in log}; date={x[0]:x[1] for x in log}
full=lambda s:next(h for h in H if h.startswith(s))
# grouping
order=[];starts={};single={}
for l in open(W+'/groups.txt'):
    if not l.startswith('@'): continue
    p=l.split();n=p[1];order.append(n)
    for t in p[2:]:
        (starts if t[0]=='>' else single)[full(t[1:])]=n
files={}
cur=None
for b in g('log','--format=%x01%H','--name-only',f'{BASE}..dev').stdout.split('\x01')[1:]:
    l=[x for x in b.split('\n') if x]; files[l[0]]=l[1:]
grp={};cur=None
for h in H:
    if h in starts: cur=starts[h]
    grp[h]='NOTES' if files[h] and all(NOTES.match(f) for f in files[h]) else single.get(h,cur)
# stripped commits, cached
C=W+'/strip.json'; S=json.load(open(C)) if os.path.exists(C) else {}
E={'GIT_AUTHOR_DATE':'2026-01-01T00:00:00Z','GIT_COMMITTER_DATE':'2026-01-01T00:00:00Z'}
def strip(h):
    ix=f'{W}/ix-{h}';e={'GIT_INDEX_FILE':ix,**E}
    g('read-tree',h,env=e); g('rm','-r','-f','-q','--cached','--ignore-unmatch',*EXC,env=e)
    t=g('write-tree',env=e).stdout.strip(); os.remove(ix)
    return h,g('commit-tree',t,'-m','s',env=e).stdout.strip()
todo=[h for h in [g('rev-parse',BASE).stdout.strip()]+H if h not in S]
with cf.ThreadPoolExecutor(6) as ex:
    for h,c in ex.map(strip,todo): S[h]=c
json.dump(S,open(C,'w'))
b=g('rev-parse',BASE).stdout.strip(); parent={h:(H[i-1] if i else b) for i,h in enumerate(H)}
def pick(cur,h):
    p=g('merge-tree','--write-tree','--name-only','--no-messages',f'--merge-base={S[parent[h]]}',cur,S[h],ok=(0,1))
    o=p.stdout.split('\n')
    if p.returncode: return None,[x for x in o[1:] if x]
    return g('commit-tree',o[0],'-p',cur,'-m',h[:8],env=E).stdout.strip(),[]
cur=S[b];pending=[];landed={};why={};final=[]
if __name__=='__main__':
    for n in order:
        todo=sorted(pending+[h for h in H if grp[h]==n],key=idx.get);pending=[]
        for h in todo:
            if S[h] and g('rev-parse',S[h]+'^{tree}').stdout==g('rev-parse',S[parent[h]]+'^{tree}').stdout: landed[h]=n;continue
            c,bad=pick(cur,h)
            if c: cur=c;landed[h]=n
            else: pending.append(h);why.setdefault(h,(n,bad))
        final.append((n,cur))
    print('commits',len(H),'notes',sum(v=='NOTES' for v in grp.values()),'groups',len(order))
    moved=[h for h in H if grp[h]!='NOTES' and landed.get(h)!=grp[h]]
    print('did not land in home group:',len(moved),'never landed:',len(pending))
    for h in moved: print(h[:8],grp[h],'->',landed.get(h,'NEVER'),'|',subj[h][:52],'|',' '.join(x.split('/')[-1] for x in why[h][1][:4]))
    print('DIFF vs dev:',g('diff','--shortstat',cur,S[H[-1]]).stdout or 'none'); print(g('diff','--stat=100',cur,S[H[-1]]).stdout[-1800:])
    json.dump({'landed':landed,'home':grp,'final':final},open(W+'/result.json','w'))
