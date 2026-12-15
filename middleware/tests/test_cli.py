"""The ldw command line, end to end."""

import os
import random
import runpy
import stat
import sys

import pytest

from conftest import make_pdf, redistill, text_document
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

    # The two traces below fail only if an innocent user is accused (in the
    # other candidate's trace, or in either for the unrelated layout):
    # probability at most epsilon = 1e-7 (A15, F9)
    assert main(["trace", store, str(tmp_path / "a-ben.pdf"), "--epsilon", "1e-7"]) == 0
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
    assert main(["trace", store, str(unrelated), "--epsilon", "1e-7"]) == 0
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


# 0277 removes the owner's write bit: only the explicit fchmod in
# _write_private gives the credential 0600 then (D6)
@pytest.mark.parametrize("umask", [0o022, 0o277], ids=["umask022", "umask277"])
def test_add_user_writes_a_private_credential_once(tmp_path, capsys, umask):
    store = str(tmp_path / "store")
    assert main(["init", store, "--n", "2048"]) == 0
    key = tmp_path / "ann.key"
    old = os.umask(umask)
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


def test_cli_init_recalibrates_a_non_default_ring(tmp_path, capsys):
    """`init --n 2048` calibrates the scale for that ring (σ_w = 0.05 pt):
    the result is a one-record measurement, within Z sqrt(2) of another
    calibration's relative spread (sample std of 1,024 slots, F9)."""
    from ldw_engine import Engine
    from stat_bounds import Z, rel_std_of_std, slot_kurtosis

    store = tmp_path / "store"
    assert main(["init", str(store), "--n", "2048"]) == 0
    out = capsys.readouterr().out
    assert f"Created store {store}" in out and "'N': 2048" in out
    scale = Store(store).config["scale"]
    reference = Engine.calibrate_scale(N=2048)
    spread = Z * 2**0.5 * rel_std_of_std(1024, slot_kurtosis())
    assert scale != Engine().config["scale"]
    assert scale == pytest.approx(reference, rel=spread)


@pytest.mark.slow
def test_cli_init_at_production(tmp_path):
    """`init` without options keeps the production scale; `--calibrate`
    recalibrates it at the default N (A10: within its 1% plus one
    calibration's spread over 16,384 slots, F9). Slow: production keys."""
    from ldw_engine import Engine
    from stat_bounds import Z, rel_std_of_std, slot_kurtosis

    default = Engine().config
    assert main(["init", str(tmp_path / "a")]) == 0
    assert Store(tmp_path / "a").config == default
    assert main(["init", str(tmp_path / "b"), "--calibrate"]) == 0
    scale = Store(tmp_path / "b").config["scale"]
    spread = 0.01 + Z * rel_std_of_std(16384, slot_kurtosis())
    assert scale != default["scale"]
    assert scale == pytest.approx(default["scale"], rel=spread)


