"""
entity_merger.py
----------------
Merge and de-duplicate PII entities from multiple detectors.

Problem
-------
Different detectors may produce overlapping spans.  For example:
* The NERDetector might label "ABC Technologies" as COMPANY [12:28].
* The RegexDetector might find "+91 9876543210" as PHONE [30:44].
* Both might (rarely) overlap on something like "123 Main St" which the
  address heuristic and the NER model both flag.

We must produce a clean, non-overlapping list of entities before applying
replacements, because applying two different replacements to the same span
would corrupt the document.

Conflict-resolution strategy
-----------------------------
1. Collect all entities from all detectors.
2. Sort by start position (ascending), then confidence (descending), then
   span length (descending — more specific wins).
3. Iterate in order.  If an entity does NOT overlap with the last kept
   entity, add it.
4. If it DOES overlap:
   a. If the new entity has higher confidence → replace the last kept.
   b. If the new entity is fully contained within the last kept AND has
      the same or lower confidence → discard the new entity.
   c. If the last kept entity is fully contained within the new entity AND
      the new entity has equal or lower confidence → keep the shorter,
      more specific one (the existing one).
   d. Otherwise (partial overlap, equal confidence) → prefer the longer
      span (covers more PII).
5. Entities below the configured confidence threshold are removed after
   merging.

This strategy is deterministic and documented, making the pipeline
reproducible and explainable.
"""

from __future__ import annotations

from typing import Dict, List

from src.models import PIIEntity
from src.utils import get_logger, count_by_type

logger = get_logger(__name__)


class EntityMerger:
    """
    Merge entities from multiple detectors into a clean, ordered,
    non-overlapping list.

    Parameters
    ----------
    confidence_thresholds:
        ``{entity_type_str: min_confidence}`` — entities below their
        threshold are dropped after merging.
    """

    def __init__(self, confidence_thresholds: Dict[str, float]) -> None:
        self.confidence_thresholds = confidence_thresholds

    def merge(self, entity_lists: List[List[PIIEntity]]) -> List[PIIEntity]:
        """
        Merge entities from all detectors.

        Parameters
        ----------
        entity_lists:
            One list per detector (each already internally non-overlapping).

        Returns
        -------
        list[PIIEntity]
            Globally sorted, non-overlapping, confidence-filtered entities.
        """
        # Flatten
        all_entities: List[PIIEntity] = []
        for lst in entity_lists:
            all_entities.extend(lst)

        if not all_entities:
            logger.info("No PII entities detected across all detectors.")
            return []

        # Apply confidence thresholds
        filtered = self._apply_thresholds(all_entities)
        logger.debug(
            "After threshold filtering: %d entities (from %d).",
            len(filtered), len(all_entities),
        )

        # Sort: start ASC, confidence DESC, length DESC
        sorted_entities = sorted(
            filtered,
            key=lambda e: (e.start, -e.confidence, -(e.end - e.start)),
        )

        # Greedy non-overlapping selection with conflict resolution
        resolved = self._resolve_overlaps(sorted_entities)

        # Final sort by start position
        resolved.sort(key=lambda e: e.start)

        counts = count_by_type(resolved)
        logger.info("Entity merge complete. %d entities kept: %s", len(resolved), counts)
        return resolved

    # ----------------------------------------------------------------------- #
    # Private helpers                                                           #
    # ----------------------------------------------------------------------- #

    def _apply_thresholds(self, entities: List[PIIEntity]) -> List[PIIEntity]:
        """Drop entities below the configured confidence threshold."""
        kept = []
        for ent in entities:
            type_str = ent.entity_type.value
            threshold = self.confidence_thresholds.get(type_str, 0.0)
            if ent.confidence >= threshold:
                kept.append(ent)
            else:
                logger.debug(
                    "Dropped %s at [%d:%d] (confidence %.2f < threshold %.2f).",
                    type_str, ent.start, ent.end, ent.confidence, threshold,
                )
        return kept

    def _resolve_overlaps(self, entities: List[PIIEntity]) -> List[PIIEntity]:
        """
        Greedy left-to-right scan to produce non-overlapping entity list.

        The input *entities* is assumed sorted by (start ASC, confidence DESC,
        length DESC).
        """
        if not entities:
            return []

        kept: List[PIIEntity] = [entities[0]]

        for candidate in entities[1:]:
            last = kept[-1]

            if candidate.start >= last.end:
                # No overlap — straightforward add
                kept.append(candidate)
                continue

            # Overlap detected between `last` and `candidate`
            # Decide which one to keep:
            winner = self._pick_winner(last, candidate)
            if winner is candidate:
                kept[-1] = candidate  # Replace last with better candidate
            # else: keep `last` (do nothing)

        return kept

    @staticmethod
    def _pick_winner(existing: PIIEntity, candidate: PIIEntity) -> PIIEntity:
        """
        Choose which of two overlapping entities to keep.

        Priority rules (in order):
        1. Higher confidence wins.
        2. Source priority: regex > ner (regex is more precise for structured PII).
        3. Longer span wins (more specific).
        4. Lower start position wins (arrived first).
        """
        # Rule 1: confidence
        if candidate.confidence > existing.confidence + 0.05:
            logger.debug(
                "Overlap: keeping %s [%d:%d] over %s [%d:%d] (confidence).",
                candidate.entity_type.value, candidate.start, candidate.end,
                existing.entity_type.value, existing.start, existing.end,
            )
            return candidate
        if existing.confidence > candidate.confidence + 0.05:
            return existing

        # Rule 2: source priority
        _SOURCE_RANK = {"regex": 0, "validator": 1, "ner": 2}
        if _SOURCE_RANK.get(candidate.source, 99) < _SOURCE_RANK.get(existing.source, 99):
            return candidate
        if _SOURCE_RANK.get(existing.source, 99) < _SOURCE_RANK.get(candidate.source, 99):
            return existing

        # Rule 3: longer span
        if (candidate.end - candidate.start) > (existing.end - existing.start):
            return candidate

        # Rule 4: keep existing (arrived first in sort order = lower start)
        return existing
