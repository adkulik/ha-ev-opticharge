"""Helpers to drive the control core through a timeline."""

from custom_components.ev_opticharge.core import Memory, Readings, step


def at(now, currents=(3, 3, 3), limit=16, **readings):
    """Return a snapshot of a connected, idle car on a quiet house."""
    return Readings(now=now, currents=currents, limit=limit, **readings)


def run(settings, timeline, memory=None):
    """Drive step through the readings; return the decisions and last memory."""
    memory = memory or Memory()
    decisions = []
    for readings in timeline:
        decision, memory = step(settings, readings, memory)
        decisions.append(decision)
    return decisions, memory


def limits(decisions):
    return [decision.set_limit for decision in decisions]


def events(decisions):
    return [decision.events for decision in decisions]
