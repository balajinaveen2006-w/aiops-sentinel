"""Deterministic Drain-inspired log parser and event template grouper (no RAG/vectors)."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Iterable, List, Optional

LEVEL_ALIASES = {
    "WARN": "WARNING",
    "ERR": "ERROR",
    "CRIT": "CRITICAL",
    "FATAL": "CRITICAL",
    "SEVERE": "CRITICAL",
}

SEVERITY_NUMERIC = {
    "DEBUG": 1,
    "INFO": 2,
    "WARNING": 3,
    "ERROR": 4,
    "CRITICAL": 5,
}

# Precompiled regexes for common timestamp & structured log patterns
ISO_TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)")
SLASH_TS_RE = re.compile(r"(\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})")
LEVEL_RE = re.compile(r"\b(CRITICAL|FATAL|SEVERE|ERROR|ERR|WARNING|WARN|INFO|DEBUG)\b", re.IGNORECASE)
SERVICE_RE = re.compile(r"(?:\[(?P<bracket_svc>[a-zA-Z0-9_.-]{2,40})\]|service=(?P<kv_svc>[a-zA-Z0-9_.-]{2,40}))")
ERROR_CODE_RE = re.compile(r"\b(ERR[-_][A-Z0-9]+|HTTP[ _]?5\d{2}|HTTP[ _]?4\d{2}|ECONNREFUSED|ETIMEDOUT|OOM|SQLSTATE\[[A-Z0-9]+\])\b", re.IGNORECASE)

# Variable masking rules inspired by Drain online template extraction
MASK_RULES = [
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<IP>"),
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<UUID>"),
    (re.compile(r"0x[0-9a-fA-F]+"), "<HEX>"),
    (re.compile(r"\b(?:req|tx|usr|ord|blk|pod|node)[_-]?[0-9a-zA-Z]{3,}\b", re.IGNORECASE), "<ID>"),
    (re.compile(r"\b\d+(?:\.\d+)?\s*(?:ms|s|MB|GB|KB|%)\b", re.IGNORECASE), "<NUM_UNIT>"),
    (re.compile(r"(?<![A-Za-z_])\d+(?:\.\d+)?(?![A-Za-z_])"), "<NUM>"),
]


@dataclass
class ParsedLogEvent:
    """Structured representation of a single parsed log line."""

    raw_line: str
    timestamp: datetime
    level: str
    severity_rank: int
    service_name: str
    message: str
    template: str
    template_id: str
    error_code: str = ""
    metadata: dict = field(default_factory=dict)


def _parse_timestamp(text: str) -> tuple[datetime, str]:
    """Extract timestamp from log text, returning (UTC datetime, remaining text)."""
    match = ISO_TS_RE.search(text)
    if match:
        raw_ts = match.group(1).replace("Z", "+00:00")
        try:
            dt = datetime.fromisoformat(raw_ts)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            else:
                dt = dt.astimezone(timezone.utc)
            cleaned = (text[:match.start()] + " " + text[match.end():]).strip()
            return dt, cleaned
        except ValueError:
            pass

    slash_match = SLASH_TS_RE.search(text)
    if slash_match:
        try:
            dt = datetime.strptime(slash_match.group(1), "%Y/%m/%d %H:%M:%S").replace(tzinfo=timezone.utc)
            cleaned = (text[:slash_match.start()] + " " + text[slash_match.end():]).strip()
            return dt, cleaned
        except ValueError:
            pass

    return datetime.now(timezone.utc), text


def extract_template(message: str) -> tuple[str, str]:
    """Normalize dynamic tokens into placeholders and compute deterministic template hash."""
    normalized = message.strip()
    for pattern, placeholder in MASK_RULES:
        normalized = pattern.sub(placeholder, normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    digest = hashlib.sha1(normalized.encode("utf-8")).hexdigest()[:12]
    return normalized, f"TPL-{digest.upper()}"


def parse_log_line(raw_line: str, default_service: str = "core-service") -> Optional[ParsedLogEvent]:
    """Parse raw text or JSON log line into a structured ParsedLogEvent."""
    line = raw_line.strip()
    if not line:
        return None

    # Support JSON-formatted log lines cleanly
    if line.startswith("{") and line.endswith("}"):
        try:
            payload = json.loads(line)
            ts_str = str(payload.get("timestamp") or payload.get("time") or "")
            ts, _ = _parse_timestamp(ts_str) if ts_str else (datetime.now(timezone.utc), "")
            raw_level = str(payload.get("level") or payload.get("severity") or "INFO").upper()
            level = LEVEL_ALIASES.get(raw_level, raw_level)
            if level not in SEVERITY_NUMERIC:
                level = "INFO"
            service = str(payload.get("service") or payload.get("component") or default_service)
            message = str(payload.get("message") or payload.get("msg") or line)
            template, tpl_id = extract_template(message)
            code_match = ERROR_CODE_RE.search(message)
            return ParsedLogEvent(
                raw_line=line,
                timestamp=ts,
                level=level,
                severity_rank=SEVERITY_NUMERIC[level],
                service_name=service,
                message=message,
                template=template,
                template_id=tpl_id,
                error_code=code_match.group(1).upper() if code_match else str(payload.get("error_code", "")),
                metadata={k: v for k, v in payload.items() if k not in {"timestamp", "time", "level", "severity", "message", "msg"}},
            )
        except json.JSONDecodeError:
            pass

    ts, remaining = _parse_timestamp(line)

    level = "INFO"
    level_match = LEVEL_RE.search(remaining)
    if level_match:
        raw_lvl = level_match.group(1).upper()
        level = LEVEL_ALIASES.get(raw_lvl, raw_lvl)
        remaining = (remaining[:level_match.start()] + " " + remaining[level_match.end():]).strip()

    service_name = default_service
    svc_match = SERVICE_RE.search(remaining)
    if svc_match:
        candidate = svc_match.group("bracket_svc") or svc_match.group("kv_svc")
        if candidate and candidate.upper() not in SEVERITY_NUMERIC and candidate.upper() not in LEVEL_ALIASES:
            service_name = candidate
            remaining = (remaining[:svc_match.start()] + " " + remaining[svc_match.end():]).strip()

    message = re.sub(r"^[\s:\-\|\]]+", "", remaining).strip() or line
    template, tpl_id = extract_template(message)
    code_match = ERROR_CODE_RE.search(message)

    return ParsedLogEvent(
        raw_line=line,
        timestamp=ts,
        level=level,
        severity_rank=SEVERITY_NUMERIC.get(level, 2),
        service_name=service_name,
        message=message,
        template=template,
        template_id=tpl_id,
        error_code=code_match.group(1).upper() if code_match else "",
    )


def parse_log_batch(lines: Iterable[str], default_service: str = "core-service") -> List[ParsedLogEvent]:
    """Parse an iterable of log lines in chronological order."""
    parsed = []
    for line in lines:
        evt = parse_log_line(line, default_service=default_service)
        if evt is not None:
            parsed.append(evt)
    parsed.sort(key=lambda e: e.timestamp)
    return parsed