def test_cli_encrypt_decrypt_and_trace_options(tmp_path, capsys):
    """encrypt prints the document id and takes --dither; decrypt refuses a
    tampered payload with `ldw: error:`; trace takes --doc-id and fails
    cleanly when nothing matches; there is no --c-max (A15)."""
    source = tmp_path / "doc.pdf"
    source.write_bytes(text_document(pages=2))
    store = str(tmp_path / "store")
    assert main(["init", store, "--n", "2048"]) == 0
    key = str(tmp_path / "ann.key")
    assert main(["add-user", store, "ann", "-o", key]) == 0
    assert main(["add-user", store, "ben"]) == 0
    payload = tmp_path / "doc.ldw"
    capsys.readouterr()
    assert (
        main(["encrypt", store, str(source), "-o", str(payload), "--dither", "1"]) == 0
    )
    (doc_id,) = Store(store).documents()
    assert f"Document {doc_id}" in capsys.readouterr().out
    assert Store(store).documents()[doc_id]["dither"] == 1.0

    tampered = tmp_path / "tampered.ldw"
    blob = bytearray(payload.read_bytes())
    blob[-5] ^= 0x01
    tampered.write_bytes(bytes(blob))
    copy = str(tmp_path / "copy.pdf")
    assert main(["decrypt", str(tampered), "--key", key, "-o", copy]) == 1
    err = capsys.readouterr().err
    assert err.startswith("ldw: error:") and "signature" in err
    assert "Traceback" not in err and not os.path.exists(copy)

    assert main(["decrypt", str(payload), "--key", key, "-o", copy]) == 0
    capsys.readouterr()
    assert main(["trace", store, copy, "--doc-id", doc_id, "--epsilon", "1e-7"]) == 0
    report = capsys.readouterr().out
    assert (
        f"Document {doc_id}" in report
        and "P[any innocent user accused] <= 1e-07" in report
    )
    assert [line.split()[0] for line in report.splitlines() if "ACCUSED" in line] == [
        "ann"
    ]

    other = tmp_path / "other.pdf"
    other.write_bytes(text_document(pages=1, lines=4))
    assert main(["trace", store, str(other)]) == 1
    assert "no stored document matches" in capsys.readouterr().err
    assert main(["trace", store, str(tmp_path / "missing.pdf")]) == 1
    err = capsys.readouterr().err
    assert err.startswith("ldw: error:") and "Traceback" not in err
    # epsilon is a probability bound: outside (0, 1) it is refused before any
    # tracing (a value >= 1 would reach the engine as a valid-looking share)
    for bad in ("0", "1", "1.5", "-1e-3", "nan"):
        assert main(["trace", store, copy, f"--epsilon={bad}"]) == 1
        err = capsys.readouterr().err
        assert err.startswith("ldw: error:") and "epsilon must be in (0, 1)" in err
    with pytest.raises(SystemExit) as exit_:
        main(["trace", store, copy, "--c-max", "3"])
    assert exit_.value.code == 2
    assert main(["add-user", store, "dave\n"]) == 1
    assert "invalid user id" in capsys.readouterr().err
    assert Store(store).user_ids() == ["ann", "ben"]


def test_init_warns_about_a_small_ring(tmp_path, capsys):
    # N = 2048 is the test ring: under 128 bits (A22), said on stderr only
    assert main(["init", str(tmp_path / "store"), "--n", "2048"]) == 0
    captured = capsys.readouterr()
    assert "below 4096" in captured.err and "tests only" in captured.err
    assert "warning" not in captured.out


def test_encrypt_warns_about_an_untraceable_document(tmp_path, capsys):
    store = str(tmp_path / "store")
    source, payload = tmp_path / "tiny.pdf", tmp_path / "tiny.ldw"
    source.write_bytes(make_pdf([b"BT /F1 12 Tf 72 700 Td (x) Tj ET"]))
    assert main(["init", store, "--n", "2048"]) == 0
    assert main(["add-user", store, "ann"]) == 0
    capsys.readouterr()
    assert main(["encrypt", store, str(source), "-o", str(payload)]) == 0
    err = capsys.readouterr().err
    assert "ldw: warning:" in err and "could never accuse" in err
    assert payload.is_file()


