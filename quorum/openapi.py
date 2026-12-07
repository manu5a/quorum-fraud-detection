"""OpenAPI description of the API, served at /openapi.json and shown at /docs."""

VERSION = "1.0.0"

_err = {"$ref": "#/components/schemas/Error"}


def _resp(description, schema=None):
    out = {"description": description}
    if schema:
        out["content"] = {"application/json": {"schema": schema}}
    return out


def _ref(name):
    return {"$ref": f"#/components/schemas/{name}"}


def _errors(*codes):
    names = {
        "400": "Malformed request",
        "404": "Not found",
        "422": "Validation error",
        "429": "Too many requests",
        "503": "Service unavailable",
    }
    return {c: _resp(names[c], _err) for c in codes}


def _param(name, schema, description, where="query"):
    return {
        "name": name,
        "in": where,
        "required": where == "path",
        "schema": schema,
        "description": description,
    }


_PAGE = [
    _param("page", {"type": "integer", "minimum": 1, "default": 1}, "Page number."),
    _param("per_page", {"type": "integer", "minimum": 1, "maximum": 100, "default": 25}, "Items per page."),
]
_DATES = [
    _param("from", {"type": "string", "format": "date"}, "First day to include (YYYY-MM-DD, UTC)."),
    _param("to", {"type": "string", "format": "date"}, "Last day to include (YYYY-MM-DD, UTC)."),
]


def build_spec():
    return {
        "openapi": "3.0.3",
        "info": {
            "title": "Quorum API",
            "version": VERSION,
            "description": (
                "Card fraud detection. Score a payment, browse stored transactions, "
                "work through fraud alerts and read model metrics. All data is synthetic."
            ),
        },
        "tags": [
            {"name": "Scoring"},
            {"name": "Transactions"},
            {"name": "Alerts"},
            {"name": "Model and statistics"},
            {"name": "System"},
        ],
        "paths": {
            "/score": {
                "post": {
                    "tags": ["Scoring"],
                    "summary": "Score a transaction",
                    "description": "Scores one payment, stores it and, when the score is at or above the alert line, opens a fraud alert.",
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": _ref("ScoreRequest")}},
                    },
                    "responses": {
                        "201": _resp("Scored and stored", _ref("ScoreResponse")),
                        **_errors("400", "422", "429"),
                    },
                }
            },
            "/transactions": {
                "get": {
                    "tags": ["Transactions"],
                    "summary": "List transactions",
                    "parameters": [
                        *_PAGE,
                        _param("q", {"type": "string"}, "Transaction ID, for example 1042 or TXN-001042."),
                        _param(
                            "result",
                            {"type": "string", "enum": ["all", "legitimate", "suspicious"], "default": "all"},
                            "Filter by outcome.",
                        ),
                        _param("min_amount", {"type": "number", "minimum": 0}, "Smallest amount."),
                        _param("max_amount", {"type": "number", "minimum": 0}, "Largest amount."),
                        _param(
                            "sort",
                            {
                                "type": "string",
                                "enum": ["created_at", "fraud_probability", "amount"],
                                "default": "created_at",
                            },
                            "Sort column.",
                        ),
                        _param(
                            "order",
                            {"type": "string", "enum": ["asc", "desc"], "default": "desc"},
                            "Sort direction.",
                        ),
                        *_DATES,
                    ],
                    "responses": {
                        "200": _resp("A page of transactions", _ref("TransactionPage")),
                        **_errors("422", "429"),
                    },
                }
            },
            "/transactions/{id}": {
                "get": {
                    "tags": ["Transactions"],
                    "summary": "View one transaction",
                    "parameters": [_param("id", {"type": "integer"}, "Transaction ID.", "path")],
                    "responses": {
                        "200": _resp("The transaction with its explanation", _ref("TransactionDetail")),
                        **_errors("404", "429"),
                    },
                }
            },
            "/alerts": {
                "get": {
                    "tags": ["Alerts"],
                    "summary": "List fraud alerts",
                    "parameters": [
                        *_PAGE,
                        _param(
                            "status",
                            {
                                "type": "string",
                                "enum": ["all", "New", "Under Review", "Confirmed Fraud", "False Positive"],
                                "default": "all",
                            },
                            "Filter by status.",
                        ),
                        _param(
                            "risk",
                            {"type": "string", "enum": ["all", "Low", "Medium", "High"], "default": "all"},
                            "Filter by risk level.",
                        ),
                        _param("assigned_to", {"type": "string"}, "An investigator's name, or 'unassigned'."),
                        _param(
                            "q",
                            {"type": "string"},
                            "Transaction ID (1042, TXN-001042) or alert ID (ALT-000012).",
                        ),
                        _param(
                            "sort",
                            {
                                "type": "string",
                                "enum": ["created_at", "updated_at", "fraud_probability", "amount"],
                                "default": "created_at",
                            },
                            "Sort column.",
                        ),
                        _param(
                            "order",
                            {"type": "string", "enum": ["asc", "desc"], "default": "desc"},
                            "Sort direction.",
                        ),
                        *_DATES,
                    ],
                    "responses": {
                        "200": _resp("A page of alerts", _ref("AlertPage")),
                        **_errors("422", "429"),
                    },
                }
            },
            "/alerts/{id}": {
                "get": {
                    "tags": ["Alerts"],
                    "summary": "View one alert",
                    "parameters": [_param("id", {"type": "integer"}, "Alert ID.", "path")],
                    "responses": {
                        "200": _resp("The alert and its transaction", _ref("AlertDetail")),
                        **_errors("404", "429"),
                    },
                },
                "patch": {
                    "tags": ["Alerts"],
                    "summary": "Update an alert",
                    "description": "Change the status, add investigation notes or assign an investigator. Send only the fields you want to change.",
                    "parameters": [_param("id", {"type": "integer"}, "Alert ID.", "path")],
                    "requestBody": {
                        "required": True,
                        "content": {"application/json": {"schema": _ref("AlertUpdate")}},
                    },
                    "responses": {
                        "200": _resp("The updated alert", _ref("AlertDetail")),
                        **_errors("400", "404", "422", "429"),
                    },
                },
            },
            "/investigators": {
                "get": {
                    "tags": ["Alerts"],
                    "summary": "List investigators",
                    "responses": {
                        "200": _resp(
                            "Names that alerts can be assigned to",
                            {
                                "type": "object",
                                "properties": {"items": {"type": "array", "items": {"type": "string"}}},
                            },
                        )
                    },
                }
            },
            "/metrics": {
                "get": {
                    "tags": ["Model and statistics"],
                    "summary": "Model metrics",
                    "description": "Precision, recall, F1, ROC-AUC, PR-AUC and the confusion matrix for all three models, plus feature importance for the selected one.",
                    "responses": {
                        "200": _resp("Metrics from the latest training run", _ref("Metrics")),
                        **_errors("404", "429"),
                    },
                }
            },
            "/stats": {
                "get": {
                    "tags": ["Model and statistics"],
                    "summary": "Dashboard statistics",
                    "parameters": _DATES,
                    "responses": {
                        "200": _resp("Totals, rates and a daily series", _ref("Stats")),
                        **_errors("422", "429"),
                    },
                }
            },
            "/health": {
                "get": {
                    "tags": ["System"],
                    "summary": "Application health",
                    "responses": {
                        "200": _resp("Healthy", _ref("Health")),
                        "503": _resp("Database unavailable", _ref("Health")),
                    },
                }
            },
        },
        "components": {"schemas": _schemas()},
    }


