#!/usr/bin/env bash
# Reproducible drasim build. Creates .build/ (git-ignored):
#   .build/kubernetes  shallow clone of kubernetes v1.37.3, checked to be commit f81a9c5f
#   .build/go1.26.6    official Go from dl.google.com, sha256 checked against go.dev's list
# then builds drasim/drasim with drasim/build.sh and prints the build record
# (the content of a batch's build.txt). Needs network only for the first run.
# Other pins, e.g. Kubernetes v1.38.0-rc.0 (batch KT2rc used this recipe on an earlier drasim source,
# so it does not rebuild KT2rc's binary b84638f3):
#   K8S_TAG=v1.38.0-rc.0 K8S_COMMIT=3e91cbdaaa528b0e35c86c33896b6b5f70b8b572 GO_VER=1.27.4 \
#   GO_SHA=91a44a2b8a716600ad94a4f143e156116620db8828086a6e3602291be9bd0bb4 OUT=drasim/drasim-v1.38.0-rc.0 OVERLAY=drasim/src-k8s138 tools/setup_build.sh
# Batch R16 (Kubernetes v1.37.4 patch release, Go unchanged):
#   K8S_TAG=v1.37.4 K8S_COMMIT=f1f5c455cad34a306c94bf844cc68f5feb1ee861 OUT=drasim/drasim-v1.37.4 tools/setup_build.sh
# Batch KT2 (Kubernetes v1.38.0 release; Go 1.27.4, overlay drasim/src-k8s138):
#   K8S_TAG=v1.38.0 K8S_COMMIT=bc998a1c03da86cbfa27d4904077a94ac827033f GO_VER=1.27.4 \
#   GO_SHA=91a44a2b8a716600ad94a4f143e156116620db8828086a6e3602291be9bd0bb4 OUT=drasim/drasim-v1.38.0 OVERLAY=drasim/src-k8s138 tools/setup_build.sh
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"; b="$root/.build"; mkdir -p "$b"
K8S_TAG=${K8S_TAG:-v1.37.3}; K8S_COMMIT=${K8S_COMMIT:-f81a9c5f95912fd97b7c8aa4966301aeae84a253}
GO_VER=${GO_VER:-1.26.6};  GO_SHA=${GO_SHA:-2dc95ce4675829f2df0e86b28bcef3283635902062a5f0580ca659bf570f3204}  # darwin-arm64
OUT=${OUT:-drasim/drasim}; case "$OUT" in /*) ;; *) OUT="$root/$OUT";; esac
KDIR="$b/kubernetes"; [ "$K8S_TAG" = v1.37.3 ] || KDIR="$b/k8s-$K8S_TAG"
[ "$(uname -s)-$(uname -m)" = "Darwin-arm64" ] || { echo "GO_SHA is for darwin-arm64; look up yours at https://go.dev/dl/?mode=json&include=all" >&2; exit 1; }

[ -d "$KDIR" ] || git clone -q --depth 1 --branch "$K8S_TAG" https://github.com/kubernetes/kubernetes.git "$KDIR"
[ "$(git -C "$KDIR" rev-parse HEAD)" = "$K8S_COMMIT" ] || { echo "k8s checkout is not $K8S_COMMIT" >&2; exit 1; }
[ -z "$(git -C "$KDIR" status --porcelain | grep -v '^?? cmd/drasim/$' || true)" ] || { echo "k8s checkout has local changes" >&2; exit 1; }

if [ ! -x "$b/go$GO_VER/bin/go" ]; then
  tgz="$b/go$GO_VER.darwin-arm64.tar.gz"
  curl -fsSL -o "$tgz" "https://dl.google.com/go/go$GO_VER.darwin-arm64.tar.gz"
  echo "$GO_SHA  $tgz" | shasum -a 256 -c -
  mkdir -p "$b/go$GO_VER" && tar -xzf "$tgz" -C "$b/go$GO_VER" --strip-components 1
fi

GO="$b/go$GO_VER/bin/go" K8S_SRC="$KDIR" OUT="$OUT" OVERLAY="${OVERLAY:-}" GOPATH="$b/gopath" GOCACHE="$b/gocache" \
  "$root/drasim/build.sh" >&2
echo "binary_sha256 $(shasum -a 256 "$OUT" | cut -d' ' -f1)"
echo "go_version $("$b/go$GO_VER/bin/go" version)"
echo "k8s_commit $(git -C "$KDIR" rev-parse HEAD)"
[ -z "${OVERLAY:-}" ] || echo "overlay $OVERLAY $(cat "$root/$OVERLAY"/*.go | shasum -a 256 | cut -d' ' -f1)"
echo "drasim_src_commit $(git -C "$root" rev-parse HEAD)$([ -z "$(git -C "$root" status --porcelain drasim/src)" ] || echo '-dirty')"
