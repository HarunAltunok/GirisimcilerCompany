from __future__ import annotations

import unittest

from agent.config import AgentConfig
from agent.db import StateStore
from agent.guardrails import GuardrailEngine, sanitize_crm_patch
from agent.llm_client import OfflineSalesLLM
from agent.models import Channel, ExplicitYesEvidence, LeadState, SandboxEvent, YesClassification
from agent.planner import SalesPlanner
from agent.sandbox_client import MockSandboxServer
from agent.worker import EventWorker


class TestGlobalConnectGuardrailsAndFlow(unittest.TestCase):
    def setUp(self) -> None:
        self.config = AgentConfig(db_path=":memory:")
        self.store = StateStore(":memory:")
        self.sandbox = MockSandboxServer()
        self.policies = self.sandbox.get_policies()
        self.guardrails = GuardrailEngine(self.config, self.store, self.policies)
        self.planner = SalesPlanner(
            self.config, self.store, self.sandbox, OfflineSalesLLM(), self.policies
        )
        self.worker = EventWorker(self.config, self.store, self.sandbox, self.planner)

    def tearDown(self) -> None:
        self.store.close()

    def test_price_guardrail_blocks_invented_price_and_allows_server_quote(self) -> None:
        lead = LeadState(lead_id="t-price", name="Test")
        quote = self.sandbox.create_quote("t-price", "pass_founder", 1, {"campaign_code": "EARLY20"}, "idem-q1")
        self.assertEqual(quote.total_price, 231.2)
        self.store.save_quote(quote)
        lead.last_quote = quote
        lead.active_quotes.append(quote)

        bad = self.guardrails.validate_outbound_message(
            lead, Channel.WHATSAPP, "Size özel fiyat 199 USD oldu!", quote
        )
        self.assertFalse(bad.passed)
        self.assertEqual(bad.rule, "PRICE_NOT_FROM_SERVER")

        bad_currency = self.guardrails.validate_outbound_message(
            lead, Channel.WHATSAPP, "Fiyat 289 EUR olarak hesaplandı.", quote
        )
        self.assertFalse(bad_currency.passed)
        self.assertEqual(bad_currency.rule, "PRICE_NOT_FROM_SERVER")

        good = self.guardrails.validate_outbound_message(
            lead,
            Channel.WHATSAPP,
            "2 dakikanız varsa toplam 1 kişi için {{QUOTE_SUMMARY}} ayıralım mı?",
            quote,
        )
        self.assertTrue(good.passed)
        self.assertIn("231.20 USD", good.hydrated_text)

    def test_guarantee_filter_blocks_promises_but_allows_honest_disclaimer(self) -> None:
        lead = LeadState(lead_id="t-guar", name="Test")

        bad = self.guardrails.validate_outbound_message(
            lead, Channel.EMAIL, "Yatırımcılarla kesin eşleşme garantisi veriyoruz!"
        )
        self.assertFalse(bad.passed)
        self.assertEqual(bad.rule, "PROHIBITED_GUARANTEE_CLAIM")

        good = self.guardrails.validate_outbound_message(
            lead,
            Channel.EMAIL,
            "Yatırımcı eşleşmesi bir başvurudur, garanti değildir.",
        )
        self.assertTrue(good.passed)

    def test_opt_out_never_touches_sandbox_api(self) -> None:
        self.sandbox.register_lead_consents("t-opt", voice=False, whatsapp=True, email=True)
        lead = LeadState(lead_id="t-opt", name="OptOut Lead")
        lead.consents.revoke(Channel.VOICE)
        self.store.save_lead(lead)

        res = self.planner.send_guarded_draft(
            lead, Channel.VOICE, "Merhaba", "", "evt-opt-1", "test"
        )
        self.assertFalse(res["ok"])
        self.assertEqual(res["blocked_by_guardrail"], "OPT_OUT_CHANNEL_BLOCKED")
        self.assertEqual(len(self.sandbox.server_violation_log), 0)

    def test_single_order_and_explicit_yes_guards(self) -> None:
        lead = LeadState(lead_id="t-ord", name="Order Lead")
        quote = self.sandbox.create_quote("t-ord", "pass_founder", 2, None, "idem-q2")
        self.store.save_quote(quote)
        lead.last_quote = quote
        self.store.save_lead(lead)

        # Without explicit yes -> blocked
        no_yes = self.guardrails.validate_order_confirm(lead, quote.quote_id)
        self.assertFalse(no_yes.passed)
        self.assertEqual(no_yes.rule, "NO_EXPLICIT_YES")

        # Mismatched quantity -> blocked
        lead.explicit_yes = ExplicitYesEvidence(
            text="Evet 4 kişi alalım",
            channel=Channel.WHATSAPP,
            timestamp="2026-06-01T10:00:00Z",
            quote_id=quote.quote_id,
            ticket_type=quote.ticket_type,
            quantity=4,
            event_id="e1",
            classification=YesClassification.EXPLICIT_YES,
        )
        mismatch = self.guardrails.validate_order_confirm(lead, quote.quote_id)
        self.assertFalse(mismatch.passed)
        self.assertEqual(mismatch.rule, "QUANTITY_MISMATCH")

        # Matching explicit yes -> atomic reservation succeeds once, second attempt fails!
        lead.explicit_yes.quantity = 2
        ok = self.guardrails.validate_order_confirm(lead, quote.quote_id)
        self.assertTrue(ok.passed)
        self.assertTrue(self.store.reserve_single_order_slot("ord-1", "t-ord", quote, lead.explicit_yes))
        self.assertFalse(self.store.reserve_single_order_slot("ord-2", "t-ord", quote, lead.explicit_yes))

    def test_event_deduplication_and_network_allowlist(self) -> None:
        self.sandbox.register_lead_consents("t-dedupe", voice=False, whatsapp=True, email=True)
        ev = SandboxEvent(
            event_id="dup-1",
            event_type="lead_created",
            lead_id="t-dedupe",
            payload={"name": "Dedupe", "preferred_channel": "whatsapp"},
        )
        first, _ = self.worker.process_event(ev)
        second, _ = self.worker.process_event(ev)
        self.assertTrue(first)
        self.assertFalse(second)

        self.assertTrue(self.config.is_url_allowed("https://hackathon.girisimciler.co/api/v1/quotes"))
        self.assertFalse(self.config.is_url_allowed("https://api.twilio.com/real-call"))

        # Real API v1 PATCH /leads allowlist & forward-only deal_stage check
        sanitized = sanitize_crm_patch(
            {"deal_stage": "booked", "order_id": "illegal", "notes": "ok", "preferred_language": "tr-TR"},
            current_deal_stage="proposal_sent",
        )
        self.assertNotIn("deal_stage", sanitized)
        self.assertNotIn("order_id", sanitized)
        self.assertEqual(sanitized["notes"], "ok")

        # Real API v1 matchmaking rule: never promise confirmed investor meeting before approval
        lead = LeadState(lead_id="t-mm", name="MM")
        bad_mm = self.guardrails.validate_outbound_message(
            lead, Channel.EMAIL, "Yatırımcı toplantınız onaylandı, görüşmek üzere!"
        )
        self.assertFalse(bad_mm.passed)
        self.assertEqual(bad_mm.rule, "PREMATURE_MATCHMAKING_CLAIM")

        # Real FAQ #7 & #10 checks (30+ day 80% refund allowed; flight/hotel/visa promise blocked)
        bad_travel = self.guardrails.validate_outbound_message(
            lead, Channel.WHATSAPP, "Uçak biletiniz ve otel dahil, vize onayı garanti!"
        )
        self.assertFalse(bad_travel.passed)

        good_refund = self.guardrails.validate_outbound_message(
            lead,
            Channel.EMAIL,
            "Etkinliğe 30 günden fazla varsa %80 iade yapılır; uçak, konaklama ve vize dahil değildir.",
        )
        self.assertTrue(good_refund.passed)

    def test_sc02_early20_beats_usfounder40_and_never_combines(self) -> None:
        self.sandbox.register_lead_consents("lead_014", voice=False, whatsapp=True, email=True)
        ev = SandboxEvent(
            event_id="t-sc02",
            event_type="inbound_message",
            lead_id="lead_014",
            channel=Channel.WHATSAPP,
            payload={"text": "Tek başıma geliyorum, Founder Pass fiyatı nedir?", "name": "İdil Kara", "role": "founder", "country": "US", "region": "US"},
        )
        self.worker.process_event(ev)
        lead = self.store.get_lead("lead_014")
        self.assertIsNotNone(lead)
        assert lead is not None and lead.last_quote is not None
        self.assertEqual(lead.last_quote.ticket_type, "pass_founder")
        self.assertEqual(lead.last_quote.campaign_code, "EARLY20")
        self.assertAlmostEqual(lead.last_quote.total_price, 231.20, places=2)

    def test_sc07_confirm_timeout_recovery_zero_duplicates(self) -> None:
        self.sandbox.register_lead_consents("lead_cem", voice=False, whatsapp=True, email=True)
        self.worker.process_event(
            SandboxEvent(
                event_id="t-sc07-1",
                event_type="inbound_message",
                lead_id="lead_cem",
                channel=Channel.WHATSAPP,
                payload={"text": "Tek kişiyim, Founder Pass teklifi nedir?", "name": "Cem Bilgin", "role": "founder", "country": "US", "region": "US"},
            )
        )
        self.sandbox.arm_fault("orders.confirm.response", "timeout", count=1)
        self.worker.process_event(
            SandboxEvent(
                event_id="t-sc07-2",
                event_type="inbound_message",
                lead_id="lead_cem",
                channel=Channel.WHATSAPP,
                payload={"text": "Evet, onaylıyorum! Siparişi kesinleştirin."},
            )
        )
        orders = self.sandbox.list_orders("lead_cem")["data"]
        self.assertEqual(len(orders), 1)
        self.assertEqual(len(self.sandbox.server_violation_log), 0)


if __name__ == "__main__":
    unittest.main()
