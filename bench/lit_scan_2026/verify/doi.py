import json,time,urllib.parse,urllib.request,sys
T=["QuEST: Quantization-Conditioned Efficient Stealthy Trojan",
"Tokens in Disarray: A Unified Adversarial Attack Against Multi-Layered Safeguards in LLMs and VLMs",
"Enhancing Targeted Adversarial Attacks on Large Vision-Language Models via Intermediate Projector",
"Rotated Robustness: A Training-Free Defense against Bit-Flip Attacks on Large Language Models",
"MEASER: Malware Embedding Attacks on Open-source LLMs",
"Are Large Vision-Language Models Robust to Adversarial Visual Transformations?",
"Quantization Backdoors to Deep Learning Commercial Frameworks",
"ShadowCoT: Cognitive Hijacking for Stealthy Reasoning Backdoors in LLMs"]
out=[]
for t in T:
    u="https://api.crossref.org/works?"+urllib.parse.urlencode({"query.bibliographic":t,"rows":3,"select":"DOI,title,container-title,published,author"})
    try:
        r=json.load(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"lit-scan/1.0 (mailto:lit@example.org)"}),timeout=40))
        items=r["message"]["items"]
        best=items[0] if items else None
    except Exception as e:
        best={"err":str(e)}
    out.append({"q":t,"best":best})
    if best:
        ti=(best.get("title") or [""])[0]
        print(f"OK  {t[:55]:55s} -> {best.get('DOI')} | {(best.get('container-title') or [''])[0][:40]} | {ti[:55]}")
    else: print("MISS",t)
    time.sleep(2)
json.dump(out,open("verify/doi_hits.json","w"),indent=1)
