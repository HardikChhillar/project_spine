"""python -m boq --data data --measurements data/measurements.csv --out out"""
import argparse
import csv
from pathlib import Path

from .graph import ActivityGraph
from .pipeline import BoqPipeline
from .repository import Catalog, load_measurements, load_overrides


def _write(path: Path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)


def main() -> None:
    p = argparse.ArgumentParser(description="Measurements -> BOQ/BOM")
    p.add_argument("--data", default="data")
    p.add_argument("--measurements", default="data/measurements.csv")
    p.add_argument("--overrides", default="data/overrides.csv", help="item_id,activity_id human decisions")
    p.add_argument("--out", default="out")
    a = p.parse_args()

    catalog = Catalog.load(a.data)
    edges = Path(a.data) / "edges.csv"
    graph = ActivityGraph.load(edges, catalog) if edges.exists() else None
    report = BoqPipeline(catalog, overrides=load_overrides(a.overrides), graph=graph).run(
        load_measurements(a.measurements))

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    _write(out / "boq.csv", ["activity_id", "name", "unit", "quantity", "rate_id", "rate", "amount", "rate_source", "is_sample"],
           [[l.activity_id, l.name, l.unit, l.quantity, l.rate_id, l.rate, l.amount, l.rate_source, l.is_sample] for l in report.boq])
    _write(out / "bom.csv", ["material", "unit", "quantity"], [[m, u, q] for (m, u), q in report.bom.items()])
    _write(out / "audit_log.csv", ["item_id", "description", "status", "activity_id", "score", "quantity", "unit", "note"],
           [[r.item_id, r.description, r.status, r.activity_id, round(r.score, 3), r.quantity, r.unit, r.note] for r in report.audit])
    _write(out / "review_queue.csv", ["item_id", "description", "status", "top_candidates", "why"],
           [[r.item_id, r.description, r.status, " | ".join(f"{i}:{s}" for i, s in r.candidates), r.note] for r in report.review_queue])

    _write(out / "warnings.csv", ["warning"], [[w] for w in report.warnings])
    print(f"BOQ lines: {len(report.boq)} | total (SAMPLE rates): {report.total_cost:,.2f}")
    print(f"Completeness warnings: {len(report.warnings)}")
    print(f"Needs human review: {len(report.review_queue)} item(s) -> {out / 'review_queue.csv'}")


if __name__ == "__main__":
    main()
