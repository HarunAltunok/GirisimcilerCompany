#!/usr/bin/env python3
"""
Faz 0 Canlı Sandbox Bilgi Çekici (Salt-Okunur).

.env içindeki SANDBOX_API_KEY (veya SANDBOX_EMAIL + SANDBOX_PASSWORD) ile
https://hackathon.girisimciler.co/api/v1 üzerinden canlı:
  /me, /runs/current, /policies, /event, /tickets, /campaigns,
  /agenda, /meeting-slots, /faq, /scenarios
verilerini çeker ve docs/live_knowledge.json dosyasına kaydeder.
"""

from __future__ import annotations

import json
from pathlib import Path

from agent.config import AgentConfig
from agent.sandbox_client import HttpSandboxClient, SandboxAPIError


def main() -> None:
    config = AgentConfig.from_env()
    config.sandbox_mode = "http"
    client = HttpSandboxClient(config)
    client.authenticate_if_needed()

    if not client.api_key:
        raise SystemExit(
            "HATA: .env dosyasında SANDBOX_API_KEY (sbx_team_...) veya SANDBOX_EMAIL + SANDBOX_PASSWORD tanımlı değil."
        )

    endpoints = {
        "me": client.get_me,
        "current_run": client.get_current_run,
        "policies": lambda: client._request("GET", "/policies"),
        "event": client.get_event_info,
        "tickets": client.get_tickets,
        "campaigns": client.get_campaigns,
        "agenda": client.get_agenda,
        "meeting_slots": client.get_meeting_slots,
        "faq": client.get_faq,
        "scenarios": client.get_scenarios,
    }

    bundle: dict[str, object] = {}
    for name, fn in endpoints.items():
        try:
            data = fn()
            bundle[name] = data
            print(f"[OK] /{name}")
        except SandboxAPIError as exc:
            bundle[name] = {"error": exc.error_code, "status": exc.status_code, "message": exc.message}
            print(f"[WARN] /{name} -> HTTP {exc.status_code} ({exc.error_code})")

    out = Path("docs/live_knowledge.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(bundle, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nKaydedildi: {out}")


if __name__ == "__main__":
    main()
