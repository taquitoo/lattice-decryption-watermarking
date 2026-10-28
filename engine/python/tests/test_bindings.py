"""ldw_engine: opaque objects with bytes I/O, errors as ValueError."""

import math
import re
import struct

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

# Small ring for speed, calibrated to sigma_w = 0.05 pt like production: the
# Delta of Engine.calibrate_scale(N=2048), root mean square of 2,000
# calibrations (2026-10-23; one spreads by 2.4%, the mean by 0.05%). The same
# value as engine/tests/test_util.hpp (kSmallScale) and
# middleware/tests/conftest.py (DECISIONS.md F9). The key path rounds every
# slot: given e1 a slot is N(0, sigma_w^2 v) with v ~ chi^2_16 / 16 (l = 8),
# so it misrounds (|w| > 0.5) with probability
# E_v[erfc(0.5 / (sigma_w sqrt(2v)))] = 2.5e-12 (stat_bounds.slot_tail).
# The former Delta = 2^40 (sigma_w = 0.0825) gave 9e-7 per slot and needed a
# separate Delta = 2^44 engine for the key path.
SMALL_CONFIG = {"N": 2048, "scale": 1.815e12}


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
    assert engine.config["scale"] == SMALL_CONFIG["scale"]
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
    # A reloaded key decrypts a reloaded ciphertext in a second engine
    # (2 slots: misrounding has probability 5e-12, F9)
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
    # All 1,024 slots of 3 users, padding included: 3,072 slots fail with
    # probability 3,072 * 2.5e-12 = 8e-9 (F9)
    for usk in users:
        assert engine.decrypt_key(usk, ct) == values + [0] * (1024 - 256)


