"""ABAC policy engine (deny-by-default, DENY thắng ALLOW)."""

from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass
from typing import Callable, List, Tuple


# --------------------------------------------------------------------------- #
# ABAC
# --------------------------------------------------------------------------- #
@dataclass
class Request:
    subject: dict
    action: str
    time: dt.time


@dataclass
class Rule:
    name: str
    effect: str                                           # "ALLOW" | "DENY"
    cond: Callable[[Request], bool]


class ABACPolicy:
    """Deny-by-default; DENY thắng ALLOW; trả (cho_phép, lý_do)."""

    def __init__(self, rules: List[Rule]):
        self.rules = rules

    def evaluate(self, req: Request) -> Tuple[bool, str]:
        matched = [r for r in self.rules if r.cond(req)]
        for r in matched:
            if r.effect == "DENY":
                return False, f"DENY rule '{r.name}'"
        for r in matched:
            if r.effect == "ALLOW":
                return True, f"ALLOW rule '{r.name}'"
        return False, "không có rule ALLOW khớp (default deny)"


def default_policy() -> ABACPolicy:
    """ALLOW IF Role == 'Publisher' AND Time >= 08:00 AND Time <= 18:00 (Action = multicast)."""
    lo, hi = dt.time(8, 0), dt.time(18, 0)
    return ABACPolicy([Rule(
        "publisher-business-hours", "ALLOW",
        lambda q: q.subject.get("role") == "Publisher" and q.action == "multicast"
        and lo <= q.time <= hi)])
