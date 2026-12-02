"""Group-level partitioning and leakage checks; no model or preprocessing fit."""
from __future__ import annotations

from collections import Counter, defaultdict
import hashlib
import itertools
import json
import math

PARTITIONS = ("train", "validation", "test")
RATIOS = (.6, .2, .2)
SEED = 20261202


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def ownership_keys(row):
    """A source-qualified subject/session belongs to one and only one partition."""
    return (("subject", row["source"], row["subject_id"]),
            ("session", row["source"], row["session_group"]),
            ("segment", row["source"], row["recording_id"], row["segment_id"]))


def components(rows):
    """Connected components, not composite subject+session keys.

    A shared session joins people; a person in another session joins those rows
    too. This transitive closure protects calibration history as well as windows.
    """
    parents = list(range(len(rows)))

    def find(i):
        while parents[i] != i:
            parents[i] = parents[parents[i]]
            i = parents[i]
        return i

    def union(a, b):
        a, b = find(a), find(b)
        if a != b: parents[max(a, b)] = min(a, b)

    owners = {}
    for i, row in enumerate(rows):
        for key in ownership_keys(row):
            if key in owners: union(i, owners[key])
            else: owners[key] = i
    grouped = defaultdict(list)
    for i, row in enumerate(rows): grouped[find(i)].append(row)
    result = []
    for members in grouped.values():
        keys = sorted({key for row in members for key in ownership_keys(row)})
        result.append({"component_id": digest(keys), "rows": members,
                       "counts": Counter(r["label"] for r in members)})
    return sorted(result, key=lambda c: c["component_id"])


def validate_identity(rows, confirmation, parent_manifest_sha256):
    if confirmation.get("parent_manifest_sha256") != parent_manifest_sha256:
        raise ValueError("Identity confirmation is for a different dataset manifest")
    if confirmation.get("status") != "owner_confirmed_disjoint":
        raise ValueError("Cross-cohort participant identities are unresolved")
    if not confirmation.get("evidence"):
        raise ValueError("Identity confirmation needs an explicit evidence note")
    actual = {cohort: sorted({r["subject_id"] for r in rows if r["cohort"] == cohort})
              for cohort in ("legacy", "field")}
    if actual != confirmation.get("subject_codes_by_cohort"):
        raise ValueError("Identity confirmation does not describe the exact device cohorts")
    if set(actual["legacy"]) & set(actual["field"]):
        raise ValueError("Conflicting participant codes across device cohorts")


def assert_no_leakage(rows, assignments):
    ids = [r["window_id"] for r in rows]
    if len(ids) != len(set(ids)): raise ValueError("Duplicate input window ID")
    if set(ids) != set(assignments): raise ValueError("Assignment must cover every window exactly once")
    if set(assignments.values()) != set(PARTITIONS): raise ValueError("Need three nonempty partitions")
    owners = {}
    timelines = defaultdict(list)
    labels = defaultdict(set)
    for row in rows:
        split = assignments[row["window_id"]]
        if row["label"] not in (0, 1): raise ValueError("Invalid binary label")
        labels[split].add(row["label"])
        for key in ownership_keys(row):
            if key in owners and owners[key] != split:
                raise ValueError("Leakage: shared " + key[0] + " crosses partitions")
            owners[key] = split
        # Clock scope is source+recording, never the label, batch or subject.
        # Same raw time copied under another identity cannot silently cross sets.
        timelines[(row["source"], row["recording_id"])].append(
            (row["window_start_ms"], row["window_end_ms"], split))
    if any(labels[s] != {0, 1} for s in PARTITIONS):
        raise ValueError("Both labels must be present in every partition")
    # Sweep intervals. Adjacent [left,right) intervals may touch without overlap.
    for intervals in timelines.values():
        latest_end = {}
        for left, right, split in sorted(intervals):
            if not (math.isfinite(left) and math.isfinite(right) and 0 <= left < right):
                raise ValueError("Invalid source window interval")
            if any(other != split and end > left for other, end in latest_end.items()):
                raise ValueError("Leakage: raw time overlap crosses partitions")
            latest_end[split] = max(right, latest_end.get(split, right))
    return {"status": "PASS", "window_id_overlap": 0, "subject_overlap": 0,
            "session_overlap": 0, "segment_overlap": 0, "raw_interval_overlap": 0,
            "all_rows_assigned_once": True, "both_labels_in_each_partition": True,
            "transitive_component_count": len(components(rows)),
            "scope": "declared identities and recording provenance; not a claim of never-before-seen historical data"}


