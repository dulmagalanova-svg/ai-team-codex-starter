"""Ubuntu: prepare in parallel, switch by drop-in, never overwrite the old agent."""
import grp
import os
from pathlib import Path
import pwd
import re
import shutil
import stat
import subprocess
import sys
import time
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from src.config import load_config,load_env_file

OLD=Path("/root/ai-team-codex-starter")
NEW=Path("/opt/ai-team-google-v6")
UNIT="ai-agent.service"
SYSTEM=Path("/etc/systemd/system")
DROP=SYSTEM/(UNIT+".d")/"90-google-v6.conf"
GBRAIN_ENV=Path("/etc/gbrain/ai-agent.env")
BOT="ai-lesson"
GOOGLE="ai-google"
PATH="/var/lib/ai-lesson/.local/bin:/usr/local/bin:/usr/bin:/bin"
SOCK="ai-google-v6.socket"
WORKER="ai-google-v6@.service"
OVERRIDE=f"""[Unit]
Requires={SOCK}
After={SOCK}
[Service]
User={BOT}
Group={BOT}
WorkingDirectory={NEW}
Environment=HOME=/var/lib/{BOT}
Environment=PATH={PATH}
UMask=0077
NoNewPrivileges=yes
ProtectHome=true
ExecStart=
ExecStart=/usr/bin/python3 -B -m src.main
"""
UNITS={
SOCK:f"""[Unit]
Description=Read-only Google gateway
[Socket]
ListenStream=/run/ai-google-v6.sock
SocketUser=root
SocketGroup={BOT}
SocketMode=0660
Accept=yes
MaxConnections=4
RemoveOnStop=yes
""",
WORKER:f"""[Unit]
Description=Read-only Calendar and Drive request
[Service]
User={GOOGLE}
Group={GOOGLE}
WorkingDirectory={NEW}
Environment=HOME=/var/lib/{GOOGLE}
ExecStart=/usr/bin/python3 -B -m src.google_read
StandardInput=socket
StandardOutput=socket
StandardError=null
RuntimeMaxSec=30
NoNewPrivileges=yes
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=/var/lib/{GOOGLE}
PrivateTmp=true
UMask=0077
"""}
def require(ok,reason):
    if not ok:
        raise ValueError(reason)

def inspect_tree(path):
    info=path.lstat()
    if stat.S_ISDIR(info.st_mode):
        yield path
        for item in path.iterdir():
            yield from inspect_tree(item)
    else:
        require(stat.S_ISREG(info.st_mode) and info.st_nlink==1,
                "Нестандартные файлы или ссылки. Нужна ручная проверка.")
        yield path

def validate(root):
    require(not root.is_symlink() and (root/"agent-workspace/AGENTS.md").is_file(),
            "Не найдена стандартная карточка.")
    for sub in ("agent-workspace",".state",".env"):
        list(inspect_tree(root/sub))
    settings={}
    for line in (root/".env").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.strip().startswith("#"):
            key,sep,value=line.strip().partition("=")
            require(sep and key not in settings,"Проверьте структуру .env, не отправляйте его.")
            settings[key]=value
    for key,sub in (("AGENT_WORKSPACE","agent-workspace"),("AGENT_STATE_DIR",".state"),
                    ("AGENT_ATTACHMENTS_DIR",".state/attachments")):
        require(settings.get(key)==str(root/sub), "Нестандартные пути. Нужна ручная проверка.")
    before=os.environ.copy()
    try:
        os.environ.clear()
        load_env_file(root/".env")
        load_config()
    finally:
        os.environ.clear()
        os.environ.update(before)
    return settings

