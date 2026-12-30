import json,glob
for p in sorted(glob.glob('H*.json')):
 if 'failure' in p:continue
 d=json.load(open(p));s=d['snapshot']
 if s:print(p,d['starts'],s['peak'],s['releases'],s['reserved']);continue
 if d['reason']:continue
 def rss(a):return round(sum(t[0] for t in a.values())/1048576,2)
 a=d['before'];b=d['post']
 print(p,d['version'],d['elapsed'],rss(a),max(map(rss,d['during']+[b])),rss(b),rss(d['closed']),round(sum(b[k][1]-a[k][1] for k in b.keys()&a.keys()),3),len(b),len(a),d['headers'].split('Content-Encoding')[-1][:100])
