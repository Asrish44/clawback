"""Deterministic PII scrubber and two-bank naming helpers for Clawback."""

from __future__ import annotations

import re

MERCHANT_BANK_PREFIX = "clawback-merchant-"
SHARED_ISSUER_BANK_ID = "clawback-issuer-intel"

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PAN_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,18}\d(?!\d)")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]?\d{3}[\s.-]?\d{4}(?!\w)"
)
_ADDRESS_RE = re.compile(
    r"\b\d{1,6}\s+(?:[A-Za-z0-9.'-]+\s+){1,4}"
    r"(?:Street|St|Avenue|Ave|Road|Rd|Boulevard|Blvd|Drive|Dr|Lane|Ln|Terrace|Ter|Court|Ct|Way|Place|Pl|Parkway|Pkwy)\.?"
    r"(?:\s*,?\s*(?:Apt|Suite|Ste|Unit|#)\s*[A-Za-z0-9-]+)?"
    r"(?:\s*,\s*[A-Za-z .'-]+,\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?)?\b",
    re.IGNORECASE,
)
_LABELED_NAME_RE = re.compile(
    r"\b(Cardholder|Customer|Buyer|Name|Recipient)\s*:\s*([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})",
    re.IGNORECASE,
)


def merchant_bank_id(merchant_id: str) -> str:
    """Return a deterministic merchant-scoped Hindsight bank ID."""
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", (merchant_id or "default").strip().lower()).strip("-")
    return f"{MERCHANT_BANK_PREFIX}{cleaned or 'default'}"


def scrub_pii(
    text: str,
    *,
    extra_names: list[str] | None = None,
    extra_addresses: list[str] | None = None,
) -> str:
    """Strip emails, phone numbers, card PANs, street addresses, and cardholder names.

    Preserves non-PII dispute signals such as 6-digit issuer BINs, reason codes (10.4, 4837),
    device fingerprints, order IDs, and evidence requirement descriptions.
    """
    if not text:
        return ""

    cleaned = _EMAIL_RE.sub("[REDACTED_EMAIL]", text)
    cleaned = _PAN_RE.sub("[REDACTED_PAN]", cleaned)
    cleaned = _PHONE_RE.sub("[REDACTED_PHONE]", cleaned)

    for addr in extra_addresses or []:
        addr_clean = addr.strip()
        if addr_clean:
            cleaned = re.sub(re.escape(addr_clean), "[REDACTED_ADDRESS]", cleaned, flags=re.IGNORECASE)
    cleaned = _ADDRESS_RE.sub("[REDACTED_ADDRESS]", cleaned)

    cleaned = _LABELED_NAME_RE.sub(lambda m: f"{m.group(1)}: [REDACTED_NAME]", cleaned)
    for name in extra_names or []:
        name_clean = name.strip()
        if len(name_clean) >= 3:
            cleaned = re.sub(rf"\b{re.escape(name_clean)}\b", "[REDACTED_NAME]", cleaned, flags=re.IGNORECASE)

    return cleaned
