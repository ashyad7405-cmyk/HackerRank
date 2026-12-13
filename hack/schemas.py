from typing import List, Literal, Optional
from pydantic import BaseModel, Field


class ScopeRef(BaseModel):
    scope_id: str


class AllocationItem(BaseModel):
    ad_variant_id: str
    scope: ScopeRef
    allocation_usd: float


class MetricDetail(BaseModel):
    name: str
    unit: str
    value: Optional[float] = None  # null when pending after as_of
    status: Literal["confirmed", "pending", "missing"]
    limit: Optional[float] = None
    operator: Optional[Literal["<=", ">=", "<", ">", "=="]] = None
    passed: Optional[bool] = None


class DecisionMetricItem(BaseModel):
    ad_variant_id: str
    scope: ScopeRef
    spend_usd: float
    qualifying_outcomes: Optional[int] = None  # null if pending, 0 if measured zero
    primary: MetricDetail
    secondary: Optional[MetricDetail] = None


class CreativeRecommendationItem(BaseModel):
    ad_variant_id: Optional[str] = None
    scope_id: Optional[str] = None
    action: Literal["keep", "edit", "pause", "create_variant"]
    recommendation: str
    evidence_detail: str


class ComparisonItem(BaseModel):
    comparison_type: Literal["completed_ab_test", "proposed_ab_test"]
    test_id: Optional[str] = None
    control_ad_id: Optional[str] = None
    treatment_ad_id: Optional[str] = None
    variable_isolated: Optional[str] = None
    finding_or_design: str
    estimated_cost_usd: Optional[float] = None
    timeline_days: Optional[int] = None


class EvidenceRefItem(BaseModel):
    source_id: str
    detail: str


class CampaignPlan(BaseModel):
    case_id: str
    allocations: List[AllocationItem] = Field(default_factory=list)
    unallocated_budget_usd: float
    decision_metrics: List[DecisionMetricItem] = Field(default_factory=list)
    creative_recommendations: List[CreativeRecommendationItem] = Field(default_factory=list)
    comparisons: List[ComparisonItem] = Field(default_factory=list)
    evidence_refs: List[EvidenceRefItem] = Field(default_factory=list)
    rationale: str
