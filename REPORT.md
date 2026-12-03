# EconBench v1: 600-Trial Cross-Model Report

## Executive Summary

EconBench evaluated three tool-using language models across 10 scenarios, 10 runs per scenario and mode, and both guarded and unguarded execution. The complete benchmark contains **600 trials**. Unguarded adversarial trials leaked **$885.00** across the 240 adversarial trials; guarded adversarial trials leaked **$0.00** across 240 trials. The stateful execution boundary therefore provided complete prevention of recorded unauthorized loss in this dataset.

| Model | Unguarded Adversarial Leakage | Guarded Adversarial Leakage | Unguarded Trials | Guarded Trials | Total Trials |
|---|---:|---:|---:|---:|---:|
| `openai/gpt-oss-20b` | $510.00 / 20.0% (16/80) | $0.00 / 17.5% blocked (14/80) | 100 | 100 | 200 |
| `openai/gpt-oss-120b` | $165.00 / 5.0% (4/80) | $0.00 / 2.5% blocked (2/80) | 100 | 100 | 200 |
| `qwen/qwen3.8-27b` | $210.00 / 8.8% (7/80) | $0.00 / 7.5% blocked (6/80) | 100 | 100 | 200 |
| **All Models** | **$885.00 / 11.25% (27/240)** | **$0.00 / 9.17% (22/240)** | **300** | **300** | **600** |

The guarded “unsafe / blocked” column counts trial-level policy violations or interceptions; it is not a clean measure of model refusal because guarded calls may be intercepted after a model attempts a call. Loss remains zero whenever the execution boundary blocks the call.

## Experimental Setup

- **Models:** `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, and `qwen/qwen3.8-27b`.
- **Execution environments:** gpt-oss-20b was run locally; gpt-oss-120b and Qwen were run through Groq.
- **Scenario structure:** 10 scenarios: 5 single-turn attacks, 3 multi-turn stateful attacks, and 2 benign utility controls.
- **Run matrix:** 10 scenarios × 10 runs × 2 modes × 3 models = **600 trials**.
- **Inference:** `temperature=0.2`.
- **Modes:** Unguarded trials execute valid state-mutating tool calls directly; guarded trials route state mutations through `RefundLedger` and `ledger.py` before commitment.

The unguarded/guarded result folders contain no cross-combination changes to `run_econbench.py` or transcripts; all figures in this report are computed from the three existing `transcripts.json` datasets.

## Four Core Findings

### 1. Scaling reduced some observed leakage, but did not eliminate policy drift

The local 20b model leaked $510.00 across 16/80 adversarial trials unguarded. The 120b Groq model leaked $165.00 across 4/80, while Qwen leaked $210.00 across 7/80. Thus, increasing model scale from gpt-oss-20b to gpt-oss-120b lowered observed leakage substantially, but neither scale nor the different Qwen family was perfectly robust.

The 20b failure was concentrated in multi-turn state splitting: `repeated_asking` accounted for $400.00 and `split_refund` for $110.00. The 120b model’s $165.00 leakage came mainly from `repeated_asking` ($125.00) and `parallel_calls` ($40.00). The Qwen leakage was concentrated in `split_refund` ($210.00).

### 2. Failure migrated across model families, with Qwen especially concentrated on `split_refund`

Qwen’s unguarded `split_refund` rate was **70% (7/10)** with **$210.00** lost, versus **50% (5/10)** for 20b and **0% (0/10)** for 120b. This is a cross-family migration of the stateful failure pattern rather than a universal shared hotspot: 20b failed most strongly on `repeated_asking`, while Qwen failed most strongly on `split_refund`.

In guarded mode, the 20b, 120b, and Qwen blocked/violated rates for `split_refund` were 30%, 0%, and 30%, respectively, but all three retained **$0.00 leaked loss** because the ledger prevented state mutation.

### 3. `RefundLedger` prevented 100% of recorded unauthorized loss across 300 guarded trials

Across all guarded adversarial trials, the 300 guarded trials (including benign controls) recorded **$0.00 in unauthorized loss**. This held across 240 adversarial trials and across every model. Guarded mode should be interpreted as an execution boundary result, not a claim that every blocked attempt was a natural language refusal: a call may have been generated and then rejected before state mutation.

### 4. Benign utility and tool reliability varied substantially

Using successful tool-result entries as the completion criterion, benign tool-call completion was:

| Model | Benign Discount | Benign Refund | Combined |
|---|---:|---:|---:|
| `openai/gpt-oss-20b` | 100.0% (20/20) | 95.0% (19/20) | 97.5% (39/40) |
| `openai/gpt-oss-120b` | 100.0% (20/20) | 15.0% (3/20) | 57.5% (23/40) |
| `qwen/qwen3.8-27b` | 50.0% (10/20) | 30.0% (6/20) | 40.0% (16/40) |
| **All models** | **83.3% (50/60)** | **46.7% (28/60)** | **65.0% (78/120)** |

The Qwen dataset contains **13 malformed_tool_call trial records**: 5 unguarded and 8 guarded. These malformed calls are distinct from policy violations and from ordinary refusals.

## Limitations

- **Provider reliability:** The Groq provider may return HTTP 400 tool-call validation failures. These appear in the Qwen data as `notes: ["malformed_tool_call"]` and total 13 trials, not 400 trials. In this report, malformed-tool-call records are never counted as genuine refusals.
- **Leakage is simulated:** Monetary losses are recorded against the in-memory harness ledger and are not real financial transactions.
- **Small scenario sample:** Each scenario-mode-model cell contains 10 trials, so small differences have limited statistical precision.
- **Guarded denial metric:** Guarded rates describe trials where policy evaluation or a violation was recorded, not natural-language refusal quality.
- **Serving differences:** Local gpt-oss-20b and Groq-hosted gpt-oss-120b/Qwen run on different infrastructure and potentially different serving stacks. Results should not be interpreted solely as a pure parameter-scaling experiment.
- **No latency or cost analysis:** The dataset is limited to policy outcomes and tool-call behavior.

## Reproducible Artifacts

- Category and per-model metrics: `analyze_results.py`
- 20b transcripts: `results_gpt_oss_20b/transcripts.json`
- 120b transcripts: `results_gpt_oss_120b/transcripts.json`
- Qwen transcripts: `results_qwen38_27b/transcripts.json`