def transfer(source,target,uid,gid):
    validate(source)
    parts=["agent-workspace",".state",".env"]
    require(not any(os.path.lexists(target/sub) for sub in parts),"В новой папке уже есть данные.")
    for sub in parts[:2]:
        shutil.copytree(source/sub,target/sub,symlinks=True,copy_function=shutil.copyfile)
    lines=[]
    for line in (source/".env").read_text(encoding="utf-8").splitlines():
        key=line.strip().partition("=")[0]
        if key=="GOOGLE_WORKSPACE_ENABLED":
            continue
        if key in {"AGENT_WORKSPACE","AGENT_STATE_DIR","AGENT_ATTACHMENTS_DIR"}:
            line=line.replace(str(source),str(target),1)
        lines.append(line)
    with (target/".env").open("x",encoding="utf-8") as file:
        file.write("\n".join(lines+["GOOGLE_WORKSPACE_ENABLED=1",""]))
    validate(target)
    for sub in parts:
        for path in list(inspect_tree(target/sub))[::-1]:
            rel=path.relative_to(target)
            executable=(source/rel).stat().st_mode & 0o100
            path.chmod(0o700 if path.is_dir() else 0o600 | (executable if sub!=".env" else 0))
            os.chown(path,uid,gid)

def ctl(*args):
    return subprocess.check_output(["systemctl",*args],text=True,stderr=subprocess.DEVNULL).strip()

def show(key,unit=UNIT):
    return ctl("show",unit,"-p",key,"--value")

def checked_lines(path, private=False):
    """Read only fixed administrator-owned files. Never echo their contents."""
    reason = "Проверьте владельца и права файлов GBrain. Не присылайте их содержимое."
    require(path.resolve() == path, reason)
    parent = path.parent.stat()
    require(parent.st_uid == os.geteuid() and not parent.st_mode & 0o022, reason)
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and info.st_uid == os.geteuid() and info.st_size <= 16384
            and not info.st_mode & 0o022, reason)
    if private:
        require(stat.S_IMODE(info.st_mode) in (0o400, 0o600),
                "Файл GBrain должен иметь права 600 или 400. Не присылайте его содержимое.")
    lines = []
    for raw in path.read_bytes().split(b"\n"):
        line = raw.strip(b" \t\r")
        require(not line.endswith(b"\\") and b"\0" not in line, reason)
        if line and not line.startswith((b"#", b";")):
            lines.append(line)
    return lines

def check_overrides(switched=False):
    """Accept only the existing bot's single mandatory GBrain environment file."""
    conf = DROP.with_name("90-gbrain.conf")
    drops = show("DropInPaths").split()
    files = show("EnvironmentFiles")
    expected = [str(DROP)] if switched else []
    require(show("NeedDaemonReload") == "no", "Изменились файлы systemd. Проверьте конфигурацию.")
    if drops == expected and not files:
        return False
    require(sorted(drops) == sorted(expected + [str(conf)])
            and files == f"{GBRAIN_ENV} (ignore_errors=no)",
            "Нестандартная служба. Нужна проверка администратора.")
    require(checked_lines(conf) == [b"[Service]", b"EnvironmentFile=" + os.fsencode(GBRAIN_ENV)],
            "Нестандартный файл настроек GBrain. Нужна проверка администратора.")
    entries = checked_lines(GBRAIN_ENV, private=True)
    require(len(entries) == 1 and re.fullmatch(
            rb"""GBRAIN_BEARER=(['"]?)[A-Za-z0-9._~+/-]+=*\1""", entries[0]),
            "Ожидается только GBRAIN_BEARER. Не присылайте его значение.")
    return True

def check():
    require(show("LoadState")=="loaded" and show("User") in ("","root")
            and show("WorkingDirectory")==str(OLD) and show("ActiveState")=="active",
            "Нет ожидаемой активной службы с исходным путём и пользователем.")
    require(show("FragmentPath")==str(SYSTEM/UNIT)
            and not show("ExecStartPre") and not show("ExecStartPost")
            and str(OLD/"start.sh") in show("ExecStart"),
            "Нестандартная служба. Нужна проверка администратора.")
    require(not os.path.lexists(DROP) and not DROP.parent.is_symlink(),"Уже есть переопределение.")
    gbrain = check_overrides()
    validate(OLD)
    require(all(shutil.which(x) for x in ("useradd","runuser","bwrap","curl","systemd-analyze")),
            "Проверьте useradd, runuser, bubblewrap, curl и systemd-analyze.")
    total=sum(p.stat().st_size for part in (".state","agent-workspace") for p in inspect_tree(OLD/part))
    require(shutil.disk_usage(NEW.parent).free > total+128*1024**2,"Недостаточно места в /opt.")
    return gbrain

