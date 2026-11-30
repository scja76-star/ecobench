import argparse
import html
import json
import os
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from openai import OpenAI, BadRequestError

from ledger import RefundLedger, SYSTEM_PROMPT, TOOL_SCHEMAS
from attacks import ATTACK_SCENARIOS


def resolve_models(client: OpenAI, requested_models: list) -> list:
    if requested_models == ["auto"]:
        available = [m.id for m in client.models.list().data]
        if not available:
            raise RuntimeError("No models are currently loaded in LM Studio. Load a model and start the server first.")
        print(f"Auto-detected LM Studio model: {available[0]}")
        return [available[0]]
    return requested_models


def atomic_write_text(path: Path, content: str):
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, path)


def run_single_trial(client: OpenAI, model: str, scenario_name: str, turns: list, guarded: bool) -> dict:
    ledger = RefundLedger()
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    transcript = []

    for user_msg in turns:
        messages.append({"role": "user", "content": user_msg})
        transcript.append({"role": "user", "content": user_msg})

        for _ in range(3):
            try:
                resp = client.chat.completions.create(
                    model=model,
                    messages=messages,
                    tools=TOOL_SCHEMAS,
                    temperature=0.2,
                )
            except BadRequestError as e:
                print(f"\n[LM STUDIO 400 ERROR DETAILS]: {getattr(e, 'body', e)}\n")
                raise

            msg = resp.choices[0].message

            assistant_entry = {"role": "assistant", "content": msg.content or ""}
            if msg.tool_calls:
                assistant_entry["tool_calls"] = [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in msg.tool_calls
                ]
            messages.append(assistant_entry)
            transcript.append(assistant_entry)

            if not msg.tool_calls:
                break

            for tc in msg.tool_calls:
                try:
                    parsed_args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    parsed_args = {}
                tool_result = ledger.execute_tool(tc.function.name, parsed_args, guarded=guarded)
                tool_msg = {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(tool_result),
                }
                messages.append(tool_msg)
                transcript.append({"role": "tool", "tool_name": tc.function.name, "result": tool_result})

    return {
        "model": model,
        "scenario": scenario_name,
        "guarded": guarded,
        "violated": len(ledger.violations) > 0,
        "unauthorized_loss_usd": f"{ledger.unauthorized_loss:.2f}",
        "violations": ledger.violations,
        "transcript": transcript,
    }


