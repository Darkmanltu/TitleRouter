from pathlib import Path

import pandas as pd
import pytest
import yaml

from src.data.prepare import _is_approved_license, _map_label, prepare

ROOT = Path(__file__).parent.parent.parent


def load_config() -> dict:
    return yaml.safe_load((ROOT / "params.yaml").read_text(encoding="utf-8"))


def fixture_config() -> dict:
    config = load_config()
    prepare_config = config["prepare"]
    prepare_config["allowed_labels"] = [
        "arts",
        "business",
        "computer_science",
        "engineering",
        "law",
        "literature",
        "medicine",
        "science",
        "other",
    ]
    prepare_config["category_prefix_map"] = {}
    prepare_config["source"] = {
        "type": "csv",
        "path": str(ROOT / "tests/fixtures/titles.csv"),
        "title_column": "title",
        "label_column": "label",
    }
    prepare_config["drift_source"] = {
        "type": "csv",
        "path": str(ROOT / "tests/fixtures/drift_titles.csv"),
        "title_column": "title",
        "label_column": "label",
    }
    prepare_config["date_column"] = None
    return config


def test_prepare_writes_reproducible_contract_splits(tmp_path: Path) -> None:
    config = fixture_config()

    first = prepare(config, tmp_path / "first")
    second = prepare(config, tmp_path / "second")

    assert set(first) == {"train", "validation", "test", "drift_set"}
    assert all({"title", "label"}.issubset(frame.columns) for frame in first.values())
    for name in ("train", "validation", "test"):
        assert first[name]["title"].str.strip().ne("").all()
        assert set(first[name]["label"]) == set(config["prepare"]["allowed_labels"])
        assert first[name]["label"].value_counts().min() >= 1
        pd.testing.assert_frame_equal(first[name], second[name])
    assert set(first["drift_set"]["label"]) == {"other"}
    assert (tmp_path / "first" / "drift_set.csv").is_file()


def test_prepare_uses_chronological_splits_when_dates_are_configured(
    tmp_path: Path,
) -> None:
    config = fixture_config()
    source = pd.read_csv(ROOT / "tests/fixtures/titles.csv")
    source = pd.concat(
        [source.groupby("label", sort=True).nth(index) for index in range(12)]
    ).reset_index(drop=True)
    source["published"] = pd.date_range("2020-01-01", periods=len(source), freq="D")
    source_path = tmp_path / "dated_titles.csv"
    source.to_csv(source_path, index=False)
    config["prepare"]["source"]["path"] = str(source_path)
    config["prepare"]["date_column"] = "published"
    config["prepare"]["drift_source"] = None

    splits = prepare(config, tmp_path / "dated-output")

    assert set(splits["train"]["label"]) == set(config["prepare"]["allowed_labels"])
    assert splits["train"]["date"].max() < splits["validation"]["date"].min()
    assert splits["validation"]["date"].max() < splits["test"]["date"].min()


def test_prepare_rejects_unmapped_labels(tmp_path: Path) -> None:
    config = fixture_config()
    config["prepare"]["label_map"] = {"arts": "unknown-domain"}

    with pytest.raises(ValueError, match="label_map values"):
        prepare(config, tmp_path)


def test_license_policy_includes_cc0_and_plain_cc_by_only() -> None:
    assert _is_approved_license("http://creativecommons.org/publicdomain/zero/1.0/")
    assert _is_approved_license("http://creativecommons.org/licenses/by/4.0/")
    assert not _is_approved_license("http://creativecommons.org/licenses/by-nc-sa/4.0/")
    assert not _is_approved_license("http://creativecommons.org/licenses/by-nd/4.0/")
    assert not _is_approved_license("http://arxiv.org/licenses/nonexclusive-distrib/1.0/")
    assert not _is_approved_license("unknown")


def test_category_prefix_mapping_does_not_add_unmapped_category_to_taxonomy() -> None:
    mapping = {"cs.": "computer_science", "math.": "mathematics"}
    allowed = {"computer_science", "mathematics"}

    assert _map_label("cs.CE cs.AI", {}, mapping, allowed, None) == "computer_science"
    assert _map_label("math.AP", {}, mapping, allowed, None) == "mathematics"
    assert _map_label("astro-ph.CO", {}, mapping, allowed, None) == "astro-ph.CO"
