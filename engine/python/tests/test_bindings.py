"""ldw_engine: bytes in, bytes out, errors as ValueError."""

import pytest

from ldw_engine import Engine

# Small ring for speed, as in the C++ test (sigma_w ~ 0.08 pt)
SMALL_CONFIG = {"N": 2048, "scale": 2.0**40}


@pytest.fixture(scope="module")
def keys():
    engine = Engine(**SMALL_CONFIG)
    pk, msk = engine.setup()
    users = [engine.user_keygen(pk, msk) for _ in range(3)]
    return engine, pk, msk, users


def test_config_and_properties(keys):
    engine = keys[0]
    assert engine.config["N"] == 2048
    assert engine.config["scale"] == 2.0**40
    assert engine.slot_count == 1024
    assert engine.width == 8
    assert engine.max_abs_value > 1000


def test_blobs_are_bytes(keys):
    _, pk, msk, users = keys
    assert all(isinstance(b, bytes) for b in [pk, msk, *users])


def test_key_path_is_exact(keys):
    engine, pk, _, users = keys
    values = list(range(256))
    ct, _ = engine.encrypt(pk, [float(v) for v in values])
    for usk in users:
        assert engine.decrypt_key(usk, ct)[:256] == values


def test_signal_path_matches_expected_watermark(keys):
    engine, pk, msk, users = keys
    values = [float(i % 500) - 250.5 for i in range(2500)]  # 3 blocks
    ct, record = engine.encrypt_signal(pk, values)
    for usk in users:
        decrypted = engine.decrypt_signal(usk, ct)
        assert len(decrypted) == len(values)
        residual = [d - v for d, v in zip(decrypted, values)]
        assert 0 < max(abs(r) for r in residual) < 1
        expected = engine.expected_watermark(record, usk, msk)
        assert max(abs(r - e) for r, e in zip(residual, expected)) < 1e-4


def test_trace_scores(keys):
    engine, pk, msk, users = keys
    values = [0.0] * 3000
    ct, record = engine.encrypt_signal(pk, values)
    leaked = engine.decrypt_signal(users[1], ct)
    scores = engine.trace_scores(leaked, record, users, msk)
    tau = engine.accusation_threshold(len(values), len(users), 1e-6, 1)
    assert [s > tau for s in scores] == [False, True, False]


def test_bad_blobs_raise_value_error(keys):
    engine, pk, msk, users = keys
    ct, _ = engine.encrypt(pk, [1.0])
    with pytest.raises(ValueError):
        engine.decrypt_key(users[0], b"junk")
    with pytest.raises(ValueError):
        engine.decrypt_key(pk, ct)  # a public key where a user key belongs
    with pytest.raises(ValueError):
        engine.decrypt_signal(users[0], ct)  # a Ciphertext, not a SignalCiphertext
    other = Engine(N=1024, scale=2.0**40)
    with pytest.raises(ValueError):
        other.decrypt_key(users[0], ct)  # wrong ring


def test_invalid_config_and_values():
    with pytest.raises(ValueError):
        Engine(N=3000)
    with pytest.raises(ValueError):
        Engine(base=1000)
    engine = Engine(**SMALL_CONFIG)
    pk, _ = engine.setup()
    with pytest.raises(ValueError):
        engine.encrypt(pk, [engine.max_abs_value * 2])
