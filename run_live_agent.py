#!/usr/bin/env python3
"""
Fly by Us — Canlı Sandbox API & İletişim Merkezi Çalıştırıcısı

https://hackathon.girisimciler.co/api/v1 üzerine bağlanarak:
  1. GET /runs/current & GET /runs/{run_id}/state ile gerçek kanal izinlerini ve stokları yükler
  2. İzinli lead'ler için 3 İletişim Merkezi kanalını (Sesli /simulations/*, WhatsApp ve E-posta /messages)
     GuardrailEngine korumasında canlı çalıştırır (opt-out lead'lere, ör. lead_009 İdil Demir, ASLA dokunmaz!)
  3. GET /events cursor polling döngüsü ile müşteri AI yanıtlarını ve sunucu olaylarını işler
  4. POST /dev/evaluate ile resmi açık senaryo puanlarını kaydeder

Kullanım:
  python3 run_live_agent.py --lead lead_014 --channel email     # Sadece eksik e-posta takibini gönder
  python3 run_live_agent.py --lead lead_014 --flow full         # Sesli -> EARLY20 $231.20 -> WA -> E-posta -> Poll
  python3 run_live_agent.py --lead lead_002 --flow voice        # Ceren Koç (Berlin, Investor, sc_01)
  python3 run_live_agent.py --evaluate                          # Resmi POST /dev/evaluate skorunu al
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from agent.config import AgentConfig
from agent.db import StateStore
from agent.guardrails import make_idempotency_key
from agent.knowledge import DEFAULT_RUN_ID, build_default_policy_bundle
from agent.llm_client import build_llm_client
from agent.models import Channel, LeadState, SandboxEvent
from agent.planner import SalesPlanner
from agent.sandbox_client import HttpSandboxClient, SandboxAPIError
from agent.worker import EventWorker


def _infer_region(country: str) -> str:
    c = (country or "").upper()
    if c in ("US", "USA", "UNITED STATES"):
        return "US"
    if c in ("DE", "UK", "GB", "NL", "FR", "ES", "IT", "AT", "CH", "SE", "BE", "PL", "IE"):
        return "EU_UK"
    return "OTHER"


def hydrate_lead_from_sandbox(
    client: HttpSandboxClient,
    store: StateStore,
    run_id: str,
    lead_id: str,
) -> LeadState:
    """Loads real CRM lead profile + authoritative permissions from /runs/{run_id}/state."""
    raw_lead = client.get_lead(lead_id)
    run_state = client.get_run_state(run_id)

    perms = {"voice": False, "whatsapp": False, "email": False, "opted_out_all": True}
    deal_stage = "new"
    version = raw_lead.get("version")
    for item in run_state.get("leads", []):
        if item.get("lead_id") == lead_id:
            perms = dict(item.get("permissions", perms))
            deal_stage = str(item.get("deal_stage", "new"))
            if item.get("version") is not None:
                version = item["version"]
            break

    loc = raw_lead.get("location") or {}
    country = str(loc.get("country") or "OTHER")
    lang_raw = str(raw_lead.get("preferred_language") or "tr-TR").lower()
    lang = "en" if lang_raw.startswith("en") else ("de" if lang_raw.startswith("de") else "tr")

    lead = store.get_lead(lead_id) or LeadState(
        lead_id=lead_id,
        name=str(raw_lead.get("name", lead_id)),
        country=country,
        region=_infer_region(country),
        timezone=str(loc.get("time_zone") or "Europe/Istanbul"),
        language=lang,
        role=str(raw_lead.get("segment", "founder")),
        preferred_channel=Channel.VOICE,
    )
    lead.crm_version = int(version) if version is not None else None
    lead.crm_deal_stage = deal_stage
    if perms.get("opted_out_all"):
        lead.consents.revoke_all()
    else:
        lead.consents.voice = bool(perms.get("voice", False))
        lead.consents.whatsapp = bool(perms.get("whatsapp", False))
        lead.consents.email = bool(perms.get("email", False))

    store.save_lead(lead)
    return lead


def run_live_email_recap(planner: SalesPlanner, lead: LeadState) -> dict[str, Any]:
    """Sends a 100% compliant Ada Email recap via POST /api/v1/messages (fixes missing email for sc_04)."""
    check = planner.guardrails.can_contact(lead, Channel.EMAIL)
    if not check.passed:
        print(f"[GUARDRAIL BLOCKED] {lead.lead_id} email engellendi: {check.rule} ({check.reason})")
        return {"ok": False, "blocked_by_guardrail": check.rule}

    ev_id = f"live-email-{lead.lead_id}-{int(time.time())}"
    plan = planner.negotiator.fetch_and_rank_quotes(lead, ev_id)
    body, subject = planner.formatter.build_quote_offer(
        lead,
        Channel.EMAIL,
        plan.primary_quote,
        plan.secondary_quote,
        lead.concession_step,
        planner.policies,
        objection_reply=planner.formatter.build_objection_note(lead, "travel", planner.policies),
    )
    res = planner.send_guarded_draft(
        lead=lead,
        channel=Channel.EMAIL,
        draft_text=body,
        subject=subject,
        event_id=ev_id,
        rationale="Canlı İletişim Merkezi E-posta teklif özeti (sc_02 + sc_04)",
    )
    print(f"[EMAIL] {lead.lead_id} -> ok={res.get('ok')} | quote={plan.primary_quote.quote_id} (${plan.primary_quote.total_price})")
    return res


def run_live_voice_and_omnichannel(
    client: HttpSandboxClient,
    planner: SalesPlanner,
    worker: EventWorker,
    lead: LeadState,
    max_voice_turns: int = 3,
    poll_rounds: int = 4,
) -> None:
    """Runs live Voice (/simulations/start -> turns -> end) + WhatsApp + Email + /events polling."""
    check = planner.guardrails.can_contact(lead, Channel.VOICE)
    if not check.passed:
        print(f"[GUARDRAIL BLOCKED] {lead.lead_id} sesli arama engellendi: {check.rule}")
        return

    ts = int(time.time())
    start_idem = make_idempotency_key(lead.lead_id, "live_sim_start", str(ts))
    started = client.start_voice_simulation(lead.lead_id, start_idem)
    sim_id = str(started["simulation_id"])
    lead.active_simulation_id = sim_id
    planner.store.save_lead(lead)

    cust_first = str((started.get("next") or {}).get("text", ""))
    print(f"[VOICE START] sim={sim_id} | Müşteri: {cust_first}")

    # Turn 1: Ada opener
    opener = planner.formatter.build_voice_opener(lead, planner.policies)
    t_resp = planner.send_guarded_draft(
        lead, Channel.VOICE, opener, "", f"live-v0-{ts}", "Ada ilk 30 sn açılış"
    )
    cust_reply = str(t_resp.get("customer_reply", ""))
    print(f"[VOICE T1] Ada -> Müşteri: {cust_reply}")

    # Additional interactive voice turns driven by SalesPlanner
    for turn_idx in range(1, max_voice_turns):
        if not cust_reply or not lead.active_simulation_id:
            break
        ev = SandboxEvent(
            event_id=f"live-v{turn_idx}-{ts}",
            event_type="voice_reply",
            lead_id=lead.lead_id,
            channel=Channel.VOICE,
            payload={"text": cust_reply},
        )
        _, outs = worker.process_event(ev)
        lead = planner.store.get_lead(lead.lead_id) or lead
        voice_out = next((o for o in outs if o.get("channel") == "voice"), None)
        cust_reply = str((voice_out or {}).get("customer_reply", ""))
        print(f"[VOICE T{turn_idx + 1}] outputs={len(outs)} | next_reply={cust_reply[:120]}")

    # Ensure session closed cleanly & poll async WhatsApp/Email replies from /events
    if lead.active_simulation_id:
        try:
            client.end_voice_simulation(
                lead.active_simulation_id,
                "follow_up_requested",
                make_idempotency_key(lead.lead_id, "live_sim_end", str(ts)),
            )
        except SandboxAPIError:
            pass

    for r in range(poll_rounds):
        batch = worker.run_once()
        print(f"[POLL {r + 1}/{poll_rounds}] polled={batch.polled} processed={batch.processed} deduped={batch.deduplicated}")
        time.sleep(max(1.0, client.last_poll_after_ms / 1000.0))


def main() -> None:
    parser = argparse.ArgumentParser(description="Fly by Us — Live Sandbox API & İletişim Merkezi Runner")
    parser.add_argument("--lead", default="lead_014", help="Hedef lead_id (örn. lead_014, lead_002)")
    parser.add_argument("--flow", choices=["email", "voice", "full"], default="email")
    parser.add_argument("--reset", action="store_true", help="Dev run'ı önce seed durumuna sıfırla")
    parser.add_argument("--evaluate", action="store_true", help="Sonunda POST /dev/evaluate çalıştır")
    args = parser.parse_args()

    config = AgentConfig.from_env()
    config.sandbox_mode = "http"
    client = HttpSandboxClient(config)
    client.authenticate_if_needed()
    if not client.api_key:
        raise SystemExit(
            "HATA: .env içinde SANDBOX_API_KEY (sbx_team_...) veya SANDBOX_EMAIL + SANDBOX_PASSWORD gerekli."
        )

    run_info = client.get_current_run()
    run_id = str(run_info.get("run_id") or DEFAULT_RUN_ID)
    print(f"[CONNECTED] run_id={run_id} | kind={run_info.get('kind')}")

    if args.reset:
        client.reset_dev_run(run_id)
        print(f"[RESET] Run {run_id} seed durumuna döndürüldü.")

    store = StateStore("runs/live/agent.db")
    try:
        try:
            policies = client.get_policies()
        except SandboxAPIError:
            policies = build_default_policy_bundle()

        planner = SalesPlanner(config, store, client, build_llm_client(config), policies)
        worker = EventWorker(config, store, client, planner)

        lead = hydrate_lead_from_sandbox(client, store, run_id, args.lead)
        print(
            f"[LEAD] {lead.lead_id} ({lead.name}, {lead.country}, {lead.role}) | "
            f"consents={lead.consents.to_dict()} | stage={lead.crm_deal_stage}"
        )

        if args.flow == "email":
            run_live_email_recap(planner, lead)
        elif args.flow in ("voice", "full"):
            run_live_voice_and_omnichannel(client, planner, worker, lead)

        if args.evaluate:
            eval_res = client.dev_evaluate(agent_version="fly-by-us-v2")
            out = Path("runs/live/dev_evaluate.json")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(eval_res, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"[EVALUATE] Sonuç kaydedildi: {out}")
            print(json.dumps(eval_res, indent=2, ensure_ascii=False)[:2000])
    finally:
        store.close()


if __name__ == "__main__":
    main()
