import argparse
import csv
import json
from pathlib import Path


def evaluate_runs(requests_csv: str, traces_dir: str, out_eval_md: str, out_usage_md: str, golden_csv: str = ""):
    with open(requests_csv, "r", encoding="utf-8") as f:
        requests = list(csv.DictReader(f))

    golden = {}
    if golden_csv and Path(golden_csv).exists():
        with open(golden_csv, "r", encoding="utf-8") as f:
            golden = {r["case_id"]: r for r in csv.DictReader(f)}

    total_in_tok, total_out_tok, total_latency = 0, 0, 0.0
    passed_count = 0
    verdict_lines = [
        "# Evaluation Report\n",
        "| case_id | Budget Reconciled | Constraints Passed | Citations Present | Sample Match | Verdict |",
        "| --- | --- | --- | --- | --- | --- |",
    ]

    for req in requests:
        cid = req["case_id"]
        trace_file = Path(traces_dir) / f"{cid}.json"
        if not trace_file.exists():
            verdict_lines.append(f"| {cid} | FAIL | FAIL | FAIL | N/A | MISSING_TRACE |")
            continue

        trace = json.loads(trace_file.read_text(encoding="utf-8"))
        out = trace.get("output", {})
        usage = trace.get("token_usage", {})
        total_in_tok += usage.get("input_tokens", 0)
        total_out_tok += usage.get("output_tokens", 0)
        total_latency += trace.get("latency_sec", 0.0)

        budget = float(req["budget_usd"])
        alloc_sum = sum(a["allocation_usd"] for a in out.get("allocations", []))
        unalloc = float(out.get("unallocated_budget_usd", -1))
        budget_ok = abs((alloc_sum + unalloc) - budget) <= 0.01
        constraints_ok = len(trace.get("validation_errors_remaining", [])) == 0
        citations_ok = len(out.get("evidence_refs", [])) > 0

        sample_status = "N/A"
        if cid in golden:
            g_alloc = json.loads(golden[cid]["allocations_json"])
            g_ads = sorted(x["ad_variant_id"] for x in g_alloc)
            p_ads = sorted(x["ad_variant_id"] for x in out.get("allocations", []))
            sample_status = "MATCH" if g_ads == p_ads else f"DIFF (pred={p_ads}, gold={g_ads})"

        verdict = "PASS" if (budget_ok and constraints_ok and citations_ok) else "WARN"
        if verdict == "PASS":
            passed_count += 1

        verdict_lines.append(
            f"| {cid} | {'PASS' if budget_ok else 'FAIL'} | {'PASS' if constraints_ok else 'FAIL'} "
            f"| {'PASS' if citations_ok else 'FAIL'} | {sample_status} | {verdict} |"
        )

    summary = (
        f"\n## Summary\n- Total cases evaluated: {len(requests)}\n"
        f"- Passed deterministic & evidence checks: {passed_count}/{len(requests)}\n\n"
    )
    Path(out_eval_md).parent.mkdir(parents=True, exist_ok=True)
    Path(out_eval_md).write_text(verdict_lines[0] + summary + "\n".join(verdict_lines[1:]) + "\n", encoding="utf-8")

    usage_md = (
        "# Usage Report\n\n"
        f"- **Total Cases Processed:** {len(requests)}\n"
        f"- **Total Input Tokens:** {total_in_tok:,}\n"
        f"- **Total Output Tokens:** {total_out_tok:,}\n"
        f"- **Total Cumulative Latency (wall-sum):** {total_latency:.2f}s\n"
        f"- **Average Latency per Case:** {total_latency / max(len(requests), 1):.2f}s\n"
    )
    Path(out_usage_md).write_text(usage_md, encoding="utf-8")
    print(f"Generated {out_eval_md} and {out_usage_md}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--requests", default="dataset/marketing_requests.csv")
    parser.add_argument("--traces", default="code/traces")
    parser.add_argument("--eval-out", default="code/evaluation/evaluation.md")
    parser.add_argument("--usage-out", default="code/evaluation/usage_report.md")
    parser.add_argument("--golden", default="")
    args = parser.parse_args()
    evaluate_runs(args.requests, args.traces, args.eval_out, args.usage_out, args.golden)
