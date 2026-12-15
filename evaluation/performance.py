"""X16: performance (DECISIONS.md G10).

Times and sizes of every operation at production parameters, so the report's
performance figures are measurements with a spread, not informal ranges.

- **Engine operations** (Setup, UserKeyGen, Encrypt, both decryptions,
  ExpectedWatermark, scoring one user, the per-trace threshold, key
  serialization and loading), each `repeats` times, once per OpenMP thread
  setting. OpenMP reads OMP_NUM_THREADS when it starts, so each setting runs
  in a child process of its own.
- **Sizes** of every key, a ciphertext block and a record block.
- **Documents**, through the `ldw` API in a temporary store: the payload
  against the PDF, and encrypt, decrypt and trace times, next to two
  baselines without any lattice operation: the PDF handling alone
  (`signal.split` + `signal.inject`) and AES-256-GCM of the PDF.

It measures and changes nothing (efficiency work is deferred, A21). Timings
under WSL2 are noisy: the result records the machine, and each figure is a
median with its 10% and 90% quantiles.

    uv run python evaluation/run.py --only X16     # about 10 minutes

Another ring, for the size-against-collusion trade-off (Fable review 2,
§1.3): `--ring N` runs the same measurements at ring dimension N with the
Delta `calibrate_scale` gives it (sigma_w = 0.05 pt), and saves
`build/evaluation/X16-N<N>.json`. Production parameters are unchanged.

    uv run python evaluation/performance.py --ring 8192   # about 5 minutes
"""

from __future__ import annotations

import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import ROOT, corpus_pdf, log  # noqa: E402

TRACE_REPEATS = 5  # a trace scores every user: fewer repetitions


def _summary(samples: list[float]) -> dict:
    ordered = sorted(samples)
    q = (
        statistics.quantiles(ordered, n=10, method="inclusive")
        if len(ordered) > 1
        else ordered * 9
    )
    return {
        "median": statistics.median(ordered),
        "p10": q[0],
        "p90": q[-1],
        "n": len(ordered),
    }


def _time(fn, repeats: int) -> dict:
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        samples.append(time.perf_counter() - start)
    return _summary(samples)


def ring_config(N: int | None) -> dict:
    """Engine parameters for ring dimension N (None: the defaults), with the
    calibrated Delta (A10)."""
    if N is None:
        return {}
    from ldw_engine import Engine

    return {"N": N, "scale": Engine.calibrate_scale(N=N)}


def engine_operations(repeats: int, config: dict | None = None) -> dict:
    """Every engine operation on one full block, in this process."""
    from ldw_engine import Engine

    engine = Engine(**(config or {}))
    slots = engine.slot_count
    values = [((i * 7919) % 1200) - 600.0 for i in range(slots)]
    key_bytes = [float(i % 256) for i in range(32)]

    pk, msk = engine.setup()
    usk = engine.user_keygen(pk, msk)
    c_key = engine.encrypt(pk, key_bytes)
    c_sig, record = engine.encrypt_signal(pk, values)
    marked = engine.decrypt_signal(usk, c_sig)
    residual = [a - b for a, b in zip(marked, values)]
    blob = usk.to_bytes()

    times = {
        "setup": _time(engine.setup, repeats),
        "user_keygen": _time(lambda: engine.user_keygen(pk, msk), repeats),
        "encrypt": _time(lambda: engine.encrypt(pk, key_bytes), repeats),
        "encrypt_signal": _time(lambda: engine.encrypt_signal(pk, values), repeats),
        "decrypt_key": _time(lambda: engine.decrypt_key(usk, c_key), repeats),
        "decrypt_signal": _time(lambda: engine.decrypt_signal(usk, c_sig), repeats),
        "expected_watermark": _time(
            lambda: engine.expected_watermark(record, usk, msk), repeats
        ),
        "trace_scores_per_user": _time(
            lambda: engine.trace_scores(residual, record, [usk], msk), repeats
        ),
        "trace_threshold": _time(
            lambda: engine.trace_threshold(residual, record, 1000, 1e-6), repeats
        ),
        "user_key_to_bytes": _time(usk.to_bytes, repeats),
        "user_key_load": _time(lambda: engine.load_user_key(blob), repeats),
    }
    sizes = {
        "public_key": len(pk.to_bytes()),
        "master_key": len(msk.to_bytes()),
        "user_key": len(blob),
        "ciphertext_block": len(c_key.to_bytes()),
        "signal_ciphertext_block": len(c_sig.to_bytes()),
        "record_block": len(record.to_bytes()),
    }
    return {"times": times, "sizes": sizes}


