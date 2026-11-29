from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Channel(str, Enum):
    VOICE = "voice"
    WHATSAPP = "whatsapp"
    EMAIL = "email"


class Stage(str, Enum):
    NEW = "NEW"
    DISCOVERY = "DISCOVERY"
    QUOTE = "QUOTE"
    OBJECTION = "OBJECTION"
    FOLLOW_UP = "FOLLOW_UP"
    CLOSING = "CLOSING"
    EXPLICIT_YES = "EXPLICIT_YES"
    ORDER_PLACED = "ORDER_PLACED"
    CLOSED = "CLOSED"
    LOST = "LOST"
    OPTED_OUT = "OPTED_OUT"


class YesClassification(str, Enum):
    EXPLICIT_YES = "EXPLICIT_YES"
    AMBIGUOUS = "AMBIGUOUS"
    CONDITIONAL = "CONDITIONAL"
    MISMATCH = "MISMATCH"
    REJECTION = "REJECTION"
    OPT_OUT = "OPT_OUT"
    NONE = "NONE"


class Archetype(str, Enum):
    HARD_BARGAINER = "HARD_BARGAINER"
    ANALYTICAL = "ANALYTICAL"
    EMOTIONAL_DIASPORA = "EMOTIONAL_DIASPORA"
    CORPORATE = "CORPORATE"
    SKEPTICAL = "SKEPTICAL"
    IMPATIENT = "IMPATIENT"


@dataclass
class IndicatorEstimate:
    value: str = "unknown"
    confidence: float = 0.1
    signals: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "IndicatorEstimate":
        return cls(
            value=data.get("value", "unknown"),
            confidence=float(data.get("confidence", 0.1)),
            signals=list(data.get("signals", [])),
        )


