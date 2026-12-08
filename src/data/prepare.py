from __future__ import annotations

import argparse
import random
import re
import warnings
from pathlib import Path
from typing import Any

import pandas as pd
import yaml
from sklearn.model_selection import train_test_split


def _map_label(
    value: Any,
    label_map: dict[str, str],
    category_prefix_map: dict[str, str],
    allowed_labels: set[str],
    fallback_label: str | None,
) -> str:
    raw_label = str(value).strip()
    primary_category = raw_label.split()[0] if raw_label else ""
    mapped_label = label_map.get(raw_label, label_map.get(primary_category))
    if mapped_label is None and primary_category in allowed_labels:
        mapped_label = primary_category
    if mapped_label is None:
        for prefix, label in sorted(
            category_prefix_map.items(), key=lambda item: len(item[0]), reverse=True
        ):
            if primary_category.startswith(prefix):
                mapped_label = label
                break
    if mapped_label is None:
        mapped_label = fallback_label if fallback_label is not None else raw_label
    return mapped_label


def _is_approved_license(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    license_value = value.strip().lower().rstrip("/")
    if license_value in {
        "cc0",
        "cc0 1.0",
        "cc0-1.0",
        "https://creativecommons.org/publicdomain/zero/1.0",
        "http://creativecommons.org/publicdomain/zero/1.0",
    }:
        return True
    return bool(
        re.fullmatch(
            r"https?://creativecommons\.org/licenses/by/\d+(?:\.\d+)?",
            license_value,
        )
        or re.fullmatch(r"cc by(?:\s+\d+(?:\.\d+)?)?", license_value)
    )


def _normalize_frame(
    frame: pd.DataFrame,
    title_column: str,
    label_column: str,
    label_map: dict[str, str],
    category_prefix_map: dict[str, str],
    allowed_labels: set[str],
    fallback_label: str | None,
    date_column: str | None,
    source_name: str,
) -> pd.DataFrame:
    required_columns = {title_column, label_column}
    if date_column:
        required_columns.add(date_column)
    missing_columns = required_columns - set(frame.columns)
    if missing_columns:
        raise ValueError(
            f"{source_name} is missing required columns: {sorted(missing_columns)}"
        )

    provenance_columns = [
        column for column in ("source_id", "license") if column in frame.columns
    ]
    columns = [title_column, label_column]
    rename = {title_column: "title", label_column: "label"}
    if date_column:
        columns.append(date_column)
        rename[date_column] = "date"
    columns.extend(provenance_columns)
    frame = frame[columns].rename(columns=rename).copy()
    frame["title"] = frame["title"].fillna("").astype(str).str.strip()
    frame["label"] = frame["label"].map(
        lambda value: _map_label(
            value,
            label_map,
            category_prefix_map,
            allowed_labels,
            fallback_label,
        )
    )
    frame = frame.loc[frame["title"].ne("")].drop_duplicates(
        subset="title", keep="first"
    )
    if date_column:
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce", utc=True)
        if frame["date"].isna().any():
            raise ValueError(
                f"{source_name} contains missing or invalid values in {date_column!r}"
            )

    unknown_labels = set(frame["label"]) - allowed_labels
    if unknown_labels:
        raise ValueError(
            f"{source_name} contains labels not in allowed_labels: "
            f"{sorted(unknown_labels)}"
        )
    if frame.empty:
        raise ValueError(f"{source_name} contains no usable title rows")
    return frame.reset_index(drop=True)


def _read_csv_source(
    source: dict[str, Any],
    label_map: dict[str, str],
    category_prefix_map: dict[str, str],
    allowed_labels: set[str],
    fallback_label: str | None,
    date_column: str | None,
) -> pd.DataFrame:
    path = Path(source["path"])
    return _normalize_frame(
        pd.read_csv(path),
        source["title_column"],
        source["label_column"],
        label_map,
        category_prefix_map,
        allowed_labels,
        fallback_label,
        date_column,
        str(path),
    )


def _read_huggingface_source(
    source: dict[str, Any],
    label_map: dict[str, str],
    category_prefix_map: dict[str, str],
    allowed_labels: set[str],
    fallback_label: str | None,
) -> pd.DataFrame:
    from datasets import load_dataset

    dataset_id = source["dataset_id"]
    revision = source.get("revision")
    data_files = source.get("data_files")
    if not revision or not data_files:
        raise ValueError(
            f"{dataset_id} must have a pinned revision and explicit data_files"
        )

    title_column = source["title_column"]
    label_column = source["label_column"]
    date_column = source.get("date_column")
    license_column = source["license_column"]
    id_column = source.get("id_column", "id")
    selected_columns = [title_column, label_column, license_column]
    if id_column not in selected_columns:
        selected_columns.append(id_column)
    if date_column:
        selected_columns.append(date_column)

    dataset = load_dataset(
        dataset_id,
        data_files=data_files,
        split=source.get("split", "train"),
        revision=revision,
        streaming=True,
    ).select_columns(selected_columns)
    max_samples = int(source["max_samples_per_label"])
    if max_samples < 1:
        raise ValueError("max_samples_per_label must be positive")

    counts = dict.fromkeys(allowed_labels, 0)
    rows_by_label: dict[str, list[dict[str, Any]]] = {
        label: [] for label in allowed_labels
    }
    seen_titles: set[str] = set()
    rng = random.Random(int(source.get("seed", 42)))
    for record in dataset:
        if not _is_approved_license(record.get(license_column)):
            continue
        title = str(record.get(title_column) or "").strip()
        if not title or title in seen_titles:
            continue
        label = _map_label(
            record.get(label_column),
            label_map,
            category_prefix_map,
            allowed_labels,
            fallback_label,
        )
        if label not in allowed_labels:
            continue
        row = {
            "title": title,
            "label": label,
            "source_id": record.get(id_column),
            "license": record.get(license_column),
        }
        if date_column:
            row["date"] = record.get(date_column)
        seen_titles.add(title)
        counts[label] += 1
        label_rows = rows_by_label[label]
        if len(label_rows) < max_samples:
            label_rows.append(row)
        else:
            replacement_index = rng.randrange(counts[label])
            if replacement_index < max_samples:
                label_rows[replacement_index] = row

    rows = [row for label in sorted(rows_by_label) for row in rows_by_label[label]]
    if not rows:
        raise ValueError(
            f"{dataset_id} produced no records under the approved license policy"
        )
    print(f"{dataset_id}: approved unique titles by label: {counts}")
    return _normalize_frame(
        pd.DataFrame(rows),
        "title",
        "label",
        {},
        {},
        allowed_labels,
        None,
        "date" if date_column else None,
        dataset_id,
    )


def _read_source(
    source: dict[str, Any],
    label_map: dict[str, str],
    category_prefix_map: dict[str, str],
    allowed_labels: set[str],
    fallback_label: str | None,
    date_column: str | None,
) -> pd.DataFrame:
    source_type = source.get("type")
    if source_type == "csv":
        return _read_csv_source(
            source,
            label_map,
            category_prefix_map,
            allowed_labels,
            fallback_label,
            date_column,
        )
    if source_type == "hf":
        return _read_huggingface_source(
            source,
            label_map,
            category_prefix_map,
            allowed_labels,
            fallback_label,
        )
    raise ValueError(f"Unsupported data source type: {source_type!r}")


def _validate_class_counts(
    splits: dict[str, pd.DataFrame],
    allowed_labels: set[str],
    minimum: int,
) -> None:
    missing_by_split: dict[str, dict[str, int]] = {}
    for split_name, frame in splits.items():
        counts = frame["label"].value_counts()
        missing = {
            label: minimum - int(counts.get(label, 0))
            for label in allowed_labels
            if counts.get(label, 0) < minimum
        }
        if missing:
            missing_by_split[split_name] = missing
    if missing_by_split:
        raise ValueError(
            f"Splits do not meet minimum class count {minimum}: {missing_by_split}"
        )


def _stratified_splits(
    data: pd.DataFrame,
    test_size: float,
    validation_size: float,
    seed: int,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    temporary_size = test_size + validation_size
    train, temporary = train_test_split(
        data,
        test_size=temporary_size,
        random_state=seed,
        stratify=data["label"],
    )
    relative_test_size = test_size / temporary_size
    validation, test = train_test_split(
        temporary,
        test_size=relative_test_size,
        random_state=seed,
        stratify=temporary["label"],
    )
    return train, validation, test


def prepare(config: dict[str, Any], output_dir: Path) -> dict[str, pd.DataFrame]:
    settings = config["prepare"]
    allowed_labels = set(settings["allowed_labels"])
    label_map = {str(key): str(value) for key, value in settings.get("label_map", {}).items()}
    category_prefix_map = {
        str(prefix): str(label)
        for prefix, label in settings.get("category_prefix_map", {}).items()
    }
    fallback_label = settings.get("fallback_label")
    if not allowed_labels:
        raise ValueError("prepare.allowed_labels must not be empty")
    if not set(label_map.values()).issubset(allowed_labels):
        raise ValueError("prepare.label_map values must all be allowed labels")
    if not set(category_prefix_map.values()).issubset(allowed_labels):
        raise ValueError(
            "prepare.category_prefix_map values must all be allowed labels"
        )
    if fallback_label is not None and fallback_label not in allowed_labels:
        raise ValueError("prepare.fallback_label must be an allowed label")

    date_column = settings.get("date_column")
    data = _read_source(
        settings["source"],
        label_map,
        category_prefix_map,
        allowed_labels,
        fallback_label,
        date_column,
    )

    test_size = float(settings["test_size"])
    validation_size = float(settings["validation_size"])
    if not 0 < test_size < 1 or not 0 < validation_size < 1:
        raise ValueError("test_size and validation_size must be between 0 and 1")
    if test_size + validation_size >= 1:
        raise ValueError("test_size + validation_size must be less than 1")

    if date_column:
        chronological = data.sort_values("date", kind="stable").reset_index(drop=True)
        test_count = round(len(chronological) * test_size)
        validation_count = round(len(chronological) * validation_size)
        train_count = len(chronological) - test_count - validation_count
        if min(train_count, validation_count, test_count) < 1:
            raise ValueError("Not enough rows to create non-empty chronological splits")
        train = chronological.iloc[:train_count]
        validation = chronological.iloc[train_count : train_count + validation_count]
        test = chronological.iloc[train_count + validation_count :]
        chronological_splits = {
            "train": train,
            "validation": validation,
            "test": test,
        }
        counts_missing = any(
            set(frame["label"]) != allowed_labels
            for frame in chronological_splits.values()
        )
        if counts_missing:
            warnings.warn(
                "Chronological splitting would omit one or more configured labels "
                "from a split; using deterministic stratified splits instead.",
                RuntimeWarning,
                stacklevel=2,
            )
            train, validation, test = _stratified_splits(
                data,
                test_size,
                validation_size,
                int(settings["seed"]),
            )
    else:
        train, validation, test = _stratified_splits(
            data,
            test_size,
            validation_size,
            int(settings["seed"]),
        )
    split_columns = ["title", "label"] + (["date"] if date_column else [])
    split_columns.extend(
        column for column in ("source_id", "license") if column in data.columns
    )
    splits = {
        "train": train[split_columns].reset_index(drop=True),
        "validation": validation[split_columns].reset_index(drop=True),
        "test": test[split_columns].reset_index(drop=True),
    }
    _validate_class_counts(
        splits,
        allowed_labels,
        int(settings["min_class_count_per_split"]),
    )

    drift_settings = settings.get("drift_source")
    if drift_settings:
        drift = _read_source(
            drift_settings,
            label_map,
            category_prefix_map,
            allowed_labels,
            fallback_label,
            drift_settings.get("date_column"),
        )
        drift_columns = ["title", "label"] + [
            column for column in ("source_id", "license") if column in drift.columns
        ]
        drift = drift[drift_columns]
    else:
        drift = pd.DataFrame(columns=["title", "label"])

    output_dir.mkdir(parents=True, exist_ok=True)
    for split_name, frame in splits.items():
        frame.to_csv(output_dir / f"{split_name}.csv", index=False)
    drift.to_csv(output_dir / "drift_set.csv", index=False)
    return {**splits, "drift_set": drift}


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare TitleRouter data splits")
    parser.add_argument("--config", type=Path, default=Path("params.yaml"))
    args = parser.parse_args()
    config = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    prepared = prepare(config, Path("data/processed"))
    for name, frame in prepared.items():
        print(f"{name}: {len(frame)} rows")


if __name__ == "__main__":
    main()
