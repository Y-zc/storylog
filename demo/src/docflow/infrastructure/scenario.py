"""Fault injection for the fake dependencies, written into the document itself.

A document whose first line is ``#scenario: flaky=2 lost_ack`` makes the OCR service
fail twice before it answers, and the queue deliver its job once more after it was
done. Tests and the traffic generator pick a scenario per document, so every run of
the demo meets the same failures in the same places.
"""

from __future__ import annotations

from dataclasses import dataclass

PREFIX = b"#scenario:"


@dataclass(frozen=True, slots=True)
class Scenario:
    """What goes wrong for one document. The default: nothing."""

    flaky: int = 0  # the OCR service resets the connection this many times
    slow: int = 0  # the first attempts take longer than the deadline
    unreadable: bool = False  # the OCR service cannot read it at all
    lost_ack: bool = False  # the queue delivers the job again after it was done

    @classmethod
    def of(cls, body: bytes) -> Scenario:
        first = body.split(b"\n", 1)[0]
        if not first.startswith(PREFIX):
            return cls()
        values: dict[str, str] = {}
        for word in first.removeprefix(PREFIX).decode().split():
            key, _, value = word.partition("=")
            values[key] = value
        return cls(
            flaky=int(values.get("flaky") or 0),
            slow=int(values.get("slow") or 0),
            unreadable="unreadable" in values,
            lost_ack="lost_ack" in values,
        )

    def marker(self) -> bytes:
        """The first line that asks for this scenario."""
        words = [f"flaky={self.flaky}"] if self.flaky else []
        words += [f"slow={self.slow}"] if self.slow else []
        words += ["unreadable"] if self.unreadable else []
        words += ["lost_ack"] if self.lost_ack else []
        return PREFIX + " ".join(words).encode() + b"\n"
