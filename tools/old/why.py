import json,sys
from collections import Counter
sys.path[:0]=['.','tools']
from pathlib import Path
from lane_agree import pairs,AREA
from score_events import iou
from lanewatch import stats,store
d=store.db();W=Counter();ex=[]
for c in json.loads(Path("labels/held_split.json").read_text())["A"]:
    f=Path(f"labels/events/{c}.json")
    if not f.exists(): continue
    A=json.loads(Path(f"labels/heldout/{c}_0.json").read_text())["lanes"];ln,_=store.lanes_for(c);ln=ln or [];of={A[j]["id"]:ln[i] for i,j in pairs(ln,A,(288,352))}
    by={l["id"]:stats.stands(d,c,l["id"]) for l in ln}
    for k,x in json.loads(f.read_text())["looks"].items():
        r=d.execute("select seconds,status from looks where camera=? and key=?",(c,k)).fetchone()
        if not x.get("usable",True) or r is None or r["status"] not in("ok","poor"): continue
        S=[dict(s) for s in d.execute("select * from stops where camera=? and key=?",(c,k))]
        for l in A:
            if l["type"] in AREA or l["id"] not in of: continue
            g=of[l["id"]]; T=[s for s in x["stands"] if l["id"] in s["lanes"]]
            if not T or stats.union([(a,b) for a,b,_ in by[g["id"]][k]],0,r["seconds"])>=.5*r["seconds"]: continue
            R=[]
            for t in T:
                m=max(S,key=lambda s:iou(json.loads(s["box"]),t["box"]),default=None); v=iou(json.loads(m["box"]),t["box"]) if m else 0
                if v<.4: R.append("no stop logged")
                elif m["lane"]!=g["id"]: R.append("stop in other lane" if m["lane"] else "stop in no lane")
                else: R.append("in this lane but short/other")
            w=min(R,key=["in this lane but short/other","stop in other lane","stop in no lane","no stop logged"].index); W[w]+=1; b=max(T,key=lambda t:(t["box"][2]-t["box"][0]))["box"]; ex.append((w,c,k,l["id"],l["type"],g["id"],[round(q) for q in b]))
print(W)
for e in sorted(ex): print(*e)
print('---- detail')
for w,c,k,l,ty,g,b in sorted(ex):
    if w=="stop in other lane" and c in("00001.06704",): continue
    sec,st=d.execute("select seconds,status from looks where camera=? and key=?",(c,k)).fetchone()
    S=sorted((dict(s) for s in d.execute("select * from stops where camera=? and key=?",(c,k))),key=lambda s:-iou(json.loads(s["box"]),b))
    m=S[0] if S and iou(json.loads(S[0]["box"]),b)>.2 else None
    p=Path(f"data/tracks/{c}/{k}.json");J=json.loads(p.read_text()) if p.exists() else {}
    if (w,c,k)==sorted(ex)[0][:3]: print({a:(type(v).__name__) for a,v in J.items()}, str(J.get('tracks',[{}])[0])[:300])
    print(w,c,k,ty,'eye box',b,round(sec,1),'| stop:',m and (m["type"],m["lane"],round(m["a"],1),round(m["b"],1),m["cover"],m["verdict"],json.loads(m["box"])))
    N=[]
    for t in J.get("tracks",[]):
        B=t["box"];h=max((iou(q,b),j) for j,q in enumerate(B))
        if h[0]>.3: N.append((round(h[0],2),t["type"],round(t["score"],2),t["t0"],t["t1"],t["n"],'still' if t["still"] else '','stops',t["stops"],'move',t["move"],'sz',t["size"]))
    for q in sorted(N,reverse=True)[:3]: print('      track',str(q)[:260])
