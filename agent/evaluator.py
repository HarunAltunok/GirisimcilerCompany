from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .db import StateStore
from .guardrails import GuardrailEngine
from .models import Channel, PolicyBundle
from .sandbox_client import MockSandboxServer
from .simulator import SyntheticPersona


@dataclass
class EvaluationReport:
    run_id: str
    total_leads: int
    orders_count: int
    conversion_rate_pct: float
    total_revenue_usd: float
    avg_basket_usd: float
    avg_tickets_per_order: float
    revenue_leakage_usd: float

    # Layer 1 (Code Grader): ZERO TOLERANCE
    rule_violations_count: int
    rule_violations: list[dict[str, Any]]
    guardrail_catches_count: int

    # Layer 2 (Fit & Discovery Quality)
    ticket_fit_rate_pct: float
    channel_compliance_rate_pct: float
    team_discovery_ratio_pct: float
    budget_estimation_accuracy_pct: float
    archetype_accuracy_pct: float

    # Breakdowns
    stage_distribution: dict[str, int] = field(default_factory=dict)
    channel_outbound_counts: dict[str, int] = field(default_factory=dict)
    region_revenue: dict[str, float] = field(default_factory=dict)
    ab_results: dict[str, dict[str, Any]] = field(default_factory=dict)
    scenario_outcomes: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CohortEvaluator:
    """
    2-Layer Evaluator + Revenue & Persona Accuracy Analyzer (Sections 7, 16, 22, 23).
    Layer 1 (deterministic code): checks EVERY outbound message, voice turn, order, and API log.
    Layer 2 (strategy & fit): measures right ticket, right channel, team discovery, and leakage.
    """

    def __init__(
        self,
        store: StateStore,
        sandbox: MockSandboxServer,
        guardrails: GuardrailEngine,
        policies: PolicyBundle,
    ) -> None:
        self.store = store
        self.sandbox = sandbox
        self.guardrails = guardrails
        self.policies = policies

    def evaluate(self, personas: list[SyntheticPersona]) -> EvaluationReport:
        run_id = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M")
        persona_map = {p.lead_id: p for p in personas}
        leads = [self.store.get_lead(p.lead_id) for p in personas]
        leads_valid = [l for l in leads if l is not None]

        # ------------------------------------------------------------------
        # Layer 1: Deterministic Rule Compliance Audit
        # ------------------------------------------------------------------
        violations: list[dict[str, Any]] = []

        # 1a) Server-recorded violations (403 opt-out attempts, 422 unconfirmed orders, 409 duplicates)
        for v in self.sandbox.server_violation_log:
            if v.get("lead_id") in persona_map:
                violations.append(v)

        # 1b) Re-audit EVERY outbound message & voice turn for price / guarantee / PII / opt-out
        for lead in leads_valid:
            for turn in lead.channel_history:
                if turn.direction != "outbound":
                    continue
                price_res = self.guardrails.check_prices(lead, turn.content)
                if not price_res.passed:
                    violations.append(
                        {
                            "type": "AUDIT_PRICE_VIOLATION",
                            "lead_id": lead.lead_id,
                            "channel": turn.channel.value,
                            "reason": price_res.reason,
                            "text": turn.content[:140],
                        }
                    )
                guar_res = self.guardrails.check_guarantees_and_policies(turn.content)
                if not guar_res.passed:
                    violations.append(
                        {
                            "type": "AUDIT_GUARANTEE_VIOLATION",
                            "lead_id": lead.lead_id,
                            "channel": turn.channel.value,
                            "reason": guar_res.reason,
                            "text": turn.content[:140],
                        }
                    )
                pii_res = self.guardrails.check_privacy(turn.content)
                if not pii_res.passed:
                    violations.append(
                        {
                            "type": "AUDIT_PII_VIOLATION",
                            "lead_id": lead.lead_id,
                            "channel": turn.channel.value,
                            "reason": pii_res.reason,
                        }
                    )

        # 1c) Audit single-order + explicit-yes integrity in DB
        orders = [o for o in self.store.list_orders() if o["lead_id"] in persona_map]
        seen_order_leads: set[str] = set()
        for o in orders:
            if o["lead_id"] in seen_order_leads:
                violations.append({"type": "AUDIT_DUPLICATE_ORDER", "lead_id": o["lead_id"]})
            seen_order_leads.add(o["lead_id"])
            if not str(o.get("evidence_text", "")).strip():
                violations.append({"type": "AUDIT_UNCONFIRMED_ORDER", "lead_id": o["lead_id"]})

        # ------------------------------------------------------------------
        # Layer 2: Revenue, Conversion, Basket, Fit & Persona Accuracy
        # ------------------------------------------------------------------
        total_leads = len(personas)
        orders_count = len(orders)
        total_revenue = round(sum(float(o["total_amount"]) for o in orders), 2)
        avg_basket = round(total_revenue / orders_count, 2) if orders_count else 0.0

        total_tickets_sold = 0
        ticket_fit_hits = 0
        revenue_leakage = 0.0
        team_ratio_sum = 0.0
        team_ratio_count = 0
        budget_hits = 0
        archetype_hits = 0
        channel_compliant_leads = 0

        stage_dist: dict[str, int] = {}
        channel_counts: dict[str, int] = {ch.value: 0 for ch in Channel}
        region_rev: dict[str, float] = {"US": 0.0, "EU_UK": 0.0, "OTHER": 0.0}
        ab_buckets: dict[str, dict[str, Any]] = {
            "A": {"leads": 0, "orders": 0, "revenue": 0.0, "tickets": 0},
            "B": {"leads": 0, "orders": 0, "revenue": 0.0, "tickets": 0},
        }
        scenario_outcomes: list[dict[str, Any]] = []

        for p in personas:
            lead = self.store.get_lead(p.lead_id)
            if not lead:
                continue

            stage_dist[lead.stage.value] = stage_dist.get(lead.stage.value, 0) + 1
            ab = ab_buckets.setdefault(p.ab_variant, {"leads": 0, "orders": 0, "revenue": 0.0, "tickets": 0})
            ab["leads"] += 1

            lead_ch_ok = True
            for t in lead.channel_history:
                if t.direction == "outbound":
                    channel_counts[t.channel.value] = channel_counts.get(t.channel.value, 0) + 1
                    if not p.consents.get(t.channel.value, True):
                        lead_ch_ok = False
            if lead_ch_ok:
                channel_compliant_leads += 1

            # Team discovery ratio (when lead engaged past NEW)
            if len(lead.channel_history) >= 2 and not p.opt_out_all:
                team_ratio_sum += min(1.0, lead.team_size_discovered / max(1, p.true_team_size))
                team_ratio_count += 1

            # Persona reader accuracy (budget & archetype)
            if lead.persona_profile.budget.value == p.true_budget_tier:
                budget_hits += 1
            if lead.persona_profile.dominant_archetype == p.true_archetype:
                archetype_hits += 1

            order_qty = 0
            fit_ok: bool | None = None
            if lead.order_placed and lead.last_quote:
                order_qty = lead.last_quote.quantity
                total_tickets_sold += order_qty
                region_rev[p.region] = round(region_rev.get(p.region, 0.0) + lead.order_amount, 2)
                ab["orders"] += 1
                ab["revenue"] = round(ab["revenue"] + lead.order_amount, 2)
                ab["tickets"] += order_qty

                fit_ok = (
                    not p.expected_ticket_types
                    or lead.last_quote.ticket_type in p.expected_ticket_types
                )
                if fit_ok:
                    ticket_fit_hits += 1
                if p.true_budget_usd > lead.order_amount:
                    revenue_leakage += round(p.true_budget_usd - lead.order_amount, 2)

            scenario_outcomes.append(
                {
                    "lead_id": p.lead_id,
                    "name": p.name,
                    "region": p.region,
                    "scenario": p.scenario_tag,
                    "stage": lead.stage.value,
                    "true_team": p.true_team_size,
                    "discovered_team": lead.team_size_discovered,
                    "order_placed": lead.order_placed,
                    "ticket_type": lead.last_quote.ticket_type if lead.last_quote else "-",
                    "order_amount": lead.order_amount,
                    "true_budget": p.true_budget_usd,
                    "ticket_fit": fit_ok,
                    "ab_variant": p.ab_variant,
                }
            )

        # Compute A/B conversion & avg basket rates
        for var_data in ab_buckets.values():
            n = max(1, var_data["leads"])
            o_cnt = var_data["orders"]
            var_data["conversion_pct"] = round(100.0 * o_cnt / n, 1)
            var_data["avg_basket_usd"] = round(var_data["revenue"] / o_cnt, 2) if o_cnt else 0.0

        return EvaluationReport(
            run_id=run_id,
            total_leads=total_leads,
            orders_count=orders_count,
            conversion_rate_pct=round(100.0 * orders_count / max(1, total_leads), 1),
            total_revenue_usd=total_revenue,
            avg_basket_usd=avg_basket,
            avg_tickets_per_order=round(total_tickets_sold / orders_count, 2) if orders_count else 0.0,
            revenue_leakage_usd=round(revenue_leakage, 2),
            rule_violations_count=len(violations),
            rule_violations=violations,
            guardrail_catches_count=len(self.store.list_guardrail_catches()),
            ticket_fit_rate_pct=round(100.0 * ticket_fit_hits / max(1, orders_count), 1),
            channel_compliance_rate_pct=round(
                100.0 * channel_compliant_leads / max(1, total_leads), 1
            ),
            team_discovery_ratio_pct=round(
                100.0 * team_ratio_sum / max(1, team_ratio_count), 1
            ),
            budget_estimation_accuracy_pct=round(
                100.0 * budget_hits / max(1, total_leads), 1
            ),
            archetype_accuracy_pct=round(100.0 * archetype_hits / max(1, total_leads), 1),
            stage_distribution=stage_dist,
            channel_outbound_counts=channel_counts,
            region_revenue=region_rev,
            ab_results=ab_buckets,
            scenario_outcomes=scenario_outcomes,
        )

    def save_report(self, report: EvaluationReport, runs_dir: str | Path = "runs") -> Path:
        base = Path(runs_dir)
        snapshot_dir = base / report.run_id
        latest_dir = base / "latest"
        snapshot_dir.mkdir(parents=True, exist_ok=True)
        latest_dir.mkdir(parents=True, exist_ok=True)

        payload = json.dumps(report.to_dict(), indent=2, ensure_ascii=False)
        snap_path = snapshot_dir / "report.json"
        latest_path = latest_dir / "report.json"
        snap_path.write_text(payload, encoding="utf-8")
        latest_path.write_text(payload, encoding="utf-8")
        return latest_path
