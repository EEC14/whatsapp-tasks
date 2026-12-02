import logging
from dataclasses import replace
from datetime import datetime, timezone

log = logging.getLogger("pipeline")


class Pipeline:
    def __init__(self, store, beeper, task_filter, drafter, ticktick, telegram):
        self.store = store
        self.beeper = beeper
        self.task_filter = task_filter
        self.drafter = drafter  # None = no drafts
        self.ticktick = ticktick
        self.telegram = telegram

    def run_once(self):
        summary = {"messages": 0, "tasks": 0, "agent_drafts": 0, "open_for_you": 0}
        scan_started = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
        messages = self.beeper.fetch_messages(since=self.store.get_metadata("beeper_last_sync"))
        new_open = []
        complete = True
        for msg in messages:
            self.store.save_message(msg)
            if self.store.message_processed(msg.id):
                continue
            try:
                found = self.task_filter.task_from(replace(msg, context=self.store.recent_messages(msg)))
            except Exception as exc:
                # Likely an outage: keep the checkpoint so the next run refetches what is left.
                log.error("Task check failed; remaining messages retry next run: %s", exc)
                complete = False
                break
            summary["messages"] += 1
            if found:
                title, details = found
                task_id, created = self.store.add_or_get_task(msg.id, title, details)
                if created:
                    summary["tasks"] += 1
                if self.store.get_task(task_id)["status"] == "new":
                    if self._process_task(task_id, title, details) == "draft_ready":
                        summary["agent_drafts"] += 1
                    else:
                        summary["open_for_you"] += 1
                        new_open.append((task_id, title))
                self._sync_ticktick_if_pending(task_id)
            # Set only after the task is persisted and routed.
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

    def _process_task(self, task_id, title, details):
        draft, reason = self._try_draft(title, details)
        if draft is None:
            self.store.update_task(task_id, route="human", status="open", verdict_reason=reason)
            return "open"
        self.store.update_task(task_id, route="agent", status="draft_ready", draft=draft, verdict_reason=reason)
        self._notify_draft(task_id, title, draft)
        return "draft_ready"

    def _try_draft(self, title, details):
        if self.drafter is None:
            return None, "drafts are off"
        try:
            draft = self.drafter.draft(title, details)
        except Exception as exc:
            return None, f"draft failed: {exc}"
        if not draft or not draft.strip():
            return None, "text alone cannot complete this"
        return draft.strip(), "awaiting your review"

    def _sync_ticktick_if_pending(self, task_id):
        task = self.store.get_task(task_id)
        if not task or task["ticktick_sync_state"] not in {"pending", "not_configured"}:
            return
        if not self.ticktick.enabled:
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
