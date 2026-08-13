"""
replacement.py
--------------
Generate and cache deterministic fake replacements for detected PII.

Design goals
------------
1. **Consistency**: the same original PII text always maps to the same fake
   value within a single processing run (and across runs with the same seed).
2. **Determinism**: given ``seed=42``, every run produces identical output.
3. **Format preservation**: fake values match the format of the original
   (Indian phone → Indian phone, SSN DDD-DD-DDDD → DDD-DD-DDDD, etc.).
4. **Validity**: generated values pass the same validators used for detection
   (fake credit cards pass Luhn, fake IPs are valid IPv4, etc.).
5. **Privacy**: no real personal information is used in replacements.

Architecture
------------
``ReplacementEngine`` maintains a mapping::

    {entity_type → {normalized_original → fake_value}}

The inner dict ensures that:
* "Rashi Patil" and "RASHI PATIL" both map to the same fake name.
* Two different people ("Rashi Patil" and "Rohan Dey") get different fake
  names.

Faker is seeded with the configured seed.  To get a different set of fake
values while keeping determinism, change the seed.

Credit card generation
-----------------------
We use a known test card number (4111 1111 1111 1111, which passes Luhn)
as the base and rotate through a small pool.  Alternatively we generate
valid Luhn-passing numbers synthetically.  We never generate real financial
credentials.
"""

from __future__ import annotations

import random
import re
from typing import Dict, Optional, Tuple

from faker import Faker

from src.models import PIIEntity, PIIType
from src.validators import normalize_card, _verhoeff_checksum_ok
from src.utils import get_logger

logger = get_logger(__name__)

# --------------------------------------------------------------------------- #
# Known Luhn-valid test card numbers (used as pool for credit-card replacement)#
# These are publicly documented test numbers — not real cards.                 #
# --------------------------------------------------------------------------- #
_TEST_CARDS = [
    "4111111111111111",  # Visa
    "4012888888881881",  # Visa
    "4222222222222",     # Visa (13-digit)
    "5500005555555559",  # Mastercard
    "5105105105105100",  # Mastercard
    "371449635398431",   # Amex
    "6011111111111117",  # Discover
    "3530111333300000",  # JCB
]


def _format_card(raw_digits: str, original: str) -> str:
    """
    Format *raw_digits* to match the grouping style of *original*.

    E.g. if original is "4111-1111-1111-1111" (hyphen-grouped),
    format the fake digits the same way.
    """
    sep = ""
    if " " in original:
        sep = " "
    elif "-" in original:
        sep = "-"
    if sep and len(raw_digits) == 16:
        return sep.join(
            [raw_digits[:4], raw_digits[4:8], raw_digits[8:12], raw_digits[12:]]
        )
    return raw_digits