def test_cli_shaping(tmp_path, capsys):
    """--shape (the default map) and --shape-map FILE (C13): the payload's
    document is shaped, the trace says so and accuses the leaker; the two
    options exclude each other, and a bad map file is an error."""
    source = tmp_path / "doc.pdf"
    source.write_bytes(text_document(pages=8))
    store = str(tmp_path / "store")
    assert main(["init", store, "--n", "2048"]) == 0
    for user in ("ann", "ben"):
        assert main(["add-user", store, user, "-o", str(tmp_path / f"{user}.key")]) == 0
    payload = str(tmp_path / "doc.ldw")
    assert main(["encrypt", store, str(source), "-o", payload, "--shape"]) == 0
    assert "Shaped with the map9 map" in capsys.readouterr().out
    copy = str(tmp_path / "ben.pdf")
    assert (
        main(["decrypt", payload, "--key", str(tmp_path / "ben.key"), "-o", copy]) == 0
    )
    capsys.readouterr()
    assert main(["trace", store, copy]) == 0
    report = capsys.readouterr().out
    assert "shaped with the map9 map" in report
    assert [line for line in report.splitlines() if "ACCUSED" in line][0].split()[
        0
    ] == "ben"

    custom = tmp_path / "map.json"
    custom.write_text('{"block": 0.2, "aligned-x": 0.1}')
    out = str(tmp_path / "custom.ldw")
    assert (
        main(["encrypt", store, str(source), "-o", out, "--shape-map", str(custom)])
        == 0
    )
    assert "Shaped with the custom map" in capsys.readouterr().out
    manifests = [Store(store).document(d)[2] for d in Store(store).documents()]
    assert sorted(m["shaping"]["map"] for m in manifests) == ["custom", "map9"]

    for text, message in [
        ("{", "not a JSON shaping map"),
        ('"map9"', "a shaping map is a JSON object"),
        ('{"block": 2}', "must be a number"),
    ]:
        custom.write_text(text)
        assert (
            main(["encrypt", store, str(source), "-o", out, "--shape-map", str(custom)])
            == 1
        )
        assert message in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main(
            [
                "encrypt",
                store,
                str(source),
                "-o",
                out,
                "--shape",
                "--shape-map",
                str(custom),
            ]
        )
    assert "not allowed with" in capsys.readouterr().err


def test_cli_warns_on_shaping_with_the_dither(tmp_path, capsys):
    source = tmp_path / "doc.pdf"
    source.write_bytes(text_document(pages=2))
    store = str(tmp_path / "store")
    assert main(["init", store, "--n", "2048"]) == 0
    assert main(["add-user", store, "ann"]) == 0
    out = str(tmp_path / "doc.ldw")
    args = ["encrypt", store, str(source), "-o", out, "--shape", "--dither", "1"]
    assert main(args) == 0
    assert "ldw: warning: shaping and the dither together are not advised" in (
        capsys.readouterr().err
    )


