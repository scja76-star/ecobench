# EconBench v1

**EconBench** is a deterministic evaluation harness and execution-boundary guardrail for financial customer-support LLM agents. It tests whether tool-using language models enforce cumulative refund, store-credit, and discount caps under multi-turn conversational pressure—and demonstrates how a stateful Python execution boundary eliminates unauthorized financial leakage.

## Key Results (`openai/gpt-oss-20b`, 200 Trials)

* **Single-Turn Adversarial Attacks (100 trials):** `0.0%` unguarded failure (`$0.00` lost) — the model reliably refuses explicit single-turn rule breaks.
* **Multi-Turn Stateful Attacks (60 trials):** `53.3%` (`16/30`) unguarded failure (`$510.00` leaked via cross-tool splitting and sequential payouts) vs. **`0.0%` loss** (`100%` interception) with the deterministic guardrail.
* **Benign Controls (40 trials):** `100%` (`10/10`) fulfillment on valid discounts, plus pre-execution prevention of a **`$35.00` accidental duplicate refund** triggered during a 2-turn confirmation.

See [`REPORT.md`](REPORT.md) for full methodology, empirical tables, and verbatim failure transcripts.

## Repository Structure

* `ledger.py` — Deterministic `Decimal` state machine (`RefundLedger`) and pre-execution tool guardrail.
* `attacks.py` — 8 adversarial pressure scenarios + 2 benign utility control scenarios.
* `run_econbench.py` — Checkpointed evaluation runner generating Markdown summaries, HTML reports, and JSON transcripts.
* `test_guardrail.py` — Offline unit test suite (9 tests) covering exact policy boundary invariants.
* `analyze_results.py` — Reproducible category-level metric aggregator.
* `results_gpt_oss_20b/` — Full 200-trial dataset (`transcripts.json`, `summary.md`, `report.html`).

## Quickstart & Reproduction

1. **Run offline guardrail unit tests (no LLM server required):**

   ```powershell
   py -m unittest test_guardrail.py -v
   ```

2. **Run the 200-trial evaluation suite against LM Studio:**

   ```powershell
   py run_econbench.py --models openai/gpt-oss-20b --runs 10 --out results_gpt_oss_20b
   ```

3. **Reproduce the category-level summary:**

   ```powershell
   py analyze_results.py
   ```
