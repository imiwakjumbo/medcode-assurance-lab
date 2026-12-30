"""Fixtures for ANA-002: dashboard result rows across dates and statuses, with CSV-hostile text."""


def generate(write, task_dir):
    # 15 result rows over 3 collection dates and 2 statuses. Numeric values keep many
    # decimals (their JSON text is the exact repr); some results are qualitative text
    # containing commas and quotes so that CSV quoting is exercised.
    layout = [
        ("2026-03-04", "accepted", 5.401, "SYN-GLU"),
        ("2026-03-04", "rejected", 0.1, "SYN-CREA"),
        ("2026-03-04", "accepted", 'weak positive, "trace"', "SYN-UROBILINOGEN"),
        ("2026-03-04", "accepted", 3.141592653589793, "SYN-LD"),
        ("2026-03-04", "rejected", 1234567.891011, "SYN-CK"),
        ("2026-03-05", "accepted", 2.675, "SYN-CREA"),
        ("2026-03-05", "rejected", 'not "confirmed"', "SYN-HCG"),
        ("2026-03-05", "accepted", 1.005, "SYN-BILI"),
        ("2026-03-05", "accepted", 0.123456789012345, "SYN-FERRITIN"),
        ("2026-03-05", "accepted", 42, "SYN-GLU"),
        ("2026-03-05", "rejected", 99.99, "SYN-NA"),
        ("2026-03-06", "rejected", 7.7, "SYN-K"),
        ("2026-03-06", "accepted", "negative", "SYN-UROBILINOGEN"),
        ("2026-03-06", "rejected", 0.30000000000000004, "SYN-CA"),
        ("2026-03-06", "accepted", 12.5, "SYN-GLU"),
    ]
    rows = []
    for index, (collected, status, value, analyte) in enumerate(layout, start=1):
        rows.append({
            "record_id": f"RES-{index:04d}",
            "patient_id": f"pat-{(index % 5) + 1:03d}",
            "collected_date": collected,
            "status": status,
            "analyte": analyte,
            "value": value,
        })
    assert len(rows) == 15
    assert len({r["collected_date"] for r in rows}) == 3
    assert {r["status"] for r in rows} == {"accepted", "rejected"}
    write("results.json", rows)
