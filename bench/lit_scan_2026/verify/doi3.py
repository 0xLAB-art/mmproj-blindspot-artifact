import json,time,urllib.parse,urllib.request
T=["BADTV Unveiling Backdoor Threats in Third-Party Task Vectors",
"Exploiting Leaderboards for Large-Scale Distribution of Poisoned Models",
"When AI Meets the Web Prompt Injection Risks in Third-Party AI Chatbot Plugins",
"Memory Backdoor Attacks on Neural Networks",
"Q-MLLM Vector Quantization for Robust Multimodal Large Language Model Security",
"ACE A Security Architecture for LLM-Integrated App Systems",
"Attention is All You Need to Defend Against Indirect Prompt Injection Attacks in LLMs",
"ObliInjection Order-Oblivious Prompt Injection Attack to LLM Agents with Multi-source Data",
"Prompt Injection Attack to Tool Selection in LLM Agents",
"Shadow in the Cache Unveiling and Mitigating Privacy Risks of KV-cache in LLM Inference",
"Causal-Guided Detoxify Backdoor Attack of Open-Weight LoRA Models",
"The Art of Hide and Seek Making Pickle-Based Model Supply Chain Poisoning Stealthy Again"]
for t in T:
    u="https://api.crossref.org/works?"+urllib.parse.urlencode({"query.bibliographic":t,"rows":2,"select":"DOI,title,container-title,published"})
    ok=False
    for attempt in range(3):
        try:
            r=json.load(urllib.request.urlopen(urllib.request.Request(u,headers={"User-Agent":"lit/1.0 (mailto:lit@example.org)"}),timeout=40))
            it=r['message']['items']; b=it[0] if it else None
            print(f"{t[:52]:52s} -> {(b or {}).get('DOI')} | {((b or {}).get('container-title') or ['-'])[0][:32]}")
            ok=True; break
        except Exception as e:
            time.sleep(8)
    if not ok: print("FAIL",t[:50])
    time.sleep(5)
