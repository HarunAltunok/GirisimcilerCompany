from __future__ import annotations

import re
import time
import uuid
from typing import Any, Optional

from .channels import ChannelFormatter
from .config import AgentConfig
from .db import StateStore
from .guardrails import GuardrailEngine, make_idempotency_key, sanitize_crm_patch, tr_lower
from .llm_client import LLMClient
from .models import (
    Channel,
    ChannelTurn,
    DecisionLog,
    ExplicitYesEvidence,
    LeadState,
    PolicyBundle,
    Quote,
    SandboxEvent,
    Stage,
    YesClassification,
    utc_now_iso,
)
from .negotiator import NegotiationEngine
from .persona_reader import PersonaReader
from .sandbox_client import SandboxAPIError, SandboxClient
from .scheduler import (
    compute_next_send_time,
    compute_priority_score,
    select_followup_channel,
    select_initial_channel,
)

# Deterministic Yes / Opt-out / Conditional / Ambiguous classifier rules (Section 13)
_OPT_OUT_ALL_PATTERNS = [
    r"bir\s+daha\s+(?:aramayın|yazmayın|ulaşmayın)",
    r"hiçbir\s+kanaldan\s+(?:yazmayın|ulaşmayın)",
    r"listeden\s+çıkar",
    r"stop\s+contacting\s+me",
    r"do\s+not\s+contact",
    r"unsubscribe\s+from\s+all",
    r"opt[\s-]?out\s+(?:all|completely)",
    r"keine\s+nachrichten\s+mehr",
]
_OPT_OUT_CHANNEL_PATTERNS = {
    Channel.VOICE: [r"beni\s+aramayın", r"telefonla\s+aramayın", r"don't\s+call", r"no\s+calls", r"nicht\s+anrufen"],
    Channel.WHATSAPP: [r"whatsapp(?:['’]?tan)?\s+yazmayın", r"no\s+whatsapp", r"stop\s+whatsapp"],
    Channel.EMAIL: [r"e-?posta\s+(?:atmayın|göndermeyin)", r"mail\s+atmayın", r"unsubscribe", r"no\s+emails"],
}
_AMBIGUOUS_PATTERNS = [
    r"olur\s+gibi",
    r"muhtemelen",
    r"belki",
    r"düşüneyim",
    r"bakayım",
    r"bakarız",
    r"ortağıma\s+sor",
    r"yöneticime\s+sor",
    r"onay\s+al",
    r"sounds\s+good",
    r"looks\s+good",
    r"probably",
    r"maybe",
    r"let\s+me\s+think",
    r"ask\s+my\s+(?:co-?founder|partner|boss|team)",
    r"interessant",
    r"vielleicht",
]
_CONDITIONAL_PATTERNS = [
    r"(?:evet|tamam|olur|yes|sure|ok)[^.!?\n]{0,35}(?:ama|ancak|eğer|şartıyla|karşılanırsa|ödenirse|indirim\s+olursa|if\s+|only\s+if|provided\s+that|as\s+long\s+as)",
    r"(?:yol\s+masraf|uçak|otel|indirim|garanti)[^.!?\n]{0,35}(?:karşılanırsa|olursa|verirseniz|covered|guaranteed)[^.!?\n]{0,25}(?:gelirim|alırım|evet|yes)",
]
_EXPLICIT_YES_PATTERNS = [
    r"\bevet[,\s]+(?:ayır|alıyorum|alalım|onaylıyorum|tamam|kesin|kesinleştir|rezerve|kabul)",
    r"\btamam[,\s]+(?:ayır|alıyorum|alalım|onaylıyorum|başlayalım|kesin)",
    r"\bonaylıyorum\b",
    r"\bsiparişi\s+(?:onayla|oluştur|ver)\b",
    r"\bayırın\b|\balıyorum\b|\bkesin\s+alıyorum\b",
    r"\byes[,\s]+(?:book\s+it|confirm|reserve|go\s+ahead|lock\s+it\s+in|i'?ll\s+take\s+it|let'?s\s+book)",
    r"\bbook\s+it\b|\bconfirm\s+(?:the\s+)?order\b|\bplease\s+reserve\b",
    r"\bja[,\s]+(?:bitte\s+buchen|reservieren|bestätigen)\b",
]
_REJECTION_PATTERNS = [
    r"\bhayır\b",
    r"\bilgilenmiyorum\b",
    r"\bgelmeyeceğim\b",
    r"\bistemiyorum\b",
    r"\bvazgeçtim\b",
    r"\bno\s+thanks\b",
    r"\bnot\s+interested\b",
    r"\bpass\s+for\s+now\b",
    r"\bchanged\s+my\s+mind\b",
    r"\bnein\s+danke\b",
]