def test_signal_path_matches_expected_watermark(keys, signal):
    engine, _, msk, users = keys
    values, ct, record = signal
    for usk in users:
        decrypted = engine.decrypt_signal(usk, ct)
        assert len(decrypted) == len(values)
        residual = [d - v for d, v in zip(decrypted, values)]
        # sigma_w = 0.05: |w| > 1 pt is a 20-sigma event, 9e-28 per slot even
        # with the heavy-tailed slot variance (slot_tail, F9)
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
    # The a-priori estimate includes the cross-block factor: values at the
    # same slot of different blocks share g's evaluation there, which raises
    # the deviation's square by f = 1 + sum_k B_k (B_k - 1) / (2 (l + 1) M)
    # (B_k values at slot k; DECISIONS.md A14): f = 1.108 for 3,000 values.
    # Around the estimate, tau has relative std below sqrt(3.3 / M) (3.3%),
    # so 5.33 times that bounds it (F9)
    m, slots, width = len(values), engine.slot_count, engine.width
    pairs = sum(
        b * (b - 1) for b in (m // slots + (k < m % slots) for k in range(slots))
    )
    f = 1 + pairs / (2 * (width + 1) * m)
    assert engine.cross_block_factor(m) == pytest.approx(f, rel=1e-12)
    estimate = engine.accusation_threshold(len(values), len(users), 1e-7, 1)
    assert estimate == pytest.approx(tau, rel=5.33 * math.sqrt(3.3 / m))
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
    other = Engine(N=1024, scale=SMALL_CONFIG["scale"])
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
    # sigma_w = 0.05 * 1.815e12 / 2^41 = 0.0413 at scale 2^41: 0.5 is a
    # 12-sigma margin, slot_tail = 1.8e-15 (F9)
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


@pytest.fixture(scope="module")
def foreign():
    """Objects of an engine with base 2^11 (same width, other parameters)."""
    wide = Engine(**SMALL_CONFIG, base=2048)
    wpk, wmsk = wide.setup()
    wsct, wrecord = wide.encrypt_signal(wpk, [1.0, 2.0])
    return {
        "public_key": wpk,
        "master_key": wmsk,
        "user_key": wide.user_keygen(wpk, wmsk),
        "ciphertext": wide.encrypt(wpk, [1.0]),
        "signal_ciphertext": wsct,
        "record": wrecord,
    }


# Every method that takes an object, with each object argument in turn
# replaced (the name is the one the error uses, then which kind of object)
OBJECT_ARGUMENTS = [
    ("user_keygen", "public_key", "public_key"),
    ("user_keygen", "master_key", "master_key"),
    ("encrypt", "public_key", "public_key"),
    ("decrypt_key", "user_key", "user_key"),
    ("decrypt_key", "ciphertext", "ciphertext"),
    ("encrypt_signal", "public_key", "public_key"),
    ("decrypt_signal", "user_key", "user_key"),
    ("decrypt_signal", "ciphertext", "signal_ciphertext"),
    ("expected_watermark", "record", "record"),
    ("expected_watermark", "user_key", "user_key"),
    ("expected_watermark", "master_key", "master_key"),
    ("trace_scores", "record", "record"),
    ("trace_scores", "user_keys", "user_key"),
    ("trace_scores", "master_key", "master_key"),
    ("trace_deviation", "record", "record"),
    ("trace_threshold", "record", "record"),
]


def _call(engine, method, objects):
    """Calls method with the given objects and valid plain arguments."""
    o = objects
    residual = [0.1] * o["record"].length
    calls = {
        "user_keygen": lambda: engine.user_keygen(o["public_key"], o["master_key"]),
        "encrypt": lambda: engine.encrypt(o["public_key"], [1.0]),
        "decrypt_key": lambda: engine.decrypt_key(o["user_key"], o["ciphertext"]),
        "encrypt_signal": lambda: engine.encrypt_signal(o["public_key"], [1.0]),
        "decrypt_signal": lambda: engine.decrypt_signal(
            o["user_key"], o["signal_ciphertext"]
        ),
        "expected_watermark": lambda: engine.expected_watermark(
            o["record"], o["user_key"], o["master_key"]
        ),
        "trace_scores": lambda: engine.trace_scores(
            residual, o["record"], [o["user_key"]], o["master_key"]
        ),
        "trace_deviation": lambda: engine.trace_deviation(residual, o["record"]),
        "trace_threshold": lambda: engine.trace_threshold(
            residual, o["record"], 3, 1e-6
        ),
    }
    return calls[method]()


@pytest.fixture(scope="module")
def own_objects(keys, signal):
    engine, pk, msk, users = keys
    _, sct, record = signal
    return {
        "public_key": pk,
        "master_key": msk,
        "user_key": users[0],
        "ciphertext": engine.encrypt(pk, [1.0]),
        "signal_ciphertext": sct,
        "record": record,
    }


@pytest.mark.parametrize(("method", "name", "kind"), OBJECT_ARGUMENTS)
def test_every_method_rejects_an_object_of_another_engine(
    keys, own_objects, foreign, method, name, kind
):
    """Each object argument of each method is checked (DECISIONS.md B2): one
    from an engine with another base is rejected, naming it and both
    values; with every object its own, the call succeeds."""
    engine = keys[0]
    _call(engine, method, own_objects)
    objects = dict(own_objects, **{kind: foreign[kind]})
    with pytest.raises(
        ValueError, match=f"{name} was made with base 2048, this engine uses 1024"
    ):
        _call(engine, method, objects)


@pytest.mark.parametrize(("method", "name", "kind"), OBJECT_ARGUMENTS)
def test_only_ciphertexts_and_records_depend_on_the_scale(
    own_objects, method, name, kind
):
    """An engine with another scale accepts keys but rejects ciphertexts
    and records, naming the scale (DECISIONS.md B2)."""
    rescaled = Engine(N=2048, scale=2.0**41)
    keys_only = {
        k: v
        for k, v in own_objects.items()
        if k in ("public_key", "master_key", "user_key")
    }
    if kind in keys_only:
        # Every data argument made by the rescaled engine itself
        pk = own_objects["public_key"]
        sct, record = rescaled.encrypt_signal(pk, [1.0, 2.0])
        objects = dict(
            keys_only,
            ciphertext=rescaled.encrypt(pk, [1.0]),
            signal_ciphertext=sct,
            record=record,
        )
        _call(rescaled, method, objects)
    else:
        with pytest.raises(ValueError, match=f"{name} was made with scale"):
            _call(rescaled, method, own_objects)


def test_invalid_config_and_values():
    with pytest.raises(ValueError):
        Engine(N=3000)
    with pytest.raises(ValueError):
        Engine(base=1000)
    # bit_size 13 passes the range check (> log2 M = 12) but no 13-bit prime
    # is 1 mod 4096 (the only candidate, 4097, is 17 * 241): a ValueError
    # saying so, not OpenFHE's own error (DECISIONS.md A24)
    with pytest.raises(ValueError, match="no prime"):
        Engine(N=2048, bit_size=13)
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


def test_defaults_are_production_and_keyword_only():
    """Engine() is the production configuration (DECISIONS.md A4-A6, A10);
    every argument is keyword-only."""
    assert Engine().config == {
        "N": 32768,
        "bit_size": 58,
        "base": 1024,
        "sigma": 3.19,
        "scale": 1.136e14,
    }
    with pytest.raises(TypeError):
        Engine(2048)


def test_no_object_has_a_python_constructor():
    for cls in (
        PublicKey,
        MasterKey,
        UserKey,
        Ciphertext,
        SignalCiphertext,
        SignalRecord,
    ):
        with pytest.raises(TypeError):
            cls()


def test_results_have_the_documented_types(keys, signal):
    engine, pk, msk, users = keys
    values, ct, record = signal
    k = engine.decrypt_key(users[0], engine.encrypt(pk, [3.0]))
    assert len(k) == engine.slot_count and all(
        isinstance(x, int) and not isinstance(x, bool) for x in k
    )
    decrypted = engine.decrypt_signal(users[0], ct)
    expected = engine.expected_watermark(record, users[0], msk)
    for out in (decrypted, expected):
        assert len(out) == len(values) and all(isinstance(x, float) for x in out)


def test_properties_match_their_definitions(keys):
    engine, pk, _, _ = keys
    # q from the repr, which names the parameters (DECISIONS.md B2)
    q = int(re.search(r"q = (\d+)", repr(pk)).group(1))
    assert q.bit_length() == 58
    assert engine.max_abs_value == q / 2 / engine.config["scale"] - 1
    # SPECTRAL_BOUND(2048, 6, 2^10), as test_tracing checks in C++
    assert 6.8e6 < engine.offset_sigma < 7.0e6
    # The a-priori estimate is an instance method (it needs the width and
    # the slot count). One block: f = 1
    width, slots = engine.width, engine.slot_count
    assert engine.cross_block_factor(1000) == 1.0
    assert engine.accusation_threshold(1000, 6, 1e-6, 4) == pytest.approx(
        math.sqrt(2 * math.log(6 / 1e-6)) * math.sqrt((1 + 1 / width) * 4 / 1000),
        rel=1e-12,
    )
    # Several blocks: f = 1 + (B - 1) / (2 (l + 1)) for B full blocks, and
    # the estimate grows by sqrt(f)
    for B in (2, 3, 5):
        f = 1 + (B - 1) / (2 * (width + 1))
        assert engine.cross_block_factor(B * slots) == pytest.approx(f, rel=1e-12)
        assert engine.accusation_threshold(B * slots, 6, 1e-6, 4) == pytest.approx(
            math.sqrt(2 * math.log(6 / 1e-6))
            * math.sqrt((1 + 1 / width) * f * 4 / (B * slots)),
            rel=1e-12,
        )
    assert engine.cross_block_factor(0) == 1.0
    with pytest.raises(TypeError):
        Engine.accusation_threshold(1000, 6, 1e-6, 4)
    # calibrate_scale is static: callable on the class
    assert Engine.calibrate_scale(N=2048) > 0


def test_input_limits_raise_value_error(keys):
    engine, pk, _, _ = keys
    with pytest.raises(ValueError):
        engine.encrypt(pk, [0.0] * (engine.slot_count + 1))
    # The error names the index and the value (C++ default stream format, 6
    # significant digits, like "%g")
    bad = -(engine.max_abs_value + 1)
    with pytest.raises(ValueError, match=re.escape(f"value[2] = {bad:g} is outside")):
        engine.encrypt(pk, [0.0, 0.0, bad])
    with pytest.raises(ValueError, match=re.escape(f"value[0] = {-bad:g} is outside")):
        engine.encrypt_signal(pk, [-bad])
    # Values that are not finite are rejected too, naming the index and
    # saying so (DECISIONS.md A25)
    for bad in (math.nan, math.inf, -math.inf):
        with pytest.raises(ValueError, match=r"value\[1\] = .* is not finite"):
            engine.encrypt(pk, [1.0, bad])
        with pytest.raises(ValueError, match=r"value\[0\] = .* is not finite"):
            engine.encrypt_signal(pk, [bad])


def test_sigma_and_modulus_mismatches_are_named(keys, signal):
    """Objects from an engine with another sigma or q are rejected, naming
    the parameter and both values (DECISIONS.md B2)."""
    _, _, _, users = keys
    _, ct, _ = signal
    noisier = Engine(**SMALL_CONFIG, sigma=6.38)
    with pytest.raises(
        ValueError, match="was made with sigma 3.19, this engine uses 6.38"
    ):
        noisier.decrypt_signal(users[0], ct)
    smaller_q = Engine(**SMALL_CONFIG, bit_size=50)
    with pytest.raises(ValueError, match="was made with q "):
        smaller_q.decrypt_signal(users[0], ct)


def test_to_bytes_writes_the_parameters_the_object_carries(keys):
    """A key loaded by an engine with another scale carries that engine's
    parameters: its bytes differ from the original's in the scale field
    only (the last 8 bytes of the 36-byte parameters block)."""
    _, _, _, users = keys
    blob = users[0].to_bytes()
    rescaled = Engine(N=2048, scale=2.0**41)
    again = rescaled.load_user_key(blob).to_bytes()
    tag = len("ldw.UserSecretKey")
    scale_at = 8 + tag + 4 + 4 + 8 + 8 + 8
    differ = [i for i, (a, b) in enumerate(zip(blob, again)) if a != b]
    assert len(again) == len(blob) and differ
    assert all(scale_at <= i < scale_at + 8 for i in differ)
    assert struct.unpack_from("<d", again, scale_at)[0] == 2.0**41


def test_loaded_objects_trace_like_the_originals(keys):
    engine, pk, msk, users = keys
    values = [float(i % 300) for i in range(1500)]
    ct, record = engine.encrypt_signal(pk, values)
    leak = [d - v for d, v in zip(engine.decrypt_signal(users[2], ct), values)]
    other = Engine(**SMALL_CONFIG)
    loaded = other.trace_scores(
        leak,
        other.load_signal_record(record.to_bytes()),
        [other.load_user_key(u.to_bytes()) for u in users],
        other.load_master_key(msk.to_bytes()),
    )
    assert loaded == engine.trace_scores(leak, record, users, msk)


def test_the_package_ships_its_stubs_and_warns_about_raw_doubles():
    """py.typed ships next to the stubs, every method and property has a
    docstring, and decrypt_signal warns never to publish the raw doubles
    (DECISIONS.md B2, C7)."""
    from pathlib import Path

    import ldw_engine

    assert Path(ldw_engine.__file__).with_name("py.typed").is_file()
    for name, member in vars(Engine).items():
        if not name.startswith("_"):
            doc = (
                member.fget.__doc__ if isinstance(member, property) else member.__doc__
            )
            assert doc and doc.strip(), name
    assert "Never publish" in Engine.decrypt_signal.__doc__


def test_every_method_documents_each_argument():
    """Each argument named in a method's signature line appears in its
    docstring body (CLAUDE.md; the load_* methods since c031353)."""
    for name, member in vars(Engine).items():
        if name.startswith("_") or isinstance(member, property):
            continue
        signature, _, body = member.__doc__.partition("\n")
        for argument in re.findall(r"(\w+): ", signature.split("->")[0]):
            if argument != "self":
                assert argument in body, (name, argument)


def test_an_empty_signal_has_no_blocks(keys):
    """An empty signal is allowed in the engine (DECISIONS.md A25): it
    encrypts to 0 blocks and decrypts to an empty list (the broadcaster
    refuses a document with nothing to watermark)."""
    engine, pk, msk, users = keys
    ct, record = engine.encrypt_signal(pk, [])
    assert ct.length == 0 and ct.blocks == 0 and record.length == 0
    assert engine.decrypt_signal(users[0], ct) == []
    assert engine.expected_watermark(record, users[0], msk) == []
