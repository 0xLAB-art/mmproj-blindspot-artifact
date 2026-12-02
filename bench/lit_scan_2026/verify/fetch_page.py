import re,html,json,sys,urllib.request,time
def get(u):
    req=urllib.request.Request(u,headers={"User-Agent":"Mozilla/5.0 (X11; Linux x86_64)"})
    return urllib.request.urlopen(req,timeout=40).read().decode('utf-8','ignore')
def clean(s):
    s=re.sub(r'<script.*?</script>','',s,flags=re.S); s=re.sub(r'<style.*?</style>','',s,flags=re.S)
    return html.unescape(re.sub(r'<[^>]+>','\n',s))
urls=json.load(open(sys.argv[1]))
out={}
for name,u in urls.items():
    try:
        t=clean(get(u)); lines=[l.strip() for l in t.split('\n') if l.strip()]
        out[name]={"url":u,"lines":lines[:400]}
        print("OK",name,len(lines),flush=True)
    except Exception as e:
        out[name]={"url":u,"err":str(e)}; print("ERR",name,e,flush=True)
    time.sleep(1.0)
json.dump(out,open(sys.argv[2],"w"))
