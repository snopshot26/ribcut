"""Compare independent coupon and plain gauge predictions with full parts."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path

import fit


PLAN = ("series,builds,manifest_sha256,insert_lot,printer,material_batch,"
        "orientation,slicer_profile,gauge_design,method,acceptance").split(",")
GAUGE = [field for field in fit.HEADER if field != "kind"]
MIN_TRIALS = 3


def read_csv(raw, header, name, check):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    try:
        if next(reader, None) != header:
            raise ValueError(f"expected the exact {name} header")
        for cells in reader:
            if len(cells) != len(header):
                raise ValueError(f"expected {len(header)} columns, got {len(cells)}")
            check(dict(zip(header, (cell.strip() for cell in cells))))
    except (ValueError, csv.Error) as exc:
        raise ValueError(f"{name} line {reader.line_num}: {exc}") from exc


def schedule(raw, digest):
    plans = {}

    def add(row):
        for field, value in row.items():
            if not value or not value.isprintable():
                raise ValueError(f"expected a nonempty printable {field}")
        if row["manifest_sha256"] != digest:
            raise ValueError("manifest_sha256 does not match this trial run")
        if row["series"] in plans:
            raise ValueError("duplicate series")
        builds = row["builds"].split()
        if len(builds) != len(set(builds)):
            raise ValueError("duplicate build")
        plans[row["series"]] = dict(row, builds=builds)

    read_csv(raw, PLAN, "series-plan.csv", add)
    return plans


def collect(plans, trials, log, controls):
    groups = {(series, build): {} for series, plan in plans.items() for build in plan["builds"]}
    codes = set()

    def group(series, build):
        if (series, build) not in groups:
            raise ValueError(f"unplanned series/build {series!r}/{build!r}")
        return groups[series, build]

    for series, builds in fit.observations(log, trials).items():
        for build, rows in builds.items():
            group(series, build).update(rows)
            codes.update(row["code"] for row in rows.values())

    def add(row):
        # Reuse the coupon measurement rules on a copy. A gauge has no kind
        # column and never enters the coupon/part log or its comparison.
        trial = fit.validate(dict(row, kind="coupon"), trials)
        rows = group(row["series"], row["build"])
        if (trial, "gauge") in rows:
            raise ValueError(f"duplicate gauge for trial {trial}")
        if row["code"] in codes:
            raise ValueError(f"duplicate specimen code {row['code']!r}")
        codes.add(row["code"])
        rows[trial, "gauge"] = row

    read_csv(controls, GAUGE, "gauge-log.csv", add)
    return groups


def compare(coupon, gauge, part):
    predictions = fit.outcome(coupon, gauge)
    if predictions in ("false_accept", "false_reject"):
        predictions = "disagree"
    return dict(coupon=coupon, gauge=gauge, part=part, predictions=predictions,
                coupon_vs_part=fit.outcome(coupon, part), gauge_vs_part=fit.outcome(gauge, part))


def summarize(rows):
    predictions = [row["predictions"] for row in rows]
    binary = set(fit.OUTCOMES.values())
    complete = [row for row in rows if row["coupon_vs_part"] in binary and row["gauge_vs_part"] in binary]
    matches = {method: sum(row[method]["verdict"] == row["part"]["verdict"] for row in complete)
               for method in ("coupon", "gauge")}
    return dict(expected=len(rows), complete=len(complete), matches_on_complete=matches,
                missing_gauges=sum(row["gauge"] is None for row in rows),
                comparable_predictions=len(rows) - predictions.count("missing") - predictions.count("inconclusive"),
                disagreements=predictions.count("disagree"),
                coupon_vs_part=fit.counts([dict(outcome=row["coupon_vs_part"]) for row in rows]),
                gauge_vs_part=fit.counts([dict(outcome=row["gauge_vs_part"]) for row in rows]))


def evaluate(trials_directory, plan, log, controls):
    raw = (Path(trials_directory) / "manifest.json").read_bytes()
    trials = fit.labels(raw)
    digest = hashlib.sha256(raw).hexdigest()
    inputs = {name: Path(path).read_bytes() for name, path in
              (("plan", plan), ("fit", log), ("gauge", controls))}
    plans = schedule(inputs["plan"], digest)
    groups = collect(plans, trials, inputs["fit"], inputs["gauge"])
    rows, series = [], []
    for name, spec in plans.items():
        results = []
        for build in spec["builds"]:
            specimens = groups[name, build]
            for trial, diameter in trials.items():
                result = compare(*(specimens.get((trial, kind)) for kind in ("coupon", "gauge", "part")))
                results.append(dict(series=name, build=build, trial=trial, nominal_mm=diameter, **result))
        series.append(dict(plan=spec, totals=summarize(results)))
        rows.extend(results)

    totals = summarize(rows)
    comparisons = (totals["coupon_vs_part"], totals["gauge_vs_part"])
    if any(item["false_accepts"] for item in comparisons):
        status, code = "false_accept", 1
    elif (not plans or len(trials) < MIN_TRIALS
          or any(len(spec["builds"]) < fit.MIN_BUILDS for spec in plans.values())
          or any(item["agreement"] != len(rows) for item in comparisons)):
        status, code = "inconclusive", 3
    else:
        status, code = "agreement", 0
    return dict(status=status, exit_code=code, trials_manifest_sha256=digest,
                log_sha256={key: hashlib.sha256(data).hexdigest() for key, data in inputs.items()},
                totals=totals, series=series, rows=rows)


def render(report):
    lines = [f"Gauge comparison: {report['status'].replace('_', ' ')}",
             f"Trial manifest SHA-256: {report['trials_manifest_sha256']}",
             f"Requires at least {fit.MIN_BUILDS} builds per series and {MIN_TRIALS} diameters. "
             "No diameter recommendation or strength assessment."]

    def summary(title, totals):
        lines.append(f"{title}: {totals['complete']}/{totals['expected']} complete triples, "
                     f"missing gauges {totals['missing_gauges']}, "
                     f"predictions disagree {totals['disagreements']}/{totals['comparable_predictions']}")
        matches = totals["matches_on_complete"]
        lines.append(f"  matches on complete triples: coupon {matches['coupon']}, gauge {matches['gauge']}")
        for method in ("coupon", "gauge"):
            lines.append(f"  {method} vs part: " + fit.summary(totals[f"{method}_vs_part"]))

    summary("Overall", report["totals"])
    for item in report["series"]:
        spec = item["plan"]
        summary(f"Series {spec['series']} ({len(spec['builds'])} builds)", item["totals"])
    for row in report["rows"]:
        verdicts = " ".join(f"{kind}={row[kind]['verdict'] if row[kind] else 'missing'}"
                            for kind in ("coupon", "gauge", "part"))
        lines.append(f"{row['series']} / {row['build']} / {row['trial']} ({row['nominal_mm']:g} mm)  "
                     f"{verdicts}  predictions={row['predictions']}  "
                     f"coupon_vs_part={row['coupon_vs_part']} gauge_vs_part={row['gauge_vs_part']}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("trials", help="original trial folder containing manifest.json")
    parser.add_argument("plan", help="series-plan.csv")
    parser.add_argument("fit_log", help="fit-log.csv")
    parser.add_argument("gauge_log", help="gauge-log.csv")
    parser.add_argument("--json", action="store_true", help="include plans and raw readings")
    args = parser.parse_args()
    try:
        report = evaluate(args.trials, args.plan, args.fit_log, args.gauge_log)
    except (OSError, ValueError, OverflowError) as exc:
        parser.error(str(exc))
    output = json.dumps(report, indent=2, allow_nan=False) if args.json else render(report)
    try:
        print(output)
    except UnicodeEncodeError:
        print(output.encode("ascii", errors="backslashreplace").decode("ascii"))
    return report["exit_code"]


if __name__ == "__main__":
    raise SystemExit(main())
