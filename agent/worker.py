from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import AgentConfig
from .db import StateStore
from .models import SandboxEvent
from .planner import SalesPlanner
from .sandbox_client import SandboxClient


@dataclass
class WorkerBatchReport:
    polled: int = 0
    processed: int = 0
    deduplicated: int = 0
    errors: int = 0
    kill_switch_stopped: bool = False
    actions: list[dict[str, Any]] = field(default_factory=list)


class EventWorker:
    """
    Event-driven worker loop (Sections 3, 6, 19):
    - Polls /events
    - Strictly deduplicates event_id in SQLite (Senaryo G6)
    - Isolates errors per lead so one channel/lead failure never halts the batch
    - Honors Kill Switch immediately
    """

    def __init__(
        self,
        config: AgentConfig,
        store: StateStore,
        sandbox: SandboxClient,
        planner: SalesPlanner,
    ) -> None:
        self.config = config
        self.store = store
        self.sandbox = sandbox
        self.planner = planner
        self.cursor: str = ""

    def process_event(self, event: SandboxEvent) -> tuple[bool, list[dict[str, Any]]]:
        """Process one event with strict deduplication. Returns (was_new, results)."""
        if self.config.is_kill_switch_active():
            return False, [{"action": "kill_switch_blocked", "event_id": event.event_id}]

        if not self.store.mark_event_processed(event.event_id, event.lead_id, event.event_type):
            return False, [{"action": "duplicate_event_ignored", "event_id": event.event_id}]

        results = self.planner.handle_event(event)
        return True, results

    def run_once(self) -> WorkerBatchReport:
        report = WorkerBatchReport()
        if self.config.is_kill_switch_active():
            report.kill_switch_stopped = True
            return report

        events, self.cursor = self.sandbox.poll_events(self.cursor)
        report.polled = len(events)

        for event in events:
            if self.config.is_kill_switch_active():
                report.kill_switch_stopped = True
                break
            try:
                was_new, actions = self.process_event(event)
                if was_new:
                    report.processed += 1
                else:
                    report.deduplicated += 1
                report.actions.extend(actions)
            except Exception as exc:  # noqa: BLE001 — isolated per-lead error boundary
                report.errors += 1
                report.actions.append(
                    {
                        "action": "worker_error_isolated",
                        "lead_id": event.lead_id,
                        "event_id": event.event_id,
                        "error": str(exc),
                    }
                )
        return report
