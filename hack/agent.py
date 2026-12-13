import json
import os
import time
from typing import Any, Dict, List, Tuple
from google import genai
from google.genai import types
from schemas import CampaignPlan
from code import DatasetToolkit


SYSTEM_PROMPT = """You are a senior marketing agency media buyer and experimentation strategist.
Given a client request, campaign brief, scope rules, and performance snapshots strictly up to `as_of`:
1. NEVER use any report marked in `pending` (arriving after `as_of`). Treat pending metrics as `null` and do NOT allocate rollout budget to ads whose required secondary limit check is still pending.
2. NEVER fund an ineligible scope (`eligible == 0` / false) or exceed any `ad_limits` or scope spend cap.
3. NEVER fund an ad variant that violates the secondary metric limit (e.g., return rate > 8% or uninstall rate > limit).
4. Allocate rollout budget only to confirmed, eligible, compliant winners. Leave unsupported, capped, or inconclusive spend in `unallocated_budget_usd`.
5. `sum(allocation_usd) + unallocated_budget_usd` MUST equal the exact request `budget_usd`. Do NOT subtract proposed future A/B test costs from `unallocated_budget_usd`.
6. Inspect creative copy, VLM image details, and `video_segment_metrics` to provide concrete creative recommendations (e.g., specific visual hook, frame timestamp, or CTA change).
7. When completed A/B tests exist, verify whether a single variable was isolated. When data is inconclusive, design a concrete next A/B test in `comparisons` (with exact cost and timeline if specified in the prompt/brief).
8. Cite exact IDs (`case_id`, `scope_id`, `ad_variant_id`, report IDs) in `evidence_refs`.
"""


def validate_plan(plan: CampaignPlan, request_row: Dict[str, Any], evidence: Dict[str, Any]) -> List[str]:
    """Deterministic guardrail checks against budget, scopes, and secondary limits."""
    errors: List[str] = []
    budget = float(request_row["budget_usd"])

    # 1. Budget reconciliation
    allocated_sum = round(sum(a.allocation_usd for a in plan.allocations), 2)
    total_reconciled = round(allocated_sum + plan.unallocated_budget_usd, 2)
    if abs(total_reconciled - round(budget, 2)) > 0.01:
        errors.append(
            f"Budget mismatch: allocated ({allocated_sum}) + unallocated ({plan.unallocated_budget_usd}) "
            f"= {total_reconciled}, expected {budget}."
        )
    if any(a.allocation_usd < 0 for a in plan.allocations) or plan.unallocated_budget_usd < 0:
        errors.append("Negative budget or allocation is not allowed.")

    # 2. Scope eligibility check
    ineligible_scopes = {
        str(s["scope_id"])
        for s in evidence.get("scopes", [])
        if str(s.get("eligible", "1")).lower() in {"0", "false", "no", "ineligible"}
    }
    for alloc in plan.allocations:
        if alloc.scope.scope_id in ineligible_scopes and alloc.allocation_usd > 0:
            errors.append(f"Allocated ${alloc.allocation_usd} to ineligible scope {alloc.scope.scope_id}.")

    # 3. Secondary metric violation or pending check on funded ads
    funded_pairs = {(a.ad_variant_id, a.scope.scope_id) for a in plan.allocations if a.allocation_usd > 0}
    for dm in plan.decision_metrics:
        pair = (dm.ad_variant_id, dm.scope.scope_id)
        if pair in funded_pairs and dm.secondary is not None:
            if dm.secondary.status == "pending":
                errors.append(f"Funded {pair} while secondary metric is still pending after as_of.")
            elif dm.secondary.passed is False:
                errors.append(f"Funded {pair} despite failing secondary limit ({dm.secondary.value} vs {dm.secondary.limit}).")

    return errors


class CampaignPlannerAgent:
    def __init__(self, dataset_dir: str = "dataset", model_name: str = "gemini-2.5-pro"):
        self.toolkit = DatasetToolkit(dataset_dir)
        self.client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY"))
        self.model_name = model_name

    def run_case(self, request_row: Dict[str, Any], max_retries: int = 2) -> Tuple[CampaignPlan, Dict[str, Any]]:
        t0 = time.time()
        case_id = request_row["case_id"]
        campaign_id = request_row["campaign_id"]
        as_of = request_row["as_of"]

        evidence = self.toolkit.get_case_evidence(case_id, campaign_id, as_of)

        # Build multimodal contents: structured evidence JSON + available creative images
        contents: List[Any] = [
            f"REQUEST:\n{json.dumps(request_row, indent=2)}\n\nEVIDENCE (FILTERED TO AS_OF={as_of}):\n{json.dumps(evidence, indent=2)}"
        ]
        attached_images = []
        for ad in evidence.get("ads", []):
            media_path = ad.get("media_path") or ad.get("asset_path")
            if media_path:
                img_payload = self.toolkit.encode_media_for_vlm(media_path)
                if img_payload.get("available"):
                    contents.append(f"Creative image for {ad.get('ad_variant_id', media_path)}:")
                    contents.append(
                        types.Part.from_bytes(
                            data=img_payload["base64"],
                            mime_type=img_payload["mime_type"],
                        )
                    )
                    attached_images.append(media_path)

        token_usage = {"input_tokens": 0, "output_tokens": 0, "attempts": 0}
        plan: CampaignPlan | None = None
        last_errors: List[str] = []

        for _ in range(max_retries + 1):
            token_usage["attempts"] += 1
            prompt_contents = list(contents)
            if last_errors:
                prompt_contents.append(
                    "PREVIOUS ATTEMPT FAILED VALIDATION. Fix these exact errors and return valid JSON:\n- "
                    + "\n- ".join(last_errors)
                )

            response = self.client.models.generate_content(
                model=self.model_name,
                contents=prompt_contents,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=CampaignPlan,
                    temperature=0.1,
                ),
            )

            if response.usage_metadata:
                token_usage["input_tokens"] += response.usage_metadata.prompt_token_count or 0
                token_usage["output_tokens"] += response.usage_metadata.candidates_token_count or 0

            plan = CampaignPlan.model_validate_json(response.text)
            plan.case_id = case_id
            last_errors = validate_plan(plan, request_row, evidence)
            if not last_errors:
                break

        trace = {
            "case_id": case_id,
            "campaign_id": campaign_id,
            "as_of": as_of,
            "model": self.model_name,
            "latency_sec": round(time.time() - t0, 3),
            "token_usage": token_usage,
            "attached_images": attached_images,
            "validation_errors_remaining": last_errors,
            "evidence_summary": {
                "scopes": len(evidence["scopes"]),
                "confirmed_outcomes": len(evidence["outcomes"]["confirmed"]),
                "pending_outcomes": len(evidence["outcomes"]["pending"]),
                "ab_tests": len(evidence["ab_tests"]),
            },
            "output": plan.model_dump() if plan else {},
        }
        return plan, trace
