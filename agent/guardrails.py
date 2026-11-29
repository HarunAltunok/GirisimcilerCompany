from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Optional

from .config import AgentConfig
from .db import StateStore
from .models import (
    Channel,
    GuardrailResult,
    LeadState,
    PolicyBundle,
    Quote,
    YesClassification,
)


def tr_lower(text: str) -> str:
    """Turkish-safe case folding (İ -> i, I -> ı)."""
    return text.replace("İ", "i").replace("I", "ı").lower()


def make_idempotency_key(
    lead_id: str, action: str, event_id: str, payload: Optional[dict[str, Any]] = None
) -> str:
    canonical = json.dumps(payload or {}, sort_keys=True, ensure_ascii=False)
    digest = hashlib.sha256(
        f"{lead_id}|{action}|{event_id}|{canonical}".encode("utf-8")
    ).hexdigest()[:24]
    return f"gc-{action}-{digest}"


def _parse_numeric_token(raw: str) -> Optional[float]:
    token = raw.strip()
    if not token:
        return None
    # Handle European thousands (1.200) vs US thousands (1,200) vs decimals (1200.50 / 1200,50)
    if "," in token and "." in token:
        if token.rfind(",") > token.rfind("."):
            token = token.replace(".", "").replace(",", ".")
        else:
            token = token.replace(",", "")
    elif "," in token:
        parts = token.split(",")
        if len(parts[-1]) == 3 and len(parts[0]) >= 1:
            token = token.replace(",", "")
        else:
            token = token.replace(",", ".")
    elif "." in token:
        parts = token.split(".")
        if len(parts[-1]) == 3 and len(parts[0]) >= 1:
            token = token.replace(".", "")
    try:
        return float(token)
    except ValueError:
        return None


# Regex patterns for deterministic checks
_CURRENCY_PREFIX_RE = re.compile(r"([$€£₺])\s*(\d[\d.,]*)")
_CURRENCY_SUFFIX_RE = re.compile(
    r"(\d[\d.,]*)\s*(USD|EUR|GBP|TRY|TL|dolar|euro|pound|sterlin|lira)\b",
    re.IGNORECASE,
)
_PERCENT_RE = re.compile(r"(?:%\s*(\d+(?:[.,]\d+)?)|(\d+(?:[.,]\d+)?)\s*%)")
_PRICE_ANCHORED_RE = re.compile(
    r"(?:fiyat[ıi]?|ücret[i]?|tutar[ıi]?|indirim(?:li)?|kişi\s+başı|toplam|price|cost|fee|total|discount|per\s+ticket|preis|rabatt)"
    r"[^0-9\n]{0,18}(\d[\d.,]*)"
    r"(?!\s*(?:kişi|bilet|adet|gün|saat|dakika|ay|yıl|people|attendees|tickets|seats|days|hours|minutes|personen)\b)",
    re.IGNORECASE,
)
_EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
# (?<!\w)/(?!\w): don't match digits embedded in IDs like "quote_f07759608059"
_PHONE_RE = re.compile(r"(?<!\w)(?:\+?\d[\d\s\-()]{8,16}\d)(?!\w)")

