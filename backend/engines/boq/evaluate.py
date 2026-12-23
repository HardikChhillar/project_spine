"""Evaluate matcher accuracy and abstention on a labelled CSV phrase set.

Run with: python -m boq.evaluate data/golden_holdout.csv data/golden_stress.csv
Use expected id NONE for out-of-catalog phrases and AMBIGUOUS for phrases that
should be sent to a human rather than automatically accepted.
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List

from .matcher import Matcher
from .models import Query
from .repository import Catalog


def evaluate(catalog: Catalog, rows: Iterable[dict], matcher: Matcher | None = None) -> Dict:
    model = matcher or Matcher(catalog)
    positives = top1 = top3 = auto_accepted = wrong_auto = 0
    negatives = negatives_refused = ambiguous = ambiguous_reviewed = 0
    by_domain: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
    failures: List[dict] = []

    for row in rows:
        expected = row["expected_activity_id"].strip()
        result = model.match(Query(
            row["description"], row["measure_as"], row.get("element_type") or None))
        candidate_ids = [activity_id for activity_id, _ in result.candidates]
        if expected in ("NONE", "AMBIGUOUS"):
            if expected == "NONE":
                negatives += 1
                safe = not result.accepted
                negatives_refused += safe
            else:
                ambiguous += 1
                safe = not result.accepted
                ambiguous_reviewed += safe
            if not safe:
                wrong_auto += 1
                failures.append({
                    **row, "got": result.activity_id, "status": result.status,
                    "why": f"expected safe abstention for {expected}",
                })
            continue

        if expected not in catalog.activities:
            raise ValueError(f"Unknown expected activity id: {expected}")
        positives += 1
        domain = catalog.activities[expected].domain or "Uncategorized"
        by_domain[domain][1] += 1
        matched = result.activity_id == expected
        top1 += matched
        top3 += expected in candidate_ids
        by_domain[domain][0] += matched
        if result.accepted:
            auto_accepted += 1
            if not matched:
                wrong_auto += 1
        if not matched:
            failures.append({
                **row, "got": result.activity_id, "status": result.status,
                "candidates": candidate_ids,
                "why": "; ".join(result.reasons),
            })

    return {
        "positives": positives, "top1": top1, "top3": top3,
        "auto_accepted": auto_accepted, "wrong_auto": wrong_auto,
        "negatives": negatives, "negatives_refused": negatives_refused,
        "ambiguous": ambiguous, "ambiguous_reviewed": ambiguous_reviewed,
        "by_domain": dict(by_domain), "failures": failures,
    }


def report(results: Dict, label: str) -> str:
    n = results["positives"]
    top1_pct = results["top1"] / n if n else 0
    top3_pct = results["top3"] / n if n else 0
    lines = [
        f"{label}: positive items={n}, top1={results['top1']}/{n} ({top1_pct:.0%}), "
        f"top3={results['top3']}/{n} ({top3_pct:.0%}), "
        f"auto-accepted={results['auto_accepted']}/{n}",
        f"wrong auto-accepts={results['wrong_auto']}; "
        f"out-of-catalog refused={results['negatives_refused']}/{results['negatives']}; "
        f"ambiguous sent to review={results['ambiguous_reviewed']}/{results['ambiguous']}",
        "top1 by domain: " + ", ".join(
            f"{domain}: {hit}/{total}"
            for domain, (hit, total) in sorted(results["by_domain"].items())),
    ]
    for failure in results["failures"]:
        lines.append(
            f"  - {failure['description']!r} [{failure['measure_as']}] "
            f"expected {failure['expected_activity_id']}, got {failure['got']} "
            f"({failure['status']}): {failure['why']}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("phrase_sets", nargs="+", help="CSV file(s) with labelled phrases")
    parser.add_argument("--data", default="data", help="catalog directory")
    args = parser.parse_args()
    catalog = Catalog.load(args.data)
    for filename in args.phrase_sets:
        path = Path(filename)
        with path.open(newline="", encoding="utf-8") as fh:
            results = evaluate(catalog, csv.DictReader(fh))
        print(report(results, str(path)))


if __name__ == "__main__":
    main()
