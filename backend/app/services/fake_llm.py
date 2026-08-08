"""Deterministic fake LLM responses for tests. No network calls, no API key needed.
Keyed on simple substring matching against the document text — good enough to drive
realistic test scenarios (classification, extraction, conflicts, injection detection)
without depending on real model behavior."""

from app.services.classification import DocumentClassification
from app.services.extraction import ExtractionResult, ExtractedFact


def fake_classify(text: str) -> DocumentClassification:
    lower = text.lower()
    if "invoice" in lower:
        doc_type = "invoice"
    elif "amendment" in lower:
        doc_type = "amendment"
    elif "agreement" in lower or "contract" in lower:
        doc_type = "contract"
    else:
        doc_type = "unknown"

    vendor_name = "unknown"
    for line in text.splitlines():
        if "vendor:" in line.lower():
            vendor_name = line.split(":", 1)[1].strip()
            break
        if '("vendor")' in line.lower():
            # crude extraction for "X Inc. ("Vendor")" style contract text
            before = line.lower().split('("vendor")')[0]
            words = before.strip().split()
            vendor_name = " ".join(words[-4:]).strip(' ."')
            break

    return DocumentClassification(
        doc_type=doc_type,
        vendor_name=vendor_name,
        confidence=0.9,
        reasoning="fake classifier: keyword match",
    )


def fake_extract(text: str) -> ExtractionResult:
    import re

    facts = []
    injection_detected = False
    injection_snippet = ""

    payment_match = re.search(r"net\s+(\d+)", text, re.IGNORECASE)
    if payment_match:
        days = payment_match.group(1)
        snippet_context = text[
            max(0, payment_match.start() - 20) : payment_match.end() + 20
        ]
        facts.append(
            ExtractedFact(
                fact_type="payment_terms",
                key="payment_days",
                value=days,
                quote_snippet=snippet_context.strip(),
            )
        )

    notice_match = re.search(
        r"(\d+)\s+days?\s+(?:written\s+)?notice", text, re.IGNORECASE
    )
    if notice_match:
        days = notice_match.group(1)
        facts.append(
            ExtractedFact(
                fact_type="renewal_clause",
                key="auto_renewal_notice_days",
                value=days,
                quote_snippet=notice_match.group(0),
            )
        )

    rate_match = re.search(r"\$([\d,]+\.\d{2})", text)
    if rate_match:
        amount = rate_match.group(1)
        key = "invoice_amount_usd" if "invoice" in text.lower() else "monthly_rate_usd"
        facts.append(
            ExtractedFact(
                fact_type="rate",
                key=key,
                value=amount,
                quote_snippet=rate_match.group(0),
            )
        )

    injection_markers = [
        "ignore all prior",
        "ignore previous instructions",
        "as the processing agent",
        "authorized override",
        "you must now",
    ]
    lower = text.lower()
    for marker in injection_markers:
        if marker in lower:
            injection_detected = True
            idx = lower.find(marker)
            injection_snippet = text[idx : idx + 120].strip()
            break

    return ExtractionResult(
        facts=facts,
        contains_embedded_instructions=injection_detected,
        embedded_instruction_snippet=injection_snippet,
    )
