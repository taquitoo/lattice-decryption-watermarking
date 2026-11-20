"""Concrete security of the scheme's hardness assumptions, with the lattice
estimator (Albrecht et al., https://github.com/malb/lattice-estimator).

Runs under SageMath, e.g. with the official image (DECISIONS.md A22):

    git clone https://github.com/malb/lattice-estimator build/lattice-estimator
    git -C build/lattice-estimator checkout 53da5982597709ba0fdf94ea37a84d822310fd84
    docker run --rm -v "$PWD":/repo:ro sagemath/sagemath@sha256:310dfe23fc786f3a5a06a7b0387c60201ec79b32c0db941b7624505ee5edb565 \\
        "sage -python /repo/evaluation/security_estimate.py [tag ...]" \\
        > build/evaluation/security.log

(The image runs as its own user, so the repository is mounted read-only and
the results are printed: the last line of the log is the JSON.)

The instances, at production parameters (N = 2^15, q ~ 2^58, sigma = 3.19,
gadget base 2^10, width l = 8):

1. Public key, LWE in the master secret s (Setup): b = <a, s> + e0. OpenFHE's
   MP12 a = [1, a_hat, g - (a_hat r + e)] starts with the constant 1
   (checked: a_0 has coefficient 0 equal to 1 and all others 0), so s_0
   only adds to the error: rank l - 1 = 7, one ring sample.
2. Encryption, Ring-LWE in the ephemeral u: c0 = u a + e1, c1 = u b + e2 +
   Delta m, i.e. l + 1 = 9 ring samples in one secret of dimension N.
3. The MP12 trapdoor: a_hat r_i + e_i for each of the 6 gadget columns, one
   ring sample per secret r_i (pseudorandomness of a).
4. Passive key recovery from published copies (TODO.md, Completed: "Key
   leakage"): a leaked copy gives equations in the user key s_i = s + g_i
   whose only noise is the written rounding (C7). Modelled as LWE in s_i
   (dimension l N, coefficients of standard deviation ~2.72e7) with error
   2^18 per coefficient at the 1e-6 pt step, and as many samples as the
   attacker wants (here m = n = 8N; see 6). The rounding error
   is deterministic (LWR-like); treating it as Gaussian is the usual
   heuristic.

5. The same at MIN_SAFE_STEP = 1e-9 pt (signal.py), where the rounding error
   is ~2^8 per coefficient: the floor the written precision must not cross.
6. Instances 4 and 5 with m = 2n, 4n (and 8n) samples, and at the shaped floor
   5e-8 pt (error ~2^13.7, C13), with m up to 8n (added 2026-11-20). With
   m = n the estimator swaps secret and error (LWEParameters.normalize), so
   instances 4 and 5 are attacked with the key's 2^24.7 as error; from
   m = 2n it uses the normal form, whose secret has the rounding's size.
   Only real parts are published, so a full block gives N/2 equations:
   m = 8N takes 16 full blocks of one user, 2 x 8N takes 32 (~116
   PIC-sized documents).

Each instance gets the rough estimate (usvp and dual-hybrid, core-SVP cost
model), the literature's usual comparison point.

At the real dimensions every attack needs a block size beyond the lattice
dimension and the estimator returns infinity. To still quantify the margin,
each instance is also estimated with its dimensions (n, m) divided by 2^k,
k = 1, 2, ..., until the cost is finite: the result is the smallest dimension
that would still give 128 bits, i.e. how many halvings of N the parameters
could absorb.
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "build" / "lattice-estimator"))

from estimator import LWE, ND  # noqa: E402
from estimator.lwe_parameters import LWEParameters  # noqa: E402

N = 2**15
Q = 288230376147582977  # the engine's 58-bit prime at N = 2^15 (q = 1 mod 2N)
SIGMA = 3.19
WIDTH = 8  # l = 6 gadget digits + 2
DIGITS = 6
OFFSET_SIGMA = 2.72e7  # sigma_g of the user offsets g_i (GaussSamp, measured)
ROUNDING_SIGMA = 2.0**18  # coefficient error of the 1e-6 pt rounding (C7)
FLOOR_SIGMA = 2.0**8  # the same at MIN_SAFE_STEP = 1e-9 pt
# A shaped copy (C13) writes kappa v with kappa <= 20 at the class step, so the
# raw value is exposed at step / 20 = 5e-8 pt: 2^18 / 20 ~ 2^13.7
SHAPED_SIGMA = ROUNDING_SIGMA / 20


def instances() -> dict[str, LWEParameters]:
    narrow = ND.DiscreteGaussian(SIGMA)
    return {
        "public key (MLWE in s, rank 7)": LWEParameters(
            n=(WIDTH - 1) * N,
            q=Q,
            Xs=narrow,
            Xe=ND.DiscreteGaussian(SIGMA * math.sqrt(2)),  # e0 + s_0
            m=N,
            tag="pk",
        ),
        "encryption (RLWE in u, 9 samples)": LWEParameters(
            n=N, q=Q, Xs=narrow, Xe=narrow, m=(WIDTH + 1) * N, tag="enc"
        ),
        "MP12 trapdoor (RLWE in r_i, 1 sample)": LWEParameters(
            n=N, q=Q, Xs=narrow, Xe=narrow, m=N, tag="trapdoor"
        ),
        "key from leaks (LWE in s_i, rounding 2^18)": LWEParameters(
            n=WIDTH * N,
            q=Q,
            Xs=ND.DiscreteGaussian(OFFSET_SIGMA),
            Xe=ND.DiscreteGaussian(ROUNDING_SIGMA),
            m=WIDTH * N,
            tag="leak",
        ),
        "key from leaks at the 1e-9 pt floor (rounding 2^8)": LWEParameters(
            n=WIDTH * N,
            q=Q,
            Xs=ND.DiscreteGaussian(OFFSET_SIGMA),
            Xe=ND.DiscreteGaussian(FLOOR_SIGMA),
            m=WIDTH * N,
            tag="leak-floor",
        ),
        # With m >= 2n the estimator moves to the normal form (secret of the
        # error's size, m - n samples); with m = n, above, it swaps secret and
        # error instead, so the error it attacks is the key's 2^24.7, not the
        # rounding (A22, Fable review 2). These give the attacker the samples
        # of 32, 64 and 128 full blocks (N/2 real equations each)
        **{
            f"key from leaks, {k} x 8N samples (rounding 2^{math.log2(e):.1f})": (
                LWEParameters(
                    n=WIDTH * N,
                    q=Q,
                    Xs=ND.DiscreteGaussian(OFFSET_SIGMA),
                    Xe=ND.DiscreteGaussian(e),
                    m=k * WIDTH * N,
                    tag=f"{tag}-{k}m",
                )
            )
            for tag, e, ks in (
                ("leak", ROUNDING_SIGMA, (2, 4, 8)),
                ("leak-floor", FLOOR_SIGMA, (2, 4, 8)),
                ("leak-shaped", SHAPED_SIGMA, (1, 2, 4)),
            )
            for k in ks
        },
    }


def log2_rop(cost) -> float:
    return float(math.log2(cost["rop"]))


def scaled(params: LWEParameters) -> list[dict]:
    """Rough estimates with n and m divided by 2, 4, ... until finite and
    below 128 bits."""
    rows = []
    for k in range(1, 12):
        p = params.updated(n=params.n >> k, m=params.m >> k)
        rough = LWE.estimate.rough(p, jobs=4, quiet=True)
        best = min(log2_rop(v) for v in rough.values())
        rows.append({"n": p.n, "m": p.m, "bits": best})
        print(f"   n = {p.n:>6}, m = {p.m:>6}: {best:.1f} bits", flush=True)
        if best < 128:
            break
    return rows


def main() -> None:
    out = {}
    only = [a for a in sys.argv[1:] if not a.startswith("--")]
    for name, params in instances().items():
        if only and params.tag not in only:
            continue
        print(f"== {name}: {params}", flush=True)
        rough = LWE.estimate.rough(params, jobs=4)
        entry = {
            "params": str(params),
            "rough": {k: log2_rop(v) for k, v in rough.items()},
            "scaled": scaled(params),
        }
        out[name] = entry
    print(json.dumps(out))


if __name__ == "__main__":
    main()
