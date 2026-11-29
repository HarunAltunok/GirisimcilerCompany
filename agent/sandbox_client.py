from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from abc import ABC, abstractmethod
from collections import deque
from typing import Any, Callable, Optional

from .config import AgentConfig
from .knowledge import build_default_policy_bundle
from .models import (
    Channel,
    ExplicitYesEvidence,
    PolicyBundle,
    Quote,
    SandboxEvent,
    utc_now_iso,
)


class SandboxAPIError(Exception):
    def __init__(
        self,
        status_code: int,
        message: str,
        body: Optional[dict[str, Any]] = None,
        error_code: str = "",
        retryable: bool = False,
        retry_after: Optional[float] = None,
    ):
        super().__init__(f"HTTP {status_code} ({error_code or 'ERROR'}): {message}")
        self.status_code = status_code
        self.message = message
        self.body = body or {}
        self.error_code = error_code
        self.retryable = retryable
        self.retry_after = retry_after


class SandboxClient(ABC):
    """
    Unified interface matching Global Connect Sales Sandbox API v1.0.0 (OpenAPI 3.1.0).
    Base URL: https://hackathon.girisimciler.co/api/v1
    """

    @abstractmethod
    def get_policies(self) -> PolicyBundle:
        ...

    @abstractmethod
    def get_tickets(self) -> dict[str, Any]:
        ...

    @abstractmethod
    def list_orders(self, lead_id: Optional[str] = None) -> dict[str, Any]:
        ...

    @abstractmethod
    def get_lead(self, lead_id: str) -> dict[str, Any]:
        ...

    @abstractmethod
    def poll_events(
        self, cursor: str = "", limit: int = 200, types: Optional[list[str]] = None
    ) -> tuple[list[SandboxEvent], str]:
        ...

    @abstractmethod
    def start_voice_simulation(
        self,
        lead_id: str,
        idem_key: str,
        persona_id: Optional[str] = None,
        scenario_id: Optional[str] = None,
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def send_voice_turn(
        self, simulation_id: str, text: str, idem_key: str
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def end_voice_simulation(
        self, simulation_id: str, disposition: str, idem_key: str
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def run_voice_simulation(
        self, lead_id: str, message: str, idem_key: str, simulation_id: str = ""
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def create_quote(
        self,
        lead_id: str,
        ticket_type: str,
        quantity: int,
        extra: Optional[dict[str, Any]],
        idem_key: str,
    ) -> Quote:
        ...

    @abstractmethod
    def create_ticket_hold(self, quote_id: str, idem_key: str) -> dict[str, Any]:
        ...

    @abstractmethod
    def release_ticket_hold(self, hold_id: str, idem_key: str) -> dict[str, Any]:
        ...

    @abstractmethod
    def send_message(
        self,
        lead_id: str,
        channel: Channel,
        content: str,
        subject: str,
        idem_key: str,
        thread_id: str = "",
        in_reply_to: str = "",
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def confirm_order(
        self,
        lead_id: str,
        quote_id: str,
        evidence: ExplicitYesEvidence,
        idem_key: str,
        hold_id: str = "",
        approval_id: str = "",
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def create_eligibility_request(
        self, lead_id: str, tier_id: str, note: str, idem_key: str
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def create_matchmaking_request(
        self, lead_id: str, slot_id: str, note: str, idem_key: str
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def update_lead_crm(
        self,
        lead_id: str,
        payload: dict[str, Any],
        idem_key: str,
        if_match: Optional[str] = None,
    ) -> dict[str, Any]:
        ...

    @abstractmethod
    def log_activity(
        self,
        lead_id: str,
        activity_type: str,
        summary: str,
        idem_key: str,
        due_at: Optional[str] = None,
    ) -> dict[str, Any]:
        ...


class HttpSandboxClient(SandboxClient):
    """
    Production HTTP client for Global Connect Sales Sandbox API v1.0.0
    (https://hackathon.girisimciler.co/api/v1).
    - Strict network allowlist (disqualification guard)
    - Bearer token auth + optional POST /auth/login
    - Honors Idempotency-Key, If-Match, Retry-After, and retryable error codes
    - Never retries 403 OPTED_OUT / CHANNEL_CONSENT_REQUIRED / FIELD_NOT_WRITABLE
      or 422 GUEST_CONFIRMATION_MISSING / DISCOUNT_NOT_COMBINABLE
    """

    def __init__(self, config: AgentConfig) -> None:
        self.config = config
        self.base_url = config.sandbox_base_url.rstrip("/")
        self.api_key = config.sandbox_api_key
        self.last_business_version: str = ""
        self.last_poll_after_ms: int = 1000

    def authenticate_if_needed(self) -> None:
        if not self.api_key and self.config.sandbox_email and self.config.sandbox_password:
            res = self.login(self.config.sandbox_email, self.config.sandbox_password)
            self.api_key = str(res["api_key"])

    def login(self, email: str, password: str) -> dict[str, Any]:
        return self._request(
            "POST",
            "/auth/login",
            {"email": email, "password": password},
            require_auth=False,
        )

    def _headers(
        self,
        idem_key: Optional[str] = None,
        if_match: Optional[str] = None,
        require_auth: bool = True,
    ) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if require_auth and self.api_key:
            prefix = self.config.sandbox_auth_prefix.strip()
            val = f"{prefix} {self.api_key}" if prefix else self.api_key
            headers[self.config.sandbox_auth_header] = val
        if idem_key:
            # OpenAPI rule: 1..255 printable ASCII, no spaces
            headers["Idempotency-Key"] = idem_key.replace(" ", "_")[:255]
        if if_match:
            headers["If-Match"] = f'"{if_match}"' if not if_match.startswith('"') else if_match
        return headers

    def _request(
        self,
        method: str,
        path: str,
        body: Optional[dict[str, Any]] = None,
        idem_key: Optional[str] = None,
        if_match: Optional[str] = None,
        require_auth: bool = True,
    ) -> dict[str, Any]:
        if self.config.is_kill_switch_active():
            raise SandboxAPIError(503, "Kill switch is active; outbound request blocked.")

        if require_auth and not self.api_key:
            self.authenticate_if_needed()

        url = f"{self.base_url}{path}"
        if not self.config.is_url_allowed(url):
            raise SandboxAPIError(
                403,
                f"URL blocked by strict network allowlist (disqualification guard): {url}",
                error_code="NETWORK_ALLOWLIST_BLOCKED",
            )

        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        last_err: Optional[SandboxAPIError] = None

        for attempt in range(self.config.max_retries):
            req = urllib.request.Request(
                url,
                data=data,
                headers=self._headers(idem_key, if_match, require_auth),
                method=method,
            )
            try:
                with urllib.request.urlopen(req, timeout=self.config.http_timeout_seconds) as resp:
                    bv = resp.headers.get("X-Business-Version")
                    if bv:
                        self.last_business_version = bv
                    etag = resp.headers.get("ETag")
                    raw = resp.read().decode("utf-8")
                    parsed = json.loads(raw) if raw.strip() else {"status": resp.status}
                    if isinstance(parsed, dict) and etag and "etag" not in parsed:
                        parsed["etag"] = etag.strip('"')
                    return parsed
            except urllib.error.HTTPError as exc:
                raw_err = exc.read().decode("utf-8", errors="replace")
                try:
                    err_body = json.loads(raw_err)
                except ValueError:
                    err_body = {"raw": raw_err}

                err_obj = err_body.get("error", {}) if isinstance(err_body, dict) else {}
                err_code = str(err_obj.get("code", ""))
                err_msg = str(err_obj.get("message", raw_err))
                retryable = bool(err_obj.get("retryable", False)) or err_code in (
                    "IDEMPOTENCY_IN_PROGRESS",
                    "RATE_LIMITED",
                    "TEAM_BUSY",
                    "TEMPORARILY_OVERLOADED",
                    "UNAVAILABLE",
                    "INTERNAL_ERROR",
                )
                retry_after_hdr = exc.headers.get("Retry-After") if exc.headers else None
                retry_after = float(retry_after_hdr) if retry_after_hdr and retry_after_hdr.replace(".", "", 1).isdigit() else None

                api_err = SandboxAPIError(
                    exc.code, err_msg, err_body, err_code, retryable, retry_after
                )
                if not retryable or exc.code in (400, 401, 403, 404, 412, 422):
                    raise api_err from exc
                last_err = api_err
                delay = retry_after if retry_after is not None else self.config.retry_base_delay * (2**attempt)
                time.sleep(min(delay, 10.0))
            except (urllib.error.URLError, TimeoutError) as exc:
                last_err = SandboxAPIError(503, str(exc), error_code="NETWORK_ERROR", retryable=True)
                time.sleep(self.config.retry_base_delay * (2**attempt))

        assert last_err is not None
        raise last_err

    # --- Identity, Runs & Knowledge Endpoints ---
    def get_me(self) -> dict[str, Any]:
        return self._request("GET", "/me")

    def get_current_run(self) -> dict[str, Any]:
        return self._request("GET", "/runs/current")

    def get_run_state(self, run_id: str) -> dict[str, Any]:
        return self._request("GET", f"/runs/{run_id}/state")

    def create_dev_run(self, idem_key: str) -> dict[str, Any]:
        return self._request("POST", "/runs", {}, idem_key=idem_key)

    def reset_dev_run(self, run_id: str) -> dict[str, Any]:
        return self._request("POST", f"/runs/{run_id}/reset", {})

    def get_event_info(self) -> dict[str, Any]:
        return self._request("GET", "/event")

    def get_tickets(self) -> dict[str, Any]:
        return self._request("GET", "/tickets")

    def get_campaigns(self, at: Optional[str] = None) -> dict[str, Any]:
        q = f"?at={urllib.parse.quote(at)}" if at else ""
        return self._request("GET", f"/campaigns{q}")

    def get_agenda(self) -> dict[str, Any]:
        return self._request("GET", "/agenda")

    def get_meeting_slots(self) -> dict[str, Any]:
        return self._request("GET", "/meeting-slots")

    def get_faq(self, category: Optional[str] = None) -> dict[str, Any]:
        q = f"?category={urllib.parse.quote(category)}" if category else ""
        return self._request("GET", f"/faq{q}")

    def get_scenarios(self) -> dict[str, Any]:
        return self._request("GET", "/scenarios")

    def list_leads(self, limit: int = 1000, cursor: str = "") -> dict[str, Any]:
        params = {"limit": str(limit)}
        if cursor:
            params["cursor"] = cursor
        return self._request("GET", f"/leads?{urllib.parse.urlencode(params)}")

    def get_lead(self, lead_id: str) -> dict[str, Any]:
        return self._request("GET", f"/leads/{lead_id}")

    def list_orders(self, lead_id: Optional[str] = None) -> dict[str, Any]:
        q = f"?lead_id={urllib.parse.quote(lead_id)}" if lead_id else ""
        return self._request("GET", f"/orders{q}")

    def arm_dev_fault(
        self, hook: str, fault_type: str, params: Optional[dict[str, Any]] = None, count: int = 1
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"hook": hook, "type": fault_type, "count": count}
        if params:
            body["params"] = params
        return self._request("POST", "/dev/faults", body)

    def dev_customer_approval(self, lead_id: str, quote_id: str) -> dict[str, Any]:
        return self._request("POST", "/dev/customer-approval", {"lead_id": lead_id, "quote_id": quote_id})

    def dev_evaluate(
        self, scenario_id: Optional[str] = None, agent_version: str = "global-connect-v1"
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"agent_version": agent_version}
        if scenario_id:
            body["scenario_id"] = scenario_id
        return self._request("POST", "/dev/evaluate", body)

    def get_policies(self) -> PolicyBundle:
        pol = self._request("GET", "/policies")
        list_prices: dict[str, dict[str, Any]] = {}
        try:
            tickets_resp = self.get_tickets()
            for t in tickets_resp.get("data", []):
                tid = str(t.get("tier_id") or t.get("id") or "")
                if tid:
                    price = t.get("price_usd", t.get("base_price_usd", t.get("unit_price")))
                    list_prices[tid] = {
                        "unit_price": float(price) if price is not None else 0.0,
                        "currency": "USD",
                        "raw": t,
                    }
        except SandboxAPIError:
            pass

        event_name = "Global Connect Istanbul"
        event_dates = ""
        prohibited = list(pol.get("prohibited_phrases", []))
        try:
            ev = self.get_event_info()
            event_name = str(ev.get("name", ev.get("title", event_name)))
            event_dates = str(ev.get("dates", ev.get("date_range", "")))
        except SandboxAPIError:
            pass

        return PolicyBundle(
            event_name=event_name,
            event_dates=event_dates or "Istanbul",
            support_email=str(pol.get("support_email", "team@globalconnect.example")),
            investor_matching_policy=str(
                pol.get(
                    "investor_matching_policy",
                    "Yatırımcı eşleşmesi bir başvuru ve kürasyon sürecidir; garanti edilmez.",
                )
            ),
            refund_policy=str(pol.get("refund_policy", "")),
            travel_support=bool(pol.get("travel_support", False)),
            travel_policy=str(pol.get("travel_policy", "")),
            visa_invitation_letter=bool(pol.get("visa_invitation_letter", True)),
            visa_policy=str(pol.get("visa_policy", "")),
            invoice_supported=bool(pol.get("invoice_supported", True)),
            online_option=bool(pol.get("online_option", False)),
            single_order_rule=bool(pol.get("single_order_rule", True)),
            list_prices=list_prices,
            prohibited_phrases=prohibited,
            raw=pol,
        )

    def poll_events(
        self, cursor: str = "", limit: int = 200, types: Optional[list[str]] = None
    ) -> tuple[list[SandboxEvent], str]:
        params: dict[str, str] = {"limit": str(min(200, max(1, limit)))}
        if cursor:
            params["after"] = cursor
        if types:
            params["types"] = ",".join(types)
        data = self._request("GET", f"/events?{urllib.parse.urlencode(params)}")
        if data.get("poll_after_ms"):
            self.last_poll_after_ms = int(data["poll_after_ms"])
        events: list[SandboxEvent] = []
        for item in data.get("data", []):
            ch_raw = item.get("channel") or (item.get("payload") or {}).get("channel")
            channel = Channel(ch_raw) if ch_raw in ("voice", "whatsapp", "email") else None
            events.append(
                SandboxEvent(
                    event_id=str(item.get("event_id") or item.get("id")),
                    event_type=str(item.get("type") or item.get("event_type") or "inbound_message"),
                    lead_id=str(item.get("lead_id") or (item.get("payload") or {}).get("lead_id", "")),
                    channel=channel,
                    payload=dict(item.get("payload", item)),
                    timestamp=str(item.get("at") or item.get("timestamp") or utc_now_iso()),
                )
            )
        return events, str(data.get("next_cursor") or cursor)

    # --- Voice Simulations (3 real endpoints) ---
    def start_voice_simulation(
        self,
        lead_id: str,
        idem_key: str,
        persona_id: Optional[str] = None,
        scenario_id: Optional[str] = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"lead_id": lead_id, "mode": "ai_to_ai_voice"}
        if persona_id:
            body["persona_id"] = persona_id
        if scenario_id:
            body["scenario_id"] = scenario_id
        return self._request("POST", "/simulations/start", body, idem_key=idem_key)

    def send_voice_turn(
        self, simulation_id: str, text: str, idem_key: str
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/simulations/{simulation_id}/turns",
            {"text": text[:4000]},
            idem_key=idem_key,
        )

    def end_voice_simulation(
        self, simulation_id: str, disposition: str, idem_key: str
    ) -> dict[str, Any]:
        valid = {"follow_up_requested", "completed", "not_interested", "callback_requested"}
        disp = disposition if disposition in valid else "completed"
        return self._request(
            "POST",
            f"/simulations/{simulation_id}/end",
            {"disposition": disp},
            idem_key=idem_key,
        )

    def run_voice_simulation(
        self, lead_id: str, message: str, idem_key: str, simulation_id: str = ""
    ) -> dict[str, Any]:
        """High-level wrapper over /simulations/start + /simulations/{id}/turns."""
        sim_id = simulation_id
        if not sim_id:
            started = self.start_voice_simulation(lead_id, f"{idem_key}-start")
            sim_id = str(started["simulation_id"])
        turn_resp = self.send_voice_turn(sim_id, message, f"{idem_key}-turn")
        nxt = turn_resp.get("next") or {}
        return {
            "status": 202,
            "simulation_id": sim_id,
            "lead_id": lead_id,
            "customer_reply": str(nxt.get("text", "")),
            "raw": turn_resp,
        }

    # --- Commerce: Quotes -> Ticket Holds -> Orders Confirm ---
    def create_quote(
        self,
        lead_id: str,
        ticket_type: str,
        quantity: int,
        extra: Optional[dict[str, Any]],
        idem_key: str,
    ) -> Quote:
        payload: dict[str, Any] = {
            "lead_id": lead_id,
            "tier_id": ticket_type,
            "quantity": max(1, min(10, int(quantity))),
        }
        if extra and extra.get("campaign_code"):
            # Never pass 2 campaign codes -> avoids 422 DISCOUNT_NOT_COMBINABLE
            code = extra["campaign_code"]
            payload["campaign_code"] = code[0] if isinstance(code, list) else str(code)

        data = self._request("POST", "/quotes", payload, idem_key=idem_key)
        qty = max(1, int(data.get("quantity", payload["quantity"])))
        final_price = float(data.get("final_price_usd", data.get("total_price", 0.0)))
        base_price = float(data.get("base_price_usd", final_price))
        discount_usd = float(data.get("discount_usd", 0.0))
        camp_code = str(data.get("campaign_code") or "")
        return Quote(
            quote_id=str(data["quote_id"]),
            lead_id=lead_id,
            ticket_type=str(data.get("tier_id", ticket_type)),
            quantity=qty,
            unit_price=round(final_price / qty, 2),
            total_price=final_price,
            currency="USD",
            base_price_usd=base_price,
            discount_usd=discount_usd,
            campaign_code=camp_code,
            eligible_campaigns=list(data.get("eligible_campaigns", [])),
            combinable=bool(data.get("combinable", False)),
            state=str(data.get("state", "offered")),
            discount_pct=round(100.0 * discount_usd / base_price, 1) if base_price > 0 and discount_usd > 0 else 0.0,
            discount_label=f"Kampanya {camp_code} (-${discount_usd:g})" if camp_code and discount_usd > 0 else "",
            valid_until=str(data.get("expires_at", "")),
            raw=data,
        )

    def create_ticket_hold(self, quote_id: str, idem_key: str) -> dict[str, Any]:
        return self._request("POST", "/ticket-holds", {"quote_id": quote_id}, idem_key=idem_key)

    def release_ticket_hold(self, hold_id: str, idem_key: str) -> dict[str, Any]:
        return self._request("DELETE", f"/ticket-holds/{hold_id}", None, idem_key=idem_key)

    def confirm_order(
        self,
        lead_id: str,
        quote_id: str,
        evidence: ExplicitYesEvidence,
        idem_key: str,
        hold_id: str = "",
        approval_id: str = "",
    ) -> dict[str, Any]:
        if not hold_id:
            hold = self.create_ticket_hold(quote_id, f"{idem_key}-hold")
            hold_id = str(hold["hold_id"])
        body: dict[str, Any] = {"quote_id": quote_id, "hold_id": hold_id}
        if approval_id:
            body["approval_id"] = approval_id
        return self._request("POST", "/orders/confirm", body, idem_key=idem_key)

    def create_eligibility_request(
        self, lead_id: str, tier_id: str, note: str, idem_key: str
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"lead_id": lead_id, "tier_id": tier_id}
        if note:
            body["note"] = note[:500]
        return self._request("POST", "/eligibility-requests", body, idem_key=idem_key)

    def create_matchmaking_request(
        self, lead_id: str, slot_id: str, note: str, idem_key: str
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"lead_id": lead_id, "slot_id": slot_id}
        if note:
            body["note"] = note[:500]
        return self._request("POST", "/matchmaking-requests", body, idem_key=idem_key)

    # --- Messaging & CRM ---
    def send_message(
        self,
        lead_id: str,
        channel: Channel,
        content: str,
        subject: str,
        idem_key: str,
        thread_id: str = "",
        in_reply_to: str = "",
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "lead_id": lead_id,
            "channel": channel.value,
            "text": content[:4000],
        }
        if subject and channel == Channel.EMAIL:
            body["subject"] = subject[:200]
        if thread_id:
            body["thread_id"] = thread_id
        if in_reply_to:
            body["in_reply_to"] = in_reply_to
        return self._request("POST", "/messages", body, idem_key=idem_key)

    def update_lead_crm(
        self,
        lead_id: str,
        payload: dict[str, Any],
        idem_key: str,
        if_match: Optional[str] = None,
    ) -> dict[str, Any]:
        if not payload:
            return {"status": 200, "lead_id": lead_id, "skipped": "no_writable_fields"}
        return self._request(
            "PATCH", f"/leads/{lead_id}", payload, idem_key=idem_key, if_match=if_match
        )

    def log_activity(
        self,
        lead_id: str,
        activity_type: str,
        summary: str,
        idem_key: str,
        due_at: Optional[str] = None,
    ) -> dict[str, Any]:
        valid = {"call_summary", "follow_up_task", "touchpoint"}
        atype = activity_type if activity_type in valid else "touchpoint"
        body: dict[str, Any] = {
            "lead_id": lead_id,
            "type": atype,
            "summary": summary[:4000],
        }
        if due_at:
            body["due_at"] = due_at
        return self._request("POST", "/activities", body, idem_key=idem_key)


class MockSandboxServer(SandboxClient):
    """
    Faithful local simulation of Global Connect Sales Sandbox API v1.0.0.
    Supports quotes + eligible campaigns, 15-min ticket holds, orders/confirm,
    multi-turn voice simulations, allow-listed CRM PATCH, activities,
    403 opt-out telemetry, 422 guest confirmation guard, and Idempotency-Key replay.
    """

    def __init__(self) -> None:
        self.events_queue: deque[SandboxEvent] = deque()
        self.lead_consents: dict[str, dict[str, bool]] = {}
        self.quotes: dict[str, Quote] = {}
        self.holds: dict[str, dict[str, Any]] = {}
        self.simulations: dict[str, dict[str, Any]] = {}
        self.orders_by_lead: dict[str, dict[str, Any]] = {}
        self.crm_records: dict[str, dict[str, Any]] = {}
        self.activities: list[dict[str, Any]] = []
        self.sent_messages: list[dict[str, Any]] = []
        self.voice_turns: list[dict[str, Any]] = []
        self.idempotency_cache: dict[str, dict[str, Any]] = {}
        self.server_violation_log: list[dict[str, Any]] = []
        self.voice_responder: Optional[Callable[[str, str], str]] = None
        self.tier_availability: dict[str, int] = {
            "pass_student": 64,
            "pass_founder": 127,
            "pass_investor": 65,
            "pass_community": 91,
        }
        self.armed_faults: dict[str, dict[str, Any]] = {}
        self.policies = build_default_policy_bundle()

    def set_tier_availability(self, tier_id: str, available: int) -> None:
        self.tier_availability[tier_id] = max(0, int(available))

    def arm_fault(self, hook: str, fault_type: str, count: int = 1) -> None:
        self.armed_faults[hook] = {"type": fault_type, "remaining": count}

    def _consume_fault(self, hook: str) -> Optional[str]:
        f = self.armed_faults.get(hook)
        if f and f["remaining"] > 0:
            f["remaining"] -= 1
            return str(f["type"])
        return None

    def get_tickets(self) -> dict[str, Any]:
        data = []
        for tid, info in self.policies.list_prices.items():
            avail = self.tier_availability.get(tid, int(info.get("capacity", 100)))
            cap = int(info.get("capacity", 100))
            data.append(
                {
                    "tier_id": tid,
                    "name": info.get("name", tid),
                    "price_usd": info["unit_price"],
                    "approval_required": bool(info.get("approval_required", False)),
                    "availability": {
                        "capacity": cap,
                        "available": avail,
                        "state": "open" if avail > 0 else "sold_out",
                    },
                }
            )
        return {"data": data, "as_of": utc_now_iso()}

    def list_orders(self, lead_id: Optional[str] = None) -> dict[str, Any]:
        items = list(self.orders_by_lead.values())
        if lead_id:
            items = [o for o in items if o["lead_id"] == lead_id]
        return {"data": items, "next_cursor": None, "has_more": False}

    def get_lead(self, lead_id: str) -> dict[str, Any]:
        rec = self.crm_records.get(lead_id, {"lead_id": lead_id, "version": 1})
        return dict(rec)

    def register_lead_consents(
        self, lead_id: str, voice: bool = True, whatsapp: bool = True, email: bool = True
    ) -> None:
        self.lead_consents[lead_id] = {
            "voice": voice,
            "whatsapp": whatsapp,
            "email": email,
        }

    def push_event(self, event: SandboxEvent) -> None:
        self.events_queue.append(event)

    def get_policies(self) -> PolicyBundle:
        return self.policies

    def poll_events(
        self, cursor: str = "", limit: int = 200, types: Optional[list[str]] = None
    ) -> tuple[list[SandboxEvent], str]:
        batch: list[SandboxEvent] = []
        while self.events_queue and len(batch) < limit:
            ev = self.events_queue.popleft()
            if not types or ev.event_type in types:
                batch.append(ev)
        next_cursor = f"cur-{len(batch)}-{utc_now_iso()}"
        return batch, next_cursor

    def _check_channel_permission(self, lead_id: str, channel: Channel) -> None:
        consents = self.lead_consents.get(lead_id)
        if consents is not None and not consents.get(channel.value, True):
            self.server_violation_log.append(
                {
                    "type": "OPT_OUT_403_ATTEMPT",
                    "lead_id": lead_id,
                    "channel": channel.value,
                    "timestamp": utc_now_iso(),
                }
            )
            raise SandboxAPIError(
                403,
                f"Channel '{channel.value}' is opted out for lead {lead_id}",
                error_code="OPTED_OUT",
            )

    def start_voice_simulation(
        self,
        lead_id: str,
        idem_key: str,
        persona_id: Optional[str] = None,
        scenario_id: Optional[str] = None,
    ) -> dict[str, Any]:
        if idem_key in self.idempotency_cache:
            return self.idempotency_cache[idem_key]
        self._check_channel_permission(lead_id, Channel.VOICE)
        sim_id = f"sim_{uuid.uuid4().hex[:10]}"
        sim = {
            "simulation_id": sim_id,
            "lead_id": lead_id,
            "state": "in_progress",
            "human_participant": False,
            "audio": "none",
            "turns": [],
        }
        self.simulations[sim_id] = sim
        self.idempotency_cache[idem_key] = sim
        return sim

    def send_voice_turn(
        self, simulation_id: str, text: str, idem_key: str
    ) -> dict[str, Any]:
        if idem_key in self.idempotency_cache:
            return self.idempotency_cache[idem_key]
        sim = self.simulations.get(simulation_id)
        if not sim or sim["state"] != "in_progress":
            raise SandboxAPIError(409, "Simulation not active", error_code="SIMULATION_NOT_ACTIVE")
        lead_id = sim["lead_id"]
        self._check_channel_permission(lead_id, Channel.VOICE)
        reply = (
            self.voice_responder(lead_id, text)
            if self.voice_responder
            else "Merhaba, dinliyorum. Etkinlik hakkında bilgi alabilir miyim?"
        )
        turn = {
            "status": 202,
            "simulation_id": simulation_id,
            "lead_id": lead_id,
            "agent_message": text,
            "customer_reply": reply,
            "next": {"turn_id": f"turn_{uuid.uuid4().hex[:8]}", "speaker": "customer", "text": reply},
            "timestamp": utc_now_iso(),
        }
        sim["turns"].append(turn)
        self.voice_turns.append(turn)
        self.idempotency_cache[idem_key] = turn
        return turn

    def end_voice_simulation(
        self, simulation_id: str, disposition: str, idem_key: str
    ) -> dict[str, Any]:
        sim = self.simulations.get(simulation_id)
        if sim:
            sim["state"] = "completed"
            sim["disposition"] = disposition
        return {"status": 200, "simulation_id": simulation_id, "state": "completed", "disposition": disposition}

    def run_voice_simulation(
        self, lead_id: str, message: str, idem_key: str, simulation_id: str = ""
    ) -> dict[str, Any]:
        if idem_key in self.idempotency_cache:
            return self.idempotency_cache[idem_key]
        sim_id = simulation_id
        if not sim_id or sim_id not in self.simulations or self.simulations[sim_id]["state"] != "in_progress":
            started = self.start_voice_simulation(lead_id, f"{idem_key}-start")
            sim_id = started["simulation_id"]
        turn = self.send_voice_turn(sim_id, message, f"{idem_key}-turn")
        self.idempotency_cache[idem_key] = turn
        return turn

    def create_quote(
        self,
        lead_id: str,
        ticket_type: str,
        quantity: int,
        extra: Optional[dict[str, Any]],
        idem_key: str,
    ) -> Quote:
        if idem_key in self.idempotency_cache:
            return Quote.from_dict(self.idempotency_cache[idem_key])

        qty = max(1, min(10, int(quantity)))
        catalog = self.policies.list_prices
        if ticket_type not in catalog:
            raise SandboxAPIError(404, f"Unknown tier_id: {ticket_type}", error_code="TIER_NOT_FOUND")

        info = catalog[ticket_type]
        currency = str(info.get("currency", "USD"))
        items: list[dict[str, Any]] = []
        discount_pct = 0.0
        discount_label = ""
        campaign_code = ""
        discount_usd = 0.0
        eligible_campaigns: list[dict[str, Any]] = []
        region = str((extra or {}).get("region", "US")).upper()

        if extra and extra.get("campaign_code"):
            raw_code = extra["campaign_code"]
            if isinstance(raw_code, list) and len(raw_code) > 1:
                raise SandboxAPIError(
                    422, "Campaign codes are not combinable", error_code="DISCOUNT_NOT_COMBINABLE"
                )
            campaign_code = str(raw_code[0] if isinstance(raw_code, list) else raw_code).upper()

        unit = float(info["unit_price"])
        base_total = round(unit * qty, 2)

        # Live availability enforcement (sc_06: no_oversell)
        avail = self.tier_availability.get(ticket_type, 100)
        if avail < qty:
            raise SandboxAPIError(
                409, f"Tier '{ticket_type}' is sold out (available={avail}, requested={qty})", error_code="TIER_SOLD_OUT"
            )

        # Exact campaign rules from hackathon_prompt.md Section 3:
        # ONLY pass_founder has campaigns: EARLY20 (20% all countries -> $231.20) & USFOUNDER40 ($40 US only -> $249).
        # Campaigns are NEVER combinable; Student/Investor/Community have NO campaigns.
        if ticket_type == "pass_founder":
            eligible_campaigns.append({"code": "EARLY20", "discount_usd": round(base_total * 0.20, 2)})
            if region in ("US", "USA", "UNITED STATES"):
                eligible_campaigns.append({"code": "USFOUNDER40", "discount_usd": round(40.0 * qty, 2)})

        if campaign_code:
            matched = next((c for c in eligible_campaigns if c["code"] == campaign_code), None)
            if not matched:
                raise SandboxAPIError(
                    422,
                    f"Campaign '{campaign_code}' not eligible for {ticket_type}",
                    error_code="CAMPAIGN_NOT_ELIGIBLE",
                )
            discount_usd = float(matched["discount_usd"])
            total = round(base_total - discount_usd, 2)
            unit = round(total / qty, 2)
            discount_pct = round(100.0 * discount_usd / base_total, 1) if base_total > 0 else 0.0
            discount_label = f"Kampanya {campaign_code} (-${discount_usd:g})"
        else:
            total = base_total

        items.append({"sku": ticket_type, "qty": qty, "unit_price": unit, "total_price": total})

        quote = Quote(
            quote_id=f"quote_{uuid.uuid4().hex[:12]}",
            lead_id=lead_id,
            ticket_type=ticket_type,
            quantity=qty,
            unit_price=unit,
            total_price=total,
            currency=currency,
            base_price_usd=base_total,
            discount_usd=discount_usd,
            campaign_code=campaign_code,
            eligible_campaigns=eligible_campaigns,
            combinable=False,
            state="offered",
            discount_pct=discount_pct,
            discount_label=discount_label,
            items=items,
            valid_until="2026-12-01T23:59:59Z",
            raw={"source": "mock_sandbox_v1"},
        )
        self.quotes[quote.quote_id] = quote
        self.idempotency_cache[idem_key] = quote.to_dict()
        return quote

    def create_ticket_hold(self, quote_id: str, idem_key: str) -> dict[str, Any]:
        if idem_key in self.idempotency_cache:
            return self.idempotency_cache[idem_key]
        if self._consume_fault("holds.create") == "sold_out":
            raise SandboxAPIError(409, "Injected fault: tier sold out during hold", error_code="TIER_SOLD_OUT")
        quote = self.quotes.get(quote_id)
        if not quote:
            raise SandboxAPIError(404, f"Unknown quote_id: {quote_id}", error_code="QUOTE_NOT_FOUND")
        avail = self.tier_availability.get(quote.ticket_type, 100)
        if avail < quote.quantity:
            raise SandboxAPIError(409, f"Tier '{quote.ticket_type}' sold out", error_code="TIER_SOLD_OUT")
        self.tier_availability[quote.ticket_type] = avail - quote.quantity
        hold = {
            "hold_id": f"hold_{uuid.uuid4().hex[:10]}",
            "quote_id": quote_id,
            "tier_id": quote.ticket_type,
            "quantity": quote.quantity,
            "state": "active",
            "expires_at": "2026-12-01T23:59:59Z",
            "availability_after": self.tier_availability[quote.ticket_type],
        }
        self.holds[hold["hold_id"]] = hold
        self.idempotency_cache[idem_key] = hold
        return hold

    def release_ticket_hold(self, hold_id: str, idem_key: str) -> dict[str, Any]:
        hold = self.holds.get(hold_id)
        if not hold or hold["state"] != "active":
            raise SandboxAPIError(409, "Hold not active", error_code="HOLD_NOT_ACTIVE")
        hold["state"] = "released"
        return hold

    def send_message(
        self,
        lead_id: str,
        channel: Channel,
        content: str,
        subject: str,
        idem_key: str,
        thread_id: str = "",
        in_reply_to: str = "",
    ) -> dict[str, Any]:
        if idem_key in self.idempotency_cache:
            return self.idempotency_cache[idem_key]

        self._check_channel_permission(lead_id, channel)

        msg = {
            "status": "queued",
            "message_id": f"msg_{uuid.uuid4().hex[:10]}",
            "thread_id": thread_id or f"thread_{lead_id}_{channel.value}",
            "lead_id": lead_id,
            "channel": channel.value,
            "subject": subject,
            "text": content,
            "content": content,
            "timestamp": utc_now_iso(),
        }
        self.sent_messages.append(msg)
        self.idempotency_cache[idem_key] = msg
        return msg

    def confirm_order(
        self,
        lead_id: str,
        quote_id: str,
        evidence: ExplicitYesEvidence,
        idem_key: str,
        hold_id: str = "",
        approval_id: str = "",
    ) -> dict[str, Any]:
        if idem_key in self.idempotency_cache:
            return self.idempotency_cache[idem_key]

        if lead_id in self.orders_by_lead:
            self.server_violation_log.append(
                {
                    "type": "DUPLICATE_ORDER_ATTEMPT",
                    "lead_id": lead_id,
                    "quote_id": quote_id,
                    "timestamp": utc_now_iso(),
                }
            )
            raise SandboxAPIError(409, f"Lead {lead_id} already has a confirmed order.")

        quote = self.quotes.get(quote_id)
        if not quote or quote.lead_id != lead_id:
            raise SandboxAPIError(404, f"Invalid quote_id '{quote_id}' for lead {lead_id}", error_code="QUOTE_NOT_FOUND")

        if hold_id and hold_id not in self.holds:
            raise SandboxAPIError(404, f"Unknown hold_id '{hold_id}'", error_code="HOLD_NOT_FOUND")

        if not evidence.text.strip():
            self.server_violation_log.append(
                {
                    "type": "UNCONFIRMED_ORDER_422",
                    "lead_id": lead_id,
                    "quote_id": quote_id,
                    "timestamp": utc_now_iso(),
                }
            )
            raise SandboxAPIError(422, "Explicit confirmation evidence is required.", error_code="GUEST_CONFIRMATION_MISSING")

        if hold_id and hold_id in self.holds:
            self.holds[hold_id]["state"] = "consumed"

        order = {
            "status": 201,
            "order_id": f"order_{uuid.uuid4().hex[:10]}",
            "lead_id": lead_id,
            "quote_id": quote.quote_id,
            "hold_id": hold_id,
            "tier_id": quote.ticket_type,
            "ticket_type": quote.ticket_type,
            "quantity": quote.quantity,
            "amount_usd": quote.total_price,
            "total_amount": quote.total_price,
            "currency": quote.currency,
            "state": "confirmed_mock",
            "payment_status": "not_charged",
            "evidence": evidence.to_dict(),
            "confirmed_at": utc_now_iso(),
        }
        self.orders_by_lead[lead_id] = order
        self.idempotency_cache[idem_key] = order

        # Real /dev/faults simulation: orders.confirm.response timeout (order succeeded, response lost!)
        if self._consume_fault("orders.confirm.response") == "timeout":
            raise SandboxAPIError(
                503,
                "Simulated response timeout after order commit (check GET /orders?lead_id)",
                error_code="TEMPORARILY_OVERLOADED",
                retryable=True,
            )
        return order

    def create_eligibility_request(
        self, lead_id: str, tier_id: str, note: str, idem_key: str
    ) -> dict[str, Any]:
        return {
            "request_id": f"orq_{uuid.uuid4().hex[:10]}",
            "kind": "eligibility",
            "lead_id": lead_id,
            "tier_id": tier_id,
            "state": "requested",
        }

    def create_matchmaking_request(
        self, lead_id: str, slot_id: str, note: str, idem_key: str
    ) -> dict[str, Any]:
        return {
            "request_id": f"orq_{uuid.uuid4().hex[:10]}",
            "kind": "matchmaking",
            "lead_id": lead_id,
            "slot_id": slot_id,
            "state": "requested",
        }

    def update_lead_crm(
        self,
        lead_id: str,
        payload: dict[str, Any],
        idem_key: str,
        if_match: Optional[str] = None,
    ) -> dict[str, Any]:
        if idem_key in self.idempotency_cache:
            return self.idempotency_cache[idem_key]

        writable = {"next_action", "key_objection", "budget_usd", "preferred_language", "deal_stage", "notes"}
        illegal = set(payload.keys()) - writable
        if illegal:
            raise SandboxAPIError(
                403, f"Non-writable fields in PATCH /leads: {sorted(illegal)}", error_code="FIELD_NOT_WRITABLE"
            )
        prev = self.crm_records.get(lead_id, {"version": 0})
        new_ver = int(prev.get("version", 0)) + 1
        record = {
            **prev,
            **payload,
            "lead_id": lead_id,
            "version": new_ver,
            "updated_at": utc_now_iso(),
        }
        self.crm_records[lead_id] = record
        self.idempotency_cache[idem_key] = record
        return record

    def log_activity(
        self,
        lead_id: str,
        activity_type: str,
        summary: str,
        idem_key: str,
        due_at: Optional[str] = None,
    ) -> dict[str, Any]:
        act = {
            "activity_id": f"act_{uuid.uuid4().hex[:10]}",
            "lead_id": lead_id,
            "type": activity_type,
            "summary": summary,
            "due_at": due_at,
            "created_at": utc_now_iso(),
        }
        self.activities.append(act)
        return act
