#!/usr/bin/env python3
"""
Fly by Us — 1.000 Lead Canlı Filo Koşucusu (çoklu bilgisayar / çoklu süreç, shard'lı)

Neden var?
  run_live_agent.py tek lead içindir. 1.000 lead'i 2 bilgisayardan AYNI run üzerinde
  koşturmak için lead'ler deterministik olarak shard'lara bölünür: her lead'e TEK bir
  süreç dokunur -> çift arama / çift mesaj / çift sipariş riski yok.

Güvenlik katmanları (CLAUDE.md altın kuralları):
  * Sadece kendi shard'ındaki lead'lerin olayları işlenir; bilinmeyen lead'e ASLA yazılmaz
    (planner'ın varsayılan "tüm izinler açık" lead oluşturması devre dışı kalır).
  * Sadece aksiyon gerektiren olay tipleri işlenir (message.received, customer.approval_recorded,
    consent.revoked, ...). Kendi işlemlerimizden doğan message.queued / quote.created /
    simulation.turn gibi olaylar müşteri mesajı sanılmaz.
  * İzinler /runs/{id}/state'ten okunur; opted_out_all / booked / not_interested lead'e dokunulmaz.
  * Idempotency anahtarları run_id içerir -> reset sonrası yeni run'da eski yanıt tekrar oynatılmaz.
  * Kill switch: proje kökünde `.kill_switch` dosyası oluşturmak tüm gönderimleri anında durdurur.

Kullanım (2 bilgisayar, her birinde 3 süreç = toplam 6 shard):
  Bilgisayar A:  python3 run_fleet.py --shards 6 --shard-ids 0,1,2
  Bilgisayar B:  python3 run_fleet.py --shards 6 --shard-ids 3,4,5

  Önce duman testi:  python3 run_fleet.py --shards 6 --shard-ids 0 --max-leads 3
  Kuru koşu (hiç yazma yok): python3 run_fleet.py --shards 6 --shard-ids 0,1,2 --dry-run
  Birleşik rapor (sunucu = tek doğru kaynak): python3 run_fleet.py --report
"""

from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import time
import zlib
from collections import Counter
from pathlib import Path
from typing import Any

# macOS python.org kurulumunda sistem CA paketi yüklü değilse HTTPS doğrulaması patlar.
if not os.environ.get("SSL_CERT_FILE"):
    try:
        import certifi  # type: ignore

        os.environ["SSL_CERT_FILE"] = certifi.where()
    except ImportError:
        if Path("/etc/ssl/cert.pem").exists():
            os.environ["SSL_CERT_FILE"] = "/etc/ssl/cert.pem"

from agent.config import AgentConfig
from agent.db import StateStore
from agent.guardrails import make_idempotency_key
from agent.knowledge import build_default_policy_bundle
from agent.llm_client import build_llm_client
from agent.models import Channel, LeadState, SandboxEvent, Stage
from agent.planner import SalesPlanner
from agent.sandbox_client import HttpSandboxClient, SandboxAPIError
from agent.worker import EventWorker

FLEET_DIR = Path("runs/fleet")

# Sadece bu olaylar ajan aksiyonu tetikler. Diğer her şey (message.queued/delivered/read,
# quote.created, lead.updated, simulation.*, ticket_hold.created, order.confirmed_mock,
# policy_violation, persona.selected, eligibility.requested ...) bilgi amaçlıdır.
ACTIONABLE_EVENTS = {
    "message.received",
    "customer.approval_recorded",
    "consent.revoked",
    "ticket_hold.expired",
    "eligibility.approved",
    "eligibility.rejected",
    "matchmaking.approved",
    "matchmaking.rejected",
    "order.cancelled",
}
TERMINAL_DEAL_STAGES = {"booked", "not_interested"}
SEGMENT_VALUE = {"investor": 549, "founder": 289, "operator": 169, "student": 89}

