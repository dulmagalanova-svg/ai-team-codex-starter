"""Narrow, read-only gwscli bridge. The bot account has no OAuth home access."""
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

SOCKET = "/run/ai-google-v6.sock"
READY = Path.home()/".google-v6-enabled"
OFF = "Google не подключён. Завершите настройку на сервере."
USAGE = "Напишите /calendar или /drive Проверка MCP (до 80 букв и цифр, пробелы, точка, дефис)."

def cli(args):
    home = Path.home()
    if not hasattr(os, "geteuid") or os.geteuid() == 0:
        raise PermissionError()
    return subprocess.run([str(home/".local/bin/gwscli"), *args], check=True,
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=20, encoding="utf-8", cwd=home, env={
            "HOME":str(home),"PATH":str(home/".local/bin")+":/usr/bin:/bin",
            "LANG":"C.UTF-8","USER":"ai-google"}).stdout

def label(text):
    if not isinstance(text,str):
        raise ValueError()
    return " ".join(text.split())[:130]

def read(text,run=cli):
    drive = re.fullmatch(r"/drive +([\w][\w .-]{0,79})",text,re.I)
    if drive:
        args=["drive","search_files",f"--query=title contains '{drive[1]}'"]
    elif text.lower()=="/calendar":
        args=["calendar","list_events"]
    else:
        raise ValueError(USAGE)
    result=json.loads(run(args))
    if isinstance(result,dict):
        if "error" in result:
            raise ValueError()
        result=result.get("files" if drive else "events", result.get("items"))
    if not isinstance(result,list):
        raise ValueError()
    if not result:
        return "В ответе Google нет файлов." if drive else "В ответе Google нет событий."
    lines = ["Google Drive · до 5 результатов" if drive else "Google Calendar · до 5 событий"]
    for entry in result[:5]:
        if not isinstance(entry,dict):
            raise ValueError()
        if drive:
            title=label(entry.get("title") or entry.get("name"))
            fid=entry.get("id")
            if not isinstance(fid,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,200}",fid):
                raise ValueError()
            lines.append(f"• {title}\nhttps://drive.google.com/open?id={fid}")
        else:
            start=entry.get("start")
            if isinstance(start,dict):
                start=start.get("dateTime") or start.get("date")
            title=label(entry.get("summary") or entry.get("title") or "Без названия")
            lines.append(f"• {label(start)} · {title}")
    return "\n".join(lines)

def request(text):
    raw=text.encode("utf-8")
    if len(raw)>512:
        return USAGE
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
        conn.settimeout(26)
        conn.connect(SOCKET)
        conn.sendall(raw+b"\n")
        conn.shutdown(socket.SHUT_WR)
        with conn.makefile("rb") as stream:
            reply=stream.read(16000).decode("utf-8").strip()
        if not reply:
            raise ValueError()
        return reply

def serve():
    raw=sys.stdin.buffer.read(514)
    if not READY.is_file():
        return OFF
    if not raw.endswith(b"\n") or len(raw)>513:
        return USAGE
    try:
        return read(raw[:-1].decode("utf-8"))
    except ValueError as exc:
        if str(exc)==USAGE:
            return USAGE
        return "Google вернул неожиданный формат. Проверьте версию gwscli."
    except (OSError,subprocess.SubprocessError):
        return "Запрос Google не выполнен. Проверьте вход, доступ и соединение."

if __name__=="__main__":
    print(serve())
