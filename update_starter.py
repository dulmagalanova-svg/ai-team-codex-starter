#!/usr/bin/env python3
"""Safely update an installed starter without replacing local agent data."""

from __future__ import annotations

import argparse
import io
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Callable


ARCHIVE_URL = (
    "https://github.com/dulmagalanova-svg/ai-team-codex-starter/"
    "archive/refs/heads/main.zip"
)
MAX_ARCHIVE_BYTES = 50 * 1024 * 1024
MAX_EXTRACTED_BYTES = 100 * 1024 * 1024
PROTECTED_ROOTS = {".env", ".git", ".state", "agent-workspace"}
REQUIRED_FILES = {"src/main.py", "start.sh", "voice_setup.py"}
EXECUTABLE_FILES = {"install.sh", "start.sh"}


class UpdateError(RuntimeError):
    """Raised when an update cannot be completed without risking local data."""


def download_archive(url: str = ARCHIVE_URL) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "ai-team-codex-updater"})
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read(MAX_ARCHIVE_BYTES + 1)
    except Exception as error:
        raise UpdateError("не удалось скачать обновление из официального GitHub") from error
    if len(data) > MAX_ARCHIVE_BYTES:
        raise UpdateError("архив обновления неожиданно большой")
    return data


def safe_archive_files(data: bytes) -> dict[Path, bytes]:
    """Return validated regular files, stripped of the GitHub archive root."""

    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except (OSError, zipfile.BadZipFile) as error:
        raise UpdateError("скачанный файл не является корректным ZIP-архивом") from error

    files: dict[Path, bytes] = {}
    extracted_bytes = 0
    with archive:
        for info in archive.infolist():
            name = PurePosixPath(info.filename)
            if name.is_absolute() or ".." in name.parts:
                raise UpdateError("архив содержит небезопасный путь")
            if info.is_dir():
                continue
            if len(name.parts) < 2:
                raise UpdateError("архив содержит небезопасный путь")
            file_type = (info.external_attr >> 16) & 0o170000
            if file_type == 0o120000:
                raise UpdateError("симлинки в архиве обновления запрещены")
            if file_type not in {0, 0o100000}:
                raise UpdateError("архив содержит файл неподдерживаемого типа")
            extracted_bytes += info.file_size
            if extracted_bytes > MAX_EXTRACTED_BYTES:
                raise UpdateError("распакованный архив неожиданно большой")
            relative = Path(*name.parts[1:])
            if not relative.parts or relative.parts[0] in PROTECTED_ROOTS:
                continue
            if relative in files:
                raise UpdateError("архив содержит повторяющийся путь")
            files[relative] = archive.read(info)

    missing = REQUIRED_FILES.difference(path.as_posix() for path in files)
    if missing:
        raise UpdateError("в архиве нет обязательных файлов: " + ", ".join(sorted(missing)))
    return files


def validate_target(target: Path) -> Path:
    target = Path(target).expanduser().resolve()
    if target == Path("/opt/ai-team-google-v6") or (target / ".google-v6-managed").exists():
        raise UpdateError("для активного Google v6 не применяйте базовый обновлятор")
    if not (target / "src" / "main.py").is_file() or not (target / "start.sh").is_file():
        raise UpdateError("указанная папка не похожа на ai-team-codex-starter")
    return target


def validate_updated_tree(target: Path) -> None:
    commands = [
        [sys.executable, "-m", "compileall", "-q", "src", "tests"],
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
    ]
    for command in commands:
        result = subprocess.run(command, cwd=target, check=False)
        if result.returncode != 0:
            raise UpdateError("проверка новой версии не прошла; изменения отменены")


def _backup_root(target: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    return target.parent / f"{target.name}-backups" / stamp


def _atomic_write(path: Path, content: bytes, mode: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.chmod(mode)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def _reject_symlinked_destination(target: Path, relative: Path) -> None:
    current = target
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise UpdateError(f"обновление не записывает через симлинк: {relative}")


def apply_archive(
    target: Path,
    data: bytes,
    validator: Callable[[Path], None] = validate_updated_tree,
) -> Path:
    """Apply an archive with backup and rollback, preserving protected roots."""

    target = validate_target(target)
    files = safe_archive_files(data)
    backup = _backup_root(target)
    overwritten: list[Path] = []
    created: list[Path] = []

    try:
        for relative, content in sorted(files.items(), key=lambda item: item[0].as_posix()):
            destination = target / relative
            _reject_symlinked_destination(target, relative)
            if destination.exists():
                if not destination.is_file():
                    raise UpdateError(f"ожидался обычный файл: {relative}")
                backup_path = backup / relative
                backup_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(destination, backup_path)
                overwritten.append(relative)
            else:
                created.append(relative)
            mode = 0o755 if relative.as_posix() in EXECUTABLE_FILES else 0o644
            _atomic_write(destination, content, mode)
        validator(target)
    except Exception as error:
        for relative in reversed(created):
            destination = target / relative
            if destination.is_file() or destination.is_symlink():
                destination.unlink()
        for relative in reversed(overwritten):
            source = backup / relative
            destination = target / relative
            if source.is_file():
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, destination)
        if isinstance(error, UpdateError):
            raise
        raise UpdateError("обновление прервано; прежний код восстановлен") from error
    return backup


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Обновить starter без замены .env, AGENTS.md и памяти"
    )
    parser.add_argument(
        "--target",
        type=Path,
        default=Path.home() / "ai-team-codex-starter",
        help="путь к установленному ai-team-codex-starter",
    )
    parser.add_argument("--archive", type=Path, help="Проверенный локальный ZIP стартера вместо загрузки main")
    arguments = parser.parse_args()
    try:
        if arguments.archive:
            if not arguments.archive.is_file() or arguments.archive.stat().st_size>MAX_ARCHIVE_BYTES:
                raise UpdateError("проверь путь и размер ZIP")
            archive = arguments.archive.read_bytes()
        else:
            archive = download_archive()
        backup = apply_archive(arguments.target, archive)
    except UpdateError as error:
        print(f"ОШИБКА: {error}", file=sys.stderr)
        return 1
    print("ГОТОВО: код стартера обновлён и проверен.")
    print("Сохранены без изменений: .env, agent-workspace, .state и .git.")
    print(f"Резервная копия прежнего кода: {backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