def split_rows(rows, seed=SEED):
    """Fixed cohort roles + closest 9/3/3 WESAD split using label counts only.

    No feature values, scores, errors or predictions are read by this function.
    The field cohort is a held-out domain; one field stress person is a known
    limitation, not a reason to split that person's windows across partitions.
    """
    groups = components(rows)
    fixed, wesad = [], []
    for group in groups:
        members = group["rows"]
        sources = {r["source"] for r in members}
        cohorts = {r["cohort"] for r in members}
        if sources == {"WESAD"}:
            if len({r["subject_id"] for r in members}) != 1:
                raise ValueError("Unexpected shared-person WESAD component; revise protocol")
            wesad.append(group)
        elif sources == {"DEVICE"} and cohorts == {"field"}:
            fixed.append((group, "test"))
        elif sources == {"DEVICE"} and cohorts == {"legacy"}:
            subjects = {r["subject_id"] for r in members}
            if subjects <= {"REAL_P01", "REAL_P03"}: fixed.append((group, "train"))
            elif subjects == {"REAL_P02"}: fixed.append((group, "validation"))
            else: raise ValueError("Unrecognized or linked legacy participants; revise protocol")
        else:
            raise ValueError("Unexpected source/cohort linkage; cannot use this split protocol")
    if len(wesad) != 15:
        raise ValueError("This versioned protocol requires all 15 WESAD participant groups")
    if {r["subject_id"] for g, _ in fixed for r in g["rows"] if r["cohort"] == "legacy"} != {"REAL_P01", "REAL_P02", "REAL_P03"}:
        raise ValueError("Missing legacy participant")
    if len({r["subject_id"] for g, _ in fixed for r in g["rows"] if r["cohort"] == "field"}) != 12:
        raise ValueError("This versioned protocol requires the 12-person field cohort")
    wesad.sort(key=lambda g: digest([seed, g["component_id"]]))
    fixed_counts = [[0, 0] for _ in PARTITIONS]
    for group, split in fixed:
        k = PARTITIONS.index(split)
        for label in (0, 1): fixed_counts[k][label] += group["counts"][label]
    counts = [[g["counts"][l] for l in (0, 1)] for g in wesad]
    wtotal = [sum(c[l] for c in counts) for l in (0, 1)]
    total = [sum(r["label"] == l for r in rows) for l in (0, 1)]
    all_indices = set(range(15))
    best = None
    tested = 0
    # Only count-based protocol design; no fitting or repeatedly looking at test scores.
    for test_indices in itertools.combinations(range(15), 3):
        remaining = sorted(all_indices - set(test_indices))
        test_counts = [sum(counts[i][l] for i in test_indices) for l in (0, 1)]
        for val_indices in itertools.combinations(remaining, 3):
            val_counts = [sum(counts[i][l] for i in val_indices) for l in (0, 1)]
            wc = [[wtotal[l] - val_counts[l] - test_counts[l] for l in (0, 1)], val_counts, test_counts]
            combined = [[wc[k][l] + fixed_counts[k][l] for l in (0, 1)] for k in range(3)]
            if any(min(c) == 0 for c in combined): continue
            loss = sum((combined[k][l] / total[l] - RATIOS[k]) ** 2
                       + (wc[k][l] / wtotal[l] - RATIOS[k]) ** 2 for k in range(3) for l in (0, 1))
            tested += 1
            # Seeded group order resolves equal-count ties reproducibly.
            key = (round(loss, 14), test_indices, val_indices)
            if best is None or key < best[0]: best = (key, test_indices, val_indices)
    if best is None: raise ValueError("No feasible grouped split with both labels")
    _, test_indices, val_indices = best
    tagged = list(fixed)
    for i, group in enumerate(wesad):
        tagged.append((group, "test" if i in test_indices else "validation" if i in val_indices else "train"))
    assignment = {r["window_id"]: split for group, split in tagged for r in group["rows"]}
    audit = assert_no_leakage(rows, assignment)
    return assignment, {"seed": seed, "target_ratios": dict(zip(PARTITIONS, RATIOS)),
        "wesad_participants": {"train": 9, "validation": 3, "test": 3},
        "count_only_allocations_checked": tested, "count_only_objective": best[0][0],
        "fixed_roles": {"REAL_P01": "train", "REAL_P03": "train", "REAL_P02": "validation", "field_cohort": "test"},
        "feature_values_used_for_assignment": False, "predictions_used_for_assignment": False,
        "audit": audit}
