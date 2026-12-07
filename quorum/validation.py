"""Checks for request bodies and query strings. Every problem is reported at once."""

import math
import re
from datetime import UTC, datetime, timedelta

from quorum.errors import validation_error
from quorum.models import RISK_LEVELS, STATUSES

# name -> (kind, minimum, maximum)
SCORE_FIELDS = {
    "amount": ("number", 0.01, 1_000_000),
    "hour": ("int", 0, 23),
    "distance_km": ("number", 0, 20_000),
    "txns_last_10min": ("int", 0, 100),
    "new_device": ("flag", 0, 1),
    "foreign": ("flag", 0, 1),
}
SOURCES = ("manual", "simulator")


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def parse_score_body(body):
    """Return (features, source, label). Raises a 422 error listing every problem."""
    if not isinstance(body, dict):
        raise validation_error([], "Send a JSON object.")
    problems, features = [], {}
    for name, (kind, low, high) in SCORE_FIELDS.items():
        value = body.get(name)
        if value is None:
            problems.append({"field": name, "message": "This field is required."})
        elif kind == "flag":
            if isinstance(value, bool) or value in (0, 1) and _is_number(value):
                features[name] = int(value)
            else:
                problems.append({"field": name, "message": "Must be 0, 1, true or false."})
        elif not _is_number(value):
            problems.append({"field": name, "message": "Must be a number."})
        elif kind == "int" and float(value) != int(value):
            problems.append({"field": name, "message": "Must be a whole number."})
        elif not low <= value <= high:
            problems.append({"field": name, "message": f"Must be between {low} and {high}."})
        else:
            features[name] = int(value) if kind == "int" else float(value)
    source = body.get("source", "manual")
    if source not in SOURCES:
        problems.append({"field": "source", "message": f"Must be one of {', '.join(SOURCES)}."})
    label = body.get("label")
    if label is not None and not (isinstance(label, bool) or label in (0, 1) and _is_number(label)):
        problems.append({"field": "label", "message": "Must be 0, 1, true, false or null."})
    if problems:
        raise validation_error(problems)
    return features, source, None if label is None else bool(label)


# ---- query strings -------------------------------------------------------


def int_param(args, name, default, low, high, problems):
    raw = args.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        problems.append({"field": name, "message": "Must be a whole number."})
        return default
    if not low <= value <= high:
        problems.append({"field": name, "message": f"Must be between {low} and {high}."})
        return default
    return value


def float_param(args, name, problems):
    raw = args.get(name)
    if raw is None or raw == "":
        return None
    try:
        value = float(raw)
    except ValueError:
        problems.append({"field": name, "message": "Must be a number."})
        return None
    if not math.isfinite(value) or value < 0:
        problems.append({"field": name, "message": "Must be zero or more."})
        return None
    return value


def choice_param(args, name, choices, default, problems):
    raw = args.get(name)
    if raw is None or raw == "":
        return default
    if raw not in choices:
        problems.append({"field": name, "message": f"Must be one of: {', '.join(choices)}."})
        return default
    return raw


def date_param(args, name, problems, end_of_day=False):
    """YYYY-MM-DD in. A UTC datetime out. For an end date we return the start of
    the next day, so the end date itself is included."""
    raw = args.get(name)
    if raw is None or raw == "":
        return None
    try:
        day = datetime.strptime(raw, "%Y-%m-%d").replace(tzinfo=UTC)
    except ValueError:
        problems.append({"field": name, "message": "Use the format YYYY-MM-DD."})
        return None
    return day + timedelta(days=1) if end_of_day else day


def date_range(args, problems):
    start = date_param(args, "from", problems)
    end = date_param(args, "to", problems, end_of_day=True)
    if start and end and start >= end:
        problems.append({"field": "from", "message": "'from' must not be after 'to'."})
    return start, end


_TX_REF = re.compile(r"^(?:TXN-?)?0*(\d{1,9})$", re.IGNORECASE)
_ALERT_REF = re.compile(r"^ALT-?0*(\d{1,9})$", re.IGNORECASE)


def parse_reference(text, problems, allow_alert=False):
    """Turn '1042', 'TXN-001042' (or 'ALT-12' for alerts) into ('tx'|'alert', id)."""
    text = (text or "").strip()
    if not text:
        return None
    if allow_alert and (m := _ALERT_REF.match(text)):
        return "alert", int(m.group(1))
    if m := _TX_REF.match(text):
        return "tx", int(m.group(1))
    hint = "1042 or TXN-001042" + (" or ALT-000012" if allow_alert else "")
    problems.append({"field": "q", "message": f"Search by ID, for example {hint}."})
    return None


def raise_if(problems):
    if problems:
        raise validation_error(problems)


def pagination(args, problems):
    page = int_param(args, "page", 1, 1, 1_000_000, problems)
    per_page = int_param(args, "per_page", 25, 1, 100, problems)
    return page, per_page


STATUS_CHOICES = ("all", *STATUSES)
RISK_CHOICES = ("all", *RISK_LEVELS)


def parse_alert_update(body):
    if not isinstance(body, dict):
        raise validation_error([], "Send a JSON object.")
    allowed = {"status", "notes", "assigned_to"}
    problems = [{"field": k, "message": "Unknown field."} for k in body if k not in allowed]
    changes = {k: v for k, v in body.items() if k in allowed}
    if not changes and not problems:
        problems.append({"field": "body", "message": "Send at least one of: status, notes, assigned_to."})
    if "status" in changes and changes["status"] not in STATUSES:
        problems.append({"field": "status", "message": f"Must be one of: {', '.join(STATUSES)}."})
    if "notes" in changes:
        n = changes["notes"]
        if not isinstance(n, str) or len(n) > 2000:
            problems.append({"field": "notes", "message": "Must be text of at most 2000 characters."})
    if "assigned_to" in changes:
        a = changes["assigned_to"]
        if a is None or (isinstance(a, str) and not a.strip()):
            changes["assigned_to"] = None
        elif not isinstance(a, str) or len(a.strip()) > 60:
            problems.append(
                {"field": "assigned_to", "message": "Must be a name of at most 60 characters, or null."}
            )
        else:
            changes["assigned_to"] = a.strip()
    raise_if(problems)
    return changes
