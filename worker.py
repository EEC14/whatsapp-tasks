"""Agent worker: produces a draft answer or deliverable for a task.

Plug in an LLM-backed class with draft(title, details) -> str | None.
The default returns None, so every task goes to you.
"""


class NoWorker:
    def draft(self, title, details):
        return None
