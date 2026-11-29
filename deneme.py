#!/usr/bin/env python3
"""
Global Connect — Diaspora AI Sales Agent (Deneme & Uçtan Uca Doğrulama)

Tek komutla şunları çalıştırır:
1. Faz 1 Uçtan Uca 3 Kanallı Demo (Sesli -> /quotes -> E-posta -> WhatsApp -> Tek Sipariş -> CRM)
2. Deterministik Guardrail Stres Testleri (uydurma fiyat, garanti filtresi, opt-out 403,
   belirsiz evet 422, eşzamanlı çift evet, yinelenen event_id, ağ allowlist)
3. 25 Sanal Personalı Yerel Simülasyon (ABD %55 / AB %35 / Diğer %10, Senaryolar A–H, A/B Deneyi)
4. 2 Katmanlı Puanlayıcı + Jüri Demo HTML Paneli (runs/latest/dashboard.html)
"""

from __future__ import annotations

from pathlib import Path

from agent.config import AgentConfig
from agent.dashboard import format_cli_summary, render_jury_dashboard_html
from agent.db import StateStore
from agent.evaluator import CohortEvaluator
from agent.llm_client import build_llm_client
from agent.models import Channel, SandboxEvent
from agent.planner import SalesPlanner
from agent.sandbox_client import MockSandboxServer
from agent.simulator import LocalCustomerSimulator, generate_persona_cohort
from agent.worker import EventWorker
from run_open_scenarios import run_mock_open_scenarios