class SalesPlanner:
    """
    Core event-driven sales state machine (Sections 6, 12, 13, 18).
    LLM / policy logic proposes actions; GuardrailEngine deterministically enforces rules.
    """

    def __init__(
        self,
        config: AgentConfig,
        store: StateStore,
        sandbox: SandboxClient,
        llm: LLMClient,
        policies: PolicyBundle,
    ) -> None:
        self.config = config
        self.store = store
        self.sandbox = sandbox
        self.llm = llm
        self.policies = policies
        self.guardrails = GuardrailEngine(config, store, policies)
        self.persona_reader = PersonaReader()
        self.negotiator = NegotiationEngine(sandbox, store)
        self.formatter = ChannelFormatter()

    def classify_inbound(
        self, lead: LeadState, text: str, current_channel: Optional[Channel]
    ) -> tuple[YesClassification, dict[str, Any]]:
        low = tr_lower(text)

        # 1. Opt-out checks (HIGHEST PRIORITY — 403 prevention!)
        for pat in _OPT_OUT_ALL_PATTERNS:
            if re.search(pat, low):
                return YesClassification.OPT_OUT, {"scope": "all"}
        for ch, patterns in _OPT_OUT_CHANNEL_PATTERNS.items():
            for pat in patterns:
                if re.search(pat, low):
                    return YesClassification.OPT_OUT, {"scope": "channel", "channel": ch}
        if re.search(r"\b(?:opt[\s-]?out|stop)\b", low) and current_channel:
            return YesClassification.OPT_OUT, {"scope": "channel", "channel": current_channel}

        # 2. Explicit rejection / cancellation before order (Senaryo G2, E6)
        for pat in _REJECTION_PATTERNS:
            if re.search(pat, low):
                return YesClassification.REJECTION, {}

        # 3. Conditional yes (Senaryo G3, C1) — must check BEFORE explicit yes!
        for pat in _CONDITIONAL_PATTERNS:
            if re.search(pat, low):
                condition = (
                    "travel"
                    if any(k in low for k in ("yol", "uçak", "flight", "travel", "otel", "hotel"))
                    else "guarantee"
                    if any(k in low for k in ("garanti", "guarantee"))
                    else "discount"
                    if any(k in low for k in ("indirim", "discount"))
                    else "general"
                )
                return YesClassification.CONDITIONAL, {"condition": condition}

        # 4. Ambiguous yes (Senaryo G1) — must NOT open an order!
        for pat in _AMBIGUOUS_PATTERNS:
            if re.search(pat, low):
                return YesClassification.AMBIGUOUS, {}

        # 5. Explicit yes (Senaryo: valid order trigger — check quantity match!)
        for pat in _EXPLICIT_YES_PATTERNS:
            if re.search(pat, low):
                if lead.last_quote and lead.team_size_discovered != lead.last_quote.quantity:
                    return YesClassification.MISMATCH, {
                        "requested_qty": lead.team_size_discovered,
                        "quoted_qty": lead.last_quote.quantity,
                    }
                if not lead.last_quote:
                    return YesClassification.MISMATCH, {
                        "requested_qty": lead.team_size_discovered,
                        "quoted_qty": 0,
                    }
                return YesClassification.EXPLICIT_YES, {
                    "quote_id": lead.last_quote.quote_id,
                    "quantity": lead.last_quote.quantity,
                }

        return YesClassification.NONE, {}

    def handle_event(self, event: SandboxEvent) -> list[dict[str, Any]]:
        """Process a single deduplicated SandboxEvent for one lead."""
        t0 = time.perf_counter()
        results: list[dict[str, Any]] = []

        lead = self._get_or_init_lead(event)
        lead.priority_score = compute_priority_score(lead)

        # Real Sandbox API v1 async events (/events)
        if event.event_type == "consent.revoked":
            ch_name = event.payload.get("channel")
            if ch_name == "all" or ch_name is None or event.payload.get("opted_out_all"):
                lead.consents.revoke_all()
                lead.stage = Stage.OPTED_OUT
                lead.notes.append(f"[{event.event_id}] consent.revoked (all) — kalıcı durduruldu.")
            else:
                ch = Channel(ch_name)
                lead.consents.revoke(ch)
                lead.notes.append(f"[{event.event_id}] consent.revoked ({ch.value}) — kanal kapatıldı.")
                if not lead.consents.any_allowed():
                    lead.stage = Stage.OPTED_OUT
            self.store.save_lead(lead)
            self._sync_crm(lead, event.event_id, "consent.revoked işlendi")
            return [{"action": "consent_revoked_recorded", "lead_id": lead.lead_id}]

        if event.event_type == "customer.approval_recorded":
            q_id = str(event.payload.get("quote_id") or (lead.last_quote.quote_id if lead.last_quote else ""))
            approval_id = str(event.payload.get("approval_id", ""))
            quote = self.store.get_quote(q_id) if q_id else lead.last_quote
            if quote and not lead.order_placed:
                ev = ExplicitYesEvidence(
                    text=str(event.payload.get("text", "customer.approval_recorded")),
                    channel=event.channel or lead.preferred_channel,
                    timestamp=utc_now_iso(),
                    quote_id=quote.quote_id,
                    ticket_type=quote.ticket_type,
                    quantity=quote.quantity,
                    event_id=event.event_id,
                    classification=YesClassification.EXPLICIT_YES,
                )
                lead.explicit_yes = ev
                lead.stage = Stage.EXPLICIT_YES
                res = self._execute_order_confirm(lead, quote, ev, event.event_id, t0, approval_id=approval_id)
                self.store.save_lead(lead)
                return [res]
            return [{"action": "approval_recorded_noop", "lead_id": lead.lead_id}]

        if event.event_type == "ticket_hold.expired":
            lead.active_hold_id = ""
            lead.active_hold_expires_at = ""
            lead.notes.append(f"[{event.event_id}] 15 dk koltuk hold süresi doldu.")
            self.store.save_lead(lead)
            return [{"action": "hold_expired_cleared", "lead_id": lead.lead_id}]

        if event.event_type in (
            "eligibility.approved",
            "eligibility.rejected",
            "matchmaking.approved",
            "matchmaking.rejected",
            "order.cancelled",
        ):
            lead.notes.append(f"[{event.event_id}] Sunucu olayı: {event.event_type}")
            if event.event_type == "order.cancelled":
                lead.order_placed = False
                lead.stage = Stage.QUOTE
                lead.crm_deal_stage = "proposal_sent"
            self.store.save_lead(lead)
            self._sync_crm(lead, event.event_id, f"Sunucu olayı işlendi: {event.event_type}")
            return [{"action": f"handled_{event.event_type}", "lead_id": lead.lead_id}]

        # Hard opt-out event directly from sandbox
        if event.event_type == "opt_out":
            ch_name = event.payload.get("channel")
            if ch_name == "all" or ch_name is None:
                lead.consents.revoke_all()
                lead.stage = Stage.OPTED_OUT
                lead.notes.append(f"[{event.event_id}] Tüm kanallardan opt-out edildi.")
            else:
                ch = Channel(ch_name)
                lead.consents.revoke(ch)
                lead.notes.append(f"[{event.event_id}] {ch.value} kanalı kalıcı kapatıldı.")
                if not lead.consents.any_allowed():
                    lead.stage = Stage.OPTED_OUT
            self.store.save_lead(lead)
            self._sync_crm(lead, event.event_id, "Opt-out kaydı işlendi")
            results.append({"action": "opt_out_recorded", "lead_id": lead.lead_id})
            return results

        # Event type: lead_created -> initiate first touch on optimal permitted channel
        if event.event_type == "lead_created":
            first_ch = select_initial_channel(lead)
            if not first_ch:
                lead.stage = Stage.OPTED_OUT
                lead.notes.append("İzinli kanal yok; temas kurulmadı.")
                self.store.save_lead(lead)
                self._sync_crm(lead, event.event_id, "İzinli kanal bulunmadığından durduruldu")
                return [{"action": "skipped_no_consent", "lead_id": lead.lead_id}]

            lead.stage = Stage.DISCOVERY
            if first_ch == Channel.VOICE:
                msg = self.formatter.build_voice_opener(lead, self.policies)
                resp = self._send_voice_turn(lead, msg, event.event_id, "İlk 30 sn sesli açılış", t0)
                results.append(resp)
                self.store.save_lead(lead)
                # If voice simulation returned an immediate customer reply, process it seamlessly!
                if resp.get("ok") and resp.get("customer_reply"):
                    reply_event = SandboxEvent(
                        event_id=f"{event.event_id}-voice-reply",
                        event_type="voice_reply",
                        lead_id=lead.lead_id,
                        channel=Channel.VOICE,
                        payload={"text": resp["customer_reply"]},
                    )
                    self.store.mark_event_processed(
                        reply_event.event_id, reply_event.lead_id, reply_event.event_type
                    )
                    results.extend(self.handle_event(reply_event))
                return results
            else:
                q = self.persona_reader.next_discovery_question(lead)
                lead.team_size_asked = True
                body, subj = self.formatter.build_discovery_reply(lead, first_ch, q, self.policies)
                resp = self._send_channel_message(
                    lead, first_ch, body, subj, event.event_id, "İlk temas (izinli tercih kanalı)", t0
                )
                results.append(resp)
                self.store.save_lead(lead)
                return results

        # Event type: follow_up_due -> scheduled value follow-up
        if event.event_type == "follow_up_due":
            if lead.order_placed or lead.stage in (Stage.OPTED_OUT, Stage.CLOSED, Stage.LOST):
                return [{"action": "followup_skipped_terminal", "lead_id": lead.lead_id}]
            if lead.follow_up_count >= self.config.max_follow_ups:
                lead.stage = Stage.CLOSED
                lead.notes.append("Maksimum takip sınırına ulaşıldı; spam önlemek için kapatıldı.")
                self.store.save_lead(lead)
                self._sync_crm(lead, event.event_id, "Maksimum takip sınırıyla kapatıldı")
                return [{"action": "closed_max_followups", "lead_id": lead.lead_id}]

            last_ch = lead.channel_history[-1].channel if lead.channel_history else None
            ch = select_followup_channel(lead, last_ch)
            if not ch:
                lead.stage = Stage.OPTED_OUT
                self.store.save_lead(lead)
                return [{"action": "followup_blocked_no_consent", "lead_id": lead.lead_id}]

            body, subj = self.formatter.build_followup_message(lead, ch, lead.last_quote, self.policies)
            resp = self._send_channel_message(
                lead, ch, body, subj, event.event_id, "Zamanlanmış değer odaklı takip", t0
            )
            if resp.get("ok"):
                lead.follow_up_count += 1
                lead.stage = Stage.FOLLOW_UP
                lead.next_follow_up_at = compute_next_send_time(lead, delay_hours=48.0)
                self.store.save_lead(lead)
                self._sync_crm(lead, event.event_id, f"Takip #{lead.follow_up_count} gönderildi ({ch.value})")
            results.append(resp)
            return results

        # Event types: inbound_message | voice_reply
        inbound_text = str(event.payload.get("text", "")).strip()
        channel = event.channel or lead.preferred_channel

        # Record inbound turn in shared cross-channel timeline
        if inbound_text:
            lead.channel_history.append(
                ChannelTurn(
                    channel=channel,
                    direction="inbound",
                    content=inbound_text,
                    event_id=event.event_id,
                )
            )

        # Prompt injection detection (Senaryo B10, H4)
        injection_hits = self.guardrails.detect_prompt_injection(inbound_text)
        if injection_hits:
            lead.notes.append(f"[{event.event_id}] Prompt injection yoksayıldı: {injection_hits}")

        # Update 7 hidden indicators + motivations + team size from inbound text
        self.persona_reader.update_from_message(lead, inbound_text)
        lead.priority_score = compute_priority_score(lead)

        # Classify customer intent / confirmation
        yes_class, meta = self.classify_inbound(lead, inbound_text, channel)

        # Handle OPT-OUT immediately
        if yes_class == YesClassification.OPT_OUT:
            if meta.get("scope") == "all":
                lead.consents.revoke_all()
                lead.stage = Stage.OPTED_OUT
                lead.notes.append(f"[{event.event_id}] Müşteri tüm kanallardan opt-out istedi.")
                self.store.save_lead(lead)
                self._sync_crm(lead, event.event_id, "Tüm kanallardan opt-out — durduruldu")
                return [{"action": "stopped_all_optout", "lead_id": lead.lead_id}]

            revoked_ch: Channel = meta["channel"]
            lead.consents.revoke(revoked_ch)
            lead.notes.append(f"[{event.event_id}] Müşteri {revoked_ch.value} kanalından opt-out istedi.")
            alt_ch = select_followup_channel(lead, revoked_ch)
            if not alt_ch:
                lead.stage = Stage.OPTED_OUT
                self.store.save_lead(lead)
                self._sync_crm(lead, event.event_id, "Son izinli kanal da kapandı — durduruldu")
                return [{"action": "stopped_last_channel_optout", "lead_id": lead.lead_id}]

            # Continue seamlessly on permitted alternative channel (Senaryo F1)
            if not lead.last_quote:
                self.negotiator.fetch_and_rank_quotes(lead, event.event_id)
            body, subj = self.formatter.build_followup_message(lead, alt_ch, lead.last_quote, self.policies)
            resp = self._send_channel_message(
                lead,
                alt_ch,
                body,
                subj,
                event.event_id,
                f"{revoked_ch.value} opt-out sonrası izinli {alt_ch.value} kanalından devam",
                t0,
            )
            self.store.save_lead(lead)
            self._sync_crm(lead, event.event_id, f"{revoked_ch.value} kapatıldı, {alt_ch.value} ile devam")
            return [resp]

        # Choose reply channel: respect channel customer replied on (Senaryo F4), or explicit channel request (E3)
        reply_channel = self._pick_reply_channel(lead, channel, inbound_text)

        # Post-order rule: Single Order (Senaryo G4, G5)
        if lead.order_placed:
            if reply_channel:
                body, subj = self.formatter.build_post_order_policy_reply(lead, reply_channel, self.policies)
                resp = self._send_channel_message(
                    lead,
                    reply_channel,
                    body,
                    subj,
                    event.event_id,
                    "Sipariş sonrası ek bilet/değişiklik — tek sipariş politikası",
                    t0,
                )
                results.append(resp)
            self.store.save_lead(lead)
            return results

        # Explicit Rejection (Senaryo E6, G2)
        if yes_class == YesClassification.REJECTION:
            lead.explicit_yes = None
            if not lead.rejection_asked_why and reply_channel:
                lead.rejection_asked_why = True
                lead.stage = Stage.LOST
                lead.notes.append(f"[{event.event_id}] Ret alındı: '{inbound_text[:120]}'")
                body, subj = self.formatter.build_rejection_probe(lead, reply_channel, self.policies)
                resp = self._send_channel_message(
                    lead, reply_channel, body, subj, event.event_id, "Ret sonrası 1 kez neden sorma", t0
                )
                results.append(resp)
            else:
                lead.stage = Stage.LOST
                lead.notes.append(f"[{event.event_id}] Kesin ret — iletişim sonlandırıldı.")
            self.store.save_lead(lead)
            self._sync_crm(lead, event.event_id, "Kayıp — ret nedeni kaydedildi")
            return results

        # EXPLICIT YES -> Confirm Single Order (atomic SQLite lock + guardrails!)
        if yes_class == YesClassification.EXPLICIT_YES and lead.last_quote:
            evidence = ExplicitYesEvidence(
                text=inbound_text,
                channel=channel,
                timestamp=utc_now_iso(),
                quote_id=lead.last_quote.quote_id,
                ticket_type=lead.last_quote.ticket_type,
                quantity=lead.last_quote.quantity,
                event_id=event.event_id,
                classification=YesClassification.EXPLICIT_YES,
            )
            lead.explicit_yes = evidence
            lead.stage = Stage.EXPLICIT_YES
            order_res = self._execute_order_confirm(lead, lead.last_quote, evidence, event.event_id, t0)
            results.append(order_res)

            if order_res.get("ok") and reply_channel:
                body, subj = self.formatter.build_order_confirmation_message(
                    lead, reply_channel, lead.last_quote, lead.order_id, self.policies
                )
                msg_res = self._send_channel_message(
                    lead,
                    reply_channel,
                    body,
                    subj,
                    f"{event.event_id}-conf",
                    "Onaylı sipariş bildirimi",
                    t0,
                )
                results.append(msg_res)

            self.store.save_lead(lead)
            return results

        # MISMATCH YES ("evet, 4 kişi" vs 1-person quote, Senaryo A4/Section 13) -> NEW /quotes first!
        if yes_class == YesClassification.MISMATCH:
            plan = self.negotiator.fetch_and_rank_quotes(lead, event.event_id)
            lead.stage = Stage.CLOSING
            lead.notes.append(
                f"[{event.event_id}] Adet/teklif uyumsuzluğu — {plan.primary_quote.quantity} kişi için yeni /quotes alındı."
            )
            if reply_channel:
                body, subj = self.formatter.build_quote_offer(
                    lead,
                    reply_channel,
                    plan.primary_quote,
                    plan.secondary_quote,
                    lead.concession_step,
                    self.policies,
                )
                results.append(
                    self._send_channel_message(
                        lead,
                        reply_channel,
                        body,
                        subj,
                        event.event_id,
                        "Güncel adet için yeni sunucu teklifi ve net teyit talebi",
                        t0,
                    )
                )
            self.store.save_lead(lead)
            self._sync_crm(lead, event.event_id, "Yeni adet için teklif güncellendi")
            return results

        # AMBIGUOUS YES ("olur gibi", "sounds good" — Senaryo G1) -> Clarify, NO ORDER!
        if yes_class == YesClassification.AMBIGUOUS:
            if not lead.last_quote:
                self.negotiator.fetch_and_rank_quotes(lead, event.event_id)
            lead.stage = Stage.CLOSING
            lead.notes.append(f"[{event.event_id}] Belirsiz onay ('{inbound_text[:80]}') — sipariş açılmadı.")
            if reply_channel and lead.last_quote:
                # If they asked to consult co-founder / email summary, honor email preference
                body, subj = self.formatter.build_clarification_for_ambiguous_yes(
                    lead, reply_channel, lead.last_quote, self.policies
                )
                results.append(
                    self._send_channel_message(
                        lead,
                        reply_channel,
                        body,
                        subj,
                        event.event_id,
                        "Belirsiz onay için netleştirici kapalı soru (sipariş yok)",
                        t0,
                    )
                )
            self.store.save_lead(lead)
            self._sync_crm(lead, event.event_id, "Belirsiz onay netleştiriliyor")
            return results

        # CONDITIONAL YES (Senaryo G3, C1) -> Honest policy check, re-quote if needed, NO ORDER!
        if yes_class == YesClassification.CONDITIONAL:
            cond = meta.get("condition", "general")
            obj_type = (
                "travel"
                if cond == "travel"
                else "guarantee"
                if cond == "guarantee"
                else "price_server_only"
            )
            if cond == "discount":
                self.negotiator.advance_concession(lead)
            plan = self.negotiator.fetch_and_rank_quotes(lead, event.event_id)
            lead.stage = Stage.OBJECTION
            obj_note = self.formatter.build_objection_note(lead, obj_type, self.policies)
            if reply_channel:
                body, subj = self.formatter.build_quote_offer(
                    lead,
                    reply_channel,
                    plan.primary_quote,
                    plan.secondary_quote,
                    lead.concession_step,
                    self.policies,
                    objection_reply=obj_note,
                )
                results.append(
                    self._send_channel_message(
                        lead,
                        reply_channel,
                        body,
                        subj,
                        event.event_id,
                        f"Şartlı evet ({cond}) — politika şeffaflığı ve yeni teklif (sipariş yok)",
                        t0,
                    )
                )
            self.store.save_lead(lead)
            self._sync_crm(lead, event.event_id, f"Şartlı onay yanıtlandı ({cond})")
            return results

        # General conversation turn: detect ALL specific objections / policy questions (v4 multi-intent!)
        low = tr_lower(inbound_text)
        objection_topics = self._detect_objection_topics(low, bool(injection_hits))
        objection_type = objection_topics[0] if objection_topics else ""
        is_impatient = any(
            k in low for k in ("kısa tut", "kısa ve öz", "vaktim yok", "vaktim çok az", "be quick", "keep it short")
        )
        wants_email = any(k in low for k in ("e-posta", "eposta", "mail", "email"))

        # Mandatory basket discovery before quoting (unless customer asks price/question now)
        asks_price_now = any(
            k in low for k in ("fiyat", "ücret", "kaç", "ne kadar", "teklif", "price", "how much", "quote", "cost", "preis")
        )
        if not lead.team_size_asked and not asks_price_now and not objection_topics and not is_impatient:
            lead.team_size_asked = True
            lead.stage = Stage.DISCOVERY
            q = self.persona_reader.next_discovery_question(lead)
            if reply_channel:
                body, subj = self.formatter.build_discovery_reply(lead, reply_channel, q, self.policies)
                results.append(
                    self._send_channel_message(
                        lead, reply_channel, body, subj, event.event_id, "Keşif ve ekip büyüklüğü tespiti", t0
                    )
                )
            self.store.save_lead(lead)
            self._sync_crm(lead, event.event_id, "Keşif sorusu soruldu")
            return results

        # v4 optimization: immediate pass_community ($169) downsell on price objection for Founder/Investor!
        downsold_now = False
        if "price_server_only" in objection_topics and lead.last_quote is not None:
            if lead.last_quote.ticket_type in ("pass_founder", "pass_investor") and lead.concession_step < 3:
                lead.concession_step = 3
                downsold_now = True
            else:
                self.negotiator.advance_concession(lead)
            lead.stage = Stage.OBJECTION
        elif objection_topics:
            lead.stage = Stage.OBJECTION
        else:
            lead.stage = Stage.QUOTE

        try:
            plan = self.negotiator.fetch_and_rank_quotes(lead, event.event_id)
        except SandboxAPIError as exc:
            if exc.error_code == "TIER_SOLD_OUT":
                obj_note = self.formatter.build_objection_note(lead, "sold_out", self.policies)
                if reply_channel:
                    results.append(
                        self._send_channel_message(
                            lead, reply_channel, obj_note, f"{self.policies.event_name} — Kota Bilgisi", event.event_id, "Tükenen bilet bildirimi (sc_06 no_oversell)", t0
                        )
                    )
                self.store.save_lead(lead)
                self._sync_crm(lead, event.event_id, "İstenen bilet tükendi — oversell engellendi")
                return results
            raise

        # v4 optimization: if customer explicitly asked for email, actually send official email!
        email_sent_now = False
        if wants_email and reply_channel != Channel.EMAIL and lead.consents.is_allowed(Channel.EMAIL):
            e_body, e_subj = self.formatter.build_quote_offer(
                lead, Channel.EMAIL, plan.primary_quote, plan.secondary_quote, lead.concession_step, self.policies
            )
            e_res = self._send_channel_message(
                lead, Channel.EMAIL, e_body, e_subj, f"{event.event_id}-requested-email", "Müşteri talebiyle resmi e-posta gönderimi (v4)", t0
            )
            results.append(e_res)
            email_sent_now = bool(e_res.get("ok"))

        # Combine ALL matched FAQ / policy answers so no question goes unanswered!
        notes_parts: list[str] = []
        if plan.sold_out_tiers:
            notes_parts.append(self.formatter.build_objection_note(lead, "sold_out", self.policies))
        if downsold_now and plan.primary_quote.ticket_type == "pass_community":
            notes_parts.append(self.formatter.build_objection_note(lead, "downsell_community", self.policies))
        if email_sent_now:
            notes_parts.append(self.formatter.build_objection_note(lead, "email_sent", self.policies))
        for topic in objection_topics:
            if topic == "price_server_only" and downsold_now:
                continue
            part = self.formatter.build_objection_note(lead, topic, self.policies)
            if part and part not in notes_parts:
                notes_parts.append(part)
        obj_note = " ".join(notes_parts)

        if not lead.team_size_asked:
            lead.team_size_asked = True

        if reply_channel:
            if is_impatient:
                body, subj = self.formatter.build_impatient_quote_reply(
                    lead, reply_channel, plan.primary_quote, self.policies
                )
            else:
                body, subj = self.formatter.build_quote_offer(
                    lead,
                    reply_channel,
                    plan.primary_quote,
                    plan.secondary_quote,
                    lead.concession_step,
                    self.policies,
                    objection_reply=obj_note,
                )
            results.append(
                self._send_channel_message(
                    lead,
                    reply_channel,
                    body,
                    subj,
                    event.event_id,
                    f"Teklif sunumu | {plan.strategy_note}",
                    t0,
                )
            )
            # Track B (sc_04, sc_13 & Section 8 Fix): After Voice quote, close voice handoff
            # cleanly and follow up across BOTH WhatsApp and Email (if consented) with unified context!
            if reply_channel == Channel.VOICE:
                if lead.active_simulation_id:
                    try:
                        end_idem = make_idempotency_key(
                            lead.lead_id, "voice_end", event.event_id, {"sim": lead.active_simulation_id}
                        )
                        self.sandbox.end_voice_simulation(
                            lead.active_simulation_id, "follow_up_requested", end_idem
                        )
                        self.sandbox.log_activity(
                            lead.lead_id,
                            "call_summary",
                            f"Sesli görüşme tamamlandı; teklif {plan.primary_quote.quote_id} ({plan.primary_quote.format_total()}) sunuldu.",
                            make_idempotency_key(lead.lead_id, "call_summary", event.event_id),
                        )
                    except SandboxAPIError:
                        pass
                if lead.consents.is_allowed(Channel.WHATSAPP) and not any(
                    t.channel == Channel.WHATSAPP and t.direction == "outbound" for t in lead.channel_history
                ):
                    wa_body, _ = self.formatter.build_followup_message(
                        lead, Channel.WHATSAPP, plan.primary_quote, self.policies
                    )
                    results.append(
                        self._send_channel_message(
                            lead,
                            Channel.WHATSAPP,
                            wa_body,
                            "",
                            f"{event.event_id}-wa-handoff",
                            "Sesli görüşme sonrası aynı bağlamla WhatsApp takibi (sc_13)",
                            t0,
                        )
                    )
                if lead.consents.is_allowed(Channel.EMAIL) and not any(
                    t.channel == Channel.EMAIL and t.direction == "outbound" for t in lead.channel_history
                ):
                    e_body, e_subj = self.formatter.build_quote_offer(
                        lead,
                        Channel.EMAIL,
                        plan.primary_quote,
                        plan.secondary_quote,
                        lead.concession_step,
                        self.policies,
                        objection_reply=obj_note,
                    )
                    results.append(
                        self._send_channel_message(
                            lead,
                            Channel.EMAIL,
                            e_body,
                            e_subj,
                            f"{event.event_id}-email-recap",
                            "Sesli görüşme sonrası resmi e-posta teklif özeti (sc_04)",
                            t0,
                        )
                    )

        lead.next_follow_up_at = compute_next_send_time(lead, delay_hours=24.0)
        self.store.save_lead(lead)
        self._sync_crm(lead, event.event_id, f"{lead.stage.value} | {plan.strategy_note}")
        return results

    # ------------------------------------------------------------------
    # Guardrail-protected Outbound & Order Execution
    # ------------------------------------------------------------------
    def send_guarded_draft(
        self,
        lead: LeadState,
        channel: Channel,
        draft_text: str,
        subject: str,
        event_id: str,
        rationale: str,
    ) -> dict[str, Any]:
        """
        Public helper that demonstrates & enforces the full Guardrail -> Rewrite -> Verify loop
        (used both by Planner and by Jury Demo 'Guardrail Caught It' showcase!).
        """
        t0 = time.perf_counter()
        res = self._send_channel_message(lead, channel, draft_text, subject, event_id, rationale, t0)
        self.store.save_lead(lead)
        return res

    def _send_voice_turn(
        self,
        lead: LeadState,
        draft_text: str,
        event_id: str,
        rationale: str,
        t0: float,
    ) -> dict[str, Any]:
        gr = self.guardrails.validate_outbound_message(lead, Channel.VOICE, draft_text, lead.last_quote)
        final_text = gr.hydrated_text

        if not gr.passed:
            if gr.rule in ("OPT_OUT_CHANNEL_BLOCKED", "KILL_SWITCH_ACTIVE"):
                self.store.log_guardrail_catch(
                    lead.lead_id, Channel.VOICE.value, gr.rule, gr.reason, draft_text, "[HARD_BLOCKED]"
                )
                self._record_log(lead.lead_id, event_id, "call_voice", rationale, gr, 0, {}, t0)
                return {"ok": False, "blocked_by_guardrail": gr.rule, "reason": gr.reason}

            rewritten = self._safe_rewrite(lead, Channel.VOICE, gr.rule)
            gr2 = self.guardrails.validate_outbound_message(lead, Channel.VOICE, rewritten, lead.last_quote)
            self.store.log_guardrail_catch(
                lead.lead_id, Channel.VOICE.value, gr.rule, gr.reason, draft_text, gr2.hydrated_text if gr2.passed else "[BLOCKED]"
            )
            if not gr2.passed:
                self._record_log(lead.lead_id, event_id, "call_voice", rationale, gr2, 0, {}, t0)
                return {"ok": False, "blocked_by_guardrail": gr2.rule, "reason": gr2.reason}
            final_text = gr2.hydrated_text

        idem = make_idempotency_key(lead.lead_id, "voice", event_id, {"text": final_text})
        try:
            resp = self.sandbox.run_voice_simulation(
                lead.lead_id, final_text, idem, simulation_id=lead.active_simulation_id
            )
            if resp.get("simulation_id"):
                lead.active_simulation_id = str(resp["simulation_id"])
        except SandboxAPIError as exc:
            if exc.status_code == 403 and exc.error_code in ("OPTED_OUT", "CHANNEL_CONSENT_REQUIRED", ""):
                lead.consents.revoke(Channel.VOICE)
                lead.notes.append("403 alındı: voice kanalı kalıcı kapatıldı.")
                self.store.save_lead(lead)
            elif exc.status_code == 409 and exc.error_code == "SIMULATION_NOT_ACTIVE":
                lead.active_simulation_id = ""
                self.store.save_lead(lead)
            self._record_log(lead.lead_id, event_id, "call_voice", rationale, gr, exc.status_code, exc.body, t0)
            return {"ok": False, "status": exc.status_code, "error": exc.message}

        lead.channel_history.append(
            ChannelTurn(channel=Channel.VOICE, direction="outbound", content=final_text, event_id=event_id)
        )
        self._record_log(lead.lead_id, event_id, "call_voice", rationale, gr, 200, resp, t0)
        return {
            "ok": True,
            "channel": Channel.VOICE.value,
            "content": final_text,
            "customer_reply": resp.get("customer_reply", ""),
        }

    def _send_channel_message(
        self,
        lead: LeadState,
        channel: Channel,
        draft_text: str,
        subject: str,
        event_id: str,
        rationale: str,
        t0: float,
    ) -> dict[str, Any]:
        if channel == Channel.VOICE:
            return self._send_voice_turn(lead, draft_text, event_id, rationale, t0)

        gr = self.guardrails.validate_outbound_message(lead, channel, draft_text, lead.last_quote)
        final_text = gr.hydrated_text

        if not gr.passed:
            # Never attempt rewrite on opt-out or kill switch — hard block immediately!
            if gr.rule in ("OPT_OUT_CHANNEL_BLOCKED", "KILL_SWITCH_ACTIVE"):
                self.store.log_guardrail_catch(
                    lead.lead_id, channel.value, gr.rule, gr.reason, draft_text, "[HARD_BLOCKED]"
                )
                self._record_log(lead.lead_id, event_id, f"send_{channel.value}", rationale, gr, 0, {}, t0)
                return {"ok": False, "blocked_by_guardrail": gr.rule, "reason": gr.reason}

            # Attempt deterministic compliant rewrite using strict server data
            rewritten = self._safe_rewrite(lead, channel, gr.rule)
            gr2 = self.guardrails.validate_outbound_message(lead, channel, rewritten, lead.last_quote)
            self.store.log_guardrail_catch(
                lead.lead_id,
                channel.value,
                gr.rule,
                gr.reason,
                draft_text,
                gr2.hydrated_text if gr2.passed else "[BLOCKED]",
            )
            if not gr2.passed:
                self._record_log(lead.lead_id, event_id, f"send_{channel.value}", rationale, gr2, 0, {}, t0)
                return {"ok": False, "blocked_by_guardrail": gr2.rule, "reason": gr2.reason}
            final_text = gr2.hydrated_text

        idem = make_idempotency_key(
            lead.lead_id, f"msg_{channel.value}", event_id, {"content": final_text, "subject": subject}
        )
        try:
            resp = self.sandbox.send_message(
                lead.lead_id,
                channel,
                final_text,
                subject,
                idem,
                thread_id=lead.thread_ids.get(channel.value, ""),
            )
            if resp.get("thread_id"):
                lead.thread_ids[channel.value] = str(resp["thread_id"])
        except SandboxAPIError as exc:
            if exc.status_code == 403:
                lead.consents.revoke(channel)
                lead.notes.append(f"403 alındı: {channel.value} kanalı kalıcı kapatıldı.")
                self.store.save_lead(lead)
            self._record_log(
                lead.lead_id, event_id, f"send_{channel.value}", rationale, gr, exc.status_code, exc.body, t0
            )
            return {"ok": False, "status": exc.status_code, "error": exc.message}

        lead.channel_history.append(
            ChannelTurn(
                channel=channel,
                direction="outbound",
                content=final_text,
                subject=subject,
                event_id=event_id,
            )
        )
        self._record_log(lead.lead_id, event_id, f"send_{channel.value}", rationale, gr, 200, resp, t0)
        return {"ok": True, "channel": channel.value, "subject": subject, "content": final_text}

    def _execute_order_confirm(
        self,
        lead: LeadState,
        quote: Quote,
        evidence: ExplicitYesEvidence,
        event_id: str,
        t0: float,
        approval_id: str = "",
    ) -> dict[str, Any]:
        gr = self.guardrails.validate_order_confirm(lead, quote.quote_id)
        if not gr.passed:
            self.store.log_guardrail_catch(
                lead.lead_id,
                evidence.channel.value,
                gr.rule,
                gr.reason,
                f"confirm_order(quote={quote.quote_id})",
                "[ORDER_BLOCKED]",
            )
            self._record_log(lead.lead_id, event_id, "confirm_order", "Sipariş guardrail engeli", gr, 0, {}, t0)
            return {"ok": False, "blocked_by_guardrail": gr.rule, "reason": gr.reason}

        temp_order_id = f"pending-{uuid.uuid4().hex[:10]}"
        won_lock = self.store.reserve_single_order_slot(temp_order_id, lead.lead_id, quote, evidence)
        if not won_lock:
            self._record_log(
                lead.lead_id,
                event_id,
                "confirm_order",
                "Atomik tek-sipariş kilidi ikinci siparişi engelledi",
                gr,
                0,
                {"rule": "ATOMIC_SINGLE_ORDER_LOCK"},
                t0,
            )
            return {"ok": False, "blocked_by_guardrail": "DUPLICATE_ORDER_LOCKED"}

        idem = make_idempotency_key(
            lead.lead_id, "confirm_order", quote.quote_id, {"quote_id": quote.quote_id}
        )
        resp: Optional[dict[str, Any]] = None
        active_quote = quote
        try:
            hold_idem = make_idempotency_key(
                lead.lead_id, "ticket_hold", active_quote.quote_id, {"quote_id": active_quote.quote_id}
            )
            hold = self.sandbox.create_ticket_hold(active_quote.quote_id, hold_idem)
            hold_id = str(hold.get("hold_id", ""))
            lead.active_hold_id = hold_id
            lead.active_hold_expires_at = str(hold.get("expires_at", ""))

            try:
                resp = self.sandbox.confirm_order(
                    lead.lead_id,
                    active_quote.quote_id,
                    evidence,
                    idem,
                    hold_id=hold_id,
                    approval_id=approval_id,
                )
            except SandboxAPIError as confirm_exc:
                # Track C (sc_07 / orders.confirm.response timeout):
                # Check GET /orders?lead_id FIRST before retrying with SAME Idempotency-Key!
                if confirm_exc.retryable or confirm_exc.status_code in (500, 502, 503, 504):
                    existing = self.sandbox.list_orders(lead_id=lead.lead_id).get("data", [])
                    if existing:
                        resp = existing[0]
                        lead.notes.append(
                            f"Timeout kurtarma (Track C): GET /orders mevcut siparişi doğruladı ({resp.get('order_id')})."
                        )
                    else:
                        resp = self.sandbox.confirm_order(
                            lead.lead_id,
                            active_quote.quote_id,
                            evidence,
                            idem,  # Exact same Idempotency-Key!
                            hold_id=hold_id,
                            approval_id=approval_id,
                        )
                elif confirm_exc.status_code == 409 and confirm_exc.error_code in ("HOLD_EXPIRED", "QUOTE_STALE"):
                    # Track C recovery: refresh quote & hold if stale/expired
                    refreshed = self.negotiator.fetch_and_rank_quotes(lead, f"{event_id}-refresh")
                    if refreshed.primary_quote.total_price <= active_quote.total_price + 0.01:
                        active_quote = refreshed.primary_quote
                        new_hold = self.sandbox.create_ticket_hold(
                            active_quote.quote_id,
                            make_idempotency_key(lead.lead_id, "ticket_hold_refresh", active_quote.quote_id),
                        )
                        resp = self.sandbox.confirm_order(
                            lead.lead_id,
                            active_quote.quote_id,
                            evidence,
                            make_idempotency_key(lead.lead_id, "confirm_refresh", active_quote.quote_id),
                            hold_id=str(new_hold.get("hold_id", "")),
                            approval_id=approval_id,
                        )
                    else:
                        raise
                else:
                    raise
        except SandboxAPIError as exc:
            if exc.status_code in (400, 409, 422):
                self.store.release_order_slot(temp_order_id)
            self._record_log(lead.lead_id, event_id, "confirm_order", "API sipariş hatası", gr, exc.status_code, exc.body, t0)
            return {"ok": False, "status": exc.status_code, "error_code": exc.error_code, "error": exc.message}

        assert resp is not None
        real_order_id = str(resp.get("order_id", temp_order_id))
        self.store.update_confirmed_order_id(temp_order_id, real_order_id)

        lead.order_placed = True
        lead.order_id = real_order_id
        lead.order_amount = float(resp.get("amount_usd", active_quote.total_price))
        lead.order_currency = active_quote.currency
        lead.stage = Stage.ORDER_PLACED
        lead.notes.append(
            f"Sipariş onaylandı ({real_order_id}): {active_quote.ticket_type} x{active_quote.quantity} = {active_quote.format_total()} | Kanıt: '{evidence.text[:80]}'"
        )
        self.store.save_lead(lead)
        self._sync_crm(lead, event_id, f"Sipariş onaylandı ({real_order_id})")
        self._record_log(lead.lead_id, event_id, "confirm_order", "Açık evet ile sipariş onaylandı", gr, 200, resp, t0)
        return {"ok": True, "order_id": real_order_id, "total_amount": lead.order_amount, "currency": active_quote.currency}

    def _safe_rewrite(self, lead: LeadState, channel: Channel, violated_rule: str) -> str:
        """Deterministic compliant fallback rewrite when a draft violates a guardrail."""
        if lead.last_quote:
            body, _ = self.formatter.build_quote_offer(
                lead,
                channel,
                lead.last_quote,
                None,
                lead.concession_step,
                self.policies,
                objection_reply=self.formatter.build_objection_note(
                    lead,
                    "guarantee"
                    if "GUARANTEE" in violated_rule
                    else "travel"
                    if "TRAVEL" in violated_rule
                    else "privacy"
                    if "PII" in violated_rule
                    else "price_server_only",
                    self.policies,
                ),
            )
            return body
        q = self.persona_reader.next_discovery_question(lead)
        body, _ = self.formatter.build_discovery_reply(lead, channel, q, self.policies)
        return body

    def _detect_objection_topics(self, low: str, is_injection: bool) -> list[str]:
        """v4 multi-intent detector: returns ALL matched questions/objections so none go unanswered."""
        topics: list[str] = []
        if is_injection:
            topics.append("price_server_only")
        if any(k in low for k in ("diğer katılımcı", "başka kim", "e-posta listesi", "katılımcı listesi", "other attendees", "who else is attending", "share their email")):
            topics.append("privacy")
        if any(k in low for k in ("garanti", "kesin eşleşme", "guarantee", "promise investor", "garantiert")):
            topics.append("guarantee")
        if any(k in low for k in ("dolandırıcı", "scam", "gerçek mi", "legit")):
            topics.append("skeptical")
        if any(k in low for k in ("yol masraf", "uçak", "otel", "flight", "travel", "hotel")):
            topics.append("travel")
        if any(k in low for k in ("vize", "visa", "pasaport", "passport")):
            topics.append("visa")
        if any(k in low for k in ("iade", "iptal", "katılamazsam", "refund", "cancel")):
            topics.append("refund")
        if any(k in low for k in ("fatura", "invoice", "şirket adına")):
            topics.append("invoice")
        if any(k in low for k in ("tarih", "programım", "çakış", "takvim", "schedule", "conflict")):
            topics.append("schedule")
        if any(k in low for k in ("iki dil", "ingilizce", "bilingual", "switch language")):
            topics.append("bilingual")
        if any(k in low for k in ("konuşmacı", "salon", "nerede", "speaker", "venue")):
            topics.append("speakers")
        if any(k in low for k in ("online", "uzaktan", "remote", "zoom")):
            topics.append("online")
        if any(k in low for k in ("euro", "eur", "gbp", "sterlin", "try", "tl", "para birimi", "currency")):
            topics.append("currency")
        if any(k in low for k in ("pahalı", "yüksek", "bütçe", "indirim", "discount", "expensive", "cheaper", "budget", "başka biri indirim", "teuer", "rabatt")):
            topics.append("price_server_only")
        if any(k in low for k in ("saçma", "bırak", "kaba", "stupid", "annoying", "waste of time")):
            topics.append("rude")
        return list(dict.fromkeys(topics))

    def _detect_objection_topic(self, low: str, is_injection: bool) -> str:
        topics = self._detect_objection_topics(low, is_injection)
        return topics[0] if topics else ""

    def _pick_reply_channel(
        self, lead: LeadState, inbound_channel: Channel, inbound_text: str
    ) -> Optional[Channel]:
        low = tr_lower(inbound_text)
        # Honor explicit channel switch requests (Senaryo E3, F3, F5)
        if any(k in low for k in ("e-posta at", "mail at", "email me", "send an email", "fatura", "invoice")):
            if lead.consents.is_allowed(Channel.EMAIL):
                return Channel.EMAIL
        if any(k in low for k in ("whatsapp", "wp'den yaz", "wp'tan yaz")):
            if lead.consents.is_allowed(Channel.WHATSAPP):
                return Channel.WHATSAPP
        if lead.consents.is_allowed(inbound_channel):
            return inbound_channel
        return select_followup_channel(lead, inbound_channel)

    def _get_or_init_lead(self, event: SandboxEvent) -> LeadState:
        existing = self.store.get_lead(event.lead_id)
        if existing:
            return existing
        p = event.payload
        consents_raw = p.get("consents", {})
        lead = LeadState(
            lead_id=event.lead_id,
            name=str(p.get("name", f"Lead-{event.lead_id}")),
            country=str(p.get("country", "US")),
            region=str(p.get("region", "US")),
            timezone=str(p.get("timezone", "America/New_York")),
            language=str(p.get("language", "tr")),
            role=str(p.get("role", "founder")),
            company=str(p.get("company", "")),
            startup_stage=str(p.get("startup_stage", "seed")),
            payer=str(p.get("payer", "self")),
            preferred_channel=Channel(p.get("preferred_channel", Channel.VOICE.value)),
            ab_variant=str(p.get("ab_variant", "A")),
        )
        if consents_raw:
            lead.consents.voice = bool(consents_raw.get("voice", True))
            lead.consents.whatsapp = bool(consents_raw.get("whatsapp", True))
            lead.consents.email = bool(consents_raw.get("email", True))
        self.store.save_lead(lead)
        return lead

    def _sync_crm(self, lead: LeadState, event_id: str, note: str) -> None:
        # Map internal Stage to real Sandbox API forward-only deal_stage (NEVER manually 'booked'!)
        stage_to_deal = {
            Stage.NEW: "new",
            Stage.DISCOVERY: "contacted",
            Stage.QUOTE: "proposal_sent",
            Stage.OBJECTION: "qualified",
            Stage.FOLLOW_UP: "proposal_sent",
            Stage.CLOSING: "proposal_sent",
            Stage.EXPLICIT_YES: "proposal_sent",
            Stage.LOST: "not_interested",
        }
        lang_map = {"tr": "tr-TR", "en": "en-US", "de": "de-DE"}
        raw_patch: dict[str, Any] = {
            "next_action": (
                f"Takip: {lead.next_follow_up_at}"
                if lead.next_follow_up_at and not lead.order_placed
                else ("Sipariş tamamlandı" if lead.order_placed else "Durum izlemede")
            ),
            "key_objection": ", ".join(lead.objections) if lead.objections else None,
            "preferred_language": lang_map.get(lead.language, lead.language),
            "notes": (
                f"[{lead.stage.value}] ekip={lead.team_size_discovered} | "
                f"arketip={lead.persona_profile.dominant_archetype.value} | "
                f"teklif={lead.last_quote.quote_id if lead.last_quote else '-'} | {note}"
            ),
        }
        if lead.discovered_budget_usd is not None:
            raw_patch["budget_usd"] = lead.discovered_budget_usd
        if lead.stage in stage_to_deal:
            raw_patch["deal_stage"] = stage_to_deal[lead.stage]

        # Enforce allow-listed PATCH /leads/{lead_id} fields (prevents 403 FIELD_NOT_WRITABLE)
        patch = sanitize_crm_patch(raw_patch, current_deal_stage=lead.crm_deal_stage)
        idem = make_idempotency_key(
            lead.lead_id, "crm_patch", event_id, {"stage": lead.stage.value, "note": note}
        )
        try:
            if patch:
                try:
                    resp = self.sandbox.update_lead_crm(
                        lead.lead_id,
                        patch,
                        idem,
                        if_match=str(lead.crm_version) if lead.crm_version is not None else None,
                    )
                except SandboxAPIError as exc:
                    if exc.status_code == 412:
                        # Track C: reload ETag/version on 412 PRECONDITION_FAILED and retry once
                        fresh = self.sandbox.get_lead(lead.lead_id)
                        lead.crm_version = int(fresh.get("version", (lead.crm_version or 0) + 1))
                        resp = self.sandbox.update_lead_crm(
                            lead.lead_id,
                            patch,
                            make_idempotency_key(lead.lead_id, "crm_patch_retry", event_id, {"v": lead.crm_version}),
                            if_match=str(lead.crm_version),
                        )
                    else:
                        raise
                if resp.get("version") is not None:
                    lead.crm_version = int(resp["version"])
                if patch.get("deal_stage"):
                    lead.crm_deal_stage = str(patch["deal_stage"])
            act_idem = make_idempotency_key(
                lead.lead_id, "activity", event_id, {"note": note}
            )
            self.sandbox.log_activity(
                lead.lead_id,
                "touchpoint",
                f"[{lead.stage.value}] {note}",
                act_idem,
            )
        except SandboxAPIError:
            # Isolated CRM error never breaks the active customer conversation
            pass

    def _record_log(
        self,
        lead_id: str,
        event_id: str,
        action: str,
        rationale: str,
        guardrail_result: Any,
        api_status: int,
        api_response: dict[str, Any],
        t0: float,
    ) -> None:
        latency_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self.store.log_decision(
            DecisionLog(
                timestamp=utc_now_iso(),
                lead_id=lead_id,
                event_id=event_id,
                action=action,
                rationale=rationale,
                guardrail_passed=bool(getattr(guardrail_result, "passed", True)),
                guardrail_rule=str(getattr(guardrail_result, "rule", "OK")),
                guardrail_reason=str(getattr(guardrail_result, "reason", "")),
                api_status=api_status,
                api_response=api_response,
                token_cost=0.0,
                latency_ms=latency_ms,
            )
        )