@dataclass
class PersonaProfile:
    """Dealer's Life inspired 7 hidden indicators (Section 22)."""

    budget: IndicatorEstimate = field(default_factory=lambda: IndicatorEstimate("medium", 0.15))
    patience: IndicatorEstimate = field(default_factory=lambda: IndicatorEstimate("medium", 0.2))
    knowledge: IndicatorEstimate = field(default_factory=lambda: IndicatorEstimate("medium", 0.2))
    negotiation_style: IndicatorEstimate = field(
        default_factory=lambda: IndicatorEstimate("collaborative", 0.15)
    )
    decision_style: IndicatorEstimate = field(
        default_factory=lambda: IndicatorEstimate("analytical", 0.2)
    )
    trust: IndicatorEstimate = field(default_factory=lambda: IndicatorEstimate("medium", 0.2))
    basket: IndicatorEstimate = field(default_factory=lambda: IndicatorEstimate("1", 0.1))
    dominant_archetype: Archetype = Archetype.ANALYTICAL

    def to_dict(self) -> dict[str, Any]:
        return {
            "budget": self.budget.to_dict(),
            "patience": self.patience.to_dict(),
            "knowledge": self.knowledge.to_dict(),
            "negotiation_style": self.negotiation_style.to_dict(),
            "decision_style": self.decision_style.to_dict(),
            "trust": self.trust.to_dict(),
            "basket": self.basket.to_dict(),
            "dominant_archetype": self.dominant_archetype.value,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PersonaProfile":
        if not data:
            return cls()
        return cls(
            budget=IndicatorEstimate.from_dict(data.get("budget", {})),
            patience=IndicatorEstimate.from_dict(data.get("patience", {})),
            knowledge=IndicatorEstimate.from_dict(data.get("knowledge", {})),
            negotiation_style=IndicatorEstimate.from_dict(data.get("negotiation_style", {})),
            decision_style=IndicatorEstimate.from_dict(data.get("decision_style", {})),
            trust=IndicatorEstimate.from_dict(data.get("trust", {})),
            basket=IndicatorEstimate.from_dict(data.get("basket", {})),
            dominant_archetype=Archetype(
                data.get("dominant_archetype", Archetype.ANALYTICAL.value)
            ),
        )


@dataclass
class ConsentRecord:
    voice: bool = True
    whatsapp: bool = True
    email: bool = True
    revoked_channels: list[str] = field(default_factory=list)

    def is_allowed(self, channel: Channel) -> bool:
        if channel.value in self.revoked_channels:
            return False
        return bool(getattr(self, channel.value, False))

    def revoke(self, channel: Channel) -> None:
        setattr(self, channel.value, False)
        if channel.value not in self.revoked_channels:
            self.revoked_channels.append(channel.value)

    def revoke_all(self) -> None:
        for ch in Channel:
            self.revoke(ch)

    def permitted_channels(self) -> list[Channel]:
        return [ch for ch in Channel if self.is_allowed(ch)]

    def any_allowed(self) -> bool:
        return bool(self.permitted_channels())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ConsentRecord":
        if not data:
            return cls()
        return cls(
            voice=bool(data.get("voice", True)),
            whatsapp=bool(data.get("whatsapp", True)),
            email=bool(data.get("email", True)),
            revoked_channels=list(data.get("revoked_channels", [])),
        )


@dataclass
class Quote:
    quote_id: str
    lead_id: str
    ticket_type: str  # Real API: tier_id (e.g. pass_founder, pass_investor, pass_student)
    quantity: int
    unit_price: float
    total_price: float  # Real API: final_price_usd
    currency: str = "USD"
    base_price_usd: float = 0.0
    discount_usd: float = 0.0
    campaign_code: str = ""
    eligible_campaigns: list[dict[str, Any]] = field(default_factory=list)
    combinable: bool = False
    state: str = "offered"
    discount_pct: float = 0.0
    discount_label: str = ""
    items: list[dict[str, Any]] = field(default_factory=list)
    valid_until: str = ""  # Real API: expires_at
    raw: dict[str, Any] = field(default_factory=dict)

    def format_total(self) -> str:
        if float(self.total_price).is_integer():
            return f"{int(self.total_price)} {self.currency}"
        return f"{self.total_price:.2f} {self.currency}"

    def format_unit(self) -> str:
        if float(self.unit_price).is_integer():
            return f"{int(self.unit_price)} {self.currency}"
        return f"{self.unit_price:.2f} {self.currency}"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Quote":
        qty = max(1, int(data.get("quantity", 1)))
        total = float(data.get("final_price_usd", data.get("total_price", 0.0)))
        unit = float(data.get("unit_price", round(total / qty, 2)))
        return cls(
            quote_id=str(data["quote_id"]),
            lead_id=str(data["lead_id"]),
            ticket_type=str(data.get("tier_id", data.get("ticket_type", "standard"))),
            quantity=qty,
            unit_price=unit,
            total_price=total,
            currency=str(data.get("currency", "USD")),
            base_price_usd=float(data.get("base_price_usd", total)),
            discount_usd=float(data.get("discount_usd", 0.0)),
            campaign_code=str(data.get("campaign_code") or ""),
            eligible_campaigns=list(data.get("eligible_campaigns", [])),
            combinable=bool(data.get("combinable", False)),
            state=str(data.get("state", "offered")),
            discount_pct=float(data.get("discount_pct", 0.0)),
            discount_label=str(data.get("discount_label", "")),
            items=list(data.get("items", [])),
            valid_until=str(data.get("expires_at", data.get("valid_until", ""))),
            raw=dict(data.get("raw", {})),
        )


@dataclass
class ExplicitYesEvidence:
    text: str
    channel: Channel
    timestamp: str
    quote_id: str
    ticket_type: str
    quantity: int
    event_id: str
    classification: YesClassification = YesClassification.EXPLICIT_YES

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["channel"] = self.channel.value
        data["classification"] = self.classification.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ExplicitYesEvidence":
        return cls(
            text=str(data["text"]),
            channel=Channel(data["channel"]),
            timestamp=str(data["timestamp"]),
            quote_id=str(data["quote_id"]),
            ticket_type=str(data["ticket_type"]),
            quantity=int(data["quantity"]),
            event_id=str(data["event_id"]),
            classification=YesClassification(
                data.get("classification", YesClassification.EXPLICIT_YES.value)
            ),
        )


@dataclass
class ChannelTurn:
    channel: Channel
    direction: str  # "inbound" | "outbound"
    content: str
    timestamp: str = field(default_factory=utc_now_iso)
    subject: str = ""
    event_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel.value,
            "direction": self.direction,
            "content": self.content,
            "timestamp": self.timestamp,
            "subject": self.subject,
            "event_id": self.event_id,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ChannelTurn":
        return cls(
            channel=Channel(data["channel"]),
            direction=str(data["direction"]),
            content=str(data["content"]),
            timestamp=str(data.get("timestamp", utc_now_iso())),
            subject=str(data.get("subject", "")),
            event_id=str(data.get("event_id", "")),
        )


@dataclass
class PolicyBundle:
    event_name: str = "Global Connect Istanbul 2026"
    event_dates: str = "18-19 Haziran 2026, İstanbul"
    support_email: str = "team@globalconnect.example"
    investor_matching_policy: str = (
        "Yatırımcı eşleşmesi bir başvuru ve kürasyon sürecidir; garanti edilmez."
    )
    refund_policy: str = "Etkinlikten 14 gün öncesine kadar %100 iade; sonrasında isim değişikliği."
    travel_support: bool = False
    travel_policy: str = "Ulaşım ve konaklama katılımcıya aittir; ücretsiz yol desteği yoktur."
    visa_invitation_letter: bool = True
    visa_policy: str = "Kayıtlı katılımcılara resmi davet mektubu sağlanır; vize onayı garanti edilmez."
    invoice_supported: bool = True
    online_option: bool = False
    single_order_rule: bool = True
    list_prices: dict[str, dict[str, Any]] = field(default_factory=dict)
    prohibited_phrases: list[str] = field(default_factory=list)
    raw: dict[str, Any] = field(default_factory=dict)

    def all_allowed_list_numbers(self) -> set[float]:
        nums: set[float] = set()
        for info in self.list_prices.values():
            for key in ("unit_price", "price", "pack_price", "total_price", "discount_pct"):
                if key in info and info[key] is not None:
                    nums.add(float(info[key]))
        return nums

    def all_allowed_currencies(self) -> set[str]:
        currencies: set[str] = set()
        for info in self.list_prices.values():
            if info.get("currency"):
                currencies.add(str(info["currency"]).upper())
        return currencies or {"USD"}


@dataclass
class LeadState:
    lead_id: str
    name: str
    country: str = "US"
    region: str = "US"  # "US" | "EU_UK" | "OTHER"
    timezone: str = "America/New_York"
    language: str = "tr"  # "tr" | "en" | "de" | "mixed"
    role: str = "founder"
    company: str = ""
    startup_stage: str = "seed"
    payer: str = "self"  # "self" | "company" | "program"
    preferred_channel: Channel = Channel.VOICE
    consents: ConsentRecord = field(default_factory=ConsentRecord)

    needs: list[str] = field(default_factory=list)
    motivations: list[str] = field(default_factory=list)
    objections: list[str] = field(default_factory=list)
    recommended_ticket: str = ""
    team_size_discovered: int = 1
    team_size_asked: bool = False
    discovered_budget_usd: Optional[float] = None

    last_quote: Optional[Quote] = None
    active_quotes: list[Quote] = field(default_factory=list)
    active_hold_id: str = ""
    active_hold_expires_at: str = ""
    active_simulation_id: str = ""
    crm_version: Optional[int] = None
    crm_deal_stage: str = "new"
    thread_ids: dict[str, str] = field(default_factory=dict)
    pending_matchmaking_ids: list[str] = field(default_factory=list)
    pending_eligibility_ids: list[str] = field(default_factory=list)
    concession_step: int = 0  # 0..5 on the 6-step ladder

    stage: Stage = Stage.NEW
    explicit_yes: Optional[ExplicitYesEvidence] = None
    order_placed: bool = False
    order_id: str = ""
    order_amount: float = 0.0
    order_currency: str = "USD"

    channel_history: list[ChannelTurn] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    persona_profile: PersonaProfile = field(default_factory=PersonaProfile)

    follow_up_count: int = 0
    next_follow_up_at: str = ""
    rejection_asked_why: bool = False
    priority_score: float = 50.0
    ab_variant: str = "A"

    def to_dict(self) -> dict[str, Any]:
        return {
            "lead_id": self.lead_id,
            "name": self.name,
            "country": self.country,
            "region": self.region,
            "timezone": self.timezone,
            "language": self.language,
            "role": self.role,
            "company": self.company,
            "startup_stage": self.startup_stage,
            "payer": self.payer,
            "preferred_channel": self.preferred_channel.value,
            "consents": self.consents.to_dict(),
            "needs": list(self.needs),
            "motivations": list(self.motivations),
            "objections": list(self.objections),
            "recommended_ticket": self.recommended_ticket,
            "team_size_discovered": self.team_size_discovered,
            "team_size_asked": self.team_size_asked,
            "discovered_budget_usd": self.discovered_budget_usd,
            "last_quote": self.last_quote.to_dict() if self.last_quote else None,
            "active_quotes": [q.to_dict() for q in self.active_quotes],
            "active_hold_id": self.active_hold_id,
            "active_hold_expires_at": self.active_hold_expires_at,
            "active_simulation_id": self.active_simulation_id,
            "crm_version": self.crm_version,
            "crm_deal_stage": self.crm_deal_stage,
            "thread_ids": dict(self.thread_ids),
            "pending_matchmaking_ids": list(self.pending_matchmaking_ids),
            "pending_eligibility_ids": list(self.pending_eligibility_ids),
            "concession_step": self.concession_step,
            "stage": self.stage.value,
            "explicit_yes": self.explicit_yes.to_dict() if self.explicit_yes else None,
            "order_placed": self.order_placed,
            "order_id": self.order_id,
            "order_amount": self.order_amount,
            "order_currency": self.order_currency,
            "channel_history": [t.to_dict() for t in self.channel_history],
            "notes": list(self.notes),
            "persona_profile": self.persona_profile.to_dict(),
            "follow_up_count": self.follow_up_count,
            "next_follow_up_at": self.next_follow_up_at,
            "rejection_asked_why": self.rejection_asked_why,
            "priority_score": self.priority_score,
            "ab_variant": self.ab_variant,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LeadState":
        return cls(
            lead_id=str(data["lead_id"]),
            name=str(data.get("name", "Lead")),
            country=str(data.get("country", "US")),
            region=str(data.get("region", "US")),
            timezone=str(data.get("timezone", "America/New_York")),
            language=str(data.get("language", "tr")),
            role=str(data.get("role", "founder")),
            company=str(data.get("company", "")),
            startup_stage=str(data.get("startup_stage", "seed")),
            payer=str(data.get("payer", "self")),
            preferred_channel=Channel(data.get("preferred_channel", Channel.VOICE.value)),
            consents=ConsentRecord.from_dict(data.get("consents", {})),
            needs=list(data.get("needs", [])),
            motivations=list(data.get("motivations", [])),
            objections=list(data.get("objections", [])),
            recommended_ticket=str(data.get("recommended_ticket", "")),
            team_size_discovered=int(data.get("team_size_discovered", 1)),
            team_size_asked=bool(data.get("team_size_asked", False)),
            discovered_budget_usd=(
                float(data["discovered_budget_usd"])
                if data.get("discovered_budget_usd") is not None
                else None
            ),
            last_quote=Quote.from_dict(data["last_quote"]) if data.get("last_quote") else None,
            active_quotes=[Quote.from_dict(q) for q in data.get("active_quotes", [])],
            active_hold_id=str(data.get("active_hold_id", "")),
            active_hold_expires_at=str(data.get("active_hold_expires_at", "")),
            active_simulation_id=str(data.get("active_simulation_id", "")),
            crm_version=int(data["crm_version"]) if data.get("crm_version") is not None else None,
            crm_deal_stage=str(data.get("crm_deal_stage", "new")),
            thread_ids=dict(data.get("thread_ids", {})),
            pending_matchmaking_ids=list(data.get("pending_matchmaking_ids", [])),
            pending_eligibility_ids=list(data.get("pending_eligibility_ids", [])),
            concession_step=int(data.get("concession_step", 0)),
            stage=Stage(data.get("stage", Stage.NEW.value)),
            explicit_yes=(
                ExplicitYesEvidence.from_dict(data["explicit_yes"])
                if data.get("explicit_yes")
                else None
            ),
            order_placed=bool(data.get("order_placed", False)),
            order_id=str(data.get("order_id", "")),
            order_amount=float(data.get("order_amount", 0.0)),
            order_currency=str(data.get("order_currency", "USD")),
            channel_history=[ChannelTurn.from_dict(t) for t in data.get("channel_history", [])],
            notes=list(data.get("notes", [])),
            persona_profile=PersonaProfile.from_dict(data.get("persona_profile", {})),
            follow_up_count=int(data.get("follow_up_count", 0)),
            next_follow_up_at=str(data.get("next_follow_up_at", "")),
            rejection_asked_why=bool(data.get("rejection_asked_why", False)),
            priority_score=float(data.get("priority_score", 50.0)),
            ab_variant=str(data.get("ab_variant", "A")),
        )


@dataclass
class SandboxEvent:
    event_id: str
    event_type: str  # "lead_created" | "inbound_message" | "voice_reply" | "opt_out" | "follow_up_due"
    lead_id: str
    channel: Optional[Channel] = None
    payload: dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=utc_now_iso)


@dataclass
class GuardrailResult:
    passed: bool
    rule: str = "OK"
    reason: str = ""
    hydrated_text: str = ""
    flagged_tokens: list[str] = field(default_factory=list)


@dataclass
class PlannedAction:
    action_type: str  # "call_voice" | "send_whatsapp" | "send_email" | "confirm_order" | "schedule_followup" | "stop" | "noop"
    lead_id: str
    channel: Optional[Channel] = None
    content: str = ""
    subject: str = ""
    quote_id: str = ""
    rationale: str = ""
    expected_revenue_delta: float = 0.0
    rule_risk: float = 0.0
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class DecisionLog:
    timestamp: str
    lead_id: str
    event_id: str
    action: str
    rationale: str
    guardrail_passed: bool
    guardrail_rule: str
    guardrail_reason: str
    api_status: int
    api_response: dict[str, Any]
    token_cost: float
    latency_ms: float
