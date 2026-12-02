import json,time,urllib.parse,urllib.request
T=["Your Compiler is Backdooring Your Model Understanding and Exploiting Compilation Inconsistency Vulnerabilities in Deep Learning Compilers",
"AttnTrace Contextual Attribution of Prompt Injection and Knowledge Corruption",
"PromptLocate Localizing Prompt Injection Attacks",
"A Large-scale Measurement of In-Page Prompt Injections Against LLM Web Agents",
"PEFTGuard Detecting Backdoor Attacks Against Parameter-Efficient Fine-Tuning",
"On the In-Security of LLM App Stores",
"One Bad Token Spoils the Barrel Assessment Detection and Remediation of Glitch Tokens in Large Language Models",
"Certified in Theory Broken in Practice Assumption Gaps in Cryptographic Model Certification"]
for t in T:
    u="https://api.crossref.org/works?"+urllib.parse.urlencode({"query.bibliographic":t,"rows":2,"select":"DOI,title,container-title,published"})
    for attempt in range(3):
        try:
            r=json.load(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"lit/1.0 (mailto:a@b.c)"}),timeout=40))
            it=r['message']['items']; b=it[0] if it else None
            print(f"{t[:50]:50s} -> {(b or {}).get('DOI')} | {((b or {}).get('container-title') or ['-'])[0][:34]} | {((b or {}).get('title') or ['-'])[0][:38]}")
            break
        except Exception as e:
            time.sleep(9)
    time.sleep(6)