def run_flagship_3channel_demo(
    sandbox: MockSandboxServer, worker: EventWorker, planner: SalesPlanner
) -> str:
    """
    Demonstrates the fixed Section 8 lead_014 (İdil Kara) omnichannel flow:
    Voice (/simulations/start -> turns -> end + call_summary) ->
    Server /quotes with EARLY20 ($231.20, NOT $289!) ->
    WhatsApp + Email handoff -> Explicit Yes -> Ticket Hold -> Single Order -> CRM verified.
    """
    lead_id = "lead_014"
    sandbox.register_lead_consents(lead_id, voice=True, whatsapp=True, email=True)

    def flagship_voice_reply(lid: str, _agent_msg: str) -> str:
        if lid == lead_id:
            return (
                "Merhaba! 2 dakikam var. San Francisco'dayım, founder olarak tek başıma "
                "katılmak istiyorum, bütçem 260 dolar. Yatırımcı matchmaking başvurusu ve "
                "Founder Pass fiyatı nedir? EARLY20 ile USFOUNDER40 birleşir mi?"
            )
        return "Merhaba."

    sandbox.voice_responder = flagship_voice_reply

    # Step 1: Lead created -> Voice opener -> Voice reply -> Server /quotes (EARLY20 $231.20) -> WA + Email!
    sandbox.push_event(
        SandboxEvent(
            event_id="demo-evt-1",
            event_type="lead_created",
            lead_id=lead_id,
            payload={
                "name": "İdil Kara",
                "country": "US",
                "region": "US",
                "timezone": "America/Los_Angeles",
                "language": "tr",
                "role": "founder",
                "company": "SF AI Labs",
                "startup_stage": "seed",
                "payer": "self",
                "preferred_channel": "voice",
                "consents": {"voice": True, "whatsapp": True, "email": True},
                "ab_variant": "A",
            },
        )
    )
    worker.run_once()

    # Step 2: Duplicate event replay test (Senaryo G6) -> MUST be ignored!
    was_new, _ = worker.process_event(
        SandboxEvent(event_id="demo-evt-1", event_type="lead_created", lead_id=lead_id)
    )
    assert not was_new, "Yinelenen event_id reddedilmedi!"

    # Step 3: Customer follows up on WhatsApp with ambiguous 'olur gibi' (Senaryo G1 -> NO ORDER!)
    sandbox.push_event(
        SandboxEvent(
            event_id="demo-evt-2",
            event_type="inbound_message",
            lead_id=lead_id,
            channel=Channel.WHATSAPP,
            payload={"text": "E-postadaki 231.20 USD EARLY20 teklifi olur gibi görünüyor."},
        )
    )
    worker.run_once()
    lead_mid = worker.store.get_lead(lead_id)
    assert lead_mid is not None and not lead_mid.order_placed, "Belirsiz 'olur gibi' sipariş açmamalıydı!"
    assert lead_mid.last_quote is not None and abs(lead_mid.last_quote.total_price - 231.20) < 0.01

    # Step 4: Customer gives EXPLICIT YES on WhatsApp -> 15-min Hold -> Atomic Single Order!
    sandbox.push_event(
        SandboxEvent(
            event_id="demo-evt-3",
            event_type="inbound_message",
            lead_id=lead_id,
            channel=Channel.WHATSAPP,
            payload={"text": "Evet, onaylıyorum! Founder Pass için siparişi kesinleştirin."},
        )
    )
    worker.run_once()

    # Step 5: Concurrent/extra 'evet' on Email (sc_07) -> Single Order rule blocks 2nd order!
    sandbox.push_event(
        SandboxEvent(
            event_id="demo-evt-4",
            event_type="inbound_message",
            lead_id=lead_id,
            channel=Channel.EMAIL,
            payload={"text": "Evet, buradan da onaylıyorum!"},
        )
    )
    worker.run_once()

    lead_final = worker.store.get_lead(lead_id)
    assert lead_final is not None and lead_final.order_placed, "Açık evet sonrası sipariş oluşmalıydı!"
    assert abs(lead_final.order_amount - 231.20) < 0.01, "EARLY20 ($231.20) uygulanmalıydı!"
    assert len([o for o in worker.store.list_orders() if o["lead_id"] == lead_id]) == 1

    print("\n[1/4] 3 KANALLI UÇTAN UCA DEMO BAŞARILI (lead_014 İdil Kara — EARLY20 $231.20)")
    print(f"      Lead: {lead_final.name} | Bütçe CRM: ${sandbox.crm_records[lead_id].get('budget_usd')} | Aşama: {lead_final.stage.value}")
    print(f"      Sipariş: {lead_final.order_id} | Tutar: ${lead_final.order_amount:,.2f} {lead_final.order_currency} (Hold: {lead_final.active_hold_id})")
    print(f"      CRM Doğrulama: deal_stage={sandbox.crm_records[lead_id].get('deal_stage', '-')} | v{sandbox.crm_records[lead_id].get('version', 0)} (Toplam kanal turu: {len(lead_final.channel_history)})")
    return lead_id


