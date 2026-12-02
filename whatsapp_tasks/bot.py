import logging
import time

log = logging.getLogger("bot")

HELP = (
    "Commands:\n"
    "/tasks - open tasks and drafts awaiting review\n"
    "/all - full task list with statuses\n"
    "/task <id> - show one task with its draft\n"
    "/approve <id> - accept an agent draft (done in TickTick)\n"
    "/reject <id> - discard an agent draft, the task becomes yours\n"
    "/done <id> - mark a task as done (done in TickTick)\n"
    "/help - this list"
)


class CommandHandler:
    def __init__(self, store, ticktick, allowed_chat_id):
        self.store = store
        self.ticktick = ticktick
        self.allowed_chat_id = str(allowed_chat_id)

    def handle(self, chat_id, text):
        if str(chat_id) != self.allowed_chat_id:
            return None  # ignore anyone except you
        head, _, arg = text.strip().partition(" ")
        cmd = head.lower().split("@")[0]
        arg = arg.strip()
        if cmd in ("/start", "/help"):
            return HELP
        if cmd in ("/tasks", "/list"):
            return self._list(["new", "open", "draft_ready"])
        if cmd == "/all":
            return self._list(["new", "open", "draft_ready", "done"])
        if cmd == "/task":
            return self._show(arg)
        if cmd == "/approve":
            return self._approve(arg)
        if cmd == "/reject":
            return self._reject(arg)
        if cmd == "/done":
            return self._done(arg)
        return "Unknown command. Send /help for the list."

    def _get(self, arg):
        try:
            task_id = int(arg)
        except ValueError:
            return None, "Give a numeric task id, e.g. /approve 3."
        task = self.store.get_task(task_id)
        if task is None:
            return None, f"No task #{task_id}."
        return task, None

    def _list(self, statuses):
        tasks = self.store.list_tasks(statuses)
        if not tasks:
            return "No tasks."
        return "\n".join(f"#{t['id']} [{t['status']}] {t['title'][:80]}" for t in tasks)

    def _show(self, arg):
        task, err = self._get(arg)
        if err:
            return err
        lines = [f"#{task['id']} [{task['status']}] {task['title']}", f"Route: {task['route']}",
                 f"Reason: {task['verdict_reason']}",
                 f"TickTick sync: {task['ticktick_sync_state']}"]
        if task["draft"]:
            lines += ["", "Draft:", task["draft"]]
        return "\n".join(lines)

    def _approve(self, arg):
        task, err = self._get(arg)
        if err:
            return err
        if task["status"] != "draft_ready":
            return f"Task #{task['id']} has no draft awaiting review (status: {task['status']})."
        self.store.update_task(task["id"], status="done")
        return f"Task #{task['id']} approved and done." + self._complete_remote(task)

    def _reject(self, arg):
        task, err = self._get(arg)
        if err:
            return err
        if task["status"] != "draft_ready":
            return f"Task #{task['id']} has no draft awaiting review (status: {task['status']})."
        self.store.update_task(task["id"], status="open", route="human", draft=None,
                               verdict_reason="draft rejected by user")
        return f"Draft for task #{task['id']} discarded. The task is yours now."

    def _done(self, arg):
        task, err = self._get(arg)
        if err:
            return err
        if task["status"] == "done":
            return f"Task #{task['id']} is already done."
        if task["status"] == "new":
            self.store.update_task(task["id"], status="open", route="human")
            task = self.store.get_task(task["id"])
        self.store.update_task(task["id"], status="done")
        return f"Task #{task['id']} marked done." + self._complete_remote(task)

    def _complete_remote(self, task):
        if not task["ticktick_id"]:
            return ""
        try:
            self.ticktick.complete_task(task["ticktick_id"])
            self.store.update_task(task["id"], ticktick_sync_state="synced")
            return ""
        except Exception as exc:
            log.warning("TickTick completion failed: %s", exc)
            try:
                self.store.update_task(task["id"], ticktick_sync_state="failed")
            except Exception:
                pass
            return " (TickTick could not be updated.)"


def run_bot(telegram, handler):
    saved_offset = handler.store.get_metadata("telegram_update_offset")
    offset = int(saved_offset) if saved_offset is not None else None
    while True:
        try:
            updates = telegram.get_updates(offset)
        except Exception as exc:
            log.warning("getUpdates failed: %s", exc)
            time.sleep(5)
            continue
        for update in updates:
            next_offset = update["update_id"] + 1
            try:
                msg = update.get("message") or {}
                text = msg.get("text")
                if text:
                    reply = handler.handle(msg.get("chat", {}).get("id"), text)
                    if reply:
                        try:
                            telegram.send(reply)
                        except Exception as exc:
                            log.warning("Telegram reply failed: %s", exc)
                # Persist even non-text updates, otherwise getUpdates will replay them forever.
                handler.store.set_metadata("telegram_update_offset", str(next_offset))
                offset = next_offset
            except Exception:
                log.exception("Failed to process Telegram update %s; will retry", update.get("update_id"))
                break
