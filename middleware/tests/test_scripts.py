"""The repository's maintenance scripts: scripts/check_docs.py (documents
against the code) and scripts/freeze_results.py (evaluation results kept in
git)."""

import gzip
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


check_docs = _load("check_docs", ROOT / "scripts/check_docs.py")
freeze_results = _load("freeze_results", ROOT / "scripts/freeze_results.py")


def _tree(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    return root


DOCS = {
    "docs/TESTS.md": "`test_known`, `test_area`\n",
    "docs/DECISIONS.md": "### A1. One\n### C7. Seven\n",
    "docs/EVALUATION.md": "## X1. One\n",
}


def test_repository_documents_match_the_code():
    assert check_docs.problems(ROOT) == []


def test_check_docs_reports_an_undescribed_test(tmp_path):
    root = _tree(
        tmp_path,
        {
            **DOCS,
            "middleware/tests/test_a.py": "def test_known(): pass\ndef test_new(): pass\n",
            "engine/tests/test_area.cpp": "",
            "engine/tests/test_other.cpp": "",
        },
    )
    found = check_docs.problems(root)
    assert len(found) == 2
    assert "test_new" in found[0] and "TESTS.md" in found[0]
    assert "test_other" in found[1]


def test_check_docs_reports_unknown_ids_and_labels(tmp_path):
    text = "A1 and C7 exist, C99 does not; Z9, A4-size and x.B2 are not ids. X1, X77.\n"
    root = _tree(tmp_path, {**DOCS, "CLAUDE.md": text})
    found = check_docs.problems(root)
    assert len(found) == 2
    assert "C99" in found[0] and "DECISIONS.md" in found[0]
    assert "X77" in found[1] and "EVALUATION.md" in found[1]


def test_check_docs_runs_from_any_directory(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert check_docs.main() == 0
    assert capsys.readouterr().out == ""


@pytest.fixture
def results(tmp_path, monkeypatch):
    """A results directory and a data directory of their own."""
    built, data = tmp_path / "build", tmp_path / "data"
    built.mkdir()
    monkeypatch.setattr(freeze_results, "RESULTS", built)
    monkeypatch.setattr(freeze_results, "DATA", data)
    return built, data


def test_freeze_keeps_the_exact_bytes_and_is_reproducible(results):
    built, data = results
    (built / "X1.json").write_text(json.dumps({"rows": [1, 2, 3]}, indent=1))
    manifest = freeze_results.freeze(["X1"], note="a test")
    frozen = (data / "X1.json.gz").read_bytes()
    assert gzip.decompress(frozen) == (built / "X1.json").read_bytes()
    entry = manifest["files"]["X1"]
    assert entry["bytes"] == (built / "X1.json").stat().st_size
    assert len(entry["sha256"]) == 64 and entry["note"] == "a test"
    assert json.loads((data / "MANIFEST.json").read_text()) == manifest
    freeze_results.freeze(["X1"], note="a test")
    assert (data / "X1.json.gz").read_bytes() == frozen  # no timestamp inside


def test_freeze_keeps_other_experiments_entries(results):
    built, data = results
    (built / "X1.json").write_text("{}")
    (built / "X2.json").write_text("[]")
    freeze_results.freeze(["X1"], note="first")
    manifest = freeze_results.freeze(["X2"], note="second")
    assert manifest["files"]["X1"]["note"] == "first"
    assert manifest["files"]["X2"]["note"] == "second"


def test_freeze_refuses_a_missing_result(results):
    with pytest.raises(FileNotFoundError, match="X3.json"):
        freeze_results.freeze(["X3"], note="x")
    assert not (results[1] / "MANIFEST.json").exists()


def test_evaluation_load_prefers_build_and_falls_back_to_frozen(results, monkeypatch):
    built, data = results
    sys.path.insert(0, str(ROOT / "evaluation"))
    try:
        import common
    finally:
        sys.path.pop(0)
    monkeypatch.setattr(common, "RESULTS", built)
    monkeypatch.setattr(common, "FROZEN", data)
    (built / "X1.json").write_text('{"from": "frozen"}')
    freeze_results.freeze(["X1"], note="x")
    (built / "X1.json").write_text('{"from": "build"}')
    assert common.load("X1") == {"from": "build"}
    (built / "X1.json").unlink()
    assert common.load("X1") == {"from": "frozen"}
    with pytest.raises(FileNotFoundError, match="X2"):
        common.load("X2")