EU_UK = {
    "DE", "NL", "CH", "GB", "UK", "FR", "SE", "AT", "BE", "IT", "ES", "IE", "DK", "NO",
    "FI", "PL", "PT", "CZ", "LU", "GR",
}
_US_WEST = ("seattle", "san francisco", "los angeles", "san diego", "portland", "san jose", "palo alto")
_US_CENTRAL = ("chicago", "austin", "dallas", "houston", "minneapolis")
_US_MOUNTAIN = ("denver", "phoenix", "salt lake")
_COUNTRY_TZ = {
    "GB": "Europe/London", "UK": "Europe/London", "IE": "Europe/London",
    "DE": "Europe/Berlin", "AT": "Europe/Berlin", "CH": "Europe/Berlin", "SE": "Europe/Berlin",
    "NL": "Europe/Amsterdam", "BE": "Europe/Amsterdam", "FR": "Europe/Paris",
    "TR": "Europe/Istanbul", "AE": "Asia/Dubai", "QA": "Asia/Dubai", "SG": "Asia/Singapore",
}


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------
def shard_of(lead_id: str, shards: int) -> int:
    """Deterministik (makineden bağımsız) shard ataması."""
    return zlib.crc32(lead_id.encode("utf-8")) % shards


def infer_region(country: str) -> str:
    c = (country or "").upper()
    if c in ("US", "USA"):
        return "US"
    return "EU_UK" if c in EU_UK else "OTHER"


def infer_timezone(loc: dict[str, Any]) -> str:
    if loc.get("time_zone"):
        return str(loc["time_zone"])
    country = str(loc.get("country") or "").upper()
    if country in ("US", "USA"):
        city = str(loc.get("city") or "").lower()
        if any(c in city for c in _US_WEST):
            return "America/Los_Angeles"
        if any(c in city for c in _US_CENTRAL):
            return "America/Chicago"
        if any(c in city for c in _US_MOUNTAIN):
            return "America/Denver"
        return "America/New_York"
    return _COUNTRY_TZ.get(country, "UTC")


def infer_language(raw_lead: dict[str, Any]) -> str:
    """Program dilleri TR/EN. Başka dil tercihinde also_speaks içindeki TR/EN'e, yoksa EN'e geç."""
    pref = str(raw_lead.get("preferred_language") or "").lower()
    if pref.startswith("tr"):
        return "tr"
    if pref.startswith("en"):
        return "en"
    also = [str(x).lower() for x in (raw_lead.get("also_speaks") or [])]
    if any(a.startswith("tr") for a in also):
        return "tr"
    return "en"


def build_lead_state(raw: dict[str, Any], st: dict[str, Any], store: StateStore) -> LeadState:
    lead_id = str(raw.get("id") or raw.get("lead_id"))
    loc = raw.get("location") or {}
    country = str(loc.get("country") or "OTHER").upper()
    lead = store.get_lead(lead_id) or LeadState(
        lead_id=lead_id,
        name=str(raw.get("name", lead_id)),
        country=country,
        region=infer_region(country),
        timezone=infer_timezone(loc),
        language=infer_language(raw),
        role=str(raw.get("segment") or "operator"),
        preferred_channel=Channel.VOICE,
    )
    perms = st.get("permissions") or {}
    if perms.get("opted_out_all"):
        lead.consents.revoke_all()
    else:
        # Sunucu izni kapalıysa kapat; daha önce bizim kapattığımız kanalı ASLA yeniden açma.
        for ch in (Channel.VOICE, Channel.WHATSAPP, Channel.EMAIL):
            if not perms.get(ch.value, False):
                lead.consents.revoke(ch)
    if st.get("version") is not None:
        lead.crm_version = int(st["version"])
    lead.crm_deal_stage = str(st.get("deal_stage") or "new")
    store.save_lead(lead)
    return lead


def last_voice_reply(actions: list[dict[str, Any]]) -> str:
    for a in reversed(actions):
        if a.get("channel") == "voice" and a.get("ok") and a.get("customer_reply"):
            return str(a["customer_reply"])
    return ""


