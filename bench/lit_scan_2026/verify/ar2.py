import json,time,urllib.parse,urllib.request,xml.etree.ElementTree as ET,re
NS={"a":"http://www.w3.org/2005/Atom","x":"http://arxiv.org/schemas/atom"}
MISS=["Exploiting Leaderboards for Large-Scale Distribution of Poisoned Models",
"LLMThief: Evaluating Configuration Leaking Risks in Commercial LLM App Stores",
"One Bad Token Spoils the Barrel: Assessment, Detection, and Remediation of Glitch Tokens in Large Language Models",
"SoK: Attack and Defense Landscape of Agentic AI Systems",
"ArchProof: A Sound Output-Contribution Certificate for Dormant-Gate Path Backdoors in ONNX Models",
"Implementation Bugs as Attacks: Adversarial Neuron Fuzzing and Supply-Chain Backdoors",
"SymSan: Mitigating Malware Embedding in Large Language Models via Parameter Space Symmetry",
"A Large-scale Measurement of In-Page Prompt Injections Against LLM Web Agents",
"A Systematic Study of TEE Build Reproducibility in the Wild",
"MetaMancer: Practical Tool Selection Attacks against LLM Agents",
"Cache Me, Catch You: Cache Related Security Threats in LLM Serving Frameworks",
"Enhancing Legal Document Security and Accessibility with TAF",
"QuEST: Quantization-Conditioned Efficient Stealthy Trojan",
"Tokens in Disarray: A Unified Adversarial Attack Against Multi-Layered Safeguards in LLMs and VLMs",
"Are Large Vision-Language Models Robust to Adversarial Visual Transformations",
"The Philosopher's Stone: Trojaning Plugins of Large Language Models",
"From Purity to Peril: Backdooring Merged Models From Harmless Benign Components",
"Rowhammer-Based Trojan Injection: One Bit Flip Is Sufficient for Backdooring DNNs",
"Game of Arrows: On the In-Security of Weight Obfuscation for On-Device TEE-Shielded LLM Partition Algorithms"]
def q(ph,n=4):
    p={"search_query":f'ti:"{ph}"',"max_results":n}
    req=urllib.request.Request("https://export.arxiv.org/api/query?"+urllib.parse.urlencode(p),headers={"User-Agent":"lit/1.0"})
    r=ET.fromstring(urllib.request.urlopen(req,timeout=45).read())
    return [{"id":e.findtext("a:id","",NS).split('/abs/')[-1],"title":" ".join(e.findtext("a:title","",NS).split()),"comments":e.findtext("x:comment","",NS),"authors":[a.findtext("a:name","",NS) for a in e.findall("a:author",NS)]} for e in r.findall("a:entry",NS)]
out={}
for t in MISS:
    words=re.sub(r'[^A-Za-z0-9 ]',' ',t).split()
    got=[]
    for k in (8,6,5):
        try: got=q(' '.join(words[:k]))
        except Exception as ex: got=[]
        if got: break
        time.sleep(2)
    out[t]=got
    print(("OK " if got else "MISS")+" "+t[:65]+" -> "+(got[0]['id'] if got else ""),flush=True)
    if got and len(got[0]['title'])>0: print("     ",got[0]['title'][:80], "|", got[0]['comments'][:90],flush=True)
    time.sleep(3.0)
json.dump(out,open("verify/ar2_hits.json","w"),indent=1)
