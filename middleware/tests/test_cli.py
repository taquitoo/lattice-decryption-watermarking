"""The ldw command line, end to end."""

import os
import random
import runpy
import stat
import sys

import pytest

from conftest import make_pdf, text_document
from ldw import Store, signal
from ldw.cli import main


def test_cli(tmp_path, capsys):
    source = tmp_path / "doc.pdf"
    source.write_bytes(text_document(pages=8))
    store = str(tmp_path / "store")
    assert main(["init", store, "--n", "2048"]) == 0
    for user in ("ann", "ben"):
        assert main(["add-user", store, user, "-o", str(tmp_path / f"{user}.key")]) == 0
    assert main(["encrypt", store, str(source), "-o", str(tmp_path / "doc.ldw")]) == 0
    out = str(tmp_path / "ben.pdf")
    args = ["decrypt", str(tmp_path / "doc.ldw"), "--key", str(tmp_path / "ben.key")]
    assert main([*args, "-o", out]) == 0
    capsys.readouterr()
    assert main(["trace", store, out]) == 0
    report = capsys.readouterr().out
    assert "ben" in report and "ACCUSED" in report
    assert [line for line in report.splitlines() if "ACCUSED" in line][0].split()[
        0
    ] == "ben"
    assert main(["decrypt", str(source), "--key", out, "-o", out]) == 1


def test_cli_trace_reports(tmp_path, capsys):
    """The trace report's other forms: a document traced through several
    candidates, no accusation, and a document without text-line chains (one
    tracing domain)."""
    source = tmp_path / "doc.pdf"
    source.write_bytes(text_document(pages=8))
    flat = tmp_path / "flat.pdf"
    flat.write_bytes(
        make_pdf([b" ".join(b"q 1 0 0 1 %d %d cm Q" % (i, 2 * i) for i in range(300))])
    )
    store = str(tmp_path / "store")
    assert main(["init", store, "--n", "2048"]) == 0
    assert main(["add-user", store, "ann"]) == 0
    assert "User ann added" in capsys.readouterr().out
    key = str(tmp_path / "ben.key")
    assert main(["add-user", store, "ben", "-o", key]) == 0
    for name, pdf in (("a", source), ("b", source), ("flat", flat)):
        payload = str(tmp_path / f"{name}.ldw")
        copy = str(tmp_path / f"{name}-ben.pdf")
        assert main(["encrypt", store, str(pdf), "-o", payload]) == 0
        assert main(["decrypt", payload, "--key", key, "-o", copy]) == 0
    capsys.readouterr()

    assert main(["trace", store, str(tmp_path / "a-ben.pdf")]) == 0
    report = capsys.readouterr().out
    assert "matches 2 stored documents" in report and "ACCUSED" in report

    # The same structure with unrelated positions: no candidate accuses
    s = Store(store)
    doc_id = next(d for d, m in s.documents().items() if m["name"] == "doc.pdf")
    _, original, manifest = s.document(doc_id)
    rng = random.Random(5)
    unrelated = tmp_path / "unrelated.pdf"
    unrelated.write_bytes(
        signal.inject(
            source.read_bytes(), manifest, [v + rng.gauss(0, 1) for v in original]
        )
    )
    assert main(["trace", store, str(unrelated)]) == 0
    report = capsys.readouterr().out
    assert "traced against each" in report and "No user accused." in report

    assert main(["trace", store, str(tmp_path / "flat-ben.pdf")]) == 0
    report = capsys.readouterr().out
    assert "operands" not in report and "(threshold" in report
    assert "whatever the leakers did" in report and "cannot accuse" not in report
    assert [line for line in report.splitlines() if "ACCUSED" in line][0].split()[
        0
    ] == "ben"

    # Two values: the threshold is above 1, and the report says no leak of
    # this document can accuse anyone
    tiny = tmp_path / "tiny.pdf"
    tiny.write_bytes(make_pdf([b"q 1 0 0 1 5 7 cm Q"]))
    payload, copy = str(tmp_path / "tiny.ldw"), str(tmp_path / "tiny-ben.pdf")
    assert main(["encrypt", store, str(tiny), "-o", payload]) == 0
    assert main(["decrypt", payload, "--key", key, "-o", copy]) == 0
    capsys.readouterr()
    assert main(["trace", store, copy, "--epsilon", "1e-7"]) == 0
    report = capsys.readouterr().out
    assert "This leak cannot accuse anyone" in report and "ACCUSED" not in report


def test_add_user_writes_a_private_credential_once(tmp_path, capsys):
    store = str(tmp_path / "store")
    assert main(["init", store, "--n", "2048"]) == 0
    key = tmp_path / "ann.key"
    old = os.umask(0o022)
    try:
        assert main(["add-user", store, "ann", "-o", str(key)]) == 0
    finally:
        os.umask(old)
    assert stat.S_IMODE(key.stat().st_mode) == 0o600
    assert key.read_bytes() == Store(store).credential("ann")
    out = capsys.readouterr().out
    assert f"credential written to {key} (mode 0600)" in out
    assert "confidential" in out

    # An existing file (or symlink) at the output path is never overwritten,
    # and no user is added
    taken = tmp_path / "taken.key"
    taken.write_bytes(b"precious")
    link = tmp_path / "link.key"
    link.symlink_to(tmp_path / "nowhere")
    for path in (key, taken, link):
        before = path.read_bytes() if path.exists() else None
        assert main(["add-user", store, "ben", "-o", str(path)]) == 1
        assert "never overwritten" in capsys.readouterr().err
        assert (path.read_bytes() if path.exists() else None) == before
    assert not (tmp_path / "nowhere").exists()
    assert Store(store).user_ids() == ["ann"]

    # A failed write after the user was added says where the credential is
    assert main(["add-user", store, "ben", "-o", str(tmp_path / "no" / "b")]) == 1
    assert "users/ben.key" in capsys.readouterr().err
    assert Store(store).user_ids() == ["ann", "ben"]


def test_python_m_ldw(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["ldw", "--help"])
    with pytest.raises(SystemExit) as exit_:
        runpy.run_module("ldw", run_name="__main__")
    assert exit_.value.code == 0
    assert "trace" in capsys.readouterr().out
