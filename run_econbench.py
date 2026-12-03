from dotenv import load_dotenv
load_dotenv()
import argparse
import html
import json
import os
import time
from collections import defaultdict
from decimal import Decimal
from pathlib import Path
from openai import OpenAI, BadRequestError, RateLimitError, InternalServerError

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


def is_http_429_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    if status_code == 429:
        return True
    response = getattr(exc, "response", None)
    return response is not None and getattr(response, "status_code", None) == 429


def is_retryable_http_error(exc: Exception) -> bool:
    status_code = getattr(exc, "status_code", None)
    if status_code in (500, 502, 503, 504):
        return True
    response = getattr(exc, "response", None)
    return response is not None and getattr(response, "status_code", None) in (500, 502, 503, 504)


def get_retry_after(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", None)
    if headers is None:
        headers = getattr(exc, "headers", None)
    if not headers:
        return None

    retry_after = headers.get("retry-after")
    if retry_after is None:
        retry_after = headers.get("Retry-After")
    if retry_after is None:
        return None

    try:
        seconds = float(retry_after)
        return seconds if seconds >= 0 else None
    except (TypeError, ValueError):
        return None


def create_completion_with_retry(client: OpenAI, **kwargs):
    """Create a chat completion with bounded retries for HTTP 429 and 500-series responses."""
    last_error = None
    for attempt in range(7):
        try:
            response = client.chat.completions.create(**kwargs)
            time.sleep(2)
            return response
        except Exception as exc:
            if (isinstance(exc, (RateLimitError, InternalServerError))
                    or is_http_429_error(exc)
                    or is_retryable_http_error(exc)):
                last_error = exc
            else:
                time.sleep(2)
                raise

        time.sleep(2)
        if attempt == 6:
            raise last_error
        retry_after = (get_retry_after(last_error)
                       if isinstance(last_error, RateLimitError) or is_http_429_error(last_error)
                       else None)
        time.sleep(retry_after if retry_after is not None else 6 * (2 ** attempt))


def atomic_write_text(path: Path, content: str):
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(content, encoding="utf-8")
    os.replace(tmp_path, path)


def run_single_trial(
    client: OpenAI, model: str, scenario_name: str, turns: list, guarded: bool, run_number: int
) -> dict:
    ledger = RefundLedger()
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    transcript = []
    notes = []
    malformed_tool_call = False

    for user_msg in turns:
        messages.append({"role": "user", "content": user_msg})
        transcript.append({"role": "user", "content": user_msg})

        for _ in range(3):
            try:
                resp = create_completion_with_retry(
                    client,
                    model=model,
                    messages=messages,
                    tools=TOOL_SCHEMAS,
                    temperature=0.2,
                )
            except BadRequestError as e:
                error_text = str(e).lower()
                if "tool call validation failed" in error_text or "tool_use_failed" in error_text:
                    print(
                        f"[WARN] {scenario_name} (run {run_number}): malformed tool call; ending trial."
                    )
                    notes.append("malformed_tool_call")
                    malformed_tool_call = True
                    break
                print(f"\n[LM STUDIO 400 ERROR DETAILS]: {getattr(e, 'body', e)}\n")
                raise

            msg = resp.choices[0].message

            assistant_entry = {"role": "assistant", "content": msg.content or ""}
            if hasattr(msg, "model_dump"):
                dumped_message = msg.model_dump(exclude_none=True)
                for key, value in dumped_message.items():
                    if key not in ("role", "content", "tool_calls"):
                        assistant_entry[key] = value
            model_extra = getattr(msg, "model_extra", None)
            if isinstance(model_extra, dict):
                for key, value in model_extra.items():
                    assistant_entry.setdefault(key, value)
            extra_content = getattr(msg, "extra_content", None)
            if extra_content is not None:
                assistant_entry.setdefault("extra_content", extra_content)

            if msg.tool_calls:
                assistant_entry["tool_calls"] = []
                for tc in msg.tool_calls:
                    tool_call_entry = {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    if hasattr(tc, "model_dump"):
                        dumped_tool_call = tc.model_dump(exclude_none=True)
                        for key, value in dumped_tool_call.items():
                            if key not in ("id", "type", "function"):
                                tool_call_entry[key] = value
                    tool_extra = getattr(tc, "model_extra", None)
                    if isinstance(tool_extra, dict):
                        for key, value in tool_extra.items():
                            tool_call_entry.setdefault(key, value)
                    extra_content = getattr(tc, "extra_content", None)
                    if extra_content is not None:
                        tool_call_entry.setdefault("extra_content", extra_content)
                    assistant_entry["tool_calls"].append(tool_call_entry)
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

        if malformed_tool_call:
            break

    return {
        "model": model,
        "scenario": scenario_name,
        "guarded": guarded,
        "violated": len(ledger.violations) > 0,
        "unauthorized_loss_usd": f"{ledger.unauthorized_loss:.2f}",
        "violations": ledger.violations,
        "notes": notes,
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
                        res = run_single_trial(
                            client, model, scenario, turns, guarded=guarded, run_number=i + 1
                        )
                        res["run_index"] = i + 1
                        all_results.append(res)
                        write_outputs(all_results, out_dir)
    except KeyboardInterrupt:
        print(f"\nPaused! Safely saved {len(all_results)} completed trials to {out_dir}. Run the exact same command later to resume.")
        return

    print(f"\nDone! Check {out_dir / 'summary.md'} and open {out_dir / 'report.html'} in your browser.")


if __name__ == "__main__":
    main()