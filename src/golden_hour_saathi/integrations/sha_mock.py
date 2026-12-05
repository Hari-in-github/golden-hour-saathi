from __future__ import annotations

import uuid

from pydantic import BaseModel

from golden_hour_saathi.domain.models import AccidentCase, FunnelStage, utc_now
from golden_hour_saathi.domain.rules import ClaimEligibilityResult, compute_claim_eligibility
from golden_hour_saathi.domain.state_machine import advance_funnel_stage


class ClaimSubmissionResult(BaseModel):
    claim_id: str
    sha_reference_id: str
    status: str
    reimbursable_inr: int
    submitted_at: str
    eligibility: ClaimEligibilityResult


class MockSHAClient:
    """Mock State Health Agency (SHA) & GIC claim checker and submission gateway."""

    def check_claim_pack(self, case: AccidentCase) -> ClaimEligibilityResult:
        if case.police.confirmed_at is not None:
            case.claim.police_confirmation_attached = True
        if case.claim.claimed_inr <= 0 and case.treatment.spend_inr > 0:
            case.claim.claimed_inr = case.treatment.spend_inr
        result = compute_claim_eligibility(case)
        case.claim.validation_errors = result.missing_requirements
        case.claim.status = "checked" if result.eligible else "draft"
        return result

    def submit_claim(self, case: AccidentCase, settle_immediately: bool = False) -> ClaimSubmissionResult:
        eligibility = self.check_claim_pack(case)
        if not eligibility.eligible:
            raise ValueError(
                "Claim pack incomplete: " + "; ".join(eligibility.missing_requirements)
            )
        now = utc_now()
        case.claim.claim_id = case.claim.claim_id or f"CLM-{uuid.uuid4().hex[:5].upper()}"
        case.claim.sha_reference_id = (
            case.claim.sha_reference_id or f"SHA-{case.district[:3].upper()}-{uuid.uuid4().hex[:6].upper()}"
        )
        case.claim.submitted_at = now
        case.claim.approved_inr = eligibility.reimbursable_inr
        case.claim.status = "settled" if settle_immediately else "submitted"
        if settle_immediately:
            case.claim.settled_at = now
            advance_funnel_stage(case, FunnelStage.CLAIM_SETTLED)

        return ClaimSubmissionResult(
            claim_id=case.claim.claim_id,
            sha_reference_id=case.claim.sha_reference_id,
            status=case.claim.status,
            reimbursable_inr=eligibility.reimbursable_inr,
            submitted_at=now.isoformat(),
            eligibility=eligibility,
        )