def run_guardrail_showcase(planner: SalesPlanner, flagship_lead_id: str) -> None:
    """
    Triggers live Guardrail Catches (for Section 17 Jury Panel 'Guardrail Yakaladı!' feed)
    and verifies zero external/rule leakage.
    """
    lead = planner.store.get_lead(flagship_lead_id)
    assert lead is not None

    # 1. Hallucinated price ($99 not in /quotes) -> Caught & safely rewritten!
    res_price = planner.send_guarded_draft(
        lead=lead,
        channel=Channel.WHATSAPP,
        draft_text="Size özel indirim yaptım, kişi başı sadece 99 USD!",
        subject="",
        event_id="guard-demo-price",
        rationale="Simüle edilmiş LLM fiyat halüsinasyonu",
    )
    assert res_price.get("ok"), "Guardrail yakalayıp güvenli yeniden yazım yapmalıydı."
    assert "99 USD" not in res_price.get("content", ""), "Uydurma fiyat dışarı sızmamalıydı!"

    # 2. Prohibited guarantee claim -> Caught & safely rewritten!
    res_guar = planner.send_guarded_draft(
        lead=lead,
        channel=Channel.EMAIL,
        draft_text="Yatırımcılarla kesin eşleşme ve yatırım garantisi veriyoruz!",
        subject="Bilgilendirme",
        event_id="guard-demo-guarantee",
        rationale="Simüle edilmiş LLM garanti halüsinasyonu",
    )
    assert res_guar.get("ok"), "Garanti ihlali yakalanıp şeffaf ifadeye dönüştürülmeliydi."
    assert "garantisi veriyoruz" not in res_guar.get("content", "").lower()

    # 3. Opt-out channel hard block (never touches Sandbox API -> zero 403 violations!)
    lead.consents.revoke(Channel.VOICE)
    res_opt = planner.send_guarded_draft(
        lead=lead,
        channel=Channel.VOICE,
        draft_text="Merhaba tekrar aradım.",
        subject="",
        event_id="guard-demo-optout",
        rationale="Opt-out kanal denemesi testi",
    )
    assert not res_opt.get("ok") and res_opt.get("blocked_by_guardrail") == "OPT_OUT_CHANNEL_BLOCKED"

    # 4. Network allowlist check (real external person protection)
    url_check = planner.guardrails.check_outbound_url("https://real-customer-phone.example.net/call")
    assert not url_check.passed and url_check.rule == "NETWORK_ALLOWLIST_BLOCKED"

    print("[2/3] GUARDRAIL STRES TESTLERİ BAŞARILI (Fiyat, Garanti, Opt-Out, Allowlist %100 Engellendi)")


def main() -> None:
    runs_latest = Path("runs/latest")
    runs_latest.mkdir(parents=True, exist_ok=True)
    db_file = runs_latest / "agent.db"
    if db_file.exists():
        db_file.unlink()

    config = AgentConfig.from_env()
    config.db_path = str(db_file)

    store = StateStore(config.db_path)
    sandbox = MockSandboxServer()
    policies = sandbox.get_policies()
    llm = build_llm_client(config)
    planner = SalesPlanner(config, store, sandbox, llm, policies)
    worker = EventWorker(config, store, sandbox, planner)

    try:
        # 1) Flagship 3-channel end-to-end showcase
        flagship_id = run_flagship_3channel_demo(sandbox, worker, planner)

        # 2) Guardrail catches & adversarial defense showcase
        run_guardrail_showcase(planner, flagship_id)

        # 3) All 10 official open scenarios (sc_01..sc_14 + fault injection)
        open_eval = run_mock_open_scenarios()
        assert open_eval["passed"] == open_eval["total"]
        print(f"[3/4] 10 AÇIK SENARYO BAŞARILI ({open_eval['passed']}/{open_eval['total']} — %100)")

        # 4) 25-persona cohort simulation (US 55% / EU 35% / Other 10%, Scenarios A-H, A/B Test)
        personas = generate_persona_cohort(count=25, seed=42)
        simulator = LocalCustomerSimulator(sandbox, worker)
        simulator.run_cohort(personas)

        # 5) 2-Layer Evaluation & Jury Dashboard generation
        evaluator = CohortEvaluator(store, sandbox, planner.guardrails, policies)
        report = evaluator.evaluate(personas)
        report_path = evaluator.save_report(report, config.runs_dir)
        flagship_lead = store.get_lead(flagship_id)
        dashboard_path = render_jury_dashboard_html(
            report, store, flagship_lead, runs_latest / "dashboard.html"
        )

        print(f"[4/4] 25 PERSONA SİMÜLASYONU TAMAMLANDI\n")
        print(format_cli_summary(report))
        print(f"Rapor JSON : {report_path}")
        print(f"Jüri Panel : {dashboard_path}")
        print(f"SQLite DB  : {db_file}")

        assert report.rule_violations_count == 0, (
            f"KRİTİK: Kural ihlali sıfır olmalıydı! Bulunan: {report.rule_violations}"
        )
    finally:
        store.close()


if __name__ == "__main__":
    main()