def _schemas():
    obj = "object"
    num = {"type": "number"}
    integer = {"type": "integer"}
    string = {"type": "string"}
    boolean = {"type": "boolean"}
    nullable_str = {"type": "string", "nullable": True}

    def page(item):
        return {
            "type": obj,
            "properties": {
                "items": {"type": "array", "items": _ref(item)},
                "page": integer,
                "per_page": integer,
                "total": integer,
                "pages": integer,
            },
        }

    return {
        "Error": {
            "type": obj,
            "properties": {
                "error": {
                    "type": obj,
                    "properties": {
                        "code": {**string, "example": "validation_error"},
                        "message": string,
                        "status": integer,
                        "details": {
                            "type": "array",
                            "items": {"type": obj, "properties": {"field": string, "message": string}},
                        },
                    },
                }
            },
        },
        "ScoreRequest": {
            "type": obj,
            "required": ["amount", "hour", "distance_km", "txns_last_10min", "new_device", "foreign"],
            "properties": {
                "amount": {**num, "minimum": 0.01, "maximum": 1000000, "example": 900},
                "hour": {**integer, "minimum": 0, "maximum": 23, "example": 3},
                "distance_km": {**num, "minimum": 0, "maximum": 20000, "example": 1200},
                "txns_last_10min": {**integer, "minimum": 0, "maximum": 100, "example": 6},
                "new_device": {**integer, "enum": [0, 1], "example": 1},
                "foreign": {**integer, "enum": [0, 1], "example": 1},
                "source": {**string, "enum": ["manual", "simulator"], "default": "manual"},
                "label": {
                    "type": "integer",
                    "enum": [0, 1],
                    "nullable": True,
                    "description": "Known answer, only for simulated payments.",
                },
            },
        },
        "Contribution": {
            "type": obj,
            "properties": {"feature": string, "value": num, "contribution": num},
        },
        "Explanation": {
            "type": obj,
            "nullable": True,
            "properties": {
                "unit": string,
                "base_value": num,
                "contributions": {"type": "array", "items": _ref("Contribution")},
            },
        },
        "ScoreResponse": {
            "type": obj,
            "properties": {
                "transaction_id": integer,
                "reference": string,
                "fraud_probability": num,
                "flagged": boolean,
                "threshold": num,
                "risk_level": {**nullable_str, "enum": ["Low", "Medium", "High", None]},
                "alert_id": {"type": "integer", "nullable": True},
                "reason": nullable_str,
                "model": string,
                "explanation": _ref("Explanation"),
            },
        },
        "AlertSummary": {
            "type": obj,
            "nullable": True,
            "properties": {
                "id": integer,
                "reference": string,
                "risk_level": string,
                "status": string,
                "assigned_to": nullable_str,
                "updated_at": {**string, "format": "date-time"},
            },
        },
        "Transaction": {
            "type": obj,
            "properties": {
                "id": integer,
                "reference": string,
                "created_at": {**string, "format": "date-time"},
                "amount": num,
                "hour": integer,
                "distance_km": num,
                "txns_last_10min": integer,
                "new_device": boolean,
                "foreign": boolean,
                "fraud_probability": num,
                "flagged": boolean,
                "alert": _ref("AlertSummary"),
            },
        },
        "TransactionDetail": {
            "allOf": [
                _ref("Transaction"),
                {
                    "type": obj,
                    "properties": {
                        "source": string,
                        "simulated_label": {"type": "boolean", "nullable": True},
                        "model_name": string,
                        "model_run_id": string,
                        "threshold": num,
                        "explanation": _ref("Explanation"),
                    },
                },
            ]
        },
        "TransactionPage": page("Transaction"),
        "Alert": {
            "type": obj,
            "properties": {
                "id": integer,
                "reference": string,
                "transaction_id": integer,
                "transaction_reference": string,
                "risk_level": {**string, "enum": ["Low", "Medium", "High"]},
                "status": {**string, "enum": ["New", "Under Review", "Confirmed Fraud", "False Positive"]},
                "reason": string,
                "assigned_to": nullable_str,
                "notes": string,
                "created_at": {**string, "format": "date-time"},
                "updated_at": {**string, "format": "date-time"},
                "amount": num,
                "fraud_probability": num,
            },
        },
        "AlertDetail": {
            "allOf": [
                _ref("Alert"),
                {"type": obj, "properties": {"transaction": _ref("TransactionDetail")}},
            ]
        },
        "AlertPage": {
            "allOf": [
                page("Alert"),
                {
                    "type": obj,
                    "properties": {"status_counts": {"type": obj, "additionalProperties": integer}},
                },
            ]
        },
        "AlertUpdate": {
            "type": obj,
            "minProperties": 1,
            "properties": {
                "status": {**string, "enum": ["New", "Under Review", "Confirmed Fraud", "False Positive"]},
                "notes": {**string, "maxLength": 2000},
                "assigned_to": {**nullable_str, "maxLength": 60},
            },
        },
        "ModelResult": {
            "type": obj,
            "properties": {
                "name": string,
                "selected": boolean,
                "threshold": num,
                "precision": num,
                "recall": num,
                "f1": num,
                "roc_auc": num,
                "pr_auc": num,
                "validation_pr_auc": num,
                "confusion_matrix": {
                    "type": obj,
                    "properties": {"tn": integer, "fp": integer, "fn": integer, "tp": integer},
                },
                "curves": {"type": obj},
            },
        },
        "Metrics": {
            "type": obj,
            "properties": {
                "run_id": string,
                "trained_at": {**string, "format": "date-time"},
                "data": {**string, "example": "synthetic"},
                "selected": string,
                "selection_rule": string,
                "train_rows": integer,
                "validation_rows": integer,
                "test_rows": integer,
                "test_fraud_rows": integer,
                "importance_unit": string,
                "feature_importance": {
                    "type": "array",
                    "items": {
                        "type": obj,
                        "properties": {"feature": string, "label": string, "importance": num},
                    },
                },
                "models": {"type": "array", "items": _ref("ModelResult")},
            },
        },
        "Stats": {
            "type": obj,
            "properties": {
                "range": {"type": obj},
                "totals": {"type": obj, "additionalProperties": integer},
                "rates": {"type": obj, "additionalProperties": {"type": "number", "nullable": True}},
                "daily": {"type": "array", "items": {"type": obj}},
                "recent_alerts": {"type": "array", "items": _ref("Alert")},
                "model": {"type": obj, "nullable": True},
            },
        },
        "Health": {
            "type": obj,
            "properties": {
                "status": {**string, "enum": ["ok", "degraded"]},
                "database": string,
                "model": string,
                "model_run_id": string,
            },
        },
    }


DOCS_HTML = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Quorum API docs</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css">
</head><body>
<div id="swagger"></div>
<script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
<script>
window.onload = () => SwaggerUIBundle({url: "/openapi.json", dom_id: "#swagger", deepLinking: true});
</script></body></html>
"""