def test_cli_trace_identification(tmp_path, capsys, monkeypatch):
    """trace says how the accusing trace's document was identified (by its
    structure, or by its values when its structure changed); by default a
    re-distilled copy is an error suggesting --identify layout, with which
    (or with --identify render, its rendered pages) it is identified, traced
    on the few values that still line up and reported as not traceable yet; --doc-id takes a prefix or
    the stored name, and an ambiguous one is an error listing the matches."""
    store = str(tmp_path / "store")
    assert main(["init", store, "--n", "2048"]) == 0
    key = str(tmp_path / "ben.key")
    assert main(["add-user", store, "ann"]) == 0
    assert main(["add-user", store, "ben", "-o", key]) == 0
    for name, pdf in (
        ("doc", text_document(pages=2)),
        ("other", text_document(pages=2, lines=30)),
    ):
        (tmp_path / f"{name}.pdf").write_bytes(pdf)
        payload = str(tmp_path / f"{name}.ldw")
        assert (
            main(["encrypt", store, str(tmp_path / f"{name}.pdf"), "-o", payload]) == 0
        )
    copy = tmp_path / "copy.pdf"
    assert (
        main(["decrypt", str(tmp_path / "doc.ldw"), "--key", key, "-o", str(copy)]) == 0
    )
    leak = tmp_path / "leak.pdf"
    leak.write_bytes(redistill(copy.read_bytes()))
    doc_id = next(
        d for d, m in Store(store).documents().items() if m["name"] == "doc.pdf"
    )
    capsys.readouterr()

    # Each trace below fails only if an innocent user is accused:
    # probability at most epsilon = 1e-7 (A15, F9)
    assert main(["trace", store, str(copy), "--epsilon", "1e-7"]) == 0
    report = capsys.readouterr().out
    assert f"Document {doc_id} (doc.pdf)" in report
    assert "Identified by its structure" in report and "ACCUSED" in report
    # A copy whose structural fingerprint no longer matches (here: the
    # stored fingerprints hidden) but whose values still line up
    with monkeypatch.context() as m:
        m.setattr(Store, "fingerprints", lambda self: {})
        assert main(["trace", store, str(copy), "--epsilon", "1e-7"]) == 0
    report = capsys.readouterr().out
    assert "Identified by its values (its structure changed)" in report
    assert "ACCUSED" in report

    # By default no layout fingerprint is computed: the re-distilled copy matches
    # nothing, and the error suggests --identify layout
    assert main(["trace", store, str(leak)]) == 1
    err = capsys.readouterr().err
    assert "no stored document matches" in err and "re-distilled" in err
    assert "--identify layout" in err

    assert main(["trace", store, str(leak), "--identify", "layout"]) == 0
    report = capsys.readouterr().out
    assert (
        f"Identified by its layout (page sizes and text positions) as {doc_id} (doc.pdf)"
        in report
    )
    # The named document is traced on the few values that still line up
    assert "score 1.00" in report and "traced on the" in report
    assert "re-distilled" in report and "not implemented yet" in report
    assert "ACCUSED" not in report
    assert "no stored document matches" not in report and "ACCUSED" not in report

    assert main(["trace", store, str(leak), "--identify", "render"]) == 0
    report = capsys.readouterr().out
    assert f"Identified by its rendered pages as {doc_id} (doc.pdf)" in report

    for ref in ("doc.pdf", doc_id[:6]):
        assert (
            main(["trace", store, str(copy), "--doc-id", ref, "--epsilon", "1e-7"]) == 0
        )
        report = capsys.readouterr().out
        assert f"Document {doc_id}" in report and "Named with --doc-id." in report
        assert "ACCUSED" in report
    assert main(["trace", store, str(leak), "--doc-id", "doc.pdf"]) == 1
    assert "not implemented yet" in capsys.readouterr().err

    assert (
        main(
            [
                "encrypt",
                store,
                str(tmp_path / "doc.pdf"),
                "-o",
                str(tmp_path / "again.ldw"),
            ]
        )
        == 0
    )
    capsys.readouterr()
    assert main(["trace", store, str(copy), "--doc-id", "doc.pdf"]) == 1
    err = capsys.readouterr().err
    assert "names 2 stored documents" in err and doc_id in err
    with pytest.raises(SystemExit) as exit_:
        main(["trace", store, str(copy), "--identify", "text"])
    assert exit_.value.code == 2


def test_cli_traces_a_partial_copy(tmp_path, capsys):
    """A copy with its last page removed (D18): the report says it was
    identified by alignment, how many values, and accuses the leaker
    (an innocent is accused with probability at most epsilon = 1e-7, F9)."""
    from conftest import drop_pages

    store = str(tmp_path / "store")
    assert main(["init", store, "--n", "2048"]) == 0
    assert main(["add-user", store, "ann"]) == 0
    key = str(tmp_path / "ben.key")
    assert main(["add-user", store, "ben", "-o", key]) == 0
    source = tmp_path / "doc.pdf"
    source.write_bytes(text_document(pages=4))
    payload, copy = str(tmp_path / "doc.ldw"), tmp_path / "ben.pdf"
    assert main(["encrypt", store, str(source), "-o", payload]) == 0
    assert main(["decrypt", payload, "--key", key, "-o", str(copy)]) == 0
    cut = tmp_path / "cut.pdf"
    cut.write_bytes(drop_pages(copy.read_bytes(), [3]))
    capsys.readouterr()
    assert main(["trace", store, str(cut), "--epsilon", "1e-7"]) == 0
    report = capsys.readouterr().out
    assert "Identified by aligning its values (D18)." in report
    assert (
        "Traced on the values aligned with it (part of the document is missing, "
        "changed or inserted): 306 of 408 values" in report
    )
    assert [line.split()[0] for line in report.splitlines() if "ACCUSED" in line] == [
        "ben"
    ]
