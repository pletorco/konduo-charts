#!/usr/bin/env bash
# Package the standalone charts without resolving dependencies. Helm records
# wall-clock metadata, so normalize every archive after packaging.
set -euo pipefail

# Git does not track directory modes. Normalize the extraction and archive
# modes even when a developer checkout uses a group-writable umask.
umask 022

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HELM="${HELM:-helm}"
OUTPUT_DIR="${1:-}"
CHART="${CHART:-}"

fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
usage() { echo "Usage: package-charts.sh OUTPUT_DIR" >&2; }

[ "$#" -eq 1 ] || { usage; exit 2; }
[ -n "$OUTPUT_DIR" ] || fail "output directory is required"
command -v "$HELM" >/dev/null 2>&1 || fail "Helm is required (set HELM to override)"
command -v tar >/dev/null 2>&1 || fail "tar is required"
command -v gzip >/dev/null 2>&1 || fail "gzip is required"
command -v sha256sum >/dev/null 2>&1 || fail "sha256sum is required"

case "$CHART" in
  "") charts=("$ROOT_DIR/charts/konduo" "$ROOT_DIR/charts/konduo-postgresql") ;;
  konduo|konduo-postgresql) charts=("$ROOT_DIR/charts/$CHART") ;;
  *) fail "unknown chart: $CHART" ;;
esac

mkdir -p "$OUTPUT_DIR/packages"
package_dir="$OUTPUT_DIR/packages"
temporary="$(mktemp -d "${TMPDIR:-/tmp}/konduo-chart-package.XXXXXX")"
cleanup() { rm -rf "$temporary"; }
trap cleanup EXIT HUP INT TERM

packages=()
for chart in "${charts[@]}"; do
  [ -f "$chart/Chart.yaml" ] || fail "chart metadata is missing: $chart"
  if awk '/^dependencies:/{ found=1 } END { exit(found ? 0 : 1) }' "$chart/Chart.yaml"; then
    fail "remote or vendored Helm dependencies are not supported: $chart"
  fi
  name="$(awk -F': *' '$1 == "name" { print $2; exit }' "$chart/Chart.yaml")"
  version="$(awk -F': *' '$1 == "version" { print $2; exit }' "$chart/Chart.yaml" | tr -d '\"')"
  [ "$name" = "$(basename "$chart")" ] || fail "chart name is invalid: $chart"
  [ -n "$version" ] || fail "chart version is missing: $chart"
  case "$name" in
    konduo) "$HELM" lint "$chart" -f "$chart/examples/bundled.yaml" >/dev/null ;;
    konduo-postgresql) "$HELM" lint "$chart" --set auth.existingSecret.name=offline-existing-secret >/dev/null ;;
  esac
  "$HELM" package "$chart" --destination "$package_dir" >/dev/null
  package="$package_dir/$name-$version.tgz"
  [ -f "$package" ] || fail "Helm did not create the expected package: $name-$version.tgz"
  tar -tzf "$package" | awk '
    /^\// || /(^|\/)\.\.?(\/|$)/ || /\\/ { exit 1 }
    END { if (NR == 0) exit 1 }
  ' || fail "chart package has an unsafe or empty archive: $(basename "$package")"
  extract_dir="$temporary/$name"
  mkdir -p "$extract_dir"
  tar --warning=no-timestamp -xzf "$package" -C "$extract_dir"
  mapfile -t members < <(find "$extract_dir" -mindepth 1 -maxdepth 1 -printf '%f\n' | LC_ALL=C sort)
  [ "${#members[@]}" -eq 1 ] || fail "chart package must have one root directory: $(basename "$package")"
  [ "${members[0]}" = "$name" ] || fail "chart package root is unexpected: $(basename "$package")"
  # These GNU tar and gzip flags intentionally match the former CE packager.
  tar --sort=name --mtime='@0' --owner=0 --group=0 --numeric-owner -C "$extract_dir" -cf - "${members[0]}" \
    | gzip -n -9 > "$temporary/$name.tgz"
  mv "$temporary/$name.tgz" "$package"
  packages+=("$package")
done

(cd "$package_dir" && sha256sum "${packages[@]##*/}" | LC_ALL=C sort > SHA256SUMS)
printf 'Packaged %s chart(s) in %s\n' "${#packages[@]}" "$package_dir"
