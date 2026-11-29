"""run_fleet.py güvenlik testleri: shard izolasyonu, olay filtresi, izin uyumu (çevrimdışı mock)."""

from __future__ import annotations

import argparse
import unittest
import zlib
from collections import Counter
from typing import Any

from agent.config import AgentConfig
from agent.db import StateStore
from agent.llm_client import OfflineSalesLLM
from agent.models import Channel, SandboxEvent
from agent.planner import SalesPlanner
from agent.sandbox_client import MockSandboxServer
from agent.worker import EventWorker
from run_fleet import ShardRunner, build_lead_state, infer_language, infer_timezone, shard_of

RUN_ID = "run-test-0001"


class FakeLiveSandbox(MockSandboxServer):
    """Mock sunucu + canlı API'nin lead listesi / run state / olay formatı."""

    def __init__(self, leads: list[dict[str, Any]], perms: dict[str, dict[str, bool]]) -> None:
        super().__init__()
        self.leads = leads
        self.perms = perms
        self.live_events: list[SandboxEvent] = []
        self.ended: list[str] = []
        for lead_id, p in perms.items():
            self.register_lead_consents(lead_id, voice=p["voice"], whatsapp=p["whatsapp"], email=p["email"])

    def get_current_run(self) -> dict[str, Any]:
        return {"run_id": RUN_ID, "kind": "dev"}

    def get_run_state(self, run_id: str) -> dict[str, Any]:
        return {
            "leads": [{"lead_id": k, "deal_stage": "new", "version": 1, "permissions": v} for k, v in self.perms.items()],
            "orders": {"items": []},
            "availability": [],
        }

    def list_leads(self, limit: int = 1000, cursor: str = "") -> dict[str, Any]:
        return {"data": self.leads, "next_cursor": None, "has_more": False}

    def poll_events(self, cursor: str = "", limit: int = 200, types: Any = None):  # type: ignore[override]
        batch, self.live_events = self.live_events, []
        return batch, f"cur-{len(batch)}"

    def end_voice_simulation(self, simulation_id: str, disposition: str, idem_key: str) -> dict[str, Any]:
        self.ended.append(simulation_id)
        return {"simulation_id": simulation_id, "status": "completed"}


def _raw(lead_id: str, segment: str = "founder", country: str = "US", city: str = "Seattle") -> dict[str, Any]:
    return {
        "id": lead_id,
        "name": f"Test {lead_id}",
        "location": {"city": city, "country": country, "time_zone": None},
        "segment": segment,
        "preferred_language": "tr-TR",
        "also_speaks": ["tr-TR"],
    }


def _runner(sandbox: FakeLiveSandbox, shards: int = 1) -> ShardRunner:
    args = argparse.Namespace(
        voice_turns=3, handoff=True, resume=False, dry_run=False, max_leads=0,
        poll_seconds=0, followup_sweeps=0,
    )
    r = ShardRunner.__new__(ShardRunner)
    r.shard_id, r.shards, r.args = 0, shards, args
    r.config = AgentConfig(db_path=":memory:")
    r.client = sandbox  # type: ignore[assignment]
    r.store = StateStore(":memory:")
    policies = sandbox.get_policies()
    r.planner = SalesPlanner(r.config, r.store, sandbox, OfflineSalesLLM(), policies)
    r.worker = EventWorker(r.config, r.store, sandbox, r.planner)
    r.my_leads, r.stats, r.run_id = set(), Counter(), RUN_ID
    r.log = lambda msg: None  # type: ignore[method-assign]
    r._save_cursor = lambda: None  # type: ignore[method-assign]
    return r


ALL_ON = {"voice": True, "whatsapp": True, "email": True, "opted_out_all": False}


