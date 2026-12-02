"""Synthetic participant IDs only; tests enforce separation, not model scores."""
import copy
import csv
import io
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from src.feature_extraction import grouped_split as g
from src.feature_extraction import shared_projection as p
from scripts import split_shared_features as tool


def row(subject, label, *, source="WESAD", cohort="wesad", session=None, index=0):
    session = session or source + ":" + subject
    return dict(window_id=g.digest([source, subject, label, session, index]), source=source,
        subject_id=subject, subject_group=source + ":" + subject, session_group=session,
        recording_id=session, segment_id=str(label), cohort=cohort, label=label,
        window_start_ms=index * 10000, window_end_ms=index * 10000 + 60000,
        short_window=False, empty_bins=0, missing_feature_count=0, feature_version=p.VERSION)


def sample_rows():
    result = [row("S" + str(i), label) for i in range(1, 16) for label in (0, 1)]
    for subject in ("REAL_P01", "REAL_P02", "REAL_P03"):
        for label in ((0,) if subject == "REAL_P03" else (0, 1)):
            result.append(row(subject, label, source="DEVICE", cohort="legacy"))
    for i in range(1, 13):
        result.append(row("FIELD_" + str(i), int(i == 11), source="DEVICE", cohort="field",
            session="FIELD_SESSION_A" if i <= 9 else "FIELD_SESSION_B", index=i))
    return result


def test_shared_session_and_person_form_transitive_components():
    a = row("A", 0, session="ONE")
    b = row("B", 0, session="ONE")
    c = row("B", 1, session="TWO")
    d = row("C", 0, session="TWO")
    groups = g.components([a, b, c, d, row("D", 0)])
    assert sorted(len(c["rows"]) for c in groups) == [1, 4]


def test_protocol_preserves_every_row_and_is_reproducible():
    rows = sample_rows()
    a, report = g.split_rows(rows)
    b, _ = g.split_rows(list(reversed(rows)))
    assert a == b
    assert report["audit"]["status"] == "PASS"
    assert report["count_only_allocations_checked"] == 100100
    assert not report["feature_values_used_for_assignment"]
    assert len(a) == len(rows)
    for r in rows:
        if r["cohort"] == "field": assert a[r["window_id"]] == "test"
        if r["subject_id"] == "REAL_P01": assert a[r["window_id"]] == "train"
        if r["subject_id"] == "REAL_P02": assert a[r["window_id"]] == "validation"
    for split, count in (("train", 9), ("validation", 3), ("test", 3)):
        assert len({r["subject_id"] for r in rows if r["source"] == "WESAD" and a[r["window_id"]] == split}) == count


def test_feature_values_never_influence_assignment():
    a = sample_rows()
    b = copy.deepcopy(a)
    for r in b:
        r.update({name: 999999 for name in p.FEATURES})
        r["model_probability"] = .999
    assert g.split_rows(a)[0] == g.split_rows(b)[0]


def test_missing_duplicate_or_moved_person_fails():
    rows = sample_rows()
    assignment, _ = g.split_rows(rows)
    broken = dict(assignment)
    broken.pop(rows[0]["window_id"])
    with pytest.raises(ValueError, match="cover every"): g.assert_no_leakage(rows, broken)
    with pytest.raises(ValueError, match="Duplicate"): g.assert_no_leakage(rows + [rows[0]], assignment)
    broken = dict(assignment)
    broken[rows[0]["window_id"]] = next(s for s in g.PARTITIONS if s != assignment[rows[0]["window_id"]])
    with pytest.raises(ValueError, match="shared subject"): g.assert_no_leakage(rows, broken)


def test_shared_session_cannot_cross_splits_even_for_different_people():
    rows = sample_rows()
    assignment, _ = g.split_rows(rows)
    changed = copy.deepcopy(rows)
    a = next(r for r in changed if assignment[r["window_id"]] == "train")
    b = next(r for r in changed if assignment[r["window_id"]] == "test")
    b["session_group"] = a["session_group"]
    with pytest.raises(ValueError, match="shared session"): g.assert_no_leakage(changed, assignment)


def test_overlapping_raw_clock_cannot_be_hidden_by_new_batch_or_subject():
    rows = sample_rows()
    assignment, _ = g.split_rows(rows)
    changed = copy.deepcopy(rows)
    a = next(r for r in changed if assignment[r["window_id"]] == "train")
    b = next(r for r in changed if assignment[r["window_id"]] == "test")
    b["recording_id"] = a["recording_id"]
    b["segment_id"] = "different-segment"
    with pytest.raises(ValueError, match="raw time overlap"): g.assert_no_leakage(changed, assignment)


