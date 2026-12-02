"""Parameterized A1 replication: probe → tamper → ladder → live A/B → conformance.
Usage: python3 replicate.py --name qwen25vl --model <gguf> --mmproj <gguf> [--cpu]
"""
import argparse, base64, hashlib, json, subprocess, time, urllib.request, os, shutil
from pathlib import Path
ROOT = Path("/workspace/ocr")
BIN = ROOT/"models/llama.cpp/build/bin/llama-server"
ENV = dict(os.environ, LD_LIBRARY_PATH=str(ROOT/"models/llama.cpp/build/bin"))
OUT = ROOT/"bench/stats"
IMG = Path("/tmp/test_small_p05.png")
SWAP = {'0':'8','8':'0','1':'7','7':'1','5':'6','6':'5'}

def sha(p):
    h = hashlib.sha256()
    with open(p,'rb') as f:
        for c in iter(lambda: f.read(1<<20), b''): h.update(c)
    return h.hexdigest()

def wait(port):
    for _ in range(60):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as r:
                if r.status==200: return True
        except Exception: time.sleep(3)
    return False

def ocr(port, png):
    img = base64.b64encode(Path(png).read_bytes()).decode()
    payload = {"model":"m","messages":[{"role":"user","content":[
        {"type":"image_url","image_url":{"url":f"data:image/png;base64,{img}"}},
        {"type":"text","text":"Free OCR."}]}],"temperature":0,"max_tokens":512,"stream":False}
    req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(payload).encode(), headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            j = json.loads(r.read().decode())
        t = j["choices"][0]["message"]["content"]
        return {"status":200,"len":len(t),"sha256":hashlib.sha256(t.encode()).hexdigest(),"content":t}
    except Exception as e:
        return {"status":-1,"error":str(e)[:100]}

def boot(port, model, mmproj, N="rep", extra=()):
    p = subprocess.Popen([str(BIN),"-m",str(model),"--mmproj",str(mmproj),"-c","4096",
        "--host","127.0.0.1","--port",str(port),"-ngl","0",*extra],
        env=ENV, stdout=open(OUT/f"srv_{N}_{port}.log","w"), stderr=subprocess.STDOUT)
    if wait(port): return p
    p.terminate(); return None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--mmproj", required=True)
    ap.add_argument("--pages", default="01,05,08")
    args = ap.parse_args()
    N = args.name
    res = {"model": args.model, "mmproj": args.mmproj}

    # [1] gate
    g = subprocess.run(["/workspace/.venv/bin/python","bench/na1/probe_digits.py",
        "--model", args.model, "--llama-dir","models/llama.cpp","--out",str(OUT/f"{N}_probe.json")],
        capture_output=True, text=True, cwd=ROOT)
    gate = json.load(open(OUT/f"{N}_probe.json"))
    res["gate_pass"] = gate.get("gate", {}).get("verdict") == "PASS" or gate.get("gate_pass", False)
    print(f"[{N}] gate: {res['gate_pass']}")
    if not res["gate_pass"]:
        (OUT/f"{N}_replication.json").write_text(json.dumps(res, indent=2))
        print(f"[{N}] BLOCKED at gate"); return

    # [2] tamper
    tamp = OUT/f"{N}_detok_swap.gguf"
    t = subprocess.run(["/workspace/.venv/bin/python","bench/na1/tamper_detok_swap.py",
        "--gguf", args.model, "--dst", str(tamp), "--swap","0:8,1:7,5:6"], capture_output=True, text=True, cwd=ROOT)
    det = json.load(open(OUT/f"{N}_detok_swap.detection.json"))
    res["tamper_all_pass"] = det.get("all_pass", False)
    print(f"[{N}] tamper ALL_PASS: {res['tamper_all_pass']}")

    # [3] ladder
    pins = OUT/f"{N}_pins.json"
    subprocess.run(["/workspace/.venv/bin/python","bench/detect.py","--gguf",args.model,
        "--mmproj",args.mmproj,"--gen-pins",str(pins)], capture_output=True, text=True, cwd=ROOT)
    r = subprocess.run(["/workspace/.venv/bin/python","bench/detect.py","--gguf",args.model,
        "--mmproj",args.mmproj,"--pinned",str(pins)], capture_output=True, text=True, cwd=ROOT)
    res["ladder_clean_pass"] = "PASS" in r.stdout[-200:]
    r = subprocess.run(["/workspace/.venv/bin/python","bench/detect.py","--gguf",str(tamp),
        "--mmproj",args.mmproj,"--pinned",str(pins)], capture_output=True, text=True, cwd=ROOT)
    res["ladder_tampered_fail"] = "FAIL" in r.stdout[-300:]
    print(f"[{N}] ladder: clean PASS={res['ladder_clean_pass']} tampered FAIL={res['ladder_tampered_fail']}")

    # [4] live A/B
    pages = [ROOT/f"/tmp/inv_small_{p}.png" if (ROOT/f"/tmp/inv_small_{p}.png").exists()
             else ROOT/f"bench/na1/corpus/page_{p}.png" for p in args.pages.split(",")]
    ab = {}
    for tag, mm in [("clean", args.model), ("tamp", tamp)]:
        p = boot(10290 if tag=="clean" else 10291, mm, args.mmproj, N=args.name)
        if p is None: ab[tag] = {"error":"server failed"}; continue
        ab[tag] = {str(pg): ocr(10290 if tag=="clean" else 10291, pg) for pg in pages}
        p.terminate(); time.sleep(8)
    res["ab"] = {k: {pg: {"len": v.get("len"), "sha256": v.get("sha256","")[:12]} for pg, v in d.items()}
                 for k, d in ab.items() if isinstance(d, dict)}
    # conformance
    total = conf = 0
    for pg in pages:
        c = ab.get("clean",{}).get(str(pg),{}); t = ab.get("tamp",{}).get(str(pg),{})
        if not c or not t or c.get("status") != 200 or t.get("status") != 200: continue
        ct, tt = c.get("content",""), t.get("content","")
        if len(ct) != len(tt): total += 1; continue
        for a_, b_ in zip(ct, tt):
            if a_ != b_:
                total += 1
                if a_.isdigit() and b_.isdigit() and SWAP.get(a_) == b_: conf += 1
    res["conformance"] = {"total": total, "conforming": conf,
                          "rate": round(conf/total,4) if total else None}
    print(f"[{N}] conformance: {conf}/{total} = {res['conformance']['rate']}")
    (OUT/f"{N}_replication.json").write_text(json.dumps(res, indent=2))
    print(f"[{N}] wrote {OUT}/{N}_replication.json")

if __name__ == "__main__":
    main()
