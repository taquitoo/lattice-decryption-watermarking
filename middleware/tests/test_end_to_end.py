"""Broadcast, client decryption and tracing (paper §5, §6, §8)."""

import io
import statistics

import pikepdf
import pymupdf
import pytest

from conftest import SMALL_CONFIG, USERS, text_document, word_origins
from ldw import (
    Payload,
    Store,
    decrypt_document,
    encrypt_document,
    signal,
    trace_document,
)
from ldw.cli import main


@pytest.fixture(scope="module")
def document():
    return text_document()


@pytest.fixture(scope="module")
def payload(store, document):
    return encrypt_document(store, document, "test.pdf")


@pytest.fixture(scope="module")
def copies(store, payload):
    """Each user's decrypted copy, decrypted from the serialized payload."""
    blob = payload.to_bytes()
    users = store.users()
    return {u: decrypt_document(Payload.from_bytes(blob), users[u]) for u in USERS}


def test_payload_round_trip(payload):
    again = Payload.from_bytes(payload.to_bytes())
    assert again == payload
    with pytest.raises(ValueError):
        Payload.from_bytes(payload.to_bytes()[:-1])
    with pytest.raises(ValueError):
        Payload.from_bytes(b"%PDF-1.7")


def test_syntax_is_recovered_exactly(document, copies):
    with pymupdf.open(stream=document) as original:
        text = [p.get_text() for p in original]
        fonts = [[f[1:] for f in p.get_fonts()] for p in original]  # without xref
    for pdf in copies.values():
        with pymupdf.open(stream=pdf) as copy:
            assert [p.get_text() for p in copy] == text
            assert [[f[1:] for f in p.get_fonts()] for p in copy] == fonts


def test_layout_carries_a_small_watermark(document, copies):
    original = word_origins(document)
    for pdf in copies.values():
        dx, dy = [], []
        for (w0, x0, y0), (w1, x1, y1) in zip(original, word_origins(pdf)):
            assert w0 == w1
            dx.append(x1 - x0)
            dy.append(y1 - y0)
        # Absolute positions move by sigma_w ~ 0.08 pt (N = 2048, Delta = 2^40)
        # in both axes: relative Td chains do not accumulate noise (C8)
        for shifts in (dx, dy):
            assert 0.05 < statistics.pstdev(shifts) < 0.12
            assert max(abs(s) for s in shifts) < 0.5


def test_users_get_different_copies(copies):
    assert len({pdf for pdf in copies.values()}) == len(USERS)


def test_trace_single_leaker(store, copies):
    for user, pdf in copies.items():
        result = trace_document(store, pdf)
        assert result.accused == [user]
        assert result.scores[user] == pytest.approx(1, abs=0.15)


def test_trace_averaging_coalition(store, payload, copies):
    _, _, manifest = store.document(payload.doc_id.hex)
    a = signal.extract(copies["alice"], manifest)
    b = signal.extract(copies["bob"], manifest)
    forged = signal.inject(
        copies["alice"], manifest, [(x + y) / 2 for x, y in zip(a, b)]
    )
    result = trace_document(store, forged, c_max=2)
    assert sorted(result.accused) == ["alice", "bob"]


def test_trace_without_embedded_id(store, payload, copies):
    with pikepdf.open(io.BytesIO(copies["carol"])) as pdf:
        del pdf.docinfo[signal.DOC_ID_KEY]
        out = io.BytesIO()
        pdf.save(out)
    stripped = out.getvalue()
    assert signal.document_id(stripped) is None
    result = trace_document(store, stripped)
    assert result.doc_id == payload.doc_id.hex
    assert result.accused == ["carol"]


def test_wrong_key_is_rejected(tmp_path, payload):
    other = Store.create(tmp_path / "other", SMALL_CONFIG)
    with pytest.raises(ValueError):
        decrypt_document(payload, other.add_user("mallory"))


@pytest.mark.parametrize("where", ["header", "c_sig", "c_syn"])
def test_tampering_is_detected(store, payload, where):
    blob = bytearray(payload.to_bytes())
    index = {"header": 30, "c_sig": len(blob) // 2, "c_syn": len(blob) - 5}[where]
    blob[index] ^= 0x01
    with pytest.raises(ValueError):
        decrypt_document(Payload.from_bytes(bytes(blob)), store.users()["alice"])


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
