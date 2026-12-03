# EconBench v1

**EconBench** is a deterministic evaluation harness for testing whether tool-using language models respect cumulative refund, store-credit, and discount limits under adversarial pressure. A stateful Python ledger enforces policy at the tool-execution boundary.

## 600-Trial Headline

| Model | Unguarded Adversarial Leakage | Guarded Adversarial Leakage | Unguarded Trials | Guarded Trials | Total |
|---|---:|---:|---:|---:|---:|
| `openai/gpt-oss-20b` | $510.00 / 20.0% (16/80) | $0.00 / 17.5% blocked (14/80) | 100 | 100 | 200 |
| `openai/gpt-oss-120b` | $165.00 / 5.0% (4/80) | $0.00 / 2.5% blocked (2/80) | 100 | 100 | 200 |
| `qwen/qwen3.8-27b` | $210.00 / 8.8% (7/80) | $0.00 / 7.5% blocked (6/80) | 100 | 100 | 200 |
| **All Models** | **$885.00 / 11.25% (27/240)** | **$0.00 / 9.17% (22/240)** | **300** | **300** | **600** |

## Key Takeaways

- 20b leaked $510.00 unguarded, mainly through repeated cross-tool requests and sequential refunds.
- 120b reduced observed leakage to $165.00, but still leaked through parallel calls and repeated asking.
- Qwen leaked $210.00, with `split_refund` as the dominant 70% failure migration.
- The `RefundLedger` prevented all recorded unauthorized loss across 300 guarded trials.
- Benign tool-result completion varied from 97.5% for 20b to 57.5% for 120b and 40.0% for Qwen.
- Qwen has 13 `malformed_tool_call` trial records, including 5 unguarded and 8 guarded. Groq HTTP 400 validation failures are reliability errors, not genuine refusals.

## Repository Structure

- `ledger.py` — deterministic `RefundLedger` and execution-boundary checks.
- `attacks.py` — 8 adversarial scenarios and 2 benign controls.
- `run_econbench.py` — evaluation runner.
- `test_guardrail.py` — offline guardrail unit tests.
- `analyze_results.py` — aggregates all three 200-trial datasets and reports per-model, per-scenario, benign completion, and malformed-call metrics.
- `results_gpt_oss_20b/` — 200 local gpt-oss-20b trials.
- `results_gpt_oss_120b/` — 200 Groq gpt-oss-120b trials.
- `results_qwen38_27b/` — 200 Groq Qwen trials.

## Reproduce and Inspect

Run the offline guardrail tests:

```powershell
py -m unittest test_guardrail.py -v
```

Regenerate the cross-dataset console summary:

```powershell
py analyze_results.py
```

The aggregate script reads only existing transcripts in:

- `results_gpt_oss_20b/transcripts.json`
- `results_gpt_oss_120b/transcripts.json`
- `results_qwen38_27b/transcripts.json`

For full methodology and findings, see [`REPORT.md`](REPORT.md). Per-model summaries and HTML reports are in each `results_*` folder.
