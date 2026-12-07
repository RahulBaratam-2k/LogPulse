"""Shared data contracts for LogPulse (Day 1).

Every module reads and writes these shapes:

    1B parser      raw OpenStack logs  -> ParsedLog        (data/processed/parsed_logs.jsonl)
    1C explorer    ParsedLog           -> DatasetSummary   (data/processed/summary.json)
    1A early-warn  ParsedLog           -> EarlyAnomaly[]   (data/processed/anomalies.json)
    1D dashboard   summary.json + anomalies.json + metrics.json

Change a field here only through a PR that also updates the JSON Schema files
(`python scripts/export_schemas.py`) and the fixtures in tests/fixtures/.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "1.0"


class _Model(BaseModel):
    # Reject unknown keys so a typo in one module fails loudly instead of silently.
    model_config = ConfigDict(extra="forbid", use_enum_values=True)


# --------------------------------------------------------------------------- enums


class LogLevel(str, Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class DatasetSplit(str, Enum):
    """Which loghub file a record came from. Baselines are learned on `normal`."""

    NORMAL = "normal"
    ABNORMAL = "abnormal"


class Severity(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class SignalType(str, Enum):
    LOG_RATE = "log_rate"              # records per window (a drop counts too: negative z)
    ERROR_RATIO = "error_ratio"        # ERROR+CRITICAL lines per window (1A reports counts: z = (n - mean) / sqrt(mean))
    WARNING_RATIO = "warning_ratio"    # WARNING / total
    SERVICE_BURST = "service_burst"    # one service's volume vs its own baseline
    RESPONSE_TIME = "response_time"    # nova-api wsgi `time:` field
    NEW_ERROR_MESSAGE = "new_error_message"  # error text never seen in the baseline
    SPAWN_TIME = "spawn_time"          # one VM's "Took N seconds to spawn the instance" vs normal spawns


# ----------------------------------------------------------------------- ParsedLog


class ParsedLog(_Model):
    """One normalised log line. Written one-per-line to parsed_logs.jsonl."""

    # required
    timestamp: datetime = Field(description="Event time, e.g. 2017-05-16T00:00:00.008")
    service: str = Field(description="Service from the file prefix: nova-api, nova-compute, nova-scheduler, ...")
    level: LogLevel
    message: str = Field(description="Message text after the [req-...] block")

    # identifiers (optional: not every line has them)
    component: Optional[str] = Field(None, description="Logger name, e.g. nova.compute.manager")
    pid: Optional[int] = None
    request_id: Optional[str] = Field(None, description="req-<uuid>")
    instance_id: Optional[str] = Field(
        None, description="VM instance UUID from '[instance: <uuid>]'; anomaly_labels.txt is keyed on this"
    )

    # nova-api wsgi request lines only
    http_method: Optional[str] = None
    http_path: Optional[str] = None
    http_status: Optional[int] = None
    response_len: Optional[int] = None
    response_time_s: Optional[float] = Field(None, description="The 'time: 0.247' value, in seconds")

    # provenance
    dataset_split: Optional[DatasetSplit] = None
    source_file: Optional[str] = None
    line_no: Optional[int] = Field(None, description="1-based line number in source_file")


# ------------------------------------------------------------------ DatasetSummary


class TimeRange(_Model):
    start: datetime
    end: datetime


class ServiceStat(_Model):
    service: str
    count: int
    error_count: int = 0
    warning_count: int = 0


class MessageStat(_Model):
    message: str = Field(description="Message text, with ids/numbers masked if a template was derived")
    count: int
    level: LogLevel
    services: list[str] = Field(default_factory=list)


class DatasetSummary(_Model):
    """Overview of a parsed dataset. Written to summary.json."""

    schema_version: str = SCHEMA_VERSION
    generated_at: datetime
    total_records: int
    malformed_lines: int = Field(0, description="Lines the parser could not parse")
    time_range: Optional[TimeRange] = None
    split_counts: dict[str, int] = Field(default_factory=dict, description="{'normal': n, 'abnormal': m}")
    level_counts: dict[str, int] = Field(default_factory=dict, description="{'INFO': n, 'ERROR': m, ...}")
    top_services: list[ServiceStat] = Field(default_factory=list)
    top_error_messages: list[MessageStat] = Field(default_factory=list)
    distinct_instances: int = 0
    distinct_requests: int = 0


# -------------------------------------------------------------------- EarlyAnomaly


class Evidence(_Model):
    """A supporting log line, small enough to show in the UI."""

    timestamp: datetime
    service: str
    level: LogLevel
    message: str
    instance_id: Optional[str] = None
    request_id: Optional[str] = None
    source_file: Optional[str] = None
    line_no: Optional[int] = None


class SignalScore(_Model):
    """How far one signal in the window deviates from its rolling baseline."""

    signal: SignalType
    observed: float
    baseline_mean: float
    baseline_std: float
    z_score: float


class EarlyAnomaly(_Model):
    """An early-warning alert for one time window. anomalies.json is a list of these."""

    schema_version: str = SCHEMA_VERSION
    anomaly_id: str = Field(description="Stable id, e.g. '<service|all>-<window_start ISO>'")
    window_start: datetime
    window_end: datetime
    window_size_s: int
    service: Optional[str] = Field(None, description="None means the whole system")
    signals: list[SignalScore] = Field(min_length=1, description="Signals that fired; the first is the strongest")
    score: float = Field(ge=0.0, le=1.0, description="Combined anomaly score")
    severity: Severity
    summary: str = Field(description="One-sentence human explanation")
    instance_ids: list[str] = Field(default_factory=list, description="Instances involved in this window")
    evidence: list[Evidence] = Field(default_factory=list, description="Up to ~5 representative log lines")
    dataset_split: Optional[DatasetSplit] = None
    detected_at: Optional[datetime] = Field(
        None, description="Earliest moment the alert could fire from the logs seen so far (streaming view)"
    )
    lead_time_s: Optional[float] = Field(
        None, description="Seconds between detected_at and the end of the event (e.g. the VM finally spawning)"
    )
    tags: list[str] = Field(
        default_factory=list,
        description="Labels such as 'recurring_daily' (known scheduled event) or 'recurring' (seen many times)",
    )


# --------------------------------------------------------------------- metrics (1D)


class MetricPoint(_Model):
    """One time bucket for the trend charts. metrics.json is a list of these."""

    window_start: datetime
    window_size_s: int
    service: Optional[str] = Field(None, description="None means all services combined")
    total: int
    error_count: int = 0
    warning_count: int = 0
    avg_response_time_s: Optional[float] = None
    p95_response_time_s: Optional[float] = None
    spawn_count: int = Field(0, description="VMs that finished spawning in this window")
    max_spawn_time_s: Optional[float] = Field(None, description="Slowest spawn finished in this window")
    dataset_split: Optional[DatasetSplit] = None


__all__ = [
    "SCHEMA_VERSION",
    "LogLevel",
    "DatasetSplit",
    "Severity",
    "SignalType",
    "ParsedLog",
    "TimeRange",
    "ServiceStat",
    "MessageStat",
    "DatasetSummary",
    "Evidence",
    "SignalScore",
    "EarlyAnomaly",
    "MetricPoint",
]
