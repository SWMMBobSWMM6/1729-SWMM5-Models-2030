import os, sys, csv, re
root = sys.argv[1]
FORBID = ['STORAGE','DIVIDERS','PUMPS','ORIFICES','WEIRS','OUTLETS']
OK_SHAPES = {'CIRCULAR','RECT_CLOSED'}
rows = []
for dp, dn, fn in os.walk(root):
    if '.git' in dp: continue
    for f in fn:
        if not f.lower().endswith('.inp'): continue
        p = os.path.join(dp, f)
        try: txt = open(p, encoding='latin-1').read()
        except Exception: continue
        sec = None; counts = {}; opts = {}; shapes = {}
        for line in txt.splitlines():
            s = line.split(';',1)[0].strip()
            if not s: continue
            if s.startswith('['):
                sec = s.strip('[]').strip().upper(); counts.setdefault(sec,0); continue
            if sec is None: continue
            counts[sec] = counts.get(sec,0)+1
            t = s.split()
            if sec == 'OPTIONS' and len(t)>=2: opts[t[0].upper()] = t[1].upper()
            if sec == 'XSECTIONS' and len(t)>=2:
                shapes[t[1].upper()] = shapes.get(t[1].upper(),0)+1
        nj, no, nc = counts.get('JUNCTIONS',0), counts.get('OUTFALLS',0), counts.get('CONDUITS',0)
        if nc == 0 or no == 0: continue
        forb = [k for k in FORBID if counts.get(k,0)>0]
        badshape = [k for k in shapes if k not in OK_SHAPES]
        route = opts.get('FLOW_ROUTING','KINWAVE')
        sur = opts.get('SURCHARGE_METHOD','EXTRAN')
        rows.append(dict(path=os.path.relpath(p,root), routing=route, surcharge=sur,
            junctions=nj, outfalls=no, conduits=nc,
            shapes='/'.join(f'{k}:{v}' for k,v in sorted(shapes.items())),
            forbidden='/'.join(forb), badshapes='/'.join(badshape),
            qualifies = (not forb and not badshape and sur in ('EXTRAN','SLOT'))))
with open(sys.argv[2],'w',newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
q = [r for r in rows if r['qualifies']]
dw = [r for r in q if r['routing']=='DYNWAVE']
print('scanned networks', len(rows), 'qualify', len(q), 'of which DYNWAVE', len(dw))
from collections import Counter
print(Counter(r['routing'] for r in q))
print(Counter(r['path'].split('/')[0] for r in dw).most_common(40))
