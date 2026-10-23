# Fix R3 (worktree build/wt-test-review, uncommitted)

R3-1 test_payload.py test_tampering_is_detected: AGREE. Now `match="signature check failed"`
(text of Payload.verify, called first by decrypt_document). Byte 30 (header) is inside the f64
scale, so from_bytes still parses it. Mutation check: with verify() removed from client.py, all
4 params fail (before: would pass).

R3-2 test_store.py test_users_are_listed_without_loading_keys: AGREE. Inside a monkeypatch
context, Engine.load_user_key, Store.user_key, Store.credential and Credential.from_bytes all
raise; user_ids()/user_count() are called there. Rest of the test unchanged.

R3-3 test_client.py test_layout_carries_a_small_watermark: AGREE. Keep one shift per line (first
word: "Page"/"last"/"scaled"), asserting 612 = 12 x 51 independent values per axis; n and the
max_abs_bound count (8 x 612) use them. sigma_w re-measured: 0.0825 pt (204,800 slots, 10 users
x 20 records, N=2048, Delta=2^40). Comment derives the window: sample variance ~ chi2_nu/nu,
nu = 2n/(kurtosis-1) = 515; the kept window 0.05 < sigma < 0.12 (ratios 0.61/1.45) has ~2e-43
per side; the 1e-7 quantiles are 0.84/1.17.

R3-6 test_trace.py test_trace_holds_one_batch_of_keys_at_a_time: AGREE. pybind11 UserKey supports
weakref (checked). Now weak-references every UserKey handed out; before each next batch all must
be dead. The Batch wrapper is gone. Mutation check: making trace.py keep the keys in a module
list makes the test fail.

R3-8 test_corpus.py test_large_operand_units_shift_by_points_not_units: AGREE. Centred on 0.0825
(measured, as above); fixed window 0.4*sigma_w < sigma < 2*sigma_w. Derived with chi2, nu=37 for
the 44 unit values: P(<0.4) = 1.1e-9, P(>2) = 3e-15 (single-slot jump ~e^-46); smaller for the
>250 group. Still rules out 8-40x larger shifts. Dropped the now-unused stat_bounds import.

Verification: the 5 files' fast tier: 76 passed, 3 deselected (20.8 s). pre-commit on the 5 files:
passed. Mutations reverted (git checkout of client.py, trace.py; neither was modified before).