def _engine_child(repeats: int, threads: int | None, config: dict) -> dict:
    env = dict(os.environ)
    env.pop("OMP_NUM_THREADS", None)
    if threads is not None:
        env["OMP_NUM_THREADS"] = str(threads)
    out = subprocess.run(
        [sys.executable, __file__, "--engine-child", str(repeats), json.dumps(config)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(out.stdout.splitlines()[-1])


def _document_pdf(name: str) -> bytes:
    if name == "PIC":
        return (ROOT / "docs" / "PIC.pdf").read_bytes()
    return corpus_pdf(name)


def document_pipeline(
    store_path, names: list[str], users: int, repeats: int, config: dict | None = None
) -> dict:
    """The `ldw` pipeline on each document, with the no-lattice baselines."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from ldw import Store, decrypt_document, encrypt_document, signal, trace_document

    shutil.rmtree(store_path, ignore_errors=True)
    store = Store.create(store_path, config or {})
    for i in range(users):
        store.add_user(f"user{i:03d}")
    credential = store.credential("user000")
    slots = store.engine.slot_count
    aes = AESGCM(os.urandom(32))

    def split_inject(pdf: bytes) -> None:
        syntax, manifest, values = signal.split(pdf)
        signal.inject(syntax, manifest, values)

    out = {}
    for name in names:
        pdf = _document_pdf(name)
        payload = encrypt_document(store, pdf, name)
        blob = payload.to_bytes()
        copy = decrypt_document(payload, credential)
        M = len(signal.split(pdf)[2])  # the Signal (C14: without baseline zeros)
        out[name] = {
            "pdf_bytes": len(pdf),
            "M": M,
            "blocks": -(-M // slots),
            "payload_bytes": len(blob),
            "payload_over_pdf": len(blob) / len(pdf),
            "encrypt": _time(lambda: encrypt_document(store, pdf, name), repeats),
            "decrypt": _time(lambda: decrypt_document(payload, credential), repeats),
            "trace": _time(
                lambda: trace_document(store, copy, doc_id=payload.doc_id.hex),
                min(repeats, TRACE_REPEATS),
            ),
            "baseline_split_inject": _time(lambda: split_inject(pdf), repeats),
            "baseline_aes_gcm": _time(
                lambda: aes.encrypt(os.urandom(12), pdf, None), repeats
            ),
        }
        log(f"X16 {name}: M = {M}, payload {len(blob) / 1e6:.1f} MB")
    shutil.rmtree(store_path, ignore_errors=True)
    return out


def performance(
    store_path,
    repeats: int,
    users: int,
    documents: list[str],
    threads: list[int | None],
    ring: int | None = None,
) -> dict:
    start = time.time()
    config = ring_config(ring)
    engine = {}
    sizes = None
    for t in threads:
        label = "default" if t is None else str(t)
        child = _engine_child(repeats, t, config)
        engine[label] = child["times"]
        sizes = child["sizes"]
        log(f"X16 engine operations, OMP threads = {label}")
    try:
        version = Path("/proc/version").read_text()
    except OSError:
        version = ""
    return {
        "engine": engine,
        "sizes": sizes,
        "config": config,
        "documents": document_pipeline(store_path, documents, users, repeats, config),
        "users": users,
        "machine": {
            "cpus": os.cpu_count(),
            "platform": platform.platform(),
            "wsl": "microsoft" in version.lower(),
        },
        "seconds": time.time() - start,
    }


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--engine-child":
        print(json.dumps(engine_operations(int(sys.argv[2]), json.loads(sys.argv[3]))))
    elif len(sys.argv) == 3 and sys.argv[1] == "--ring":
        from common import RESULTS, save
        from run import FULL

        ring = int(sys.argv[2])
        store = RESULTS / f"X16-N{ring}-store"
        save(f"X16-N{ring}", performance(store, **FULL["X16"], ring=ring))
    else:
        sys.exit("run it through evaluation/run.py --only X16")
