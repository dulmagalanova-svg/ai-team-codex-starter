#!/usr/bin/env bash
set -Eeuo pipefail
SOURCE_ROOT=$(cd "$(dirname "$0")" && pwd)
RELEASE_B64="$SOURCE_ROOT/releases/diana-student-738237609d.tar.gz.b64"
EXPECTED_SHA256="738237609d1fa7920edf7d667386c5681053c050944bb179a977c8c9fddde08e"
[[ -f "$RELEASE_B64" ]] || { echo "ОШИБКА: архив новой версии не найден" >&2; exit 1; }
TEMP_ROOT=$(mktemp -d)
trap 'rm -rf "$TEMP_ROOT"' EXIT
base64 -d "$RELEASE_B64" > "$TEMP_ROOT/release.tar.gz"
echo "$EXPECTED_SHA256  $TEMP_ROOT/release.tar.gz" | sha256sum -c -
mkdir "$TEMP_ROOT/app"
tar -xzf "$TEMP_ROOT/release.tar.gz" -C "$TEMP_ROOT/app"

bash "$TEMP_ROOT/app/install.sh"
