"""Fixtures for ANA-001: received specimen records with accepted/rejected statuses."""


def generate(write, task_dir):
    # 12 received records: 7 accepted, 5 rejected (accepted + rejected == 12).
    statuses = [
        "accepted", "rejected", "accepted", "accepted", "rejected", "accepted",
        "rejected", "accepted", "accepted", "rejected", "accepted", "rejected",
    ]
    sites = ["site-alpha", "site-beta", "site-gamma"]
    rows = []
    for index, status in enumerate(statuses, start=1):
        rows.append({
            "record_id": f"SPC-{index:04d}",
            "status": status,
            "collected_date": f"2026-02-{(index % 3) + 9:02d}",
            "site": sites[index % 3],
            "value": round(3.0 + index * 0.37, 2),
        })
    assert len(rows) == 12
    assert sum(1 for r in rows if r["status"] == "accepted") + sum(1 for r in rows if r["status"] == "rejected") == 12
    write("received.json", rows)
    # Edge case: an empty batch must not divide by zero.
    write("received_empty.json", [])
