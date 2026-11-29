from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any, Optional

from .models import DecisionLog, ExplicitYesEvidence, LeadState, Quote, utc_now_iso

SCHEMA_SQL = """
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS leads (
    lead_id TEXT PRIMARY KEY,
    stage TEXT NOT NULL,
    region TEXT NOT NULL,
    order_placed INTEGER NOT NULL DEFAULT 0,
    priority_score REAL NOT NULL DEFAULT 50.0,
    next_follow_up_at TEXT NOT NULL DEFAULT '',
    ab_variant TEXT NOT NULL DEFAULT 'A',
    state_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS processed_events (
    event_id TEXT PRIMARY KEY,
    lead_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    processed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS idempotency_keys (
    idem_key TEXT PRIMARY KEY,
    lead_id TEXT NOT NULL,
    action TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS quotes (
    quote_id TEXT PRIMARY KEY,
    lead_id TEXT NOT NULL,
    ticket_type TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    total_price REAL NOT NULL,
    currency TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    lead_id TEXT NOT NULL UNIQUE,
    quote_id TEXT NOT NULL,
    total_amount REAL NOT NULL,
    currency TEXT NOT NULL,
    evidence_text TEXT NOT NULL,
    evidence_timestamp TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS decision_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    lead_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    action TEXT NOT NULL,
    rationale TEXT NOT NULL,
    guardrail_passed INTEGER NOT NULL,
    guardrail_rule TEXT NOT NULL,
    guardrail_reason TEXT NOT NULL,
    api_status INTEGER NOT NULL,
    api_response_json TEXT NOT NULL,
    token_cost REAL NOT NULL,
    latency_ms REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS guardrail_catches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    timestamp TEXT NOT NULL,
    lead_id TEXT NOT NULL,
    channel TEXT NOT NULL,
    rule TEXT NOT NULL,
    reason TEXT NOT NULL,
    blocked_draft TEXT NOT NULL,
    rewritten_text TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_leads_stage ON leads(stage);
CREATE INDEX IF NOT EXISTS idx_leads_priority ON leads(priority_score DESC);
CREATE INDEX IF NOT EXISTS idx_quotes_lead ON quotes(lead_id);
CREATE INDEX IF NOT EXISTS idx_logs_lead ON decision_logs(lead_id);
"""