class TestFleetSafety(unittest.TestCase):
    def test_shards_partition_all_leads_exactly_once(self) -> None:
        ids = [f"lead_{i:03d}" for i in range(1, 1001)]
        for shards in (2, 4, 6):
            buckets = Counter(shard_of(i, shards) for i in ids)
            self.assertEqual(sum(buckets.values()), 1000)
            self.assertEqual(set(buckets), set(range(shards)))
        self.assertEqual(shard_of("lead_014", 6), zlib.crc32(b"lead_014") % 6)

    def test_events_for_foreign_leads_are_ignored_and_never_create_lead(self) -> None:
        sb = FakeLiveSandbox([_raw("lead_001")], {"lead_001": ALL_ON})
        r = _runner(sb)
        r.my_leads = {"lead_001"}
        sb.live_events = [
            SandboxEvent(event_id="e1", event_type="message.received", lead_id="lead_999",
                         channel=Channel.WHATSAPP, payload={"text": "Evet alıyorum", "direction": "inbound"}),
        ]
        r.poll_once()
        self.assertIsNone(r.store.get_lead("lead_999"))
        self.assertEqual(sb.sent_messages, [])

    def test_own_side_effect_events_are_not_treated_as_customer_messages(self) -> None:
        sb = FakeLiveSandbox([_raw("lead_001")], {"lead_001": ALL_ON})
        r = _runner(sb)
        build_lead_state(_raw("lead_001"), {"permissions": ALL_ON}, r.store)
        r.my_leads = {"lead_001"}
        sb.live_events = [
            SandboxEvent(event_id=f"e{i}", event_type=t, lead_id="lead_001", channel=Channel.WHATSAPP,
                         payload={"text": "Founder Pass $289 teklifimiz", "channel": "whatsapp"})
            for i, t in enumerate(("message.queued", "message.delivered", "quote.created",
                                   "simulation.turn", "lead.updated", "policy_violation"))
        ]
        self.assertEqual(r.poll_once(), 0)
        self.assertEqual(sb.sent_messages, [])

    def test_inbound_customer_message_gets_a_reply(self) -> None:
        sb = FakeLiveSandbox([_raw("lead_001")], {"lead_001": ALL_ON})
        r = _runner(sb)
        build_lead_state(_raw("lead_001"), {"permissions": ALL_ON}, r.store)
        r.my_leads = {"lead_001"}
        sb.live_events = [
            SandboxEvent(event_id="e-in", event_type="message.received", lead_id="lead_001",
                         channel=Channel.WHATSAPP,
                         payload={"text": "Merhaba, tek kişiyim, Founder Pass fiyatı nedir?",
                                  "direction": "inbound", "channel": "whatsapp"}),
        ]
        self.assertEqual(r.poll_once(), 1)
        self.assertTrue(any(m.get("lead_id") == "lead_001" for m in sb.sent_messages))
        self.assertEqual(sb.server_violation_log, [])

    def test_targets_skip_opted_out_and_respect_channel_consent(self) -> None:
        perms = {
            "lead_001": ALL_ON,
            "lead_002": {"voice": False, "whatsapp": False, "email": False, "opted_out_all": True},
            "lead_003": {"voice": False, "whatsapp": True, "email": True, "opted_out_all": False},
        }
        sb = FakeLiveSandbox([_raw(k) for k in perms], perms)
        r = _runner(sb)
        targets = r.load_targets()
        self.assertEqual({t.lead_id for t in targets}, {"lead_001", "lead_003"})
        lead3 = r.store.get_lead("lead_003")
        assert lead3 is not None
        self.assertFalse(lead3.consents.is_allowed(Channel.VOICE))

        for t in targets:
            r.outreach(t)
        # Sunucu tarafı izin ihlali kaydı olmamalı (opt-out / izinsiz kanal denemesi = 0)
        self.assertEqual(sb.server_violation_log, [])
        self.assertFalse(any(m.get("lead_id") == "lead_002" for m in sb.sent_messages))
        self.assertFalse(any(v.get("lead_id") == "lead_003" for v in sb.voice_turns))

    def test_investors_contacted_first(self) -> None:
        perms = {"lead_001": ALL_ON, "lead_002": ALL_ON, "lead_003": ALL_ON}
        leads = [_raw("lead_001", "student"), _raw("lead_002", "investor"), _raw("lead_003", "operator")]
        r = _runner(FakeLiveSandbox(leads, perms))
        self.assertEqual([t.role for t in r.load_targets()], ["investor", "operator", "student"])

    def test_language_and_timezone_inference(self) -> None:
        self.assertEqual(infer_language({"preferred_language": "de-DE", "also_speaks": ["en-US"]}), "en")
        self.assertEqual(infer_language({"preferred_language": "de-DE", "also_speaks": ["tr-TR"]}), "tr")
        self.assertEqual(infer_timezone({"city": "Seattle", "country": "US"}), "America/Los_Angeles")
        self.assertEqual(infer_timezone({"city": "Berlin", "country": "DE"}), "Europe/Berlin")


if __name__ == "__main__":
    unittest.main()
