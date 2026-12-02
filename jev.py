"""Decides with Jev (TypeSafe AI) whether a WhatsApp message should become a task.

Enable in .env:  TYPESAFE_API_KEY=...  EXTRACTOR_ADAPTER=jev:extractor
Docs: https://docs.typesafe.ai/api

Jev returns probabilities, not text, so the task title is the cleaned message itself.
Any API problem raises; the pipeline then keeps the message for the next run.
"""
import html
import logging
import math
import os
import re

import requests

from extractor import TaskCandidate

log = logging.getLogger("jev")

URL = "https://api.typesafe.ai/v1/systemone"
TITLE_LENGTH = 120

# Atomic yes/no questions; combined in task_probability().
QUESTIONS = {
    "asks_for_action": {
        "type": "noul",
        "instructions": "Does `message` itself ask the person receiving it to do something concrete?",
        "criteria": {
            "true": "A request or reminder, in any language, for the recipient to do, send, make, change, "
                    "answer, pay, order, book or check something, including polite or hypothetical phrasing "
                    "such as 'would you be able to'",
            "false": "Small talk, opinions, news, acknowledgements, status updates, or something the sender "
                     "or someone else will do",
        },
    },
    "still_to_do_later": {
        "type": "noul",
        "instructions": "Would what `message` asks for make sense as an item on the recipient's to-do list?",
        "criteria": {
            "true": "A piece of work, an errand or a reply that stays outstanding until it is done",
            "false": "Nothing is asked, or it is only live coordination such as whether to call or meet now",
        },
    },
    "clear_request": {
        "type": "noul",
        "instructions": "Using `earlier_messages` as background, does `message` itself make a specific request "
                        "that is clear enough to act on?",
        "criteria": {
            "true": "It asks for a specific thing, including a new or alternative change to something the earlier "
                    "messages identify, such as 'or make it shorter?'. The action is named, even if the item is "
                    "only called 'the document' or 'the slides' because the recipient knows which one",
            "false": "A reaction, a vague remark, or only a reason or extra detail about a request already made in "
                     "an earlier message",
        },
    },
    "mass_message": {
        "type": "noul",
        "instructions": "Is `message` a mass message rather than one written for this recipient or small group?",
        "criteria": {
            "true": "An ad, newsletter, event promotion, survey, forwarded appeal, call for volunteers, or an "
                    "automatic system notice",
            "false": "A personal message, or a specific request in a conversation",
        },
    },
}


def clean_text(text):
    text = re.sub(r"(?i)<br\s*/?>|</p>", "\n", text)
    text = re.sub(r"<[^<>]+>", "", text)
    return html.unescape(text).strip()


def context_lines(msg):
    cleaned = ((sender, clean_text(text)[:500]) for sender, text in msg.context)
    return [(sender, text) for sender, text in cleaned if text]


def task_title(text):
    line = " ".join(text.split())
    return line if len(line) <= TITLE_LENGTH else line[:TITLE_LENGTH - 3] + "..."


def task_probability(answers):
    """The weakest condition decides."""
    values = {}
    for name in QUESTIONS:
        value = answers[name]["noul"]
        if isinstance(value, bool) or not isinstance(value, (int, float)) \
                or not math.isfinite(value) or not 0 <= value <= 1:
            raise ValueError(f"Jev returned an invalid probability for {name}")
        values[name] = value
    return min(values["asks_for_action"], values["still_to_do_later"],
               values["clear_request"], 1 - values["mass_message"])


class JevExtractor:
    def __init__(self, api_key, model="jev-latest", threshold=0.5, session=None, timeout=15):
        if not math.isfinite(threshold) or not 0 <= threshold <= 1:
            raise ValueError("JEV_TASK_THRESHOLD must be a number in [0, 1]")
        self.api_key = api_key
        self.model = model
        self.threshold = threshold
        self.session = session or requests.Session()
        self.timeout = timeout

    def probability(self, msg, text):
        if not self.api_key:
            raise RuntimeError("TYPESAFE_API_KEY is not set")
        resp = self.session.post(
            URL,
            headers={"Authorization": f"Bearer {self.api_key}"},
            json={
                "model": self.model,
                "state": {
                    "chat_type": msg.chat_type or "unknown",
                    "earlier_messages": [{"sender": s, "text": t} for s, t in context_lines(msg)],
                    "sender": msg.sender,
                    "message": text,
                },
                "questions": QUESTIONS,
            },
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return task_probability(resp.json()["answers"])

    def __call__(self, msg):
        text = clean_text(msg.text)
        if not text:
            return []
        probability = self.probability(msg, text)
        log.info("message %s: task probability %.2f", msg.id, probability)
        if probability < self.threshold:
            return []
        details = text
        earlier = context_lines(msg)
        if earlier:
            details += "\n\nEarlier in this chat (background only):\n" + "\n".join(f"{s}: {t}" for s, t in earlier)
        return [TaskCandidate(title=task_title(text), details=details)]


def extractor():
    return JevExtractor(
        os.getenv("TYPESAFE_API_KEY", ""),
        model=os.getenv("JEV_MODEL", "jev-latest"),
        threshold=float(os.getenv("JEV_TASK_THRESHOLD", "0.5")),
    )