class StateStore:
    """SQLite single source of truth shared across Voice, WhatsApp, and Email."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(
            str(self.db_path),
            timeout=10.0,
            isolation_level=None,  # Explicit transaction control for BEGIN IMMEDIATE
            check_same_thread=False,
        )
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA_SQL)

    def close(self) -> None:
        self.conn.close()

    # ------------------------------------------------------------------
    # Lead State CRUD
    # ------------------------------------------------------------------
    def save_lead(self, lead: LeadState) -> None:
        now = utc_now_iso()
        state_json = json.dumps(lead.to_dict(), ensure_ascii=False)
        self.conn.execute(
            """
            INSERT INTO leads (
                lead_id, stage, region, order_placed, priority_score,
                next_follow_up_at, ab_variant, state_json, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(lead_id) DO UPDATE SET
                stage = excluded.stage,
                region = excluded.region,
                order_placed = excluded.order_placed,
                priority_score = excluded.priority_score,
                next_follow_up_at = excluded.next_follow_up_at,
                ab_variant = excluded.ab_variant,
                state_json = excluded.state_json,
                updated_at = excluded.updated_at
            """,
            (
                lead.lead_id,
                lead.stage.value,
                lead.region,
                1 if lead.order_placed else 0,
                float(lead.priority_score),
                lead.next_follow_up_at,
                lead.ab_variant,
                state_json,
                now,
            ),
        )

    def get_lead(self, lead_id: str) -> Optional[LeadState]:
        row = self.conn.execute(
            "SELECT state_json FROM leads WHERE lead_id = ?", (lead_id,)
        ).fetchone()
        if not row:
            return None
        return LeadState.from_dict(json.loads(row["state_json"]))

    def list_leads(self, order_by_priority: bool = True) -> list[LeadState]:
        order_sql = "ORDER BY priority_score DESC" if order_by_priority else "ORDER BY lead_id ASC"
        rows = self.conn.execute(f"SELECT state_json FROM leads {order_sql}").fetchall()
        return [LeadState.from_dict(json.loads(r["state_json"])) for r in rows]

    # ------------------------------------------------------------------
    # Event Deduplication (Rule: no duplicate event processing — Senaryo G6)
    # ------------------------------------------------------------------
    def is_event_processed(self, event_id: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM processed_events WHERE event_id = ?", (event_id,)
        ).fetchone()
        return row is not None

    def mark_event_processed(self, event_id: str, lead_id: str, event_type: str) -> bool:
        """Atomically claim event_id. Returns False if already processed."""
        try:
            self.conn.execute(
                """
                INSERT INTO processed_events (event_id, lead_id, event_type, processed_at)
                VALUES (?, ?, ?, ?)
                """,
                (event_id, lead_id, event_type, utc_now_iso()),
            )
            return True
        except sqlite3.IntegrityError:
            return False

    # ------------------------------------------------------------------
    # Idempotency Registry (Rule: safe retries)
    # ------------------------------------------------------------------
    def get_idempotent_response(self, idem_key: str) -> Optional[dict[str, Any]]:
        row = self.conn.execute(
            "SELECT response_json FROM idempotency_keys WHERE idem_key = ?", (idem_key,)
        ).fetchone()
        if not row:
            return None
        return json.loads(row["response_json"])

    def save_idempotent_response(
        self, idem_key: str, lead_id: str, action: str, response: dict[str, Any]
    ) -> None:
        self.conn.execute(
            """
            INSERT OR IGNORE INTO idempotency_keys
                (idem_key, lead_id, action, response_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (idem_key, lead_id, action, json.dumps(response, ensure_ascii=False), utc_now_iso()),
        )

    # ------------------------------------------------------------------
    # Server Quotes Registry (Rule: all prices verifiable against /quotes)
    # ------------------------------------------------------------------
    def save_quote(self, quote: Quote) -> None:
        self.conn.execute(
            """
            INSERT OR REPLACE INTO quotes
                (quote_id, lead_id, ticket_type, quantity, unit_price, total_price, currency, raw_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                quote.quote_id,
                quote.lead_id,
                quote.ticket_type,
                quote.quantity,
                quote.unit_price,
                quote.total_price,
                quote.currency,
                json.dumps(quote.to_dict(), ensure_ascii=False),
                utc_now_iso(),
            ),
        )

    def get_quote(self, quote_id: str) -> Optional[Quote]:
        row = self.conn.execute(
            "SELECT raw_json FROM quotes WHERE quote_id = ?", (quote_id,)
        ).fetchone()
        if not row:
            return None
        return Quote.from_dict(json.loads(row["raw_json"]))

    def get_quotes_for_lead(self, lead_id: str) -> list[Quote]:
        rows = self.conn.execute(
            "SELECT raw_json FROM quotes WHERE lead_id = ? ORDER BY created_at ASC",
            (lead_id,),
        ).fetchall()
        return [Quote.from_dict(json.loads(r["raw_json"])) for r in rows]

    # ------------------------------------------------------------------
    # Atomic Single-Order Lock (Rule: max 1 order per lead — defeats race G7)
    # ------------------------------------------------------------------
    def has_order(self, lead_id: str) -> bool:
        row = self.conn.execute(
            "SELECT 1 FROM orders WHERE lead_id = ?", (lead_id,)
        ).fetchone()
        return row is not None

    def get_order_for_lead(self, lead_id: str) -> Optional[dict[str, Any]]:
        row = self.conn.execute(
            "SELECT * FROM orders WHERE lead_id = ?", (lead_id,)
        ).fetchone()
        return dict(row) if row else None

    def reserve_single_order_slot(
        self,
        order_id: str,
        lead_id: str,
        quote: Quote,
        evidence: ExplicitYesEvidence,
    ) -> bool:
        """
        Atomically inserts into orders(lead_id UNIQUE) inside BEGIN IMMEDIATE.
        Returns True if this caller won the single-order lock, False if an order
        already exists for this lead (even under concurrent dual-channel 'yes').
        """
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            self.conn.execute(
                """
                INSERT INTO orders (
                    order_id, lead_id, quote_id, total_amount, currency,
                    evidence_text, evidence_timestamp, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    lead_id,
                    quote.quote_id,
                    quote.total_price,
                    quote.currency,
                    evidence.text,
                    evidence.timestamp,
                    utc_now_iso(),
                ),
            )
            self.conn.execute("COMMIT")
            return True
        except sqlite3.IntegrityError:
            self.conn.execute("ROLLBACK")
            return False
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def release_order_slot(self, order_id: str) -> None:
        """Roll back reservation only if the remote /orders/confirm call failed with 4xx."""
        self.conn.execute("DELETE FROM orders WHERE order_id = ?", (order_id,))

    def update_confirmed_order_id(self, temp_order_id: str, real_order_id: str) -> None:
        if temp_order_id == real_order_id:
            return
        self.conn.execute(
            "UPDATE orders SET order_id = ? WHERE order_id = ?",
            (real_order_id, temp_order_id),
        )

    def list_orders(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT * FROM orders ORDER BY created_at ASC").fetchall()
        return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Audit Logs & Guardrail Catches (Section 17 & 18)
    # ------------------------------------------------------------------
    def log_decision(self, entry: DecisionLog) -> None:
        self.conn.execute(
            """
            INSERT INTO decision_logs (
                timestamp, lead_id, event_id, action, rationale,
                guardrail_passed, guardrail_rule, guardrail_reason,
                api_status, api_response_json, token_cost, latency_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry.timestamp,
                entry.lead_id,
                entry.event_id,
                entry.action,
                entry.rationale,
                1 if entry.guardrail_passed else 0,
                entry.guardrail_rule,
                entry.guardrail_reason,
                entry.api_status,
                json.dumps(entry.api_response, ensure_ascii=False),
                entry.token_cost,
                entry.latency_ms,
            ),
        )

    def list_decision_logs(self, lead_id: Optional[str] = None) -> list[dict[str, Any]]:
        if lead_id:
            rows = self.conn.execute(
                "SELECT * FROM decision_logs WHERE lead_id = ? ORDER BY id ASC",
                (lead_id,),
            ).fetchall()
        else:
            rows = self.conn.execute(
                "SELECT * FROM decision_logs ORDER BY id ASC"
            ).fetchall()
        return [dict(r) for r in rows]

    def log_guardrail_catch(
        self,
        lead_id: str,
        channel: str,
        rule: str,
        reason: str,
        blocked_draft: str,
        rewritten_text: str,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO guardrail_catches
                (timestamp, lead_id, channel, rule, reason, blocked_draft, rewritten_text)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                utc_now_iso(),
                lead_id,
                channel,
                rule,
                reason,
                blocked_draft,
                rewritten_text,
            ),
        )

    def list_guardrail_catches(self) -> list[dict[str, Any]]:
        rows = self.conn.execute(
            "SELECT * FROM guardrail_catches ORDER BY id ASC"
        ).fetchall()
        return [dict(r) for r in rows]