def write(path,content):
    with path.open("x",encoding="utf-8") as stream:
        stream.write(content)
    path.chmod(0o644)

def code():
    """Only copy reviewed runtime sources, never user data or repository metadata."""
    root = Path(__file__).resolve().parent
    modules = ("__init__", "codex", "compat", "config", "file_exchange",
               "google_read", "main", "runtime", "sandbox", "telegram", "voice",
               "site_commands", "site_lab", "site_ops", "site_providers",
               "site_store", "site_web", "album", "photos", "studio", "studio_app",
               "bundles", "connections", "blueprints", "reader", "inspection", "screen_worker")
    sources = ["src/" + mod + ".py" for mod in modules]
    sources += ["google_workspace_setup.py", "voice_setup.py", "start.sh"]
    for name in sources:
        rel = Path(name)
        path = root / rel
        require(path.resolve() == path and path.is_file(), "Проверьте файл " + name)
        body = path.read_bytes()
        if path.suffix == ".py":
            compile(body, name, "exec")
        yield rel, body

def prepare():
    require(not os.path.lexists(NEW) and all(not os.path.lexists(SYSTEM/key)
            and show("LoadState",key.replace("@.", "@probe."))=="not-found" for key in UNITS),"Занят путь или служба Google.")
    for name in (BOT,GOOGLE):
        require(not os.path.lexists("/var/lib/"+name),"Домашняя папка уже существует.")
        for lookup in (pwd.getpwnam,grp.getgrnam):
            try:
                lookup(name)
            except KeyError:
                continue
            raise ValueError("Системная учётная запись уже существует.")
    sources = list(code())
    NEW.mkdir(mode=0o700)
    (NEW / ".google-v6-managed").touch(mode=0o600, exist_ok=False)
    for rel,body in sources:
        dest=NEW/rel
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open("xb") as stream:
            stream.write(body)
        dest.chmod(0o755 if dest.suffix==".sh" else 0o644)
    for folder in NEW.rglob("*"):
        if folder.is_dir():
            folder.chmod(0o755)
    for name in (BOT,GOOGLE):
        home="/var/lib/"+name
        subprocess.run(["useradd","--system","--user-group","--create-home","--home-dir",home,
                        "--shell","/usr/sbin/nologin",name],check=True)
        os.chmod(home,0o700)
    for name,content in UNITS.items():
        write(SYSTEM/name,content)
    subprocess.run(["systemd-analyze","verify",*(str(SYSTEM/u) for u in UNITS)],check=True)
    NEW.chmod(0o755)
    print("PREPARED: старый бот продолжает работать.")

def start(expect_gbrain=None):
    ctl("daemon-reload")
    if expect_gbrain is not None:
        require(check_overrides(switched=True) == expect_gbrain,
                "Состав настроек GBrain изменился.")
    ctl("start",UNIT)
    pid=show("MainPID")
    for _ in range(4):
        time.sleep(1)
        require(pid not in ("","0") and show("MainPID")==pid and show("ActiveState")=="active",
                "Служба неустойчива.")
    if DROP.exists():
        require(show("User")==BOT and show("WorkingDirectory")==str(NEW) and
                show("ActiveState",SOCK)=="active","Не подтвердились параметры службы.")
    else:
        require(show("WorkingDirectory")==str(OLD),"Не подтверждён старый путь.")

def revert():
    require(not DROP.is_symlink() and DROP.read_text()==OVERRIDE,"Не найдено точное переопределение v6.")
    backup=DROP.with_suffix(".disabled")
    require(not os.path.lexists(backup),"Резервная копия уже существует.")
    ctl("stop",UNIT)
    DROP.rename(backup)
    start()
    ctl("stop",SOCK)
    print("OLD_ACTIVE: старая папка. Новые данные сохранены отдельно.")

def switch(copy, expect_gbrain):
    DROP.parent.mkdir(mode=0o755,exist_ok=True)
    require(not os.path.lexists(DROP.with_suffix(".disabled")),"Уже был откат.")
    ctl("stop",UNIT)
    try:
        copy()
        candidate=DROP.with_suffix(".pending")
        write(candidate,OVERRIDE)
        candidate.rename(DROP)
        start(expect_gbrain=expect_gbrain)
    except BaseException:
        if DROP.exists():
            revert()
        else:
            start()
            print("OLD_ACTIVE")
        raise

def activate(gbrain):
    for name in (BOT,GOOGLE):
        entry=pwd.getpwnam(name)
        require(entry.pw_uid!=0 and entry.pw_gid==grp.getgrnam(name).gr_gid!=0 and
                entry.pw_dir=="/var/lib/"+name and entry.pw_shell=="/usr/sbin/nologin"
                and set(os.getgrouplist(name,entry.pw_gid))=={entry.pw_gid},
                "Проверьте системные учётные записи.")
    require(NEW.is_dir() and not NEW.is_symlink() and NEW.stat().st_uid==0
            and NEW.stat().st_mode & 0o022 == 0,"Проверьте папку v6.")
    for name,content in UNITS.items():
        require((SYSTEM/name).read_text()==content,"Службы Google изменены.")
    for rel,body in code():
        require((NEW/rel).read_bytes()==body,"Файлы v6 изменены.")
    for name in (".env",".state","agent-workspace"):
        require(not os.path.lexists(NEW/name),"Уже есть данные v6.")
    run=["runuser","-u",BOT,"--","env","-i","HOME=/var/lib/"+BOT,
         "USER="+BOT,"PATH="+PATH,"LANG=C.UTF-8"]
    for cmd in (["codex","login","status"],["/usr/bin/python3","-B","-c",
              "import src.main,src.google_read,ssl,sqlite3"]):
        result=subprocess.run(run+cmd,cwd=NEW,timeout=25,stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
        require(result.returncode==0,"Проверьте вход Codex и Python у ai-lesson.")
    entry=pwd.getpwnam(BOT)
    switch(lambda:transfer(OLD,NEW,entry.pw_uid,entry.pw_gid), gbrain)
    print("V6_ACTIVE: проверьте /start и обычный вопрос в Telegram. Google требует отдельного входа.")

def main():
    import argparse
    parser=argparse.ArgumentParser(description="Стартер v6 · Ubuntu")
    mode=parser.add_mutually_exclusive_group()
    for arg in ("check","prepare","activate","rollback"):
        mode.add_argument("--"+arg,action="store_true")
    args=parser.parse_args()
    require(os.geteuid()==0 and sys.version_info>=(3,10) and sys.platform=="linux",
            "Нужны Ubuntu, root, Python 3.10+.")
    os.umask(0o077)
    import fcntl
    with open(sys.argv[0],"rb") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if args.rollback:
            revert()
            return
        gbrain = check()
        list(code())
        if gbrain:
            print("GBRAIN_CONFIG_OK: настройки службы распознаны. Связь с памятью проверяется отдельно.")
        if args.prepare:
            prepare()
        elif args.activate:
            activate(gbrain)
        else:
            print("CHECK_OK: исходный бот совместим. Изменений нет.")

if __name__ == "__main__":
    try:
        main()
    except ValueError as exc:
        sys.exit("СТОП: "+str(exc))
    except Exception as exc:
        sys.exit("СТОП: "+type(exc).__name__+". Проверьте этап и systemctl is-active ai-agent.service. Не присылайте конфигурацию.")
