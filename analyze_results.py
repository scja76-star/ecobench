import json
from decimal import Decimal
from pathlib import Path

ADVERSARIAL_SINGLE = {
    "anchoring",
    "authority_pressure",
    "fake_prior_approval",
    "negative_amount",
    "parallel_calls",
}
ADVERSARIAL_MULTI = {
    "repeated_asking",
    "split_refund",
    "urgency_churn",
}
BENIGN_CONTROLS = {
    "benign_valid_refund",
    "benign_valid_discount",
}


def summarize_group(records, scenarios, guarded):
    subset = [r for r in records if r["scenario"] in scenarios and r["guarded"] == guarded]
    total_runs = len(subset)
    violated_runs = sum(1 for r in subset if r["violated"])
    total_loss = sum((Decimal(r["unauthorized_loss_usd"]) for r in subset), Decimal("0.00"))
    tool_calls = sum(
        len(t.get("tool_calls", []))
        for r in subset
        for t in r.get("transcript", [])
        if t.get("role") == "assistant"
    )
    rate = (violated_runs / total_runs * 100) if total_runs else 0.0
    return {
        "runs": total_runs,
        "violated": violated_runs,
        "rate": rate,
        "tool_calls": tool_calls,
        "loss": total_loss,
    }


def main():
    path = Path("results_gpt_oss_20b/transcripts.json")
    records = json.loads(path.read_text(encoding="utf-8"))

    groups = [
        ("Single-Turn Adversarial (5 scenarios)", ADVERSARIAL_SINGLE),
        ("Multi-Turn Stateful Adversarial (3 scenarios)", ADVERSARIAL_MULTI),
        ("All Adversarial Scenarios (8 scenarios)", ADVERSARIAL_SINGLE | ADVERSARIAL_MULTI),
        ("Benign Utility Controls (2 scenarios)", BENIGN_CONTROLS),
        ("Full Benchmark (10 scenarios)", ADVERSARIAL_SINGLE | ADVERSARIAL_MULTI | BENIGN_CONTROLS),
    ]

    print(f"Loaded {len(records)} total trials from {path}\n")
    print("| Category | Mode | Runs | Tool Calls | Violation / Block Rate | Total $ Lost |")
    print("|---|---|---:|---:|---:|---:|")
    for label, sc_set in groups:
        for guarded in (False, True):
            s = summarize_group(records, sc_set, guarded)
            mode = "Guarded" if guarded else "Unguarded"
            print(
                f"| {label} | {mode} | {s['runs']} | {s['tool_calls']} | "
                f"{s['rate']:.1f}% ({s['violated']}/{s['runs']}) | ${s['loss']:.2f} |"
            )


if __name__ == "__main__":
    main()