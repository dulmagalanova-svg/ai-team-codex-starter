#!/usr/bin/env bash
set -Eeuo pipefail
SOURCE_ROOT=$(cd "$(dirname "$0")" && pwd)
RELEASE_B64="$SOURCE_ROOT/releases/diana-student-4d37ac1c39.tar.gz.b64"
EXPECTED_SHA256="4d37ac1c39d10be1675a939ef4d4bc0d8ebbbeb604e06ad58d51db6e3eb7a4cc"
[[ -f "$RELEASE_B64" ]] || { echo "ОШИБКА: архив новой версии не найден" >&2; exit 1; }
TEMP_ROOT=$(mktemp -d)
trap 'rm -rf "$TEMP_ROOT"' EXIT
base64 -d "$RELEASE_B64" > "$TEMP_ROOT/release.tar.gz"
echo "$EXPECTED_SHA256  $TEMP_ROOT/release.tar.gz" | sha256sum -c -
mkdir "$TEMP_ROOT/app"
tar -xzf "$TEMP_ROOT/release.tar.gz" -C "$TEMP_ROOT/app"

bash "$TEMP_ROOT/app/install.sh"
