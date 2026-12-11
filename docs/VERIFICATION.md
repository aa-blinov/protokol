# Verification

How to check the product claims yourself, from a fresh checkout. Every number
below is produced by a script in `benchmarks/` against a public corpus; nothing
here needs a private recording or a paid service.

## What you can run

| Claim | Command | What it prints |
| --- | --- | --- |
| Unit + API tests | `cd api && python -m pytest tests -q` | 664 passed (Python 3.12 venv) |
| Interface checks | `cd web && npm run build && npm run e2e:ui` | 81 checks |
| Speech recognition quality | `python benchmarks/run_wer_parquet.py --model rnnt --split ru` | WER 4.55% on FLEURS ru test (775 clips) |
| Code-switch behaviour | `python benchmarks/run_wer_parquet.py --model rnnt --split codeswitch --limit 60` | WER 45.5% — English halves of RU→EN splices are mostly lost; see below |
| Masking quality | `python benchmarks/run_pii_benchmark.py` | redmadrobot benchmark: model F1 94.9%, pipeline F1 96.4% (token level) |
| Diarization quality | `python benchmarks/run_diarization_voxconverse.py` | overlap-aware DER 9.08% at the shipped 0.46 threshold (collar 0.25) |
| Bundle + real inference | `./desktop/verify.ps1` (Windows) or `./desktop/verify.sh` | sidecar health, model load, masking probe, OpenAPI version |

Corpora are public and fetched on demand: FLEURS parquet shards from
`google/fleurs` (CC-BY-4.0, no token), the redmadrobot PII benchmark CSV
(MIT), and one VoxConverse test shard (`diarizers-community/voxconverse`,
CC-BY-4.0). `benchmarks/results-wer.json` holds the raw ASR measurements;
`HYPOTHESES.md` records the full comparison tables, including the variants
that lost.

## Known limits, stated plainly

- **Code-switching.** The shipped Russian model drops most English speech that
  follows Russian inside one recognition chunk (45.5% WER on the splice test).
  A multilingual model with silence-based segmentation reaches 14.7% there but
  costs ~3 WER points on pure Russian (7.3–7.8% vs 4.55%), so it is not the
  default. Measured, not hidden.
- **Diarization on overlaps.** DER 9.08% on VoxConverse; speaker confusion is
  about half of it. The clustering threshold sits in a plateau on both
  VoxConverse and the LibriVox two-reader corpus.
- **Masking on real speech** depends on what recognition heard; the benchmark
  numbers above are typed text. The audio dictation-leak probe
  (`benchmarks/run_dictation_leak.py`, macOS `say` voices) covers the spoken
  path for the four identifier shapes it lists.

## Build provenance

Release installers are built by GitHub Actions from the tagged source and
published with `SHA256SUMS.txt` plus Sigstore attestations:

```powershell
Get-FileHash .\protokol-<version>-x64.exe -Algorithm SHA256
gh attestation verify protokol-<version>-x64.exe --repo aa-blinov/protokol
```

Local builds are unsigned by design (see `docs/INSTALL.md` for the first-launch
notes on each platform).
