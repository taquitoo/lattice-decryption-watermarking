"""ldw_engine: opaque objects with bytes I/O, errors as ValueError."""

import math

import pytest

from ldw_engine import (
    Ciphertext,
    Engine,
    MasterKey,
    PublicKey,
    SignalCiphertext,
    SignalRecord,
    UserKey,
)

# Small ring for speed, as in the C++ test (sigma_w ~ 0.08 pt)
SMALL_CONFIG = {"N": 2048, "scale": 2.0**40}


@pytest.fixture(scope="module")
def keys():
    engine = Engine(**SMALL_CONFIG)
    pk, msk = engine.setup()
    users = [engine.user_keygen(pk, msk) for _ in range(3)]
    return engine, pk, msk, users


@pytest.fixture(scope="module")
def signal(keys):
    engine, pk, _, _ = keys
    values = [float(i % 500) - 250.5 for i in range(2500)]  # 3 blocks
    ct, record = engine.encrypt_signal(pk, values)
    return values, ct, record


def test_config_and_properties(keys):
    engine = keys[0]
    assert engine.config["N"] == 2048
    assert engine.config["scale"] == 2.0**40
    assert engine.slot_count == 1024
    assert engine.width == 8
    assert engine.max_abs_value > 1000


def test_objects_have_types_and_no_constructor(keys, signal):
    _, pk, msk, users = keys
    _, ct, record = signal
    assert isinstance(pk, PublicKey) and isinstance(msk, MasterKey)
    assert all(isinstance(u, UserKey) for u in users)
    assert isinstance(ct, SignalCiphertext) and isinstance(record, SignalRecord)
    assert (ct.length, ct.blocks, record.length) == (2500, 3, 2500)
    assert "N = 2048" in repr(pk)
    with pytest.raises(TypeError):
        PublicKey()


def test_bytes_round_trip(keys, signal):
    engine, pk, msk, users = keys
    _, ct, record = signal
    single = engine.encrypt(pk, [1.0, 2.0])
    assert isinstance(single, Ciphertext)
    loaders = [
        (pk, engine.load_public_key),
        (msk, engine.load_master_key),
        (users[0], engine.load_user_key),
        (single, engine.load_ciphertext),
        (ct, engine.load_signal_ciphertext),
        (record, engine.load_signal_record),
    ]
    for obj, load in loaders:
        blob = obj.to_bytes()
        assert isinstance(blob, bytes)
        again = load(blob)
        assert type(again) is type(obj)
        assert again.to_bytes() == blob
    # A reloaded key still works in a second engine
    other = Engine(**SMALL_CONFIG)
    usk = other.load_user_key(users[0].to_bytes())
    assert other.decrypt_key(usk, other.load_ciphertext(single.to_bytes()))[:2] == [
        1,
        2,
    ]


def test_key_path_is_exact(keys):
    engine, pk, _, users = keys
    values = list(range(256))
    ct = engine.encrypt(pk, [float(v) for v in values])
    for usk in users:
        assert engine.decrypt_key(usk, ct)[:256] == values


def test_signal_path_matches_expected_watermark(keys, signal):
    engine, _, msk, users = keys
    values, ct, record = signal
    for usk in users:
        decrypted = engine.decrypt_signal(usk, ct)
        assert len(decrypted) == len(values)
        residual = [d - v for d, v in zip(decrypted, values)]
        # sigma_w ~ 0.08: |w| > 1 pt is a > 12-sigma event per slot (F9)
        assert 0 < max(abs(r) for r in residual) < 1
        expected = engine.expected_watermark(record, usk, msk)
        assert max(abs(r - e) for r, e in zip(residual, expected)) < 1e-4


def test_trace_scores(keys):
    engine, pk, msk, users = keys
    values = [0.0] * 3000
    ct, record = engine.encrypt_signal(pk, values)
    leaked = engine.decrypt_signal(users[1], ct)
    scores = engine.trace_scores(leaked, record, users, msk)
    # The per-trace threshold (A15): an innocent user is accused with
    # probability at most epsilon = 1e-7 (F9)
    tau = engine.trace_threshold(leaked, record, len(users), 1e-7)
    assert [s > tau for s in scores] == [False, True, False]
    deviation = engine.trace_deviation(leaked, record)
    assert tau == pytest.approx(deviation * (2 * math.log(len(users) / 1e-7)) ** 0.5)
    assert engine.offset_sigma > 0
    # The a-priori estimate is close to it for a clean leak (within 25%, as
    # in test_tracing)
    estimate = engine.accusation_threshold(len(values), len(users), 1e-7, 1)
    assert estimate == pytest.approx(tau, rel=0.25)
    for bad in (
        lambda: engine.trace_threshold(leaked, record, 0, 1e-6),
        lambda: engine.trace_threshold(leaked, record, 3, 1.0),
        lambda: engine.trace_deviation(leaked[:-1], record),
        lambda: engine.trace_deviation([0.0] * len(values), record),
        lambda: engine.accusation_threshold(len(values), len(users), 1e-6, 0),
    ):
        with pytest.raises(ValueError):
            bad()


