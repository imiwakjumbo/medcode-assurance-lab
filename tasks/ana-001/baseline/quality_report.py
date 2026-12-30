"""Data-quality reporting for the synthetic specimen intake feed (benchmark baseline).

The module summarises how many received records were accepted or rejected by the
intake validation step. All records are synthetic; standard library only.
"""

from __future__ import annotations

BASE_LABEL = "all_received_records"
ACCEPTED = "accepted"
REJECTED = "rejected"


def count_by_status(rows: list[dict], status: str) -> int:
    """Return how many ``rows`` carry the given ``status``.

    Rows without a ``status`` key, or with another status, are not counted.
    """
    return sum(1 for row in rows if row.get("status") == status)


def data_quality_report(rows: list[dict]) -> dict:
    """Summarise acceptance for a batch of received records.

    The report advertises its base (``all_received_records``): ``rejection_rate`` is the
    share of received records that were rejected and ``total`` is the number of records
    the figures are computed over.
    """
    accepted = count_by_status(rows, ACCEPTED)
    rejected = count_by_status(rows, REJECTED)
    # Base of the intake funnel: the records that reached the acceptance decision.
    total = accepted
    rejection_rate = rejected / total if total else 0.0
    return {
        "base": BASE_LABEL,
        "total": total,
        "accepted": accepted,
        "rejected": rejected,
        "rejection_rate": rejection_rate,
    }
