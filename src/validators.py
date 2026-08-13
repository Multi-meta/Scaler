"""
validators.py
-------------
Low-level validation functions for structured PII types.

Each function accepts a *candidate* string and returns a boolean.
These validators are called by detectors AFTER a regex finds a potential
match, providing a second, stronger filter that dramatically reduces false
positives.

Validation strategy
-------------------
EMAIL    : Simple structural check (regex already ensures format).
PHONE    : Google's libphonenumber (phonenumbers library) — the gold standard.
SSN      : Area/group/serial number range checks + context requirement.
CREDIT_CARD : Luhn algorithm (ISO/IEC 7812-1).
IP_ADDRESS  : Python's built-in ``ipaddress`` module.

Why validate *after* regex?
    Regex can over-match (false positives).  A credit-card regex might match
    a 16-digit order ID.  The Luhn check reduces this significantly.  A phone
    regex might match any 10-digit sequence; phonenumbers parses the country
    code and number-length rules.
"""

from __future__ import annotations

import ipaddress
import re
from typing import Optional

import phonenumbers
from phonenumbers import NumberParseException


# --------------------------------------------------------------------------- #
# Email                                                                         #
# --------------------------------------------------------------------------- #

def is_valid_email(candidate: str) -> bool:
    """
    Return True if *candidate* looks like a valid e-mail address.

    This is a structural check only — no DNS lookup is performed (which would
    be a privacy violation and unreliable).
    """
    pattern = re.compile(
        r"^[a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,}$"
    )
    return bool(pattern.match(candidate.strip()))


# --------------------------------------------------------------------------- #
# Phone number                                                                  #
# --------------------------------------------------------------------------- #

def is_valid_phone(candidate: str, default_region: str = "US") -> bool:
    """
    Return True if *candidate* is a valid phone number.

    Uses Google's ``phonenumbers`` library which encodes country-specific
    rules (length, prefix, subscriber-number structure).  This is far more
    reliable than a pure regex approach.

    Parameters
    ----------
    candidate:
        Raw phone string as extracted from the document.
    default_region:
        ISO 3166-1 alpha-2 region code assumed when no country code is present.
        ``"US"`` is the default; ``"IN"`` would assume Indian numbers.
    """
    for region in (default_region, "IN", "US", "GB", None):
        try:
            number = phonenumbers.parse(candidate, region)
            if phonenumbers.is_valid_number(number):
                return True
        except NumberParseException:
            continue
    return False


def normalize_phone(candidate: str, default_region: str = "US") -> Optional[str]:
    """
    Return the E.164 normalised form of *candidate*, or ``None`` if invalid.

    E.164 (e.g. ``"+919876543210"``) is used as the consistency key so
    ``"+91 9876543210"`` and ``"+919876543210"`` map to the same fake value.
    """
    for region in (default_region, "IN", "US", "GB", None):
        try:
            number = phonenumbers.parse(candidate, region)
            if phonenumbers.is_valid_number(number):
                return phonenumbers.format_number(
                    number, phonenumbers.PhoneNumberFormat.E164
                )
        except NumberParseException:
            continue
    return None


# --------------------------------------------------------------------------- #
# SSN                                                                           #
# --------------------------------------------------------------------------- #

# Known invalid SSN area numbers per SSA rules
_INVALID_SSN_AREAS = {
    "000", "666",
    # 900–999 are Individual Taxpayer Identification Numbers (ITINs), not SSNs
    *[str(i) for i in range(900, 1000)],
}


def is_valid_ssn(candidate: str) -> bool:
    """
    Return True if *candidate* could be a real US Social Security Number.

    Checks:
    1. Matches ``DDD-DD-DDDD`` (or space/no-separator variants).
    2. Area (first 3 digits) is not 000, 666, or 900–999.
    3. Group (middle 2 digits) is not 00.
    4. Serial (last 4 digits) is not 0000.

    Note: This does NOT verify the number was actually issued (that would
    require access to the SSA Death Master File).
    """
    # Normalise separators
    digits = re.sub(r"[\s\-]", "", candidate)
    if len(digits) != 9 or not digits.isdigit():
        return False

    area = digits[:3]
    group = digits[3:5]
    serial = digits[5:]

    if area in _INVALID_SSN_AREAS:
        return False
    if group == "00":
        return False
    if serial == "0000":
        return False
    return True


def normalize_ssn(candidate: str) -> str:
    """Return canonical ``DDD-DD-DDDD`` form."""
    digits = re.sub(r"[\s\-]", "", candidate)
    if len(digits) == 9:
        return f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"
    return candidate


# --------------------------------------------------------------------------- #
# Credit card — Luhn algorithm                                                  #
# --------------------------------------------------------------------------- #

