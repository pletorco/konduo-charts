#!/usr/bin/env bash
set -euo pipefail

repo_root=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
chart="$repo_root/charts/konduo-postgresql"
helm_bin=${HELM_BIN:-helm}
fixture_dir=$(mktemp -d)
trap 'rm -rf "$fixture_dir"' EXIT HUP INT TERM

"$helm_bin" template konduo "$chart" \
  --namespace konduo \
  --set auth.existingSecret.name=konduo-postgresql-auth \
  > "$fixture_dir/default.yaml"
rg -q 'imageName: "ghcr.io/cloudnative-pg/postgresql:18.4-system-trixie"' "$fixture_dir/default.yaml"
rg -q '^    synchronous:$' "$fixture_dir/default.yaml"

"$helm_bin" template konduo "$chart" \
  --namespace konduo \
  --set auth.existingSecret.name=konduo-postgresql-auth \
  --set-string cluster.imageName='registry.example.invalid/konduo/postgresql:18.4-system-trixie@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa' \
  > "$fixture_dir/mirror.yaml"
rg -q 'imageName: "registry.example.invalid/konduo/postgresql:18.4-system-trixie@sha256:aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"' "$fixture_dir/mirror.yaml"

"$helm_bin" template konduo "$chart" \
  --namespace konduo \
  --set auth.existingSecret.name=konduo-postgresql-auth \
  --set replication.synchronous.enabled=false \
  > "$fixture_dir/async.yaml"
if rg -q '^    synchronous:$' "$fixture_dir/async.yaml"; then
  printf 'asynchronous policy unexpectedly rendered a synchronous stanza\n' >&2
  exit 1
fi

if "$helm_bin" template konduo "$chart" \
  --set auth.existingSecret.name=konduo-postgresql-auth \
  --set cluster.instances=4 >/dev/null 2>&1; then
  printf 'invalid instance count was accepted\n' >&2
  exit 1
fi

if "$helm_bin" template konduo "$chart" \
  --set auth.existingSecret.name=konduo-postgresql-auth \
  --set-string cluster.imageName= >/dev/null 2>&1; then
  printf 'empty image reference was accepted\n' >&2
  exit 1
fi

printf 'konduo-postgresql render tests passed\n'