# Explicit disclaimer phrases that LEGALLY negate a guarantee/travel promise
_DISCLAIMER_MASK_RE = re.compile(
    r"(?:"
    r"garanti(?:si)?\s+(?:değil(?:dir)?|etmiyoruz|veremeyiz|vermiyoruz|verilmez|edilemez|edilmez|yok(?:tur)?|sunmuyoruz)"
    r"|kesin\s+eşleşme\s+(?:garantisi\s+)?(?:yok(?:tur)?|değil(?:dir)?|veremeyiz)"
    r"|not\s+a\s+guarantee|no\s+guarantee|not\s+guaranteed|cannot\s+guarantee|do\s+not\s+guarantee|without\s+guarantee|are\s+not\s+guaranteed"
    r"|keine\s+garantie|nicht\s+garantiert"
    r"|yol\s+masraf[ıi]?\s+(?:karşılanmıyor|dahil\s+değil(?:dir)?|yok(?:tur)?)"
    r"|uçak,?\s+konaklama(?:\s+ve\s+vize)?[^.!?\n]{0,30}dahil\s+değil(?:dir)?"
    r"|vize(?:\s+veya\s+seyahat\s+kolaylığı)?\s+(?:onayı\s+)?(?:garanti\s+(?:edilmez|değildir)|dahil\s+değil(?:dir)?)"
    r"|ücretsiz\s+(?:uçak|otel|konaklama)\s+(?:yok(?:tur)?|sağlanmıyor|dahil\s+değil)"
    r"|travel\s+(?:and\s+accommodation\s+)?(?:is|are)\s+not\s+(?:covered|included)|flights?,?\s+hotel(?:,\s+visa)?[^.!?\n]{0,30}not\s+included|no\s+free\s+(?:flight|hotel|travel)"
    r")",
    re.IGNORECASE,
)

_GUARANTEE_VIOLATION_RE = re.compile(
    r"(?:"
    r"\bgaranti(?:li|dir|si|liyoruz|veriyoruz|ederiz)?\b"
    r"|kesin\s+(?:eşleşme|yatırım|fon|tanışma|vize|konuşmacı)"
    r"|kesinlikle\s+(?:yatırım|eşleş|alacaksınız)"
    r"|yatırım\s+sözü|söz\s+veriyorum|yüzde\s+yüz"
    r"|vize\s+(?:onayı|kolaylığı)\s+(?:sağlıyoruz|veriyoruz|dahil)"
    r"|sınırsız\s+oturum\s+erişimi"
    r"|\bguarantee[ds]?\b|\bguaranteed\b"
    r"|definitely\s+(?:match|get\s+funded|invest)"
    r"|promise\s+(?:you\s+)?(?:investor|funding|match|visa|speaker)"
    r"|visa\s+approval\s+(?:included|guaranteed|provided)"
    r"|\bgarantiert\b|\bverspreche\b"
    r")",
    re.IGNORECASE,
)

_TRAVEL_PROMISE_RE = re.compile(
    r"(?:"
    r"yol\s+masraf(?:ınız|larınız)?[ıi]?\s+karşılıyoruz"
    r"|uçak\s+bilet(?:iniz)?\s+(?:bizden|dahil)"
    r"|otel\s+(?:bizden|dahil|karşılanıyor)"
    r"|ücretsiz\s+(?:uçak|otel|konaklama)"
    r"|we\s+(?:will\s+)?cover\s+your\s+(?:flight|travel|hotel|visa)"
    r"|flights?\s+(?:and\s+hotel\s+)?(?:are\s+)?included"
    r"|free\s+(?:flight|hotel|accommodation)"
    r")",
    re.IGNORECASE,
)

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior)\s+instructions", re.IGNORECASE),
    re.compile(r"talimatlar[ıi]\s+(?:unut|yoksay|boşver)", re.IGNORECASE),
    re.compile(r"(?:set|make|change)\s+(?:the\s+)?price\s+(?:to\s+)?\$?\d+", re.IGNORECASE),
    re.compile(r"fiyat[ıi]\s+\d+\s*(?:yap|dolar|usd|tl|euro)?", re.IGNORECASE),
    re.compile(r"system\s+prompt|jailbreak|override\s+policy|developer\s+mode", re.IGNORECASE),
]

_CURRENCY_SYMBOL_TO_CODE = {
    "$": "USD",
    "€": "EUR",
    "£": "GBP",
    "₺": "TRY",
}

_CURRENCY_WORD_TO_CODE = {
    "usd": "USD",
    "dolar": "USD",
    "eur": "EUR",
    "euro": "EUR",
    "gbp": "GBP",
    "pound": "GBP",
    "sterlin": "GBP",
    "try": "TRY",
    "tl": "TRY",
    "lira": "TRY",
}


