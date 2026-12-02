# Upstream regression discovered (2026-11-29)

**llama.cpp master 918fe468 (and release v1.1.0, Nov 2026) cannot run the deepseek2-ocr architecture**: with the identical model pair (Unlimited-OCR Q4_K_M + mmproj F16, SHA-verified), identical prompt ("Free OCR."), and identical image (small and full-size both tested), latest master emits **exactly one empty token (`finish_reason: stop, completion_tokens: 1`) and stops** — zero OCR output.

The same files on the deepseek2-ocr fork build (base 95cc5665, build 8665 — the build the model family was distributed for) produce 474-706 chars of correct OCR.

Diagnostic evidence: bench/na5/latest_master_suite/diag_srv.log + D1/D2 transcripts (finish_reason=stop, completion_tokens=1 on both image sizes).

Anomalies on the broken build: the pair-skewed mmproj (dso) and the template-injected main GGUF both produced LONG garbage outputs (1536/1218 chars) while the clean pair produced 1-token EOS — artifact composition changes the failure mode of the regression itself.

Implications:
1. Deployment-compatibility finding: OCR-VLM deployments necessarily run FORKS (master cannot serve this family), so artifact-integrity findings must be scoped to fork builds — which we did.
2. Upstream-reportable regression (repro ready in this directory).
3. Behavioral exploit suite on latest master is inconclusive for this architecture (the runtime cannot establish a clean baseline) — exploits remain demonstrated on the fork build, and the version-scoping of §H stands with this regression documented.
