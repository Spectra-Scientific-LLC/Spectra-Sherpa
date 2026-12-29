"""Group overlap between the training and test assignments a Run executed.

Sherpa counts. The assistant explains the counts. Values of the groups never
leave: only how many groups each side holds, how many are on both sides, and how
many observations have no recorded membership.
"""

from __future__ import annotations

from typing import Any, Literal

from spectra_sherpa.app.services.inspection_science import ClosedModel

SPLIT_PORTS = ("X_train", "X_test")
# Identity levels whose overlap matters for generalization. A die is only identified with its wafer.
# The lot is the carrier at one step and a wafer can change lots, so it is not part of a die's identity.
LEVELS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("lot", ("lot_id",)),
    ("wafer", ("wafer_id",)),
    ("die", ("wafer_id", "die_number")),
    ("target", ("target_instance_id",)),
    ("specimen", ("specimen_id",)),
)


class GroupOverlap(ClosedModel):
    level: str
    attributes: list[str]
    executed_grouping: bool
    training_groups: int
    test_groups: int
    groups_in_both: int
    observations_without_membership: int
    verdict: Literal["disjoint", "overlap_detected", "not_established"]


class Partition(ClosedModel):
    node_id: str
    assignment_source: Literal["executed", "unavailable"]
    training_observations: int | None
    test_observations: int | None
    executed_group_column: str | None
    levels: list[GroupOverlap]
    limitations: list[str]


def _missing(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value != value


def _members(table: dict, columns: tuple[str, ...], rows: int) -> list[tuple | None]:
    if not all(column in table and len(table[column]) == rows for column in columns):
        return []
    keys = []
    for index in range(rows):
        values = tuple(table[column][index] for column in columns)
        keys.append(None if any(_missing(value) for value in values) else tuple(map(str, values)))
    return keys


def overlap(train: dict, test: dict, n_train: int, n_test: int, level: str, columns: tuple[str, ...], executed: bool):
    left, right = _members(train, columns, n_train), _members(test, columns, n_test)
    if not left or not right:
        return None
    missing = sum(key is None for key in left + right)
    a, b = {key for key in left if key is not None}, {key for key in right if key is not None}
    both = len(a & b)
    verdict = "overlap_detected" if both else "not_established" if missing else "disjoint"
    return GroupOverlap(
        level=level,
        attributes=list(columns),
        executed_grouping=executed,
        training_groups=len(a),
        test_groups=len(b),
        groups_in_both=both,
        observations_without_membership=missing,
        verdict=verdict,
    )


def _table(value: Any) -> tuple[dict, int, str | None]:
    if not isinstance(value, dict):
        raise ValueError("Retained split output is not a dataset")
    axis = value.get("y_axis") or {}
    table = axis.get("sample_table") if isinstance(axis, dict) else None
    rows = value.get("n_samples")
    binding = (value.get("extra") or {}).get("supervision_binding") or {}
    group = binding.get("group_column") if isinstance(binding, dict) else None
    return (table if isinstance(table, dict) else {}), int(rows) if isinstance(rows, int) else 0, group


def run_partitions(user_id: int, evidence, nodes: list[dict]) -> list[dict[str, Any]]:
    """Every split step of the executed definition. Reads only retained outputs, never the current worksheet."""
    from spectra_sherpa.app.services.run_output_retention import read_output

    result = []
    for node in nodes:
        node_id = node.get("node_id")
        ports = evidence.outputs.get(node_id, {}) if isinstance(node_id, str) else {}
        if not all(port in ports for port in SPLIT_PORTS):
            continue
        try:
            (train, n_train, group), (test, n_test, _) = (_table(read_output(user_id, ports[p])) for p in SPLIT_PORTS)
        except (FileNotFoundError, ValueError, TypeError, KeyError):
            result.append(
                Partition(
                    node_id=node_id,
                    assignment_source="unavailable",
                    training_observations=None,
                    test_observations=None,
                    executed_group_column=None,
                    levels=[],
                    limitations=["The retained assignment could not be read within the inspection limits."],
                ).model_dump(mode="json")
            )
            continue
        levels = []
        if group:
            found = overlap(train, test, n_train, n_test, "executed_grouping", (group,), True)
            if found is not None:
                levels.append(found)
        for level, columns in LEVELS:
            if group and columns == (group,):
                continue
            found = overlap(train, test, n_train, n_test, level, columns, False)
            if found is not None:
                levels.append(found)
        limitations = [
            "Counts come from the assignments this Run executed. They are not the worksheet's current split.",
            "Disjoint groups with complete membership show recorded separation at that level. They do not establish "
            "statistical independence or that a model generalizes.",
        ]
        if any(item.verdict == "not_established" for item in levels):
            limitations.append("Some observations have no recorded membership, so disjointness is not established.")
        if not levels:
            limitations.append("No grouping or identity attribute was retained with this split.")
        result.append(
            Partition(
                node_id=node_id,
                assignment_source="executed",
                training_observations=n_train,
                test_observations=n_test,
                executed_group_column=group,
                levels=levels,
                limitations=limitations,
            ).model_dump(mode="json")
        )
    return result
