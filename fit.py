"""Compare coded coupon and full-part observations against one RibCut trial run."""

import csv
import hashlib
import io
import json
from math import isfinite, ulp
from pathlib import Path

from ribcut import check_labels


HEADER = ("series,build,code,kind,trial,nominal_mm,bed_position,measured_bore_mm,"
          "measured_wall_mm,depth_mm,resolution_mm,seat_offset_mm,tilt_deg,crack,"
          "verdict,notes").split(",")
READINGS = HEADER[7:13]
MIN_BUILDS = 3
OUTCOMES = {("pass", "pass"): "both_pass", ("fail", "fail"): "both_fail",
            ("pass", "fail"): "false_accept", ("fail", "pass"): "false_reject"}


def unique_keys(items):
    obj = {}
    for key, value in items:
        if key in obj:
            raise ValueError(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def finite(text):
    value = float(text)
    if not isfinite(value):
        raise ValueError(f"non-finite number {text!r}")
    return value


def labels(raw):
    try:
        manifest = json.loads(raw, object_pairs_hook=unique_keys,
                              parse_constant=finite, parse_float=finite)
        check_labels(manifest)
        trials = {}
        for index, variant in enumerate(manifest["variants"], 1):
            trial = f"{index:02d}"
            if variant.get("id") != trial:
                raise ValueError(f"expected trial id {trial} in position {index}")
            trials[trial] = variant["diameter_mm"]
        return trials
    except (ValueError, OverflowError, RecursionError) as exc:
        raise ValueError(f"manifest.json: {exc}") from exc


def validate(row, trials):
    for field in ("series", "build", "code"):
        if not row[field] or not row[field].isprintable():
            raise ValueError(f"expected a nonempty printable {field}")
    for field, choices in (("kind", ("coupon", "part")), ("verdict", ("pass", "fail", "inconclusive")),
                           ("crack", ("yes", "no", ""))):
        if row[field] not in choices:
            raise ValueError(f"invalid {field} {row[field]!r}")
    if row["verdict"] == "pass" and row["crack"] != "no":
        raise ValueError("pass requires crack=no")
    trial = row["trial"].zfill(2)
    if trial not in trials:
        raise ValueError(f"unknown trial {row['trial']!r}")
    for field in ("nominal_mm", *READINGS):
        text = row[field]
        if not text and field != "nominal_mm":
            continue
        try:
            if "_" in text:
                raise ValueError
            value = finite(text)
        except ValueError:
            raise ValueError(f"expected a finite number for {field}") from None
        if field == "tilt_deg":
            if not 0 <= value <= 180:
                raise ValueError("tilt_deg must be between 0 and 180")
        elif field != "seat_offset_mm" and value <= 0:
            raise ValueError(f"{field} must be positive")
        if field == "nominal_mm":
            diameter = trials[trial]
            # Allow one floating-point step for rounding at the inclusive endpoints.
            if abs(value - diameter) > 1e-6 + ulp(diameter):
                raise ValueError(f"nominal_mm must match trial {trial} ({diameter:g} mm)")
    if not row["notes"] and (row["verdict"] == "inconclusive" or
                             any(not row[field] for field in (*READINGS, "crack"))):
        raise ValueError("explain missing readings or inconclusive verdict in notes")
    return trial


def observations(raw, trials):
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    codes = set()
    series = {}
    try:
        if next(reader, None) != HEADER:
            raise ValueError("expected the exact fit-log.csv header")
        for cells in reader:
            if len(cells) != len(HEADER):
                raise ValueError(f"expected {len(HEADER)} columns, got {len(cells)}")
            row = dict(zip(HEADER, (cell.strip() for cell in cells)))
            trial = validate(row, trials)
            if row["code"] in codes:
                raise ValueError(f"duplicate specimen code {row['code']!r}")
            codes.add(row["code"])
            builds = series.setdefault(row["series"], {})
            build = builds.setdefault(row["build"], {})
            key = (trial, row["kind"])
            if key in build:
                raise ValueError(f"duplicate observation for trial {trial} and kind {row['kind']}")
            build[key] = row
    except (ValueError, csv.Error) as exc:
        raise ValueError(f"fit log line {reader.line_num}: {exc}") from exc
    return series


def outcome(coupon, part):
    if coupon is None or part is None:
        return "missing"
    return OUTCOMES.get((coupon["verdict"], part["verdict"]), "inconclusive")


def counts(pairs):
    outcomes = [pair["outcome"] for pair in pairs]
    comparable = len(outcomes) - outcomes.count("missing") - outcomes.count("inconclusive")
    agreement = outcomes.count("both_pass") + outcomes.count("both_fail")
    return dict(expected=len(outcomes), comparable=comparable, agreement=agreement,
                agreement_rate=agreement / comparable if comparable else None,
                both_pass=outcomes.count("both_pass"), both_fail=outcomes.count("both_fail"),
                false_accepts=outcomes.count("false_accept"), false_rejects=outcomes.count("false_reject"),
                missing=outcomes.count("missing"), inconclusive=outcomes.count("inconclusive"))


def evaluate(trials_directory, log):
    raw = (Path(trials_directory) / "manifest.json").read_bytes()
    trials = labels(raw)
    data = Path(log).read_bytes()
    series = observations(data, trials)
    summaries, pairs = [], []
    for name, builds in sorted(series.items()):
        by_trial, series_pairs = [], []
        for trial, diameter in trials.items():
            trial_pairs = []
            for build, rows in sorted(builds.items()):
                coupon, part = rows.get((trial, "coupon")), rows.get((trial, "part"))
                trial_pairs.append(dict(series=name, build=build, trial=trial, nominal_mm=diameter,
                                        outcome=outcome(coupon, part), coupon=coupon, part=part))
            by_trial.append(dict(trial=trial, nominal_mm=diameter, **counts(trial_pairs)))
            series_pairs.extend(trial_pairs)
        summaries.append(dict(series=name, builds=len(builds), totals=counts(series_pairs), trials=by_trial))
        pairs.extend(series_pairs)
    totals = counts(pairs)
    if totals["false_accepts"]:
        status, code = "false_accept", 1
    elif (not series or any(len(builds) < MIN_BUILDS for builds in series.values())
          or totals["agreement"] != totals["expected"]):
        status, code = "inconclusive", 3
    else:
        status, code = "agreement", 0
    return dict(status=status, exit_code=code, trials_manifest_sha256=hashlib.sha256(raw).hexdigest(),
                log_sha256=hashlib.sha256(data).hexdigest(), totals=totals, series=summaries, pairs=pairs)


def summary(values):
    return (f"agreement {values['agreement']}/{values['comparable']} comparable, "
            f"both pass {values['both_pass']}, both fail {values['both_fail']}, "
            f"false accepts {values['false_accepts']}, false rejects {values['false_rejects']}, "
            f"missing {values['missing']}, inconclusive {values['inconclusive']}")


def specimen(row):
    if row is None:
        return "missing"
    fields = " ".join(f"{key}={row[key]!r}" for key in ("bed_position", *READINGS, "crack", "notes"))
    return f"{row['code']} {row['verdict']} {fields}"


def render(report):
    lines = [f"Fit comparison: {report['status'].replace('_', ' ')}",
             summary(report["totals"]),
             f"Agreement requires at least {MIN_BUILDS} builds per series and matching binary "
             "verdicts on every trial. This does not establish strength or recommend a diameter."]
    for group in report["series"]:
        lines.append(f"Series {group['series']} ({group['builds']} builds): {summary(group['totals'])}")
        for row in group["trials"]:
            lines.append(f"  Trial {row['trial']} ({row['nominal_mm']:g} mm): {summary(row)}")
    for pair in report["pairs"]:
        lines.append(f"{pair['series']} / {pair['build']} / {pair['trial']}  {pair['outcome']}")
        lines.append(f"  coupon  {specimen(pair['coupon'])}")
        lines.append(f"  part    {specimen(pair['part'])}")
    return "\n".join(lines)