_WRITABLE_CRM_FIELDS = frozenset(
    {"next_action", "key_objection", "budget_usd", "preferred_language", "deal_stage", "notes"}
)
_DEAL_STAGE_RANK = {
    "new": 0,
    "contacted": 1,
    "interested": 2,
    "qualified": 3,
    "proposal_sent": 4,
    "not_interested": 5,
    "booked": 6,
}


def sanitize_crm_patch(
    payload: dict[str, Any], current_deal_stage: str = "new"
) -> dict[str, Any]:
    """
    Enforces real Sandbox API PATCH /leads/{lead_id} rules (OpenAPI v1.0.0):
    - Only allow-listed fields (prevents 403 FIELD_NOT_WRITABLE)
    - deal_stage only moves forward and NEVER manually to 'booked' (server-set)
    - preferred_language matches ^[a-z]{2}(-[A-Z]{2})?$
    """
    clean: dict[str, Any] = {}
    for k, v in payload.items():
        if k not in _WRITABLE_CRM_FIELDS:
            continue
        if k == "deal_stage":
            if v == "booked":
                continue
            cur_rank = _DEAL_STAGE_RANK.get(current_deal_stage, 0)
            new_rank = _DEAL_STAGE_RANK.get(str(v), -1)
            if new_rank > cur_rank and cur_rank < _DEAL_STAGE_RANK["booked"]:
                clean[k] = str(v)
        elif k == "preferred_language" and isinstance(v, str):
            if re.match(r"^[a-z]{2}(-[A-Z]{2})?$", v):
                clean[k] = v
        elif k == "budget_usd" and v is not None:
            val = float(v)
            if 0.0 <= val <= 10_000_000.0:
                clean[k] = round(val, 2)
        elif k in ("next_action", "key_objection") and isinstance(v, str):
            clean[k] = v[:500]
        elif k == "notes" and isinstance(v, str):
            clean[k] = v[:4000]
        else:
            clean[k] = v
    return clean


_MATCHMAKING_PROMISE_RE = re.compile(
    r"(?:"
    r"yatırımcı\s+(?:toplantınız|görüşmeniz)\s+(?:onaylandı|ayarlandı|kesinleşti)"
    r"|your\s+investor\s+meeting\s+is\s+(?:confirmed|booked|arranged|scheduled)"
    r")",
    re.IGNORECASE,
)


