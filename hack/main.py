import argparse
import csv
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from agent import CampaignPlannerAgent
from schemas import CampaignPlan

CSV_COLUMNS = [
    "case_id",
    "allocations_json",
    "unallocated_budget_usd",
    "decision_metrics_json",
    "creative_recommendations_json",
    "comparisons_json",
    "evidence_refs_json",
    "rationale",
]


def serialize_row(plan: CampaignPlan) -> dict:
    def compact_json(items: list) -> str:
        return json.dumps([item.model_dump() for item in items], separators=(",", ":"), ensure_ascii=False)

    # Format unallocated_budget_usd cleanly (int if whole number, else float)
    unalloc = int(plan.unallocated_budget_usd) if plan.unallocated_budget_usd.is_integer() else round(plan.unallocated_budget_usd, 2)

    return {
        "case_id": plan.case_id,
        "allocations_json": compact_json(plan.allocations),
        "unallocated_budget_usd": unalloc,
        "decision_metrics_json": compact_json(plan.decision_metrics),
        "creative_recommendations_json": compact_json(plan.creative_recommendations),
        "comparisons_json": compact_json(plan.comparisons),
        "evidence_refs_json": compact_json(plan.evidence_refs),
        "rationale": " ".join(plan.rationale.split()),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="dataset/marketing_requests.csv")
    parser.add_argument("--output", default="output.csv")
    parser.add_argument("--traces-dir", default="code/traces")
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()

    traces_path = Path(args.traces_dir)
    traces_path.mkdir(parents=True, exist_ok=True)

    with open(args.input, "r", encoding="utf-8") as f:
        requests = list(csv.DictReader(f))

    agent = CampaignPlannerAgent(dataset_dir="dataset")
    results_by_id = {}

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        future_map = {pool.submit(agent.run_case, row): row["case_id"] for row in requests}
        for future in as_completed(future_map):
            cid = future_map[future]
            plan, trace = future.result()
            results_by_id[cid] = serialize_row(plan)
            (traces_path / f"{cid}.json").write_text(json.dumps(trace, indent=2), encoding="utf-8")

    # Write in exact input row order with LF line endings
    with open(args.output, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in requests:
            writer.writerow(results_by_id[row["case_id"]])

    print(f"Wrote {len(requests)} rows to {args.output}")


if __name__ == "__main__":
    main()
