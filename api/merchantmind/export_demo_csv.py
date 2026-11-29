"""Export the exact synthetic fixtures used by the demo, without a database connection."""
import csv
from pathlib import Path

from .seed import FIXTURES, fixture_rows


def main():
    output = Path("data/synthetic")
    output.mkdir(parents=True, exist_ok=True)
    for fixture in FIXTURES:
        for table, rows in fixture_rows(fixture).items():
            if not rows:
                continue
            path = output / f"{fixture.id}_{table.name}.csv"
            with path.open("w", newline="", encoding="utf-8") as file:
                writer = csv.DictWriter(file, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
    print(f"Exported synthetic fixtures to {output}")


if __name__ == "__main__":
    main()