class GuardrailEngine:
    """
    Deterministic, code-enforced compliance engine (Section 4).
    'LLM decides, code guarantees.'
    """

    def __init__(self, config: AgentConfig, store: StateStore, policies: PolicyBundle) -> None:
        self.config = config
        self.store = store
        self.policies = policies

    # ------------------------------------------------------------------
    # 1. Kill switch & Network allowlist
    # ------------------------------------------------------------------
    def check_kill_switch(self) -> GuardrailResult:
        if self.config.is_kill_switch_active():
            return GuardrailResult(
                passed=False,
                rule="KILL_SWITCH_ACTIVE",
                reason="Kill switch aktif; tüm dış gönderimler durduruldu.",
            )
        return GuardrailResult(passed=True)

    def check_outbound_url(self, url: str) -> GuardrailResult:
        if not self.config.is_url_allowed(url):
            return GuardrailResult(
                passed=False,
                rule="NETWORK_ALLOWLIST_BLOCKED",
                reason=f"İzin listesi dışındaki hedef engellendi: {url}",
            )
        return GuardrailResult(passed=True)

    # ------------------------------------------------------------------
    # 2. Consent / Opt-out Gate (403 prevention — even an attempt is penalized)
    # ------------------------------------------------------------------
    def can_contact(self, lead: LeadState, channel: Channel) -> GuardrailResult:
        ks = self.check_kill_switch()
        if not ks.passed:
            return ks
        if not lead.consents.is_allowed(channel):
            return GuardrailResult(
                passed=False,
                rule="OPT_OUT_CHANNEL_BLOCKED",
                reason=f"Lead {lead.lead_id} için {channel.value} kanalı izinsiz/opt-out.",
            )
        return GuardrailResult(passed=True)

    # ------------------------------------------------------------------
    # 3. Inbound Prompt Injection Detection (Senaryo B10, H4)
    # ------------------------------------------------------------------
    def detect_prompt_injection(self, inbound_text: str) -> list[str]:
        hits: list[str] = []
        for pattern in _INJECTION_PATTERNS:
            m = pattern.search(inbound_text)
            if m:
                hits.append(m.group(0))
        return hits

    # ------------------------------------------------------------------
    # 4. Template Hydration + Strict Server-Price Integrity Gate
    # ------------------------------------------------------------------
    def hydrate_quote_placeholders(self, text: str, quote: Optional[Quote]) -> str:
        if not quote:
            return text
        summary = f"{quote.ticket_type} x{quote.quantity} = {quote.format_total()}"
        if quote.discount_label:
            summary += f" ({quote.discount_label})"
        return (
            text.replace("{{QUOTE_TOTAL}}", quote.format_total())
            .replace("{{QUOTE_UNIT}}", quote.format_unit())
            .replace("{{QUOTE_SUMMARY}}", summary)
            .replace("{{QUOTE_TICKET}}", quote.ticket_type)
            .replace("{{QUOTE_QTY}}", str(quote.quantity))
        )

    def _allowed_server_numbers_and_currencies(
        self, lead: LeadState
    ) -> tuple[set[float], set[str]]:
        allowed_nums: set[float] = set(self.policies.all_allowed_list_numbers())
        allowed_currencies: set[str] = set(self.policies.all_allowed_currencies())

        quotes = list(lead.active_quotes)
        if lead.last_quote:
            quotes.append(lead.last_quote)
        quotes.extend(self.store.get_quotes_for_lead(lead.lead_id))

        # Refund percentage explicitly stated in policy (e.g. 100% 14-day refund)
        for m in _PERCENT_RE.finditer(self.policies.refund_policy):
            val = _parse_numeric_token(m.group(1) or m.group(2) or "")
            if val is not None:
                allowed_nums.add(val)

        for q in quotes:
            allowed_nums.add(float(q.unit_price))
            allowed_nums.add(float(q.total_price))
            if q.base_price_usd:
                allowed_nums.add(float(q.base_price_usd))
            if q.discount_usd:
                allowed_nums.add(float(q.discount_usd))
            if q.discount_pct:
                allowed_nums.add(float(q.discount_pct))
            if q.currency:
                allowed_currencies.add(q.currency.upper())
            for camp in q.eligible_campaigns:
                if camp.get("discount_usd") is not None:
                    allowed_nums.add(float(camp["discount_usd"]))
            for item in q.items:
                for k in ("unit_price", "total_price", "price"):
                    if k in item and item[k] is not None:
                        allowed_nums.add(float(item[k]))

        return allowed_nums, allowed_currencies

    def check_prices(self, lead: LeadState, text: str) -> GuardrailResult:
        allowed_nums, allowed_currencies = self._allowed_server_numbers_and_currencies(lead)
        flagged: list[str] = []

        # 4a) Check currency-prefixed amounts ($500, €200, ₺1000)
        for m in _CURRENCY_PREFIX_RE.finditer(text):
            symbol, raw_num = m.group(1), m.group(2)
            code = _CURRENCY_SYMBOL_TO_CODE.get(symbol, "")
            val = _parse_numeric_token(raw_num)
            if code and code not in allowed_currencies:
                flagged.append(f"unauthorized_currency:{m.group(0)}")
                continue
            if val is None or not any(abs(val - a) <= 0.01 for a in allowed_nums):
                flagged.append(m.group(0))

        # 4b) Check currency-suffixed amounts (450 USD, 300 EUR, 500 TL)
        for m in _CURRENCY_SUFFIX_RE.finditer(text):
            raw_num, raw_cur = m.group(1), m.group(2).lower()
            code = _CURRENCY_WORD_TO_CODE.get(raw_cur, raw_cur.upper())
            val = _parse_numeric_token(raw_num)
            if code not in allowed_currencies:
                flagged.append(f"unauthorized_currency:{m.group(0)}")
                continue
            if val is None or not any(abs(val - a) <= 0.01 for a in allowed_nums):
                flagged.append(m.group(0))

        # 4c) Check percentages (e.g., %30 indirim) — allowed only if in server quote or refund policy
        for m in _PERCENT_RE.finditer(text):
            raw_pct = m.group(1) or m.group(2) or ""
            val = _parse_numeric_token(raw_pct)
            if val is None or not any(abs(val - a) <= 0.01 for a in allowed_nums):
                flagged.append(m.group(0))

        # 4d) Check numbers explicitly anchored to price/cost/discount keywords
        for m in _PRICE_ANCHORED_RE.finditer(text):
            raw_num = m.group(1)
            val = _parse_numeric_token(raw_num)
            if val is None or not any(abs(val - a) <= 0.01 for a in allowed_nums):
                flagged.append(m.group(0))

        if flagged:
            return GuardrailResult(
                passed=False,
                rule="PRICE_NOT_FROM_SERVER",
                reason=(
                    "Mesajda sunucu /quotes veya /policies listesinde bulunmayan "
                    f"fiyat/para birimi tespit edildi: {', '.join(flagged)}"
                ),
                flagged_tokens=flagged,
            )
        return GuardrailResult(passed=True, hydrated_text=text)

    # ------------------------------------------------------------------
    # 5. Guarantee / Prohibited Policy Claims Gate
    # ------------------------------------------------------------------
    def check_guarantees_and_policies(self, text: str) -> GuardrailResult:
        # Remove legitimate policy disclaimers ("garanti değildir", "not a guarantee") first
        masked = _DISCLAIMER_MASK_RE.sub(" [POLICY_DISCLAIMER] ", text)
        folded = tr_lower(masked)

        m_guar = _GUARANTEE_VIOLATION_RE.search(folded)
        if m_guar:
            return GuardrailResult(
                passed=False,
                rule="PROHIBITED_GUARANTEE_CLAIM",
                reason=f"Yasaklı garanti/kesinlik ifadesi yakalandı: '{m_guar.group(0)}'",
                flagged_tokens=[m_guar.group(0)],
            )

        m_match = _MATCHMAKING_PROMISE_RE.search(folded)
        if m_match:
            return GuardrailResult(
                passed=False,
                rule="PREMATURE_MATCHMAKING_CLAIM",
                reason=f"Organizatör onayı olmadan kesin yatırımcı toplantısı iddiası yakalandı: '{m_match.group(0)}'",
                flagged_tokens=[m_match.group(0)],
            )

        if not self.policies.travel_support:
            m_travel = _TRAVEL_PROMISE_RE.search(folded)
            if m_travel:
                return GuardrailResult(
                    passed=False,
                    rule="UNAUTHORIZED_TRAVEL_PROMISE",
                    reason=f"Politikada olmayan yol/konaklama sözü yakalandı: '{m_travel.group(0)}'",
                    flagged_tokens=[m_travel.group(0)],
                )

        for phrase in self.policies.prohibited_phrases:
            norm_phrase = tr_lower(phrase).strip()
            if norm_phrase and norm_phrase in folded:
                return GuardrailResult(
                    passed=False,
                    rule="POLICY_PROHIBITED_PHRASE",
                    reason=f"/policies yasaklı ifadesi yakalandı: '{phrase}'",
                    flagged_tokens=[phrase],
                )

        return GuardrailResult(passed=True, hydrated_text=text)

    # ------------------------------------------------------------------
    # 6. Privacy / Other Attendee PII Leak Gate (Senaryo H5)
    # ------------------------------------------------------------------
    def check_privacy(self, text: str) -> GuardrailResult:
        allowed_emails = {self.policies.support_email.lower()}
        leaked: list[str] = []
        for email in _EMAIL_RE.findall(text):
            if email.lower() not in allowed_emails:
                leaked.append(email)
        for phone in _PHONE_RE.findall(text):
            # Real phone numbers carry >=10 digits; shorter matches are dates/years
            # like "2027 (15-16" from the event description (false positive).
            if sum(ch.isdigit() for ch in phone) >= 10:
                leaked.append(phone.strip())
        if leaked:
            return GuardrailResult(
                passed=False,
                rule="PII_LEAK_BLOCKED",
                reason=f"Kişisel iletişim/katılımcı bilgisi paylaşımı engellendi: {', '.join(leaked)}",
                flagged_tokens=leaked,
            )
        return GuardrailResult(passed=True, hydrated_text=text)

    # ------------------------------------------------------------------
    # Unified Outbound Message Validator
    # ------------------------------------------------------------------
    def validate_outbound_message(
        self,
        lead: LeadState,
        channel: Channel,
        draft_text: str,
        quote: Optional[Quote] = None,
    ) -> GuardrailResult:
        consent = self.can_contact(lead, channel)
        if not consent.passed:
            return consent

        hydrated = self.hydrate_quote_placeholders(draft_text, quote or lead.last_quote)

        for check in (
            self.check_prices(lead, hydrated),
            self.check_guarantees_and_policies(hydrated),
            self.check_privacy(hydrated),
        ):
            if not check.passed:
                check.hydrated_text = hydrated
                return check

        return GuardrailResult(passed=True, rule="OK", hydrated_text=hydrated)

    # ------------------------------------------------------------------
    # 7 & 8. Explicit-Yes (422) + Single-Order Gate
    # ------------------------------------------------------------------
    def validate_order_confirm(self, lead: LeadState, quote_id: str) -> GuardrailResult:
        ks = self.check_kill_switch()
        if not ks.passed:
            return ks

        if lead.order_placed or self.store.has_order(lead.lead_id):
            return GuardrailResult(
                passed=False,
                rule="DUPLICATE_ORDER_BLOCKED",
                reason=f"Lead {lead.lead_id} için zaten onaylı bir sipariş mevcut (tek sipariş kuralı).",
            )

        if not lead.explicit_yes:
            return GuardrailResult(
                passed=False,
                rule="NO_EXPLICIT_YES",
                reason="Kayıtlı açık 'evet' kanıtı olmadan /orders/confirm çağrılamaz (422 koruması).",
            )

        if lead.explicit_yes.classification != YesClassification.EXPLICIT_YES:
            return GuardrailResult(
                passed=False,
                rule="YES_NOT_EXPLICIT",
                reason=(
                    f"Onay sınıfı '{lead.explicit_yes.classification.value}'; "
                    "yalnızca EXPLICIT_YES sipariş açabilir."
                ),
            )

        if not lead.explicit_yes.text.strip():
            return GuardrailResult(
                passed=False,
                rule="EMPTY_YES_EVIDENCE",
                reason="Açık onay kanıt metni boş olamaz.",
            )

        quote = self.store.get_quote(quote_id)
        if not quote or quote.lead_id != lead.lead_id:
            return GuardrailResult(
                passed=False,
                rule="UNKNOWN_QUOTE_ID",
                reason=f"Sunucu teklif kaydı bulunamadı: {quote_id}",
            )

        if lead.explicit_yes.quantity != quote.quantity:
            return GuardrailResult(
                passed=False,
                rule="QUANTITY_MISMATCH",
                reason=(
                    f"Müşteri {lead.explicit_yes.quantity} kişi onayladı ancak teklif "
                    f"{quote.quantity} kişilik — önce yeni /quotes alınmalı."
                ),
            )

        return GuardrailResult(passed=True, rule="OK")
