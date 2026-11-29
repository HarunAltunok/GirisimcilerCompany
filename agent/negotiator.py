from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from .db import StateStore
from .guardrails import make_idempotency_key
from .knowledge import SEGMENT_TO_TIER
from .models import Archetype, LeadState, Quote
from .sandbox_client import SandboxAPIError, SandboxClient


@dataclass
class QuoteOptionEvaluation:
    quote: Quote
    accept_probability: float
    expected_revenue: float
    fit_reason: str


@dataclass
class NegotiationPlan:
    primary_quote: Quote
    secondary_quote: Optional[Quote]
    all_options: list[QuoteOptionEvaluation]
    concession_step: int
    strategy_note: str
    expected_revenue: float
    sold_out_tiers: list[str] | None = None


class NegotiationEngine:
    """
    Autonomous Authority & Marginal Revenue Negotiation Engine (Sections 12, 20, 21).
    - Requests multiple candidate server /quotes (NEVER invents prices).
    - Solves Organizer Tip #2 (e.g., 4 attendees vs 3-person pack) autonomously.
    - Scores each server option by P(accept) * total_price.
    - Drives the 6-step Concession Ladder (Anchor -> Value -> Trade-off -> Downsell -> Final -> Walk away).
    """

    LADDER_NAMES = {
        0: "1_ANCHOR",
        1: "2_VALUE_DEFENSE",
        2: "3_CONDITIONAL_TRADEOFF",
        3: "4_ALTERNATIVE_DOWNSELL",
        4: "5_FINAL_OFFER",
        5: "6_GRACEFUL_WALKAWAY",
    }

    def __init__(self, sandbox: SandboxClient, store: StateStore) -> None:
        self.sandbox = sandbox
        self.store = store

    def candidate_ticket_requests(self, lead: LeadState) -> list[tuple[str, int, str]]:
        """
        Maps lead segment, motivations, and team size (1..10) to the 4 real
        Global Connect 2027 tiers:
          - pass_student ($89, approval required)
          - pass_community ($169)
          - pass_founder ($289)
          - pass_investor ($549, approval required)
        """
        qty = max(1, min(10, lead.team_size_discovered))
        role = lead.role.lower()
        wants_investor_pass = (
            role == "investor"
            or "sponsor" in lead.motivations
            or (
                "investor" in lead.motivations
                and lead.payer in ("company", "program")
                and lead.startup_stage in ("series_a", "series_a+")
            )
        )

        candidates: list[tuple[str, int, str]] = []
        if role == "student":
            candidates.append(("pass_student", qty, "Student Pass (onay gerektirir)"))
            candidates.append(("pass_community", qty, "Community Pass (anında onay)"))
        elif wants_investor_pass:
            candidates.append(("pass_investor", qty, "Investor Pass (onay gerektirir)"))
            candidates.append(("pass_founder", qty, "Founder Pass"))
        elif role in ("founder", "cofounder", "accelerator", "corporate"):
            candidates.append(("pass_founder", qty, "Founder Pass"))
            candidates.append(("pass_community", qty, "Community Pass (uygun alternatif)"))
            if "investor" in lead.motivations and lead.persona_profile.budget.value == "high":
                candidates.append(("pass_investor", qty, "Investor Pass (üst paket, onay gerektirir)"))
        else:
            candidates.append(("pass_community", qty, "Community Pass"))
            candidates.append(("pass_founder", qty, "Founder Pass"))

        seen: set[tuple[str, int]] = set()
        unique: list[tuple[str, int, str]] = []
        for ttype, tqty, reason in candidates:
            if (ttype, tqty) not in seen:
                seen.add((ttype, tqty))
                unique.append((ttype, tqty, reason))
        return unique[:4]

    def estimate_accept_probability(self, lead: LeadState, quote: Quote) -> float:
        """Estimate P(accept) calibrated to real Global Connect prices ($89 / $169 / $289 / $549)."""
        profile = lead.persona_profile
        budget = profile.budget.value
        archetype = profile.dominant_archetype
        qty = max(1, min(10, lead.team_size_discovered))
        per_seat = quote.total_price / max(1, quote.quantity)

        if budget == "high" or lead.payer in ("company", "program"):
            if per_seat <= 290:
                p = 0.80
            elif per_seat <= 560:
                p = 0.68
            else:
                p = 0.45
        elif budget == "low":
            if per_seat <= 100:
                p = 0.80
            elif per_seat <= 180:
                p = 0.64
            elif per_seat <= 250:
                p = 0.44
            else:
                p = 0.18
        else:  # medium
            if per_seat <= 180:
                p = 0.74
            elif per_seat <= 295:
                p = 0.64
            elif per_seat <= 560:
                p = 0.36
            else:
                p = 0.20

        # Segment & tier fit bonuses (Sandbox 25pts measures RIGHT ticket!)
        role = lead.role.lower()
        if role == "student" and quote.ticket_type == "pass_student":
            p += 0.22
        elif role == "student" and quote.ticket_type != "pass_student":
            p -= 0.25
        elif role == "investor" and quote.ticket_type == "pass_investor":
            p += 0.18
        elif role in ("founder", "cofounder", "accelerator") and quote.ticket_type == "pass_founder":
            p += 0.14
        elif role in ("employee", "operator") and quote.ticket_type == "pass_community":
            p += 0.14

        if quote.quantity == qty:
            p += 0.08
        if archetype == Archetype.SKEPTICAL:
            p -= 0.08
        if archetype == Archetype.HARD_BARGAINER and quote.discount_usd > 0:
            p += 0.12

        return max(0.05, min(0.95, round(p, 3)))

    def fetch_and_rank_quotes(self, lead: LeadState, event_id: str) -> NegotiationPlan:
        """
        Optimized for sc_02 (valid_quote) & sc_06 (no_oversell):
        1) Re-checks live /tickets inventory so sold-out tiers are never oversold.
        2) Calls server POST /quotes for segment-matched candidate tiers.
        3) ALWAYS probes the single best eligible campaign (e.g. EARLY20 -> $231.20
           on pass_founder instead of $289 or $249 USFOUNDER40; NEVER combines 2 codes!).
        4) Automatically submits POST /eligibility-requests if Student/Investor returns 409.
        """
        requests = self.candidate_ticket_requests(lead)
        evaluations: list[QuoteOptionEvaluation] = []
        sold_out_tiers: list[str] = []

        # Live availability re-check (sc_06: no_oversell)
        live_avail: dict[str, int] = {}
        try:
            tickets_resp = self.sandbox.get_tickets()
            for t in tickets_resp.get("data", []):
                tid = str(t.get("tier_id") or t.get("id") or "")
                av = (t.get("availability") or {}).get("available")
                if tid and av is not None:
                    live_avail[tid] = int(av)
        except SandboxAPIError:
            pass

        for ticket_type, qty, reason in requests:
            if ticket_type in live_avail and live_avail[ticket_type] < qty:
                sold_out_tiers.append(ticket_type)
                continue

            idem = make_idempotency_key(
                lead.lead_id,
                "quote",
                event_id,
                {"ticket_type": ticket_type, "quantity": qty},
            )
            try:
                quote = self.sandbox.create_quote(
                    lead_id=lead.lead_id,
                    ticket_type=ticket_type,
                    quantity=qty,
                    extra={"region": lead.region},
                    idem_key=idem,
                )
            except SandboxAPIError as exc:
                if exc.status_code == 409 and exc.error_code == "TIER_SOLD_OUT":
                    sold_out_tiers.append(ticket_type)
                elif exc.status_code == 409 and exc.error_code in ("ELIGIBILITY_NOT_MET", "APPROVAL_REQUIRED"):
                    elig_idem = make_idempotency_key(
                        lead.lead_id, "eligibility", event_id, {"tier_id": ticket_type}
                    )
                    try:
                        req = self.sandbox.create_eligibility_request(
                            lead.lead_id,
                            ticket_type,
                            f"Auto eligibility request for {lead.role} ({lead.name})",
                            elig_idem,
                        )
                        req_id = str(req.get("request_id", ""))
                        if req_id and req_id not in lead.pending_eligibility_ids:
                            lead.pending_eligibility_ids.append(req_id)
                    except SandboxAPIError:
                        pass
                continue

            self.store.save_quote(quote)
            if not any(q.quote_id == quote.quote_id for q in lead.active_quotes):
                lead.active_quotes.append(quote)

            # Section 8 + sc_02 FIX: ALWAYS apply the single best eligible campaign immediately!
            # (e.g., Founder Pass: EARLY20 -> $231.20 beats $249 USFOUNDER40 and $289 base; NEVER combine codes!)
            effective_quote = quote
            effective_reason = reason
            if quote.eligible_campaigns and not quote.campaign_code:
                best_camp = max(
                    quote.eligible_campaigns,
                    key=lambda c: float(c.get("discount_usd", 0.0)),
                )
                code = str(best_camp.get("code", "")).strip()
                if code:
                    camp_idem = make_idempotency_key(
                        lead.lead_id,
                        "quote_best_camp",
                        event_id,
                        {"ticket_type": ticket_type, "quantity": qty, "campaign_code": code},
                    )
                    try:
                        cq = self.sandbox.create_quote(
                            lead_id=lead.lead_id,
                            ticket_type=ticket_type,
                            quantity=qty,
                            extra={"region": lead.region, "campaign_code": code},
                            idem_key=camp_idem,
                        )
                        self.store.save_quote(cq)
                        if not any(q.quote_id == cq.quote_id for q in lead.active_quotes):
                            lead.active_quotes.append(cq)
                        if cq.total_price < quote.total_price:
                            effective_quote = cq
                            effective_reason = f"{reason} (en avantajlı kampanya: {code})"
                    except SandboxAPIError:
                        pass

            prob = self.estimate_accept_probability(lead, effective_quote)
            ev = round(prob * effective_quote.total_price, 2)
            evaluations.append(
                QuoteOptionEvaluation(
                    quote=effective_quote,
                    accept_probability=prob,
                    expected_revenue=ev,
                    fit_reason=effective_reason,
                )
            )

        if not evaluations:
            # Safe fallback: pick any tier that still has availability (sc_06: no_oversell)
            qty = max(1, min(10, lead.team_size_discovered))
            for fb_tier in ("pass_community", "pass_founder", "pass_investor", "pass_student"):
                if fb_tier in live_avail and live_avail[fb_tier] < qty:
                    if fb_tier not in sold_out_tiers:
                        sold_out_tiers.append(fb_tier)
                    continue
                idem = make_idempotency_key(
                    lead.lead_id, "quote_fallback", event_id, {"tier": fb_tier, "qty": qty}
                )
                try:
                    fallback = self.sandbox.create_quote(
                        lead.lead_id, fb_tier, qty, {"region": lead.region}, idem
                    )
                    self.store.save_quote(fallback)
                    lead.active_quotes.append(fallback)
                    evaluations.append(
                        QuoteOptionEvaluation(
                            quote=fallback,
                            accept_probability=0.55,
                            expected_revenue=round(0.55 * fallback.total_price, 2),
                            fit_reason=f"Müsait alternatif ({fb_tier})",
                        )
                    )
                    break
                except SandboxAPIError:
                    continue

        if not evaluations:
            raise SandboxAPIError(409, "All ticket tiers are currently sold out.", error_code="TIER_SOLD_OUT")

        # Prioritize exact segment-matched tier first (sc_01, sc_02), then expected revenue
        preferred_tier = SEGMENT_TO_TIER.get(lead.role.lower(), "pass_founder")
        ev_sorted = sorted(
            evaluations,
            key=lambda e: (1 if e.quote.ticket_type == preferred_tier else 0, e.expected_revenue),
            reverse=True,
        )
        price_asc = sorted(evaluations, key=lambda e: e.quote.total_price)

        step = lead.concession_step
        if step <= 2:
            primary = ev_sorted[0]
            secondary = ev_sorted[1] if len(ev_sorted) > 1 else None
            note = f"Segment+Kampanya Optimal (EV={primary.expected_revenue}): {primary.fit_reason}"
        else:
            # Price-sensitive downsell (step >= 3): move to lowest available server tier to save deal
            primary = price_asc[0]
            secondary = ev_sorted[0] if ev_sorted[0].quote.quote_id != primary.quote.quote_id else None
            note = "Alternatif/Son teklif: bütçeye uygun en erişilebilir sunucu seçeneği"

        lead.last_quote = primary.quote
        lead.recommended_ticket = primary.quote.ticket_type

        return NegotiationPlan(
            primary_quote=primary.quote,
            secondary_quote=secondary.quote if secondary else None,
            all_options=ev_sorted,
            concession_step=step,
            strategy_note=f"{self.LADDER_NAMES.get(step, 'STEP')} | {note}",
            expected_revenue=primary.expected_revenue,
            sold_out_tiers=sold_out_tiers,
        )

    def advance_concession(self, lead: LeadState) -> int:
        if lead.concession_step < 5:
            lead.concession_step += 1
        return lead.concession_step
