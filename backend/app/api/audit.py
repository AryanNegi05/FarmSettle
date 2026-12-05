"""Audit console API (read-only, all roles that can read claims).

Surfaces the full decision timeline across all claims in a single response:
who made every status change, when, and why. Also exposes agent run history
so an auditor can replay what the AI recommended and compare it with what the
insurer actually approved.
"""
from fastapi import APIRouter, Depends
from app.models.user import UserRole
from app.core.deps import require_role
from app.services.firestore_service import firestore_service as fs

router = APIRouter(prefix="/api/audit", tags=["audit"])
READ_ROLES = (UserRole.insurer, UserRole.admin, UserRole.auditor)


@router.get("/summary")
def summary(current_user=Depends(require_role(*READ_ROLES))):
    """High-level counters: total decisions made, by whom, outcome breakdown."""
    claims = fs.list_claims()
    payments = fs.list_payments()

    decisions: list[dict] = []
    for c in claims:
        for h in c.get("history", []):
            if h.get("to") and h.get("by"):
                decisions.append({
                    "claim_id": c["id"],
                    "farm_id": c.get("farm_id"),
                    "policy_id": c.get("policy_id"),
                    "event_id": c.get("event_id"),
                    "at": h["at"],
                    "by": h["by"],
                    "from_status": h.get("from"),
                    "to_status": h["to"],
                    "reason": h.get("reason", ""),
                    "amount": c.get("recommended_amount", 0),
                    "outcome": c.get("outcome"),
                })

    # Outcome breakdown
    outcome_counts: dict[str, int] = {}
    for c in claims:
        s = c.get("status", "UNKNOWN")
        outcome_counts[s] = outcome_counts.get(s, 0) + 1

    # Unique decision makers
    makers: dict[str, int] = {}
    for d in decisions:
        makers[d["by"]] = makers.get(d["by"], 0) + 1

    total_paid = sum(float(p.get("amount", 0)) for p in payments)

    return {
        "total_claims": len(claims),
        "total_decisions": len(decisions),
        "total_payments": len(payments),
        "total_paid_inr": round(total_paid, 2),
        "outcome_breakdown": outcome_counts,
        "decision_makers": makers,
    }


@router.get("/decisions")
def all_decisions(current_user=Depends(require_role(*READ_ROLES))):
    """Every status-change event across all claims, newest first."""
    claims = fs.list_claims()

    decisions: list[dict] = []
    for c in claims:
        for h in c.get("history", []):
            if not (h.get("to") and h.get("by")):
                continue
            decisions.append({
                "claim_id": c["id"],
                "farm_id": c.get("farm_id"),
                "policy_id": c.get("policy_id"),
                "event_id": c.get("event_id"),
                "at": h["at"],
                "by": h["by"],
                "from_status": h.get("from"),
                "to_status": h["to"],
                "reason": h.get("reason", ""),
                "amount": c.get("recommended_amount", 0),
                "current_claim_status": c.get("status"),
                "outcome": c.get("outcome"),
                "agent_run_id": c.get("agent_run_id"),
            })

    decisions.sort(key=lambda d: d["at"], reverse=True)
    return decisions


@router.get("/claims/{claim_id}")
def claim_detail(claim_id: str, current_user=Depends(require_role(*READ_ROLES))):
    """Full claim record for audit: calculation inputs, all history, agent run id, payment."""
    from fastapi import HTTPException
    claim = fs.get_claim(claim_id)
    if not claim:
        raise HTTPException(status_code=404, detail="Claim not found")
    payment = fs.get_payment(claim_id)
    agent_run = None
    if claim.get("agent_run_id"):
        agent_run = fs.get_agent_run(claim["agent_run_id"])
    return {"claim": claim, "payment": payment, "agent_run": agent_run}


@router.get("/agent-runs")
def agent_runs(current_user=Depends(require_role(*READ_ROLES))):
    """All saved agent investigation runs (most recent 20)."""
    return fs.list_agent_runs()


@router.get("/payments")
def payments(current_user=Depends(require_role(*READ_ROLES))):
    """All simulated payment records."""
    from app.services import payments as pay_svc
    all_payments = fs.list_payments()
    all_claims = fs.list_claims()
    recon = pay_svc.reconcile(all_claims, all_payments)
    return {"payments": all_payments, "reconciliation": recon}
