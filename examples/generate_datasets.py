"""Regenerate the three deterministic, synthetic demo datasets."""

from __future__ import annotations

import csv
import random
from datetime import date, timedelta
from pathlib import Path


OUTPUT = Path(__file__).resolve().parent / "datasets"
RANDOM = random.Random(42)


def write_csv(filename: str, headers: list[str], rows: list[list[object]]) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with (OUTPUT / filename).open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(headers)
        writer.writerows(rows)


def retail_sales() -> None:
    categories = ["Electronics", "Furniture", "Office", "Accessories"]
    regions = ["North", "South", "East", "West"]
    rows = []
    for index in range(1, 121):
        quantity = 1 + index % 7
        price = round(12.5 + (index * 17 % 450), 2)
        rows.append([
            f"ORD-{index:04d}",
            (date(2026, 1, 1) + timedelta(days=index * 2)).isoformat(),
            categories[index % len(categories)],
            regions[(index // 3) % len(regions)],
            quantity,
            price,
            "" if index == 19 else round(quantity * price, 2),
            "yes" if index % 13 == 0 else "no",
        ])
    rows[39] = rows[38].copy()  # A deliberate duplicate for cleaning demonstrations.
    write_csv("retail_sales.csv", ["order_id", "order_date", "category", "region", "quantity", "unit_price", "sales", "returned"], rows)


def student_performance() -> None:
    programs = ["Computer Science", "Civil Engineering", "Electrical Engineering", "Business"]
    rows = []
    for index in range(1, 101):
        attendance = round(62 + (index * 11 % 39) + RANDOM.random(), 1)
        assignment = round(45 + (index * 7 % 54) + RANDOM.random(), 1)
        exam = round(max(0, min(100, assignment * 0.55 + attendance * 0.35 + RANDOM.uniform(-12, 12))), 1)
        rows.append([
            f"STU-{index:04d}",
            "not-a-date" if index == 27 else (date(2025, 9, 1) + timedelta(days=index % 14)).isoformat(),
            programs[index % len(programs)],
            1 + index % 5,
            "" if index == 21 else attendance,
            assignment,
            exam,
            "yes" if exam >= 50 else "no",
        ])
    rows[59] = rows[58].copy()
    write_csv("student_performance.csv", ["student_id", "enrollment_date", "program", "year", "attendance_pct", "assignment_avg", "exam_score", "passed"], rows)


def industrial_sensors() -> None:
    machines = ["Press-01", "Press-02", "Lathe-01", "CNC-03", "Weld-02"]
    sites = ["Plant A", "Plant B", "Plant C"]
    rows = []
    for index in range(1, 121):
        temperature = round(54 + 12 * RANDOM.random(), 2)
        vibration = round(1.2 + 2.3 * RANDOM.random(), 3)
        pressure = round(92 + 18 * RANDOM.random(), 2)
        if index in {33, 88}:
            temperature = 118.5  # Deliberate outliers for profiling and cleanup.
        rows.append([
            "bad-timestamp" if index == 44 else (date(2026, 3, 1) + timedelta(hours=index * 3)).isoformat() + "T00:00:00",
            machines[index % len(machines)],
            sites[(index // 2) % len(sites)],
            temperature,
            "" if index == 51 else vibration,
            pressure,
            "alert" if temperature > 80 or vibration > 3.1 else "normal",
        ])
    rows[99] = rows[98].copy()
    write_csv("industrial_sensors.csv", ["timestamp", "machine_id", "site", "temperature_c", "vibration_mm_s", "pressure_kpa", "status"], rows)


if __name__ == "__main__":
    retail_sales()
    student_performance()
    industrial_sensors()
    print(f"Generated demo CSV files in {OUTPUT}")