def test_identity_confirmation_must_cover_exact_dataset_and_cohorts():
    rows = sample_rows()
    c = dict(parent_manifest_sha256="parent", status="owner_confirmed_disjoint", evidence="synthetic confirmation",
        subject_codes_by_cohort={cohort: sorted({r["subject_id"] for r in rows if r["cohort"] == cohort}) for cohort in ("legacy", "field")})
    g.validate_identity(rows, c, "parent")
    with pytest.raises(ValueError, match="different dataset"): g.validate_identity(rows, c, "different")
    c["status"] = "unknown"
    with pytest.raises(ValueError, match="unresolved"): g.validate_identity(rows, c, "parent")
    c["status"] = "owner_confirmed_disjoint"
    c["subject_codes_by_cohort"]["field"].pop()
    with pytest.raises(ValueError, match="exact device cohorts"): g.validate_identity(rows, c, "parent")


def make_parent(tmp_path):
    folder = tmp_path / "parent"
    folder.mkdir()
    metadata = sample_rows()
    buffer = io.StringIO(newline="")
    columns = ("window_id", "source", "cohort", "subject_id", "recording_id", "segment_id", "window_start_ms", "window_end_ms", "label", *p.FEATURES)
    writer = csv.DictWriter(buffer, columns, lineterminator="\n")
    writer.writeheader()
    for r in metadata:
        record = {key: r[key] for key in columns if key in r}
        record.update({key: "" if key == "hr_mean" else 1.25 for key in p.FEATURES})
        writer.writerow(record)
    (folder / "dataset.csv").write_bytes(buffer.getvalue().encode())
    (folder / "windows.jsonl").write_bytes(b"".join(tool.packed(r) for r in metadata))
    (folder / "contract.json").write_bytes(tool.packed({"feature_names": list(p.FEATURES)}))
    manifest = dict(feature_version=p.VERSION, feature_names=list(p.FEATURES), window_count=len(metadata),
        outputs_sha256={f.name: tool.sha(f.read_bytes()) for f in folder.iterdir()})
    (folder / "manifest.json").write_bytes(tool.packed(manifest))
    confirmation = dict(parent_manifest_sha256=tool.sha((folder / "manifest.json").read_bytes()),
        status="owner_confirmed_disjoint", evidence="synthetic fixture", subject_codes_by_cohort={
            cohort: sorted({r["subject_id"] for r in metadata if r["cohort"] == cohort}) for cohort in ("legacy", "field")})
    identity = tmp_path / "identity.json"
    identity.write_bytes(tool.packed(confirmation))
    return folder, identity, metadata


def test_export_separates_x_y_metadata_and_preserves_missing_values(tmp_path):
    parent, identity, rows = make_parent(tmp_path)
    output = tmp_path / "split"
    m = tool.build(parent, identity, output)
    assert m["rows_dropped"] == m["synthetic_rows_added"] == 0
    assert not m["preprocessing_fitted"]
    assert m["historical_data_previously_analyzed"] and not m["pristine_prospective_test_claim"]
    assert sum(s["windows"] for s in m["partitions"].values()) == len(rows)
    assert tool.build(parent, identity, output) == m
    for split in g.PARTITIONS:
        x = list(csv.DictReader(io.StringIO((output / split / "X.csv").read_text())))
        assert list(x[0]) == list(p.FEATURES)
        assert all(r["hr_mean"] == "" for r in x)
    with (output / "test/X.csv").open("a") as stream: stream.write("tampered\n")
    with pytest.raises(ValueError, match="checksum"): tool.verify(output)


def test_source_metadata_disagreement_fails_before_splitting(tmp_path):
    parent, _, _ = make_parent(tmp_path)
    manifest = json.loads((parent / "manifest.json").read_bytes())
    data = (parent / "windows.jsonl").read_bytes().splitlines()
    r = json.loads(data[0]); r["label"] = 1 - r["label"]
    data[0] = tool.packed(r).strip()
    (parent / "windows.jsonl").write_bytes(b"\n".join(data) + b"\n")
    manifest["outputs_sha256"]["windows.jsonl"] = tool.sha((parent / "windows.jsonl").read_bytes())
    (parent / "manifest.json").write_bytes(tool.packed(manifest))
    with pytest.raises(ValueError, match="CSV metadata mismatch"): tool.load_parent(parent)
