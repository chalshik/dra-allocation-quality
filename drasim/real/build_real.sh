#!/usr/bin/env bash
# Build the real-scheduler replay as a test binary inside a Kubernetes checkout.
#   K8S_SRC  path to a kubernetes/kubernetes checkout (tested: v1.37.3);  GO  go binary
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
K8S_SRC="${K8S_SRC:?set K8S_SRC to a kubernetes checkout}"; GO="${GO:-go}"
dst="$K8S_SRC/test/integration/drareplay"
rm -rf "$dst" && mkdir -p "$dst"
for f in "$here"/../src/*.go; do sed 's/^package main$/package drareplay/' "$f" > "$dst/$(basename "$f")"; done
cp "$here"/plugin.go "$here"/replay_test.go "$dst/"
OUT="${OUT:-$here/drareplay.test}"
(cd "$K8S_SRC" && GOTOOLCHAIN=local GOFLAGS=-mod=vendor "$GO" test -c -o "$OUT" ./test/integration/drareplay)
rm -rf "$dst"   # leave the pinned checkout clean (tools/setup_build.sh checks it)
echo "built $OUT"
