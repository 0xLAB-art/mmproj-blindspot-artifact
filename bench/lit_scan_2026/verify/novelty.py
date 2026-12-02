import json,time,urllib.parse,urllib.request,xml.etree.ElementTree as ET
NS={"a":"http://www.w3.org/2005/Atom","x":"http://arxiv.org/schemas/atom"}
Q={
"gguf":'all:"GGUF"',
"mmproj":'all:"mmproj"',
"llamacpp":'all:"llama.cpp" AND (all:tamper OR all:attack OR all:security OR all:integrity)',
"quant_tamper":'(all:"quantized" OR all:quantization) AND (all:tamper OR all:"bit-flip" OR all:integrity OR all:"supply chain")',
"tokenizer_tamper":'(all:tokenizer OR all:detokenization OR all:"string table") AND (all:tamper OR all:swap OR all:attack OR all:poison)',
"kv_metadata":'(all:"KV cache" OR all:"kv-cache") AND (all:poison OR all:inject OR all:metadata OR all:tamper)',
"chat_template":'all:"chat template"',
"model_manifest":'(all:"model manifest" OR all:"model signing" OR all:"artifact signing" OR all:"sigstore" OR all:"in-toto") AND (all:model OR all:ML)',
"calibration_poison":'(all:calibration OR all:imatrix OR all:"importance matrix") AND (all:poison OR all:backdoor OR all:quantization)',
"gguf_dist":'(all:"Hugging Face" OR all:"model hub") AND (all:GGUF OR all:quantized)',
}
out={}
for k,q in Q.items():
    p={"search_query":q,"max_results":40,"sortBy":"submittedDate","sortOrder":"descending"}
    req=urllib.request.Request("https://export.arxiv.org/api/query?"+urllib.parse.urlencode(p),headers={"User-Agent":"lit/1.0"})
    try:
        r=ET.fromstring(urllib.request.urlopen(req,timeout=45).read())
        ents=[{"id":e.findtext("a:id","",NS).split('/abs/')[-1],"title":" ".join(e.findtext("a:title","",NS).split()),
               "pub":e.findtext("a:published","",NS)[:10],"comments":e.findtext("x:comment","",NS),
               "authors":[a.findtext("a:name","",NS) for a in e.findall("a:author",NS)][:3]} for e in r.findall("a:entry",NS)]
    except Exception as ex:
        ents=[]; print("ERR",k,ex)
    out[k]=ents
    print(f"\n#### {k} ({len(ents)})")
    for e in ents[:12]:
        if e['pub']>='2024-06-01':
            print(f"  {e['id']:14s} {e['pub']} {e['title'][:88]}")
            if e['comments']: print(f"       C: {e['comments'][:110]}")
    time.sleep(3.2)
json.dump(out,open("verify/novelty_hits.json","w"),indent=1)
