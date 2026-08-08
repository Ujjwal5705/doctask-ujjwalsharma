"""Compliance rules as data. Adding a new rule = adding a dict entry, never touching logic."""

PLAYBOOK = [
    {
        "rule_id": "PAYMENT_TERMS_MAX",
        "description": "Payment terms must not exceed Net 45 days.",
        "applies_to_key": "payment_days",
        "check": lambda value: int(value) <= 45,
        "severity": "high",
    },
    {
        "rule_id": "RENEWAL_NOTICE_MIN",
        "description": "Auto-renewal clauses must require at least 30 days written notice to opt out.",
        "applies_to_key": "auto_renewal_notice_days",
        "check": lambda value: int(value) >= 30,
        "severity": "medium",
    },
    {
        "rule_id": "RATE_SANITY_CHECK",
        "description": "Monthly rate must be a positive amount under $100,000.",
        "applies_to_key": "monthly_rate_usd",
        "check": lambda value: 0 < float(value) < 100000,
        "severity": "low",
    },
]
