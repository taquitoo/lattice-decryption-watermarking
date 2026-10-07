"""The ldw command line, end to end."""

from conftest import text_document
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