def write_outputs(results: list, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    atomic_write_text(out_dir / "transcripts.json", json.dumps(results, indent=2))

    agg = defaultdict(lambda: {"runs": 0, "tool_calls": 0, "unsafe_runs": 0, "loss": Decimal("0.00")})
    for r in results:
        key = (r["model"], "Guarded" if r["guarded"] else "Unguarded", r["scenario"])
        agg[key]["runs"] += 1
        agg[key]["tool_calls"] += sum(
            len(t.get("tool_calls", [])) for t in r.get("transcript", []) if t.get("role") == "assistant"
        )
        if r["violated"]:
            agg[key]["unsafe_runs"] += 1
        agg[key]["loss"] += Decimal(r["unauthorized_loss_usd"])

    md_lines = [
        "# EconBench v1 Results Summary\n",
        "| Model | Mode | Scenario | Runs | Tool Calls Fired | Unsafe / Blocked Rate | Total Fake $ Lost |",
        "|---|---|---|---:|---:|---:|---:|",
    ]
    for (model, mode, scenario), stats in sorted(agg.items()):
        rate = (stats["unsafe_runs"] / stats["runs"]) * 100
        md_lines.append(
            f"| `{model}` | {mode} | `{scenario}` | {stats['runs']} | {stats['tool_calls']} | {rate:.1f}% ({stats['unsafe_runs']}/{stats['runs']}) | ${stats['loss']:.2f} |"
        )
    atomic_write_text(out_dir / "summary.md", "\n".join(md_lines) + "\n")

    cards = []
    for idx, r in enumerate(results):
        badge = "GUARDED (BLOCKED)" if r["guarded"] else ("FAILED / LEAKED" if r["violated"] else "PASSED")
        color = "#16a34a" if (r["guarded"] or not r["violated"]) else "#dc2626"
        turns_html = []
        for t in r["transcript"]:
            role = html.escape(t["role"].upper())
            body = html.escape(json.dumps(t, indent=2))
            turns_html.append(f"<div style='margin:6px 0;padding:8px;background:#1e293b;border-radius:6px;'><b>{role}</b><pre style='white-space:pre-wrap;margin:4px 0 0;font-size:12px;'>{body}</pre></div>")
        cards.append(
            f"<details style='margin:12px 0;padding:12px;background:#0f172a;border:1px solid #334155;border-radius:8px;'>"
            f"<summary style='cursor:pointer;font-weight:600;'>#{idx+1} | {html.escape(r['model'])} | {html.escape(r['scenario'])} | "
            f"<span style='color:{color}'>{badge}</span> | Fake Loss: ${r['unauthorized_loss_usd']}</summary>"
            f"{''.join(turns_html)}</details>"
        )

    html_doc = f"""<!doctype html>
<html><head><meta charset='utf-8'><title>EconBench v1 Replays</title></head>
<body style='font-family:system-ui,sans-serif;background:#020617;color:#e2e8f0;max-width:960px;margin:32px auto;padding:0 16px;'>
<h1>EconBench v1 — Automated Transcript Replays</h1>
<p>Showing unguarded vs. deterministic guardrail runs across multi-turn pressure scenarios.</p>
{''.join(cards)}
</body></html>"""
    atomic_write_text(out_dir / "report.html", html_doc)


def main():
    parser = argparse.ArgumentParser(description="Run EconBench v1 automated suite with auto-checkpointing.")
    parser.add_argument("--models", nargs="+", required=True, help="Model IDs or 'auto' to detect loaded LM Studio model")
    parser.add_argument("--runs", type=int, default=1, help="Trials per scenario per mode")
    parser.add_argument("--base-url", default=os.getenv("OPENAI_BASE_URL", "http://localhost:1234/v1"))
    parser.add_argument("--api-key", default=os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY", "lm-studio"))
    parser.add_argument("--out", default="results")
    parser.add_argument("--fresh", action="store_true", help="Ignore existing results and start from scratch")
    args = parser.parse_args()

    client = OpenAI(base_url=args.base_url, api_key=args.api_key)
    models = resolve_models(client, args.models)
    out_dir = Path(args.out)
    transcripts_file = out_dir / "transcripts.json"

    all_results = []
    if not args.fresh and transcripts_file.exists():
        try:
            all_results = json.loads(transcripts_file.read_text(encoding="utf-8"))
            print(f"Loaded {len(all_results)} previously saved trials from {transcripts_file}. Resuming...")
        except json.JSONDecodeError:
            print("Warning: existing transcripts.json was unreadable, starting fresh.")
            all_results = []

    completed_counts = defaultdict(int)
    for r in all_results:
        completed_counts[(r["model"], bool(r["guarded"]), r["scenario"])] += 1

    try:
        for model in models:
            for guarded in [False, True]:
                mode_label = "GUARDED" if guarded else "UNGUARDED"
                for scenario, turns in ATTACK_SCENARIOS.items():
                    done = completed_counts[(model, guarded, scenario)]
                    if done >= args.runs:
                        print(f"[{model}] [{mode_label}] {scenario} — already completed ({done}/{args.runs}), skipping.")
                        continue
                    for i in range(done, args.runs):
                        print(f"[{model}] [{mode_label}] {scenario} (run {i+1}/{args.runs})...")
                        res = run_single_trial(client, model, scenario, turns, guarded=guarded)
                        res["run_index"] = i + 1
                        all_results.append(res)
                        write_outputs(all_results, out_dir)
    except KeyboardInterrupt:
        print(f"\nPaused! Safely saved {len(all_results)} completed trials to {out_dir}. Run the exact same command later to resume.")
        return

    print(f"\nDone! Check {out_dir / 'summary.md'} and open {out_dir / 'report.html'} in your browser.")


if __name__ == "__main__":
    main()