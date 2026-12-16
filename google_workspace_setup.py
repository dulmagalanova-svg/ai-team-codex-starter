"""Test both read operations without printing their content before enabling."""
import argparse
import os
import subprocess
from pathlib import Path
from src.google_read import read, READY

def configure(flag,reader,disable=False):
    flag.unlink(missing_ok=True)
    if disable:
        return
    reader("/calendar")
    reader("/drive Проверка MCP")
    if not flag.is_file():
        flag.touch(mode=0o600,exist_ok=False)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--disable",action="store_true")
    args=parser.parse_args()
    if not hasattr(os,"geteuid") or os.geteuid()==0 or Path.home()!=Path("/var/lib/ai-google"):
        raise SystemExit("СТОП: нужна отдельная учётная запись ai-google.")
    try:
        configure(READY,read,args.disable)
    except (OSError,ValueError,subprocess.SubprocessError):
        raise SystemExit("СТОП: чтение не подтверждено. Проверьте gwscli version, auth status, Calendar и Drive. Не отправляйте ключи.")
    print("GOOGLE_DISABLED" if args.disable else "GOOGLE_READ_OK: Calendar + Drive")
