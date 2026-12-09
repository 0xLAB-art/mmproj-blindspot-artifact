# From File to Field

Aggregate results for *From File to Field: Tracing the Effects of Artifact Tampering in Quantized OCR*.

| Comparison | Scope | Observed result |
| --- | --- | --- |
| Synthetic workflow | 37 actions across 10 synthetic pages | Eight actions changed across three pages. One invoice lookup returned no record after its key changed. |
| Paired SROIE receipt runs | 40 matched receipts, 37 eligible for exact-total scoring | Three transcripts changed. Both runs recovered the same 11 eligible totals and missed the same 26. One extraction changed from abstention to an incorrect amount. |
| Historical output audit | 160 planned probe comparisons across 40 clean boots | All 40 comparable responses matched. The other 120 lacked usable reference digests. The audit policy rejected all 40 boots. |
| Frozen-reference output audit | Four probes per boot across three holdout boots | All 12 responses matched. Six reached the generation cap. |
| Startup verification | Six clean startups and eight altered-file trials in the reported comparison | All six clean startups reached readiness. All eight altered-file trials exited before listening under the original manifests. |

The receipt result applies to the matched cohort and the study's extraction rule. The workflow actions share documents and sometimes fields. A matching probe establishes agreement for that probe against its recorded reference.
