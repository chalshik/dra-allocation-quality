#!/usr/bin/env bash
# Build drasim inside a Kubernetes source tree so that it links the unmodified
# upstream allocator from the tree's vendored workspace (no network needed).
#   K8S_SRC  path to a kubernetes/kubernetes checkout (tested: v1.37.3)
#   GO       go binary (>= the version in the checkout's go.mod)
#   OUT      output path (default drasim/drasim)
#   OVERLAY  optional dir whose *.go replace same-named files of src/ (e.g. drasim/src-k8s138)
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
K8S_SRC="${K8S_SRC:?set K8S_SRC to a kubernetes checkout}"
GO="${GO:-go}"
OUT="${OUT:-$here/drasim}"
rm -rf "$K8S_SRC/cmd/drasim" && mkdir -p "$K8S_SRC/cmd/drasim"
cp "$here"/src/*.go "$K8S_SRC/cmd/drasim/"
[ -z "${OVERLAY:-}" ] || cp "$OVERLAY"/*.go "$K8S_SRC/cmd/drasim/"
(cd "$K8S_SRC" && GOTOOLCHAIN=local GOFLAGS=-mod=vendor "$GO" build -o "$OUT" ./cmd/drasim)
echo "built $OUT against $(git -C "$K8S_SRC" describe --tags 2>/dev/null || echo unknown)"
