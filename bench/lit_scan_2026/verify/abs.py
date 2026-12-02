import re,html,json,sys,urllib.request,time
IDS=sys.argv[1].split(',')
def get(u):
    req=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0 (lit-scan)"})
    return urllib.request.urlopen(req,timeout=40).read().decode('utf-8','ignore')
def meta(s,name):
    m=re.search(r'<meta[^>]+name="'+name+r'"[^>]+content="([^"]*)"',s)
    if not m: m=re.search(r'<meta[^>]+content="([^"]*)"[^>]+name="'+name+r'"',s)
    return html.unescape(m.group(1)) if m else ""
out={}
for i in IDS:
    try:
        s=get(f"https://arxiv.org/abs/{i}")
        ab=re.search(r'<blockquote class="abstract[^"]*">(.*?)</blockquote>',s,re.S)
        abt=html.unescape(re.sub('<[^>]+>',' ',ab.group(1))) if ab else ""
        au=re.findall(r'<meta name="citation_author" content="([^"]*)"',s)
        out[i]={"title":meta(s,"citation_title"),"authors":au[:6],"abstract":" ".join(abt.split()),
                "comment":meta(s,"citation_comment"),"date":meta(s,"citation_date")}
        print(f"\n{i}: {out[i]['title'][:100]}\n  A: {', '.join(au[:3])}\n  C: {out[i]['comment'][:120]}\n  AB: {out[i]['abstract'][:300]}")
    except Exception as e:
        out[i]={"err":str(e)}; print("ERR",i,e)
    time.sleep(2.6)
json.dump(out,open("verify/abs.json","w"),indent=1)
