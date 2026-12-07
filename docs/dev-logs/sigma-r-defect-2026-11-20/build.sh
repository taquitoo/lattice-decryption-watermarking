#!/bin/sh
# Build sigma_r_probe on the host against the system-wide OpenFHE 1.5.1,
# compiling the engine sources of the current checkout with the flags of
# build/host (Release), into build/sigma-r-probe/sigma_r_probe.
set -e
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/../../.." && pwd)
out="$repo/build/sigma-r-probe"
mkdir -p "$out"
FLAGS="-DMATHBACKEND=4 -I$repo/engine/include -isystem /usr/local/include/openfhe \
 -isystem /usr/local/include/openfhe/third-party/include -isystem /usr/local/include/openfhe/core \
 -isystem /usr/local/include/openfhe/pke -isystem /usr/local/include/openfhe/binfhe \
 -O3 -DNDEBUG -std=c++17 -Wall -Wextra -fopenmp"
c++ $FLAGS -o "$out/sigma_r_probe" "$here/sigma_r_probe.cpp" \
  "$repo/engine/src/engine.cpp" "$repo/engine/src/serialization.cpp" \
  -Wl,-rpath,/usr/local/lib /usr/local/lib/libOPENFHEpke.so.1.5.1 \
  /usr/local/lib/libOPENFHEbinfhe.so.1.5.1 /usr/local/lib/libOPENFHEcore.so.1.5.1 \
  -fopenmp -ldl -lpthread
