import logging
import math
from dataclasses import replace
from datetime import datetime, timezone

from extractor import extract_tasks

log = logging.getLogger("pipeline")


def _confidence_ok(value, threshold):
    return isinstance(value, (int, float)) and math.isfinite(value) and threshold <= value <= 1.0


def extract_from_message(msg):
    return extract_tasks(msg.text)


class Pipeline:
    def __init__(self, store, beeper, verifier, worker, ticktick, telegram, threshold=0.8, extractor=None):
        if not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0 <= threshold <= 1:
            raise ValueError("agent confidence threshold must be a finite number in [0, 1]")
        self.store = store
        self.beeper = beeper
        self.verifier = verifier
        self.worker = worker
        self.ticktick = ticktick
        self.telegram = telegram
        self.threshold = threshold
        self.extractor = extractor or extract_from_message

    def run_once(self):
        summary = {"messages": 0, "tasks": 0, "agent_drafts": 0, "open_for_you": 0}
        scan_started = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        messages = self.beeper.fetch_messages(since=self.store.get_metadata("beeper_last_sync"), limit=20)
        new_open = []
        complete = True
        for msg in messages:
            self.store.save_message(msg)
            if self.store.message_processed(msg.id):
                continue
            try:
                candidates = self.extractor(replace(msg, context=self.store.recent_messages(msg)))
            except Exception as exc:
                # Likely an outage: keep the checkpoint so the next run refetches what is left.
                log.error("Task extraction failed; remaining messages retry next run: %s", exc)
                complete = False
                break
            summary["messages"] += 1
            for cand in candidates:
                task_id, created = self.store.add_or_get_task(msg.id, cand.title, cand.details)
                if created:
                    summary["tasks"] += 1
                task = self.store.get_task(task_id)
                if task["status"] == "new":
                    outcome = self.process_task(task_id, cand.title, cand.details)
                    key = "agent_drafts" if outcome == "draft_ready" else "open_for_you"
                    summary[key] += 1
                    if outcome == "open":
                        new_open.append((task_id, cand.title))
                self._sync_ticktick_if_pending(task_id)
            # Set only after all candidates for the message are persisted/routed.
            self.store.mark_message_processed(msg.id)

        # A process killed during a remote create leaves an ambiguous outcome.
        # Never retry automatically: that could duplicate a task in TickTick.
        for task in self.store.list_all():
            if task["ticktick_sync_state"] == "syncing":
                self.store.update_task(task["id"], ticktick_sync_state="unknown")
                log.warning("Recovered interrupted TickTick sync for task %s as unknown", task["id"])
            elif task["status"] != "new" and task["ticktick_sync_state"] in {"pending", "not_configured"}:
                self._sync_ticktick_if_pending(task["id"])
        if complete:
            self.store.set_metadata("beeper_last_sync", scan_started)
        self._notify_open(new_open)
        return summary

    def process_task(self, task_id, title, details):
        draft, reason = self._try_agent(title, details)
        if draft is not None:
            self.store.update_task(task_id, route="agent", status="draft_ready",
                                   draft=draft, verdict_reason=reason)
            self._notify_draft(task_id, title, draft)
            return "draft_ready"
        self.store.update_task(task_id, route="human", status="open", verdict_reason=reason)
        return "open"

    def _try_agent(self, title, details):
        """Returns a verified draft or routes conservatively to the human."""
        try:
            feas = self.verifier.assess_feasibility(title, details)
        except Exception as exc:
            return None, f"feasibility check failed: {exc}"
        if feas.can_agent is not True or not _confidence_ok(feas.confidence, self.threshold):
            return None, f"not agent-doable or confidence invalid/low: {feas.reason}"
        try:
            draft = self.worker.draft(title, details)
        except Exception as exc:
            return None, f"worker failed: {exc}"
        if not isinstance(draft, str) or not draft.strip():
            return None, "worker produced no output"
        try:
            check = self.verifier.check_correctness(title, draft, details)
        except Exception as exc:
            return None, f"correctness check failed: {exc}"
        if check.correct is not True or not _confidence_ok(check.confidence, self.threshold):
            return None, f"draft rejected or confidence invalid/low: {check.reason}"
        return draft.strip(), check.reason

    def _sync_ticktick_if_pending(self, task_id):
        task = self.store.get_task(task_id)
        if not task or task["ticktick_sync_state"] not in {"pending", "not_configured"}:
            return
        if not getattr(self.ticktick, "enabled", True):
            self.store.mark_ticktick_not_configured(task_id)
            return

        # Atomic claim prevents concurrent runs from both creating the same remote task.
        # If the process dies mid-request, the next run will not blindly retry it.
        if not self.store.claim_ticktick_sync(task_id):
            return
        try:
            tt_id = self.ticktick.create_task(
                task["title"], content=f"Source: WhatsApp\n\n{task['details'] or ''}"
            )
            if tt_id:
                self.store.update_task(task_id, ticktick_id=str(tt_id), ticktick_sync_state="synced")
                # The local task may have been completed while the create request was in flight.
                latest = self.store.get_task(task_id)
                if latest and latest["status"] == "done":
                    self.ticktick.complete_task(str(tt_id))
                    self.store.update_task(task_id, ticktick_sync_state="synced")
            else:
                self.store.update_task(task_id, ticktick_sync_state="unknown")
                log.warning("TickTick accepted task %s without returning an id; reconcile manually", task_id)
        except Exception as exc:
            response = getattr(exc, "response", None)
            code = getattr(response, "status_code", None)
            state = "failed" if isinstance(code, int) and 400 <= code < 500 else "unknown"
            self.store.update_task(task_id, ticktick_sync_state=state)
            log.warning("TickTick sync for task %s ended in %s state: %s", task_id, state, exc)

    def _notify_open(self, tasks):
        """One message per run listing tasks newly routed to you."""
        if not tasks:
            return
        lines = [f"{len(tasks)} new task(s) for you:"]
        for task_id, title in tasks:
            short = title if len(title) <= 120 else title[:117] + "..."
            lines.append(f"#{task_id} {short}")
        lines.append("\nReply /done <id> when finished, or /tasks for the full list.")
        try:
            self.telegram.send("\n".join(lines))
        except Exception as exc:
            log.warning("Telegram notification for new tasks failed: %s", exc)

    def _notify_draft(self, task_id, title, draft):
        text = (
            f"Agent draft ready for task #{task_id}\n{title}\n\nDraft:\n{draft}\n\n"
            f"Reply /approve {task_id} to accept or /reject {task_id} to take it back."
        )
        try:
            self.telegram.send(text)
        except Exception as exc:
            log.warning("Telegram notification failed for task %s: %s", task_id, exc)