class ReplacementEngine:
    """
    Generate and cache fake replacements for PII entities.

    Parameters
    ----------
    seed:
        RNG seed for Faker and the internal random generator.
        Same seed → same fake values.
    """

    def __init__(self, seed: int = 42) -> None:
        self.seed = seed
        self._faker = Faker(["en_US", "en_IN"])
        Faker.seed(seed)
        self._rng = random.Random(seed)

        # Two-level cache:  {PIIType → {normalized_original: fake_value}}
        self._cache: Dict[PIIType, Dict[str, str]] = {t: {} for t in PIIType}

        # Per-type counters for deterministic index selection
        self._counters: Dict[PIIType, int] = {t: 0 for t in PIIType}

    def get_replacement(self, entity: PIIEntity) -> str:
        """
        Return a fake replacement for *entity*, creating one if needed.

        The normalised value of *entity* is used as the cache key so that
        two entities with the same canonical PII receive the same replacement.

        Parameters
        ----------
        entity:
            A PIIEntity with ``normalized_value`` already set.

        Returns
        -------
        str
            A fake value in the same general format as the original.
        """
        key = entity.normalized_value
        cache = self._cache[entity.entity_type]

        if key not in cache:
            fake = self._generate(entity)
            cache[key] = fake
            logger.debug(
                "Generated new replacement for %s (key length %d chars).",
                entity.entity_type.value, len(key),
            )
        return cache[key]

    def populate_replacements(self, entities: list[PIIEntity]) -> None:
        """
        Populate the ``replacement`` field for each entity in-place.

        This is called once after merging so all replacements are generated
        in a single pass (and cached).
        """
        for entity in entities:
            entity.replacement = self.get_replacement(entity)

    # ----------------------------------------------------------------------- #
    # Generation dispatchers                                                    #
    # ----------------------------------------------------------------------- #

    def _generate(self, entity: PIIEntity) -> str:
        """Dispatch to the appropriate generator based on entity type."""
        generators = {
            PIIType.EMAIL: self._gen_email,
            PIIType.PHONE: self._gen_phone,
            PIIType.SSN: self._gen_ssn,
            PIIType.CREDIT_CARD: self._gen_credit_card,
            PIIType.IP_ADDRESS: self._gen_ip,
            PIIType.DOB: self._gen_dob,
            PIIType.FULL_NAME: self._gen_name,
            PIIType.COMPANY: self._gen_company,
            PIIType.ADDRESS: self._gen_address,
            PIIType.PAN: self._gen_pan,
            PIIType.AADHAAR: self._gen_aadhaar,
        }
        gen = generators.get(entity.entity_type)
        if gen is None:
            return f"[REDACTED_{entity.entity_type.value}]"
        return gen(entity)

    # ----------------------------------------------------------------------- #
    # Per-type generators                                                       #
    # ----------------------------------------------------------------------- #

    def _gen_email(self, entity: PIIEntity) -> str:
        """Generate a fake email that preserves domain structure."""
        original = entity.original_text
        # Try to preserve the domain TLD
        parts = original.lower().split("@")
        tld = "com"
        if len(parts) == 2:
            domain_parts = parts[1].split(".")
            tld = domain_parts[-1] if len(domain_parts) > 1 else "com"

        first = self._faker.first_name().lower()
        last = self._faker.last_name().lower()
        domains = ["example", "mail", "demo", "test", "sample"]
        domain = self._rng.choice(domains)
        return f"{first}.{last}@{domain}.{tld}"

    def _gen_phone(self, entity: PIIEntity) -> str:
        """Generate a fake phone number matching the original's format."""
        original = entity.original_text.strip()

        # Detect format features from original
        has_plus = original.startswith("+")
        has_parens = "(" in original and ")" in original
        sep = " "
        if "-" in re.sub(r"^\+\d+[-\s]", "", original):
            sep = "-"
        elif " " in original:
            sep = " "

        if has_plus and original.startswith("+91"):
            # Indian mobile number: +91 XXXXX XXXXX
            n1 = self._rng.randint(70000, 99999)
            n2 = self._rng.randint(10000, 99999)
            return f"+91{sep}{n1}{sep}{n2}"
        elif has_plus and original.startswith("+1"):
            area = self._rng.randint(200, 999)
            mid = self._rng.randint(200, 999)
            end = self._rng.randint(1000, 9999)
            return f"+1{sep}{area}{sep}{mid}{sep}{end}"
        elif has_parens:
            area = self._rng.randint(200, 999)
            mid = self._rng.randint(200, 999)
            end = self._rng.randint(1000, 9999)
            return f"({area}){sep}{mid}-{end}"
        else:
            # Generic 10-digit
            n1 = self._rng.randint(200, 999)
            n2 = self._rng.randint(100, 999)
            n3 = self._rng.randint(1000, 9999)
            return f"{n1}{sep}{n2}{sep}{n3}"

    def _gen_ssn(self, entity: PIIEntity) -> str:
        """Generate a fake SSN in DDD-DD-DDDD format."""
        # Avoid known-invalid areas
        while True:
            area = self._rng.randint(1, 899)
            if area != 666:
                break
        group = self._rng.randint(1, 99)
        serial = self._rng.randint(1, 9999)
        return f"{area:03d}-{group:02d}-{serial:04d}"

    def _gen_credit_card(self, entity: PIIEntity) -> str:
        """Return a test card number formatted like the original."""
        original = entity.original_text
        original_digits = "".join(c for c in original if c.isdigit())
        
        for _ in range(len(_TEST_CARDS)):
            idx = self._counters[PIIType.CREDIT_CARD] % len(_TEST_CARDS)
            self._counters[PIIType.CREDIT_CARD] += 1
            raw = _TEST_CARDS[idx]
            if raw != original_digits:
                return _format_card(raw, original)
                
        return _format_card(_TEST_CARDS[0], original)

    def _gen_ip(self, entity: PIIEntity) -> str:
        """Generate a fake private IPv4 address."""
        # Use RFC 1918 private ranges to avoid generating real public IPs
        block = self._rng.choice([
            (10, self._rng.randint(0, 255), self._rng.randint(0, 255), self._rng.randint(1, 254)),
            (172, self._rng.randint(16, 31), self._rng.randint(0, 255), self._rng.randint(1, 254)),
            (192, 168, self._rng.randint(0, 255), self._rng.randint(1, 254)),
        ])
        return ".".join(str(o) for o in block)

    def _gen_dob(self, entity: PIIEntity) -> str:
        """Generate a fake date in the same format as the original."""
        original = entity.original_text.strip()
        fake_dob = self._faker.date_of_birth(minimum_age=18, maximum_age=80)

        # Detect original format and reproduce it
        if re.match(r"\d{1,2}[/\-\.]\d{1,2}[/\-\.]\d{4}", original):
            sep = "/" if "/" in original else ("-" if "-" in original else ".")
            return f"{fake_dob.day:02d}{sep}{fake_dob.month:02d}{sep}{fake_dob.year}"
        elif re.match(r"\d{1,2}\s+\w+\s+\d{4}", original):
            months = [
                "January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December",
            ]
            # Abbreviation if original uses abbreviated month
            if len(original.split()[1]) <= 3:
                month_str = months[fake_dob.month - 1][:3]
            else:
                month_str = months[fake_dob.month - 1]
            return f"{fake_dob.day:02d} {month_str} {fake_dob.year}"
        elif re.match(r"\w+\s+\d{1,2},?\s+\d{4}", original):
            months = [
                "January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December",
            ]
            month_str = months[fake_dob.month - 1]
            return f"{month_str} {fake_dob.day:02d}, {fake_dob.year}"
        else:
            return fake_dob.strftime("%d/%m/%Y")

    def _gen_name(self, entity: PIIEntity) -> str:
        """Generate a fake full name."""
        return f"{self._faker.first_name()} {self._faker.last_name()}"

    def _gen_company(self, entity: PIIEntity) -> str:
        """Generate a fake company name."""
        original = entity.original_text
        # Preserve common suffixes (Pvt Ltd, Inc, Corp, LLC)
        suffix_match = re.search(
            r"\b(Pvt\.?\s*Ltd\.?|Private\s+Limited|Inc\.?|"
            r"Corp\.?|Corporation|LLC|LLP|Limited)\s*$",
            original,
            re.IGNORECASE,
        )
        base = self._faker.company()
        if suffix_match:
            return f"{base.split(',')[0]} {suffix_match.group(1)}"
        return base

    def _gen_address(self, entity: PIIEntity) -> str:
        """Generate a fake address."""
        return self._faker.address().replace("\n", ", ")

    def _gen_pan(self, entity: PIIEntity) -> str:
        """Generate a fake PAN (5 letters + 4 digits + 1 letter)."""
        letters1 = "".join(self._rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(5))
        digits = "".join(str(self._rng.randint(0, 9)) for _ in range(4))
        letter2 = self._rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ")
        return f"{letters1}{digits}{letter2}"

    def _gen_aadhaar(self, entity: PIIEntity) -> str:
        """Generate a fake Aadhaar number (12 digits, Verhoeff-valid, grouped 4-4-4)."""
        while True:
            first = str(self._rng.randint(2, 9))
            rest = "".join(str(self._rng.randint(0, 9)) for _ in range(10))
            body = first + rest
            for check in range(10):
                candidate = body + str(check)
                if _verhoeff_checksum_ok(candidate):
                    digits = candidate
                    break
            else:
                continue
            break
        original = entity.original_text
        sep = "-" if "-" in original else (" " if " " in original else "")
        if sep:
            return sep.join([digits[:4], digits[4:8], digits[8:]])
        return digits

    # ----------------------------------------------------------------------- #
    # Introspection / audit                                                     #
    # ----------------------------------------------------------------------- #

    def mapping_summary(self) -> Dict[str, int]:
        """Return count of cached replacements per type (no raw PII)."""
        return {t.value: len(cache) for t, cache in self._cache.items()}
