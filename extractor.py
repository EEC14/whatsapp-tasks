import re
from dataclasses import dataclass

ACTION_HINTS = re.compile(
    r"\b(please|can you|could you|would you|need to|needs to|remind me|don'?t forget|send|book|"
    r"schedule|prepare|call|submit|upload|review|pay|buy|update|fix|write|create|finish|check|"
    r"reply|confirm|organi[sz]e|share)\b",
    re.IGNORECASE,
)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")


@dataclass(frozen=True)
class TaskCandidate:
    title: str
    details: str


def extract_tasks(text: str):
    """Heuristic extraction: each sentence containing an action cue becomes a task candidate.
    Replace with an LLM extractor if you need higher precision."""
    candidates, seen = [], set()
    for sentence in SENTENCE_SPLIT.split(text):
        sentence = sentence.strip(" -*\u2022\t")
        if len(sentence) < 4 or not ACTION_HINTS.search(sentence):
            continue
        title = sentence[:200]
        if title.lower() in seen:
            continue
        seen.add(title.lower())
        candidates.append(TaskCandidate(title=title, details=text[:1000]))
    return candidates
