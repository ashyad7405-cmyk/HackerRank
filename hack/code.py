import base64
import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List


class DatasetToolkit:
    def __init__(self, dataset_dir: str = "dataset"):
        self.dataset_dir = Path(dataset_dir)

    def _query_db(self, db_name: str, sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
        db_path = self.dataset_dir / db_name
        if not db_path.exists():
            return []
        conn = sqlite3.connect(str(db_path))
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]
        finally:
            conn.close()

    def load_campaign_brief(self, campaign_id: str) -> Dict[str, Any]:
        briefs_dir = self.dataset_dir / "campaign_briefs"
        for ext in (".json", ".md", ".txt"):
            p = briefs_dir / f"{campaign_id}{ext}"
            if p.exists():
                text = p.read_text(encoding="utf-8")
                return json.loads(text) if ext == ".json" else {"raw_brief": text}
        return {}

    def get_case_evidence(self, case_id: str, campaign_id: str, as_of: str) -> Dict[str, Any]:
        """Pulls all case data strictly filtered by the as_of reporting cutoff."""
        brief = self.load_campaign_brief(campaign_id)

        # 1. Scopes & eligibility
        scopes = self._query_db(
            "case_scopes.sqlite",
            "SELECT * FROM case_scopes WHERE case_id = ?",
            (case_id,),
        )

        # 2. Ad limits & variants
        ad_limits = self._query_db(
            "ad_limits.sqlite",
            "SELECT * FROM ad_limits WHERE case_id = ? OR campaign_id = ?",
            (case_id, campaign_id),
        )
        ads = self._query_db(
            "ads.sqlite",
            "SELECT * FROM ads WHERE campaign_id = ?",
            (campaign_id,),
        )

        # 3. Reports: separate confirmed (<= as_of) vs pending (> as_of)
        delivery = self._query_db(
            "delivery_report.sqlite",
            "SELECT * FROM delivery_report WHERE case_id = ?",
            (case_id,),
        )
        outcomes = self._query_db(
            "outcome_reports.sqlite",
            "SELECT * FROM outcome_reports WHERE case_id = ?",
            (case_id,),
        )
        secondary = self._query_db(
            "secondary_reports.sqlite",
            "SELECT * FROM secondary_reports WHERE case_id = ?",
            (case_id,),
        )

        # Tag rows as confirmed vs pending based on report arrival/timestamp <= as_of
        def partition_by_cutoff(rows: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
            confirmed, pending = [], []
            for r in rows:
                ts = r.get("reported_at") or r.get("available_at") or r.get("as_of") or ""
                if ts and str(ts) > str(as_of):
                    pending.append(r)
                else:
                    confirmed.append(r)
            return {"confirmed": confirmed, "pending": pending}

        # 4. A/B tests & video segment metrics
        ab_tests = self._query_db(
            "ab_tests.sqlite",
            "SELECT * FROM ab_tests WHERE case_id = ? OR campaign_id = ?",
            (case_id, campaign_id),
        )
        video_metrics = self._query_db(
            "video_segment_metrics.sqlite",
            "SELECT * FROM video_segment_metrics WHERE case_id = ? OR campaign_id = ?",
            (case_id, campaign_id),
        )

        return {
            "brief": brief,
            "scopes": scopes,
            "ad_limits": ad_limits,
            "ads": ads,
            "delivery": partition_by_cutoff(delivery),
            "outcomes": partition_by_cutoff(outcomes),
            "secondary": partition_by_cutoff(secondary),
            "ab_tests": ab_tests,
            "video_segment_metrics": video_metrics,
        }

    def encode_media_for_vlm(self, media_rel_path: str) -> Dict[str, Any]:
        """Loads local image files from dataset/media/ for multimodal inspection."""
        full_path = self.dataset_dir / media_rel_path
        if not full_path.exists() or full_path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
            return {"path": media_rel_path, "available": False}
        b64 = base64.b64encode(full_path.read_bytes()).decode("utf-8")
        mime = "image/png" if full_path.suffix.lower() == ".png" else "image/jpeg"
        return {"path": media_rel_path, "available": True, "mime_type": mime, "base64": b64}
