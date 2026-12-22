#!/usr/bin/env bash
# Build the simulator inside a Kubernetes checkout, so that it links the
# unmodified allocator of that version. Downloads Kubernetes and Go once.
#
#   simulator/build.sh          the simulator, Kubernetes v1.37.3
#   simulator/build.sh real     the real-scheduler replay, v1.37.3
#   simulator/build.sh 1.37.4   the simulator on another version
#   simulator/build.sh 1.38.0
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
build="$here/../.build"
what="${1:-1.37.3}"

version=1.37.3; commit=f81a9c5f95912fd97b7c8aa4966301aeae84a253
go_version=1.26.6
case "$what" in
  1.37.3|real) ;;
  1.37.4) version=1.37.4; commit=f1f5c455cad34a306c94bf844cc68f5feb1ee861 ;;
  1.38.0) version=1.38.0; commit=bc998a1c03da86cbfa27d4904077a94ac827033f; go_version=1.27.4 ;;
  *) echo "usage: $0 [real | 1.37.3 | 1.37.4 | 1.38.0]" >&2; exit 1 ;;
esac

mkdir -p "$build"
build="$(cd "$build" && pwd)"
k8s="$build/kubernetes-$version"
if [ ! -d "$k8s" ]; then
  git clone -q --depth 1 --branch "v$version" https://github.com/kubernetes/kubernetes.git "$k8s"
fi
[ "$(git -C "$k8s" rev-parse HEAD)" = "$commit" ] || { echo "$k8s is not at commit $commit" >&2; exit 1; }

# Set GO to use your own Go toolchain instead.
if [ -z "${GO:-}" ]; then
  GO="$build/go$go_version/bin/go"
  if [ ! -x "$GO" ]; then
    os="$(uname -s | tr '[:upper:]' '[:lower:]')"
    arch="$(uname -m)"
    case "$arch" in x86_64) arch=amd64 ;; aarch64) arch=arm64 ;; esac
    mkdir -p "$build/go$go_version"
    curl -fsSL "https://dl.google.com/go/go$go_version.$os-$arch.tar.gz" | tar -xz -C "$build/go$go_version" --strip-components 1
  fi
fi
export GOTOOLCHAIN=local GOFLAGS=-mod=vendor

if [ "$what" = real ]; then
  dst="$k8s/test/integration/drareplay"
  rm -rf "$dst"; mkdir -p "$dst"
  for f in "$here"/src/*.go; do
    sed 's/^package main$/package drareplay/' "$f" > "$dst/$(basename "$f")"
  done
  cp "$here"/real_scheduler/*.go "$dst/"
  (cd "$k8s" && "$GO" test -c -o "$build/real_scheduler.test" ./test/integration/drareplay)
  echo "built .build/real_scheduler.test"
else
  dst="$k8s/cmd/drasim"
  out="$build/drasim"
  [ "$version" = 1.37.3 ] || out="$build/drasim-$version"
  rm -rf "$dst"; mkdir -p "$dst"
  cp "$here"/src/*.go "$dst/"
  [ "$version" != 1.38.0 ] || cp "$here"/kubernetes-1.38/*.go "$dst/"
  (cd "$k8s" && "$GO" build -o "$out" ./cmd/drasim)
  echo "built .build/$(basename "$out")"
fi
rm -rf "$dst"
