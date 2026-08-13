"""
detector.py
-----------
Abstract base class for all PII detectors.

Every concrete detector (EmailDetector, PhoneDetector, NERDetector, …) must
subclass ``BaseDetector`` and implement the ``detect`` method.

Why use an ABC?
---------------
* Forces a consistent interface across all 9+ detector types.
* Makes the pipeline in ``redactor.py`` type-safe: it holds a
  ``list[BaseDetector]`` and calls ``detect`` on each.
* Adding a new PII type (e.g. ``PassportDetector``) only requires:
  1. Subclassing ``BaseDetector``.
  2. Implementing ``detect``.
  3. Registering the new instance in ``redactor.py``.
  No changes to any other file are necessary.

Example usage
-------------
>>> class MyDetector(BaseDetector):
...     def detect(self, text: str) -> list[PIIEntity]:
...         return []
...
>>> d = MyDetector(name="MyDetector", pii_types=frozenset({"EMAIL"}))
>>> d.detect("hello world")
[]
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import FrozenSet, List

from src.models import PIIEntity


class BaseDetector(ABC):
    """
    Abstract base class for PII detectors.

    Parameters
    ----------
    name:
        Human-readable name used in logging (e.g. ``"EmailDetector"``).
    pii_types:
        The set of ``PIIType`` *string values* this detector can produce.
        Used by the pipeline to decide which detectors to run for a given
        ``Config.supported_pii_types`` setting.
    """

    def __init__(self, name: str, pii_types: FrozenSet[str]) -> None:
        self.name = name
        self.pii_types = pii_types

    @abstractmethod
    def detect(self, text: str) -> List[PIIEntity]:
        """
        Detect PII in *text* and return a list of ``PIIEntity`` objects.

        Parameters
        ----------
        text:
            The full document text (not a single paragraph).  Character
            offsets in returned entities must reference *this* string.

        Returns
        -------
        list[PIIEntity]
            May be empty if no PII of this detector's types is found.
            Entities must NOT overlap *within a single detector's output*;
            inter-detector overlaps are handled by ``EntityMerger``.
        """
        ...

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(types={self.pii_types})"