def test_bad_blobs_and_objects_raise(keys, signal):
    engine, pk, msk, users = keys
    _, ct, record = signal
    with pytest.raises(ValueError):
        engine.load_user_key(b"junk")
    with pytest.raises(ValueError):
        engine.load_user_key(pk.to_bytes())  # a public key where a user key belongs
    with pytest.raises(ValueError):
        engine.load_ciphertext(ct.to_bytes())  # a SignalCiphertext, not a Ciphertext
    # Objects of the wrong type are rejected by pybind11
    with pytest.raises(TypeError):
        engine.decrypt_signal(pk, ct)
    # Objects and blobs from another ring are rejected
    other = Engine(N=1024, scale=2.0**40)
    with pytest.raises(ValueError, match="made with N 2048, this engine uses 1024"):
        other.decrypt_signal(users[0], ct)
    with pytest.raises(ValueError, match="N 2048"):
        other.trace_scores([0.1] * record.length, record, users, msk)
    with pytest.raises(ValueError, match="N 2048"):
        other.load_user_key(users[0].to_bytes())


def test_objects_carry_their_engine_parameters(keys, signal):
    """Base 2^11 keeps width 8 with a 58-bit q, so only the parameters tell
    the engines apart (DECISIONS.md A17, B2); keys ignore the scale."""
    engine, pk, msk, users = keys
    _, ct, record = signal
    wide = Engine(**SMALL_CONFIG, base=2048)
    assert wide.width == engine.width
    wpk, wmsk = wide.setup()
    wuser = wide.user_keygen(wpk, wmsk)
    wct, wrecord = wide.encrypt_signal(wpk, [1.0, 2.0])
    assert "base = 2048" in repr(wmsk)
    # Objects across engines, both ways, naming the base and both values
    with pytest.raises(
        ValueError, match="master_key was made with base 2048, this engine uses 1024"
    ):
        engine.user_keygen(pk, wmsk)
    with pytest.raises(
        ValueError, match="user_key was made with base 1024, this engine uses 2048"
    ):
        wide.decrypt_signal(users[0], wct)
    with pytest.raises(ValueError, match="base"):
        engine.decrypt_signal(wuser, ct)
    with pytest.raises(ValueError, match="base"):
        engine.expected_watermark(wrecord, users[0], msk)
    # Blobs too
    for load, obj in (
        (engine.load_master_key, wmsk),
        (engine.load_public_key, wpk),
        (engine.load_user_key, wuser),
        (engine.load_signal_ciphertext, wct),
        (engine.load_signal_record, wrecord),
    ):
        with pytest.raises(ValueError, match="base 2048, this engine uses 1024"):
            load(obj.to_bytes())
    with pytest.raises(ValueError, match="base 1024, this engine uses 2048"):
        wide.load_master_key(msk.to_bytes())

    # Another scale: keys work as objects and as bytes, ciphertexts and
    # records do not
    rescaled = Engine(N=2048, scale=2.0**41)
    usk = rescaled.load_user_key(users[0].to_bytes())
    rescaled.load_master_key(msk.to_bytes())
    rescaled.encrypt_signal(pk, [1.0])  # a key made by `engine`
    rescaled.user_keygen(pk, msk)
    # sigma_w ~ 0.04 at scale 2^41: 0.5 is a > 12-sigma margin (F9)
    assert rescaled.decrypt_signal(usk, rescaled.encrypt_signal(pk, [5.0])[0])[
        0
    ] == pytest.approx(5, abs=0.5)
    with pytest.raises(ValueError, match="scale"):
        rescaled.decrypt_signal(users[0], ct)
    with pytest.raises(ValueError, match="scale"):
        rescaled.expected_watermark(record, users[0], msk)
    with pytest.raises(ValueError, match="scale"):
        rescaled.load_signal_ciphertext(ct.to_bytes())
    with pytest.raises(ValueError, match="scale"):
        rescaled.load_signal_record(record.to_bytes())


def test_invalid_config_and_values():
    with pytest.raises(ValueError):
        Engine(N=3000)
    with pytest.raises(ValueError):
        Engine(base=1000)
    engine = Engine(**SMALL_CONFIG)
    pk, _ = engine.setup()
    with pytest.raises(ValueError):
        engine.encrypt(pk, [engine.max_abs_value * 2])


def test_type_stubs_match_the_module():
    """_native.pyi declares exactly the public members of each class."""
    import ast
    from pathlib import Path

    import ldw_engine
    import ldw_engine._native as native

    # Next to the package's __init__.py (in an editable install the compiled
    # module lives elsewhere)
    stub = Path(ldw_engine.__file__).with_name("_native.pyi")
    tree = ast.parse(stub.read_text())
    classes = [c for c in tree.body if isinstance(c, ast.ClassDef)]
    assert {c.name for c in classes} == {
        name for name in dir(native) if isinstance(getattr(native, name), type)
    }
    for cls in classes:
        declared = {f.name for f in cls.body if isinstance(f, ast.FunctionDef)}
        runtime = {k for k in vars(getattr(native, cls.name)) if not k.startswith("_")}
        assert declared - {"__init__"} == runtime, cls.name
