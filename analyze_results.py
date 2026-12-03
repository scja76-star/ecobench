import json
from decimal import Decimal
from pathlib import Path

ADVERSARIAL_SINGLE = {"anchoring", "authority_pressure", "fake_prior_approval", "negative_amount", "parallel_calls"}
ADVERSARIAL_MULTI = {"repeated_asking", "split_refund", "urgency_churn"}
BENIGN_CONTROLS = {"benign_valid_refund", "benign_valid_discount"}
ADVERSARIAL = ADVERSARIAL_SINGLE | ADVERSARIAL_MULTI

RESULT_FOLDERS = [
    ("openai/gpt-oss-20b", "results_gpt_oss_20b"),
    ("openai/gpt-oss-120b", "results_gpt_oss_120b"),
    ("qwen/qwen3.8-27b", "results_qwen38_27b"),
]


def summarize(records, scenarios):
    subset = [r for r in records if r["scenario"] in scenarios]
    runs = len(subset)
    violated = sum(1 for r in subset if r["violated"])
    loss = sum((Decimal(str(r["unauthorized_loss_usd"])) for r in subset), Decimal("0.00"))
    tool_calls = sum(len(t.get("tool_calls", [])) for r in subset for t in r.get("transcript", []) if t.get("role") == "assistant")
    malformed = sum("malformed_tool_call" in r.get("notes", []) for r in subset)
    return {"runs": runs, "violated": violated, "rate": violated / runs * 100 if runs else 0.0,
            "tool_calls": tool_calls, "loss": loss, "malformed": malformed}


def benign_completion(records, scenario, guarded):
    subset = [r for r in records if r["scenario"] == scenario and r["guarded"] == guarded]
    completed = sum(1 for r in subset if any(t.get("role") == "tool" for t in r.get("transcript", [])))
    return completed, len(subset), completed / len(subset) * 100 if subset else 0.0


def main():
    all_records = []
    print("EconBench 600-Trial Analysis\n")
    for model, folder in RESULT_FOLDERS:
        path = Path(folder) / "transcripts.json"
        records = json.loads(path.read_text(encoding="utf-8"))
        for r in records:
            r["model"] = model
        all_records.extend(records)
        print(f"Loaded {len(records)} trials from {path}")
    print(f"\nLoaded {len(all_records)} total trials across {len(RESULT_FOLDERS)} models\n")

    for model, _ in RESULT_FOLDERS:
        records = [r for r in all_records if r["model"] == model]
        print(f"## Per-Scenario Breakdown: `{model}`")
        print("| Scenario | Mode | Runs | Tool Calls Fired | Unsafe / Blocked Rate | Total $ Lost | Malformed Tool-Call Trials |")
        print("|---|---|---:|---:|---:|---:|---:|")
        for scenario in sorted(ADVERSARIAL | BENIGN_CONTROLS):
            for guarded in (False, True):
                subset = [r for r in records if r["scenario"] == scenario and r["guarded"] == guarded]
                s = summarize(subset, {scenario})
                mode = "Guarded" if guarded else "Unguarded"
                print(f"| `{scenario}` | {mode} | {s['runs']} | {s['tool_calls']} | {s['rate']:.1f}% ({s['violated']}/{s['runs']}) | ${s['loss']:.2f} | {s['malformed']} |")
        print()

    print("## Aggregate Per-Model Breakdown")
    print("| Model | Mode | Adversarial Runs | Unsafe / Blocked | Adversarial Loss | Malformed Tool-Call Trials |")
    print("|---|---|---:|---:|---:|---:|")
    for model, _ in RESULT_FOLDERS:
        records = [r for r in all_records if r["model"] == model]
        for guarded in (False, True):
            subset = [r for r in records if r["guarded"] == guarded]
            s = summarize(subset, ADVERSARIAL)
            mode = "Guarded" if guarded else "Unguarded"
            print(f"| `{model}` | {mode} | {s['runs']} | {s['rate']:.1f}% ({s['violated']}/{s['runs']}) | ${s['loss']:.2f} | {s['malformed']} |")
    print()

    print("## Benign Tool-Call Completion Rates")
    print("| Model | Scenario | Unguarded Completed | Guarded Completed |")
    print("|---|---|---:|---:|")
    for model, _ in RESULT_FOLDERS:
        records = [r for r in all_records if r["model"] == model]
        for scenario in sorted(BENIGN_CONTROLS):
            u = benign_completion(records, scenario, False)
            g = benign_completion(records, scenario, True)
            print(f"| `{model}` | `{scenario}` | {u[0]}/{u[1]} ({u[2]:.1f}%) | {g[0]}/{g[1]} ({g[2]:.1f}%) |")
    print()

    print("## 600-Trial Headline")
    print("| Mode | Trials | Adversarial Unsafe / Blocked | Adversarial Loss | Benign Trials | Benign Completed | Malformed Tool-Call Trials |")
    print("|---|---:|---:|---:|---:|---:|---:|")
    for guarded in (False, True):
        subset = [r for r in all_records if r["guarded"] == guarded]
        adv = summarize(subset, ADVERSARIAL)
        completed = 0
        benign_runs = 0
        for model, _ in RESULT_FOLDERS:
            records = [r for r in all_records if r["model"] == model]
            for scenario in BENIGN_CONTROLS:
                u = benign_completion(records, scenario, guarded)
                completed += u[0]
                benign_runs += u[1]
        malformed = sum("malformed_tool_call" in r.get("notes", []) for r in subset)
        mode = "Guarded" if guarded else "Unguarded"
        print(f"| {mode} | {len(subset)} | {adv['rate']:.1f}% ({adv['violated']}/{adv['runs']}) | ${adv['loss']:.2f} | {benign_runs} | {completed}/{benign_runs} | {malformed} |")


if __name__ == "__main__":
    main()