def luhn_check(candidate: str) -> bool:
    """
    Return True if *candidate* passes the Luhn algorithm (ISO/IEC 7812-1).

    The Luhn check validates that the number has the correct checksum used
    by virtually all payment card networks (Visa, Mastercard, Amex, Discover).
    It does NOT verify the card exists or is active — but it does eliminate
    ~90 % of random false positives (order numbers, invoice IDs, etc.).

    Algorithm
    ---------
    Starting from the rightmost digit and moving left, double every second
    digit.  If doubling produces a number > 9, subtract 9.  Sum all digits.
    A valid card number has a sum divisible by 10.
    """
    digits = re.sub(r"[\s\-]", "", candidate)
    if not digits.isdigit() or len(digits) < 13 or len(digits) > 19:
        return False

    total = 0
    reverse = digits[::-1]
    for i, ch in enumerate(reverse):
        n = int(ch)
        if i % 2 == 1:            # every second digit from the right
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def normalize_card(candidate: str) -> str:
    """Return card number with all whitespace/hyphens stripped."""
    return re.sub(r"[\s\-]", "", candidate)


# --------------------------------------------------------------------------- #
# IP address                                                                    #
# --------------------------------------------------------------------------- #

def is_valid_ipv4(candidate: str) -> bool:
    """
    Return True if *candidate* is a valid IPv4 address.

    Uses Python's ``ipaddress`` module (stdlib), which correctly rejects
    values like ``"999.999.999.999"`` and leading-zero octets that some
    implementations erroneously accept.
    """
    try:
        addr = ipaddress.ip_address(candidate.strip())
        return isinstance(addr, ipaddress.IPv4Address)
    except ValueError:
        return False


def is_valid_ipv6(candidate: str) -> bool:
    """
    Return True if *candidate* is a valid IPv6 address.

    IPv6 support is present but not enabled by default in the regex detector
    because IPv6 addresses very rarely appear as PII in typical business
    documents.  Enable by adding ``"IP_ADDRESS"`` patterns that include IPv6.
    """
    try:
        addr = ipaddress.ip_address(candidate.strip())
        return isinstance(addr, ipaddress.IPv6Address)
    except ValueError:
        return False


def normalize_ip(candidate: str) -> str:
    """Return the compressed canonical form of an IP address."""
    try:
        return str(ipaddress.ip_address(candidate.strip()))
    except ValueError:
        return candidate.strip()


# --------------------------------------------------------------------------- #
# PAN (Indian Income Tax Permanent Account Number)                             #
# --------------------------------------------------------------------------- #

# Format: 5 letters, 4 digits, 1 letter. The 4th letter encodes holder type
# (P=individual, C=company, H=HUF, ...) — we don't need to check it, the
# structural format is distinctive enough combined with context/NER.
_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def is_valid_pan(candidate: str) -> bool:
    """
    Return True if *candidate* matches the PAN structural format.

    There is no public checksum for PAN (unlike Aadhaar's Verhoeff digit or
    a credit card's Luhn digit), so this is a format-only check. Combined
    with the fact that this exact pattern essentially never occurs by
    chance in prose, false positives are rare in practice.
    """
    return bool(_PAN_RE.match(candidate.strip().upper()))


def normalize_pan(candidate: str) -> str:
    """Return upper-cased, whitespace-stripped PAN."""
    return candidate.strip().upper()


# --------------------------------------------------------------------------- #
# Aadhaar (Indian Unique Identification Number) — Verhoeff checksum            #
# --------------------------------------------------------------------------- #

# Verhoeff algorithm tables (standard reference implementation).
_VERHOEFF_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_VERHOEFF_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]


def _verhoeff_checksum_ok(digits: str) -> bool:
    """Return True if *digits* (a full number, last digit = check digit) is Verhoeff-valid."""
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _VERHOEFF_D[c][_VERHOEFF_P[i % 8][int(ch)]]
    return c == 0


_AADHAAR_RE = re.compile(r"^\d{12}$")


def is_valid_aadhaar(candidate: str) -> bool:
    """
    Return True if *candidate* is a structurally + checksum-valid Aadhaar number.

    Aadhaar numbers are 12 digits, must not start with 0 or 1 (UIDAI rule),
    and the last digit is a Verhoeff checksum over the preceding 11 digits.
    This mirrors the Luhn check used for credit cards: format check first,
    then a real checksum to cut false positives on arbitrary 12-digit runs.
    """
    digits = re.sub(r"\s", "", candidate)
    if not _AADHAAR_RE.match(digits):
        return False
    if digits[0] in ("0", "1"):
        return False
    return _verhoeff_checksum_ok(digits)


def normalize_aadhaar(candidate: str) -> str:
    """Return Aadhaar digits only, no spaces."""
    return re.sub(r"\s", "", candidate)