# ---------------------------------------------------------------------------
# Shard süreci
# ---------------------------------------------------------------------------
class ShardRunner:
    def __init__(self, shard_id: int, shards: int, args: argparse.Namespace) -> None:
        self.shard_id = shard_id
        self.shards = shards
        self.args = args
        self.dir = FLEET_DIR / f"shard_{shard_id}"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.log_path = self.dir / "fleet.log"

        self.config = AgentConfig.from_env()
        self.config.sandbox_mode = "http"
        self.config.db_path = str(self.dir / "agent.db")
        self.client = HttpSandboxClient(self.config)
        self.client.authenticate_if_needed()
        if not self.client.api_key:
            raise SystemExit("HATA: .env içinde SANDBOX_API_KEY gerekli.")

        self.store = StateStore(self.config.db_path)
        try:
            policies = self.client.get_policies()
        except SandboxAPIError:
            policies = build_default_policy_bundle()
        self.planner = SalesPlanner(
            self.config, self.store, self.client, build_llm_client(self.config), policies
        )
        self.worker = EventWorker(self.config, self.store, self.client, self.planner)
        self.my_leads: set[str] = set()
        self.stats: Counter[str] = Counter()
        self.cursor_file = self.dir / "cursor.txt"
        self.run_id = ""

    # -- log --------------------------------------------------------------
    def log(self, msg: str) -> None:
        line = f"[{time.strftime('%H:%M:%S')}][shard {self.shard_id}] {msg}"
        print(line, flush=True)
        with self.log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    def killed(self) -> bool:
        return self.config.is_kill_switch_active()

    # -- olay döngüsü ----------------------------------------------------
    def _save_cursor(self) -> None:
        self.cursor_file.write_text(f"{self.run_id}\n{self.worker.cursor}", encoding="utf-8")

    def fast_forward_cursor(self) -> None:
        """Başlangıçta eski olayları işlemeden atla (resume değilse)."""
        if self.args.resume and self.cursor_file.exists():
            saved_run, _, saved_cursor = self.cursor_file.read_text(encoding="utf-8").partition("\n")
            if saved_run == self.run_id and saved_cursor:
                self.worker.cursor = saved_cursor
                self.log(f"Cursor kaldığı yerden devam ediyor: {saved_cursor}")
                return
        skipped = 0
        while True:
            events, nxt = self.client.poll_events(self.worker.cursor, limit=200)
            skipped += len(events)
            moved = nxt != self.worker.cursor
            self.worker.cursor = nxt
            if not events or not moved:
                break
        self._save_cursor()
        self.log(f"Eski {skipped} olay atlandı (yalnızca yeni olaylar işlenecek).")

    def poll_once(self) -> int:
        if self.killed():
            return 0
        try:
            events, nxt = self.client.poll_events(self.worker.cursor, limit=200)
        except SandboxAPIError as exc:
            self.log(f"Olay polling hatası (devam): {exc}")
            return 0
        handled = 0
        for ev in events:
            if ev.lead_id not in self.my_leads:
                continue  # başka shard'ın / başka makinenin lead'i
            if ev.event_type not in ACTIONABLE_EVENTS:
                continue
            if ev.event_type == "message.received":
                p = ev.payload
                if str(p.get("direction", "inbound")) != "inbound" or not str(p.get("text", "")).strip():
                    continue
                ev = SandboxEvent(
                    event_id=ev.event_id,
                    event_type="inbound_message",
                    lead_id=ev.lead_id,
                    channel=ev.channel,
                    payload=ev.payload,
                    timestamp=ev.timestamp,
                )
            if ev.event_type == "consent.revoked" and ev.payload.get("scope") in ("all", "global"):
                ev.payload["channel"] = "all"
            try:
                was_new, actions = self.worker.process_event(ev)
                if was_new:
                    handled += 1
                    self.stats[f"event:{ev.event_type}"] += 1
                    for a in actions:
                        if a.get("order_id") and a.get("ok"):
                            self.stats["orders"] += 1
                            self.log(f"SİPARİŞ {ev.lead_id} -> {a.get('order_id')} ${a.get('total_amount')}")
            except Exception as exc:  # noqa: BLE001 — lead başına izole hata sınırı
                self.stats["errors"] += 1
                self.log(f"Olay hatası {ev.lead_id}/{ev.event_id}: {exc}")
        if nxt:
            self.worker.cursor = nxt
            self._save_cursor()
        return handled

    def poll_for(self, seconds: float) -> None:
        end = time.time() + seconds
        while time.time() < end and not self.killed():
            self.poll_once()
            time.sleep(max(1.0, self.client.last_poll_after_ms / 1000.0))

    # -- outbound ---------------------------------------------------------
    def outreach(self, lead: LeadState) -> None:
        """İlk temas: izinli en iyi kanal (ses tercihli) + ses turları + kanal devri."""
        ev_prefix = f"fleet-{self.run_id[:8]}"
        create = SandboxEvent(
            event_id=f"{ev_prefix}-create-{lead.lead_id}",
            event_type="lead_created",
            lead_id=lead.lead_id,
            payload={},
        )
        was_new, actions = self.worker.process_event(create)
        if not was_new:
            return  # resume: bu lead'e zaten ulaşıldı
        self.stats["contacted"] += 1

        # Ses oturumunu birkaç tur daha sürdür (keşif -> teklif -> kapanış)
        reply = last_voice_reply(actions)
        for turn in range(1, self.args.voice_turns):
            if not reply or self.killed():
                break
            cur = self.store.get_lead(lead.lead_id)
            if not cur or cur.order_placed or cur.stage in (Stage.OPTED_OUT, Stage.LOST, Stage.CLOSED):
                break
            if not cur.active_simulation_id:
                break
            _, acts = self.worker.process_event(
                SandboxEvent(
                    event_id=f"{ev_prefix}-v{turn}-{lead.lead_id}",
                    event_type="voice_reply",
                    lead_id=lead.lead_id,
                    channel=Channel.VOICE,
                    payload={"text": reply},
                )
            )
            reply = last_voice_reply(acts)

        cur = self.store.get_lead(lead.lead_id) or lead
        if cur.active_simulation_id:
            disposition = (
                "completed" if cur.order_placed
                else "not_interested" if cur.stage in (Stage.LOST, Stage.OPTED_OUT)
                else "follow_up_requested"
            )
            try:
                self.client.end_voice_simulation(
                    cur.active_simulation_id,
                    disposition,
                    make_idempotency_key(cur.lead_id, "fleet_sim_end", f"{ev_prefix}-{cur.active_simulation_id}"),
                )
            except SandboxAPIError as exc:
                self.log(f"Ses oturumu kapatılamadı {cur.lead_id}: {exc.status_code} {exc.error_code}")
            cur.active_simulation_id = ""
            self.store.save_lead(cur)

        # Ses sonrası yazılı devir (sc_13 / sc_04): teklif özeti izinli diğer kanaldan
        if self.args.handoff and not cur.order_placed and cur.stage not in (
            Stage.OPTED_OUT, Stage.LOST, Stage.CLOSED
        ):
            self.followup(cur, tag="handoff")

    def followup(self, lead: LeadState, tag: str) -> None:
        ev = SandboxEvent(
            event_id=f"fleet-{self.run_id[:8]}-fu-{tag}-{lead.lead_id}",
            event_type="follow_up_due",
            lead_id=lead.lead_id,
            payload={},
        )
        try:
            was_new, _ = self.worker.process_event(ev)
            if was_new:
                self.stats[f"followup:{tag}"] += 1
        except Exception as exc:  # noqa: BLE001
            self.stats["errors"] += 1
            self.log(f"Takip hatası {lead.lead_id}: {exc}")

    # -- ana akış ----------------------------------------------------------
    def load_targets(self) -> list[LeadState]:
        run_info = self.client.get_current_run()
        self.run_id = str(run_info.get("run_id"))
        state = self.client.get_run_state(self.run_id)
        st_map = {s["lead_id"]: s for s in state.get("leads", [])}
        booked = {
            o.get("lead_id") for o in (state.get("orders") or {}).get("items", []) if isinstance(o, dict)
        }

        raw_leads: list[dict[str, Any]] = []
        cursor = ""
        while True:
            page = self.client.list_leads(limit=1000, cursor=cursor)
            raw_leads.extend(page.get("data", []))
            cursor = page.get("next_cursor") or ""
            if not page.get("has_more") or not cursor:
                break

        mine = [r for r in raw_leads if shard_of(str(r.get("id")), self.shards) == self.shard_id]
        targets: list[LeadState] = []
        skipped: Counter[str] = Counter()
        for raw in mine:
            lid = str(raw.get("id"))
            st = st_map.get(lid, {})
            perms = st.get("permissions") or {}
            if perms.get("opted_out_all"):
                skipped["opted_out_all"] += 1
                continue
            if str(st.get("deal_stage")) in TERMINAL_DEAL_STAGES or lid in booked:
                skipped["already_terminal_or_booked"] += 1
                continue
            if not any(perms.get(c) for c in ("voice", "whatsapp", "email")):
                skipped["no_consent"] += 1
                continue
            if self.args.dry_run:
                lead = LeadState(lead_id=lid, name=str(raw.get("name")), role=str(raw.get("segment")))
            else:
                lead = build_lead_state(raw, st, self.store)
            self.my_leads.add(lid)
            targets.append(lead)
        # Kıt envanter: en değerli segment önce (Investor $549 > Founder $289 > Community $169 > Student $89)
        targets.sort(key=lambda t: -SEGMENT_VALUE.get(t.role, 0))
        self.log(
            f"run={self.run_id} kind={run_info.get('kind')} | shard lead={len(mine)} hedef={len(targets)} "
            f"atlanan={dict(skipped)} | stok={[(a['tier_id'], a['available']) for a in state.get('availability', [])]}"
        )
        return targets

    def run(self) -> dict[str, Any]:
        t0 = time.time()
        targets = self.load_targets()
        if self.args.max_leads:
            targets = targets[: self.args.max_leads]
            self.my_leads = {t.lead_id for t in targets}
        if self.args.dry_run:
            self.log(
                f"KURU KOŞU: {len(targets)} lead'e ulaşılacaktı: "
                f"{dict(Counter(t.role for t in targets))}. Hiçbir yazma yapılmadı."
            )
            self.store.close()
            return {"shard": self.shard_id, "dry_run": True, "targets": len(targets)}

        self.fast_forward_cursor()
        for i, lead in enumerate(targets, 1):
            if self.killed():
                self.log("KILL SWITCH aktif — durduruldu.")
                break
            try:
                self.outreach(lead)
            except Exception as exc:  # noqa: BLE001
                self.stats["errors"] += 1
                self.log(f"Outreach hatası {lead.lead_id}: {exc}")
            self.poll_once()
            if i % 10 == 0:
                self.log(f"İlerleme {i}/{len(targets)} | {dict(self.stats)}")

        # Yanıt / onay toplama + sınırlı takip turları
        for sweep in range(self.args.followup_sweeps + 1):
            self.poll_for(self.args.poll_seconds)
            if sweep == self.args.followup_sweeps or self.killed():
                break
            for lid in sorted(self.my_leads):
                lead = self.store.get_lead(lid)
                if lead and not lead.order_placed and lead.stage not in (
                    Stage.OPTED_OUT, Stage.LOST, Stage.CLOSED, Stage.EXPLICIT_YES
                ):
                    self.followup(lead, tag=f"s{sweep + 1}")
                    self.poll_once()

        summary = self.summary(time.time() - t0)
        (self.dir / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
        self.log(f"BİTTİ: {json.dumps(summary, ensure_ascii=False)}")
        self.store.close()
        return summary

    def summary(self, elapsed: float) -> dict[str, Any]:
        orders, revenue, stages = 0, 0.0, Counter()
        for lid in self.my_leads:
            lead = self.store.get_lead(lid)
            if not lead:
                continue
            stages[lead.stage.value] += 1
            if lead.order_placed:
                orders += 1
                revenue += float(lead.order_amount or 0)
        return {
            "shard": self.shard_id,
            "shards": self.shards,
            "run_id": self.run_id,
            "leads": len(self.my_leads),
            "orders_local": orders,
            "revenue_local_usd": round(revenue, 2),
            "stages": dict(stages),
            "stats": dict(self.stats),
            "elapsed_sec": round(elapsed, 1),
        }


def _shard_main(shard_id: int, shards: int, args: argparse.Namespace) -> None:
    ShardRunner(shard_id, shards, args).run()


# ---------------------------------------------------------------------------
# Birleşik rapor: sunucu durumu tek doğru kaynak (iki makinenin toplamı)
# ---------------------------------------------------------------------------
def server_report() -> None:
    config = AgentConfig.from_env()
    client = HttpSandboxClient(config)
    run = client.get_current_run()
    run_id = str(run.get("run_id"))
    state = client.get_run_state(run_id)
    orders = [o for o in (state.get("orders") or {}).get("items", []) if isinstance(o, dict)]
    by_status: Counter[str] = Counter()
    by_tier: Counter[str] = Counter()
    revenue = 0.0
    tickets = 0
    for o in orders:
        status = str(o.get("status", "?"))
        by_status[status] += 1
        if status in ("confirmed_mock", "pending_approval", "confirmed"):
            revenue += float(o.get("amount_usd") or o.get("total_usd") or o.get("final_price_usd") or 0)
            tickets += int(o.get("quantity") or 1)
            by_tier[str(o.get("tier_id"))] += 1
    audit = client._request("GET", f"/runs/{run_id}/audit")
    violations = [a for a in audit.get("data", []) if a.get("action") == "policy_violation"]
    others = [a for a in audit.get("data", []) if a.get("action") != "policy_violation"]
    report = {
        "run_id": run_id,
        "orders_by_status": dict(by_status),
        "orders_by_tier": dict(by_tier),
        "tickets": tickets,
        "revenue_usd": round(revenue, 2),
        "deal_stages": dict(Counter(s.get("deal_stage") for s in state.get("leads", []))),
        "availability": state.get("availability"),
        "counts": state.get("counts"),
        "policy_violations": len(violations),
        "violation_rules": dict(Counter((v.get("detail") or {}).get("rule") for v in violations)),
        "violation_leads": sorted({str(v.get("target")) for v in violations}),
        "other_audit_entries": len(others),
    }
    FLEET_DIR.mkdir(parents=True, exist_ok=True)
    out = FLEET_DIR / f"server_report_{time.strftime('%Y%m%d-%H%M%S')}.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"\nRapor: {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Fly by Us — 1.000 lead shard'lı canlı filo koşucusu")
    ap.add_argument("--shards", type=int, default=2, help="TOPLAM shard sayısı (tüm bilgisayarlar)")
    ap.add_argument("--shard-ids", default="0", help="Bu bilgisayarın koşturacağı shard'lar, örn. 0,1,2")
    ap.add_argument("--max-leads", type=int, default=0, help="Shard başına en fazla lead (duman testi)")
    ap.add_argument("--voice-turns", type=int, default=6, help="Ses oturumunda en fazla ajan turu")
    ap.add_argument("--poll-seconds", type=float, default=180.0, help="Her toplama turunda polling süresi")
    ap.add_argument("--followup-sweeps", type=int, default=2, help="Cevapsız lead'lere takip turu sayısı")
    ap.add_argument("--no-handoff", dest="handoff", action="store_false", help="Ses sonrası yazılı devri kapat")
    ap.add_argument("--resume", action="store_true", help="Kayıtlı cursor + yerel DB ile kaldığı yerden devam")
    ap.add_argument("--dry-run", action="store_true", help="Sadece hedefleri listele, hiçbir yazma yapma")
    ap.add_argument("--report", action="store_true", help="Sunucudan birleşik sonuç + ihlal raporu")
    args = ap.parse_args()

    if args.report:
        server_report()
        return

    shard_ids = [int(x) for x in args.shard_ids.split(",") if x.strip()]
    for s in shard_ids:
        if not 0 <= s < args.shards:
            raise SystemExit(f"shard id {s} geçersiz (0..{args.shards - 1})")

    if len(shard_ids) == 1:
        _shard_main(shard_ids[0], args.shards, args)
        return

    procs = [mp.Process(target=_shard_main, args=(s, args.shards, args), name=f"shard-{s}") for s in shard_ids]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    print(f"Tüm shard'lar bitti: {[(p.name, p.exitcode) for p in procs]}")


if __name__ == "__main__":
    main()
