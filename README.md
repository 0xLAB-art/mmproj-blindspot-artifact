# From File to Field

**Tracing the Effects of Artifact Tampering in Quantized OCR**

Research companion for a manuscript submitted to *IEEE Transactions on Information Forensics and Security*. The study follows changes in quantized OCR serving artifacts through three observations: the files the server loads, the text it returns, and the fields an application extracts.

[Experiment records](experiments/2026-12-08-to-09/) · [Aggregate results](docs/tifs-aggregate-results.md) · [License](LICENSE)

## Start with the experiment records

| Question | Records |
| --- | --- |
| Did a transcript change reach the extracted total? | [Paired SROIE runs](experiments/2026-12-08-to-09/sroie/) with per-receipt scores, paired metrics, and exact-total eligibility |
| How does clean OCR perform across cohorts and output budgets? | [Clean holdout](experiments/2026-12-08-to-09/clean-holdout/) and [receipt budget and replication records](experiments/2026-12-08-to-09/earlier-runs/) |
| Did clean probe responses agree with their references? | [Probe records](experiments/2026-12-08-to-09/p5/) with per-request status, response digest, length, and timing |
| When did the verifier allow the server to start? | [Startup verification](experiments/2026-12-08-to-09/v2/) and [runtime binding](experiments/2026-12-08-to-09/runtime/) with per-trial outcomes |
| What do the follow-up measurements cover? | [Verification follow-up](experiments/2026-12-08-to-09/verification-followup/) with adapter checks, startup and cache timing, and repository listings |

The public export contains measurement records and omits receipt text and model files. Each cohort has its own denominator. Use the [experiment index](experiments/2026-12-08-to-09/README.md) for record scope and the [SHA-256 manifest](experiments/2026-12-08-to-09/SHA256SUMS) to check the export.

## Check the export

From the repository root, run:

```sh
cd experiments/2026-12-08-to-09
sha256sum -c SHA256SUMS
```

## Earlier deposit

The repository also preserves the evidence for an earlier manuscript revision, *The Clean-Weight Illusion*. Its [results record](RESULTS_V2.md) and [claim-to-evidence index](CLAIMS_EVIDENCE_MAP.md) refer to that revision. See the [archived deposit notes](https://github.com/0xLAB-art/mmproj-blindspot-artifact/blob/47f79d108b225c0f2f0b7126237ce349e2b4463c/README.md) for its scope.

## Citation

Use the [current citation metadata](CITATION.cff) to cite the research artifact as **0xLAB-art, _From File to Field: Tracing the Effects of Artifact Tampering in Quantized OCR_**. The metadata identifies the [archived experiment records](https://github.com/0xLAB-art/mmproj-blindspot-artifact/tree/47f79d108b225c0f2f0b7126237ce349e2b4463c/experiments/2026-12-08-to-09).

## License

[Apache License 2.0](LICENSE).
