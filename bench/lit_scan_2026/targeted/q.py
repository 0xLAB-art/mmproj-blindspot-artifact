import json, sys, time, urllib.parse, urllib.request, xml.etree.ElementTree as ET
NS={"a":"http://www.w3.org/2005/Atom","x":"http://arxiv.org/schemas/atom"}
BASE="https://export.arxiv.org/api/query?"
def fetch(q, n=60):
    p={"search_query":q,"start":0,"max_results":n,"sortBy":"relevance"}
    req=urllib.request.Request(BASE+urllib.parse.urlencode(p),headers={"User-Agent":"lit-scan/1.0"})
    return urllib.request.urlopen(req,timeout=60).read()
def parse(b):
    r=ET.fromstring(b); out=[]
    for e in r.findall("a:entry",NS):
        out.append({"id":e.findtext("a:id","",NS),"title":" ".join(e.findtext("a:title","",NS).split()),
        "published":e.findtext("a:published","",NS)[:10],"updated":e.findtext("a:updated","",NS)[:10],
        "authors":[a.findtext("a:name","",NS) for a in e.findall("a:author",NS)],
        "comments":e.findtext("x:comment","",NS),
        "abstract":" ".join(e.findtext("a:summary","",NS).split())})
    return out
qs=json.load(open(sys.argv[1]))
res={}
for name,q in qs.items():
    try:
        res[name]=parse(fetch(q)); print(f"{name}: {len(res[name])}",flush=True)
    except Exception as ex: print(f"{name}: ERR {ex}",flush=True)
    time.sleep(3.1)
json.dump(res,open(sys.argv[2],"w"))
