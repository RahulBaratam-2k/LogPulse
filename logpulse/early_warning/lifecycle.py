"""Per-VM lifecycle extraction: how long each instance took to spawn.

Every VM in the OpenStack logs follows the same ~25-line lifecycle
(claim -> create image -> started -> paused -> resumed -> spawned -> ...).
nova-compute logs "Took N seconds to spawn the instance on the hypervisor",
and the labelled anomalies in loghub are exactly the VMs where N is too large.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Optional

from logpulse.schemas import ParsedLog

SPAWN_RE = re.compile(r"Took ([\d.]+) seconds to spawn the instance")
BUILD_RE = re.compile(r"Took ([\d.]+) seconds to build instance")

# Lifecycle steps worth showing as evidence, in order.
KEY_STEPS = [
    re.compile(r"Claim successful|Attempting claim"),
    re.compile(r"Creating image"),
    re.compile(r"VM Started \(Lifecycle Event\)"),
    SPAWN_RE,
    re.compile(r"Instance spawned successfully"),
]


@dataclass
class Spawn:
    """One VM from its first log line to the line reporting its spawn time."""

    instance_id: str
    start: datetime                 # first log line mentioning the instance (the resource claim)
    end: datetime                   # the "Took N seconds to spawn" line
    spawn_s: float                  # N, as reported by nova-compute
    build_s: Optional[float]
    source_file: Optional[str]
    dataset_split: Optional[str]
    records: list[ParsedLog] = field(default_factory=list)

    @property
    def elapsed_s(self) -> float:
        """Wall-clock seconds from the first line to the spawn line."""
        return (self.end - self.start).total_seconds()

    def key_lines(self, limit: int = 5) -> list[ParsedLog]:
        """The claim, image, start and spawn lines: a compact evidence trail."""
        picked: list[ParsedLog] = []
        for step in KEY_STEPS:
            hit = next((r for r in self.records if step.search(r.message) and r not in picked), None)
            if hit is not None:
                picked.append(hit)
        if not picked:
            picked = self.records[:limit]
        return sorted(picked, key=lambda r: r.timestamp)[:limit]


def extract_spawns(records: Iterable[ParsedLog]) -> list[Spawn]:
    """Group records by instance_id and return every instance that reported a spawn time."""
    by_instance: dict[str, list[ParsedLog]] = defaultdict(list)
    for r in records:
        if r.instance_id:
            by_instance[r.instance_id].append(r)

    spawns: list[Spawn] = []
    for instance_id, recs in by_instance.items():
        recs.sort(key=lambda r: r.timestamp)
        spawn_line = next((r for r in recs if SPAWN_RE.search(r.message)), None)
        if spawn_line is None:
            continue
        build_line = next((r for r in recs if BUILD_RE.search(r.message)), None)
        upto = [r for r in recs if r.timestamp <= spawn_line.timestamp]
        spawns.append(
            Spawn(
                instance_id=instance_id,
                start=recs[0].timestamp,
                end=spawn_line.timestamp,
                spawn_s=float(SPAWN_RE.search(spawn_line.message).group(1)),
                build_s=float(BUILD_RE.search(build_line.message).group(1)) if build_line else None,
                source_file=spawn_line.source_file,
                dataset_split=spawn_line.dataset_split,
                records=upto,
            )
        )
    spawns.sort(key=lambda s: s.start)
    return spawns
