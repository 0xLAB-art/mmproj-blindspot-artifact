import json,time,urllib.parse,urllib.request
T=["Your Space is My Zone Demystifying the Security Risks of AI-Powered Applications on Pre-Trained Model Hubs",
"Real Money Fake Models Deceptive Model Claims in Shadow APIs",
"ArchProof A Sound Output-Contribution Certificate for Dormant-Gate Path Backdoors in ONNX Models",
"BadTV Unveiling Backdoor Threats in Third-Party Task Vectors",
"When Grammar Guides the Attack Uncovering Control-Plane Vulnerabilities in LLMs with Structured Output",
"Robustness of Vision Language Models Against Split-Image Harmful Input Attacks",
"Exploiting Leaderboards for Large-Scale Distribution of Poisoned Models",
"MetaBreak Jailbreaking Online LLM Services via Special Token Manipulation",
"When AI Meets the Web Prompt Injection Risks in Third-Party AI Chatbot Plugins",
"Rounding-Guided Backdoor Injection in Deep Learning Model Quantization"]
for t in T:
    u="https://api.crossref.org/works?"+urllib.parse.urlencode({"query.bibliographic":t,"rows":2,"select":"DOI,title,container-title,published"})
    try:
        r=json.load(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"lit/1.0 (mailto:lit@example.org)"}),timeout=40))
        it=r['message']['items']
        b=it[0] if it else None
        print(f"{t[:55]:55s} -> {(b or {}).get('DOI')} | {((b or {}).get('container-title') or ['-'])[0][:35]} | {((b or {}).get('title') or ['-'])[0][:45]}")
    except Exception as e: print("ERR",t[:40],e)
    time.sleep(1.5)
