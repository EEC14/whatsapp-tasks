"""Feasibility and correctness checks around the draft writer.

Your adapter object must provide:
  assess_feasibility(title, details) -> Feasibility   (can an AI agent do this?)
  check_correctness(title, draft, details) -> Correctness   (is the agent's draft correct?)

Load it with VERIFIER_ADAPTER="module:factory". DraftOnlyAdapter skips model checks;
with no adapter, every task is routed to you.
"""
import importlib
import logging
from dataclasses import dataclass

log = logging.getLogger("verifier")


@dataclass(frozen=True)
class Feasibility:
    can_agent: bool
    confidence: float
    reason: str


@dataclass(frozen=True)
class Correctness:
    correct: bool
    confidence: float
    reason: str


class HumanOnlyAdapter:
    def assess_feasibility(self, title, details):
        return Feasibility(False, 0.0, "no AI verifier configured")

    def check_correctness(self, title, draft, details=None):
        return Correctness(False, 0.0, "no AI verifier configured")


class DraftOnlyAdapter:
    """No model checks: the worker may decline to draft, and you review every draft in Telegram."""

    def assess_feasibility(self, title, details):
        return Feasibility(True, 1.0, "left to the draft writer")

    def check_correctness(self, title, draft, details=None):
        return Correctness(True, 1.0, "not model-checked; awaiting your review")


def load_object(spec: str, default_factory):
    """Loads 'module:factory' and calls it. Empty spec returns default_factory()."""
    if not spec:
        log.warning("No adapter configured; using default")
        return default_factory()
    module_name, _, attr = spec.partition(":")
    module = importlib.import_module(module_name)
    return getattr(module, attr or "adapter")()


def load_verifier(spec: str):
    return load_object(spec, HumanOnlyAdapter)
