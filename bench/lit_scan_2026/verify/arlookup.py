import json,time,urllib.parse,urllib.request,xml.etree.ElementTree as ET,re,sys
NS={"a":"http://www.w3.org/2005/Atom","x":"http://arxiv.org/schemas/atom"}
def q(title):
    t=re.sub(r'[^A-Za-z0-9 ]',' ',title).strip()
    # use first 12 words to avoid over-constraining
    words=t.split()[:14]
    phrase=' '.join(words)
    p={"search_query":f'ti:"{phrase}"',"max_results":3}
    req=urllib.request.Request("https://export.arxiv.org/api/query?"+urllib.parse.urlencode(p),headers={"User-Agent":"lit-scan/1.0"})
    b=urllib.request.urlopen(req,timeout=45).read()
    r=ET.fromstring(b); out=[]
    for e in r.findall("a:entry",NS):
        out.append({"id":e.findtext("a:id","",NS).split('/abs/')[-1],
          "title":" ".join(e.findtext("a:title","",NS).split()),
          "authors":[a.findtext("a:name","",NS) for a in e.findall("a:author",NS)],
          "comments":e.findtext("x:comment","",NS)})
    return out
cands=json.load(open(sys.argv[1]))
out=[]
for title,venue,claim in cands:
    try:
        hits=q(title)
    except Exception as ex:
        hits=[]; print("ERR",title[:50],ex,flush=True)
    best=None
    if hits:
        def norm(s): return re.sub(r'[^a-z0-9]','',s.lower())
        for h in hits:
            if norm(h['title'])[:60]==norm(title)[:60] or norm(title)[:40] in norm(h['title']):
                best=h; break
        if best is None: best=hits[0]
    out.append({"title":title,"venue":venue,"claim":claim,"match":best,"other":hits[:2]})
    print(f"{'OK ' if best else 'MISS'} {venue:7s} {title[:70]:70s} -> {(best or {}).get('id','')}",flush=True)
    time.sleep(3.1)
json.dump(out,open(sys.argv[2],"w"),indent=1)
