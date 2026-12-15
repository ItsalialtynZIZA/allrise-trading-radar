"""Per-user Windows Task Scheduler setup for the ALLRISE observer.

No administrator privileges, password, firewall rule, registry modification,
PowerShell execution-policy change, or remotely reachable server is needed.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import webbrowser
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, HTTPRedirectHandler

ROOT = Path(__file__).resolve().parents[1]
NS = "http://schemas.microsoft.com/windows/2004/02/mit/task"
DESCRIPTION = "ALLRISE Trading Radar - local public market observer (current user)"
URL = "http://127.0.0.1:8765/"
FILES = (
    "scripts/local_monitor.py", "scripts/market_snapshot.py", "scripts/windows_setup.py",
    "scripts/signal_review.py", "scripts/telegram_alerts.py", "scripts/telegram_setup.py", "scripts/telegram_menu.py",
    "web/index.html", "web/style.css", "web/analysis.js", "web/app.js",
    "web/advisor.js", "web/advisor-ui.js", "web/advanced.js", "web/advanced-ui.js",
    "web/server-ui.js", "web/freshness.js", "web/local-monitor-ui.js",
    "INSTALL-WINDOWS.cmd", "START-WINDOWS.cmd", "STATUS-WINDOWS.cmd", "TELEGRAM-WINDOWS.cmd",
    "STOP-WINDOWS.cmd", "RESUME-WINDOWS.cmd", "UNINSTALL-WINDOWS.cmd",
    "README.md", "SECURITY.md",
)
SID_RE = re.compile(r"S-1-5(?:-\d+){2,}")

def node(parent, name, value=None, **attributes):
    item = ET.SubElement(parent, "{"+NS+"}"+name, attributes)
    if value is not None:
        item.text = str(value)
    return item

def task_arguments(root):
    return subprocess.list2cmdline([str(root / "scripts" / "local_monitor.py"), "--no-browser"])

def task_xml(sid, executable, root):
    if not SID_RE.fullmatch(sid):
        raise ValueError("Invalid Windows user SID")
    ET.register_namespace("", NS)
    task = ET.Element("{"+NS+"}Task", {"version": "1.2"})
    info = node(task, "RegistrationInfo")
    node(info, "Description", DESCRIPTION)
    trigger = node(node(task, "Triggers"), "LogonTrigger")
    node(trigger, "Enabled", "true")
    node(trigger, "UserId", sid)
    node(trigger, "Delay", "PT15S")
    principal = node(node(task, "Principals"), "Principal", id="CurrentUser")
    node(principal, "UserId", sid)
    node(principal, "LogonType", "InteractiveToken")
    node(principal, "RunLevel", "LeastPrivilege")
    settings = node(task, "Settings")
    for key, value in (
        ("MultipleInstancesPolicy", "IgnoreNew"),
        ("DisallowStartIfOnBatteries", "false"),
        ("StopIfGoingOnBatteries", "false"),
        ("AllowHardTerminate", "true"),
        ("StartWhenAvailable", "true"),
        ("RunOnlyIfNetworkAvailable", "false"),
        ("AllowStartOnDemand", "true"),
        ("Enabled", "true"),
        ("Hidden", "false"),
        ("RunOnlyIfIdle", "false"),
        ("WakeToRun", "false"),
        ("ExecutionTimeLimit", "PT0S"),
        ("Priority", "7"),
    ):
        node(settings, key, value)
    retry = node(settings, "RestartOnFailure")
    node(retry, "Interval", "PT1M")
    node(retry, "Count", "3")
    action = node(node(task, "Actions", Context="CurrentUser"), "Exec")
    node(action, "Command", str(executable))
    node(action, "Arguments", task_arguments(root))
    node(action, "WorkingDirectory", str(root))
    return ET.tostring(task, encoding="utf-16", xml_declaration=True)

def parse_xml(raw):
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return ET.fromstring(raw.decode("utf-16").strip())
    if b"\x00" in raw[:60]:
        return ET.fromstring(raw.decode("utf-16-le").strip())
    return ET.fromstring(raw.decode("utf-8-sig", errors="replace").strip())

def task_validation_errors(raw, sid, root):
    try:
        xml = parse_xml(raw)
        ns = {"t": NS}
        text = lambda path: xml.findtext(path, default="", namespaces=ns)
        execs = xml.findall("t:Actions/t:Exec", ns)
        actions = xml.find("t:Actions", ns)
        python_executable=Path(sys.executable).resolve()
        allowed_executables={os.path.normcase(str(python_executable)),os.path.normcase(str(python_executable.with_name('pythonw.exe')))}
        user=text("t:Principals/t:Principal/t:UserId")
        # Task Scheduler can return a canonical account name instead of its SID.
        same_user=user.casefold()==sid.casefold()
        if not same_user and os.name=='nt' and current_sid()==sid:
            account=run_tool("whoami.exe", []).stdout.decode("oem",errors="replace").strip()
            same_user=bool(account) and user.casefold()==account.casefold()
        checks={
            "single_action": len(execs)==1 and actions is not None and len(actions)==1,
            "description": text("t:RegistrationInfo/t:Description")==DESCRIPTION,
            "principal": same_user,
            "logon_type": text("t:Principals/t:Principal/t:LogonType")=="InteractiveToken",
            "run_level": text("t:Principals/t:Principal/t:RunLevel") in ("LeastPrivilege",""),
            "command": os.path.normcase(text("t:Actions/t:Exec/t:Command")) in allowed_executables,
            "working_directory": os.path.normcase(os.path.normpath(text("t:Actions/t:Exec/t:WorkingDirectory")))==os.path.normcase(os.path.normpath(str(root))),
            "arguments": text("t:Actions/t:Exec/t:Arguments")==task_arguments(root),
        }
        return [k for k,v in checks.items() if not v]
    except (ET.ParseError,UnicodeError,ValueError,OSError,RuntimeError):
        return ["invalid_xml_or_identity"]

def is_ours(raw, sid, root):
    return not task_validation_errors(raw,sid,root)

def system_binary(name):
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / name)

def run_tool(name, args, *, check=True):
    result = subprocess.run([system_binary(name), *args], capture_output=True, timeout=30, shell=False)
    if check and result.returncode:
        raise RuntimeError(f"{name} failed (exit {result.returncode}). Open Task Scheduler to inspect permissions.")
    return result

def current_sid():
    raw = run_tool("whoami.exe", ["/user", "/fo", "csv", "/nh"]).stdout
    m = SID_RE.search(raw.decode("ascii", errors="ignore"))
    if not m:
        raise RuntimeError("Cannot identify current Windows account")
    return m.group()

def task_name(sid):
    return "ALLRISE Trading Radar - " + sid

def query(name):
    return run_tool("schtasks.exe", ["/Query", "/TN", name, "/XML"], check=False)

def assert_existing(name, sid, root):
    result = query(name)
    if result.returncode:
        raise RuntimeError("ALLRISE task not found or inaccessible. Run INSTALL-WINDOWS.cmd first.")
    errors=task_validation_errors(result.stdout,sid,root)
    if errors:
        raise RuntimeError("Task has unexpected settings; refusing to modify it ("+", ".join(errors)+").")
    return result

def writable_root():
    local = Path(os.environ["LOCALAPPDATA"])
    if not local.is_absolute() or not local.is_dir():
        raise RuntimeError("LOCALAPPDATA unavailable")
    base = local / "ALLRISE" / "TradingRadar"
    if base.resolve() != local.resolve() / "ALLRISE" / "TradingRadar":
        raise RuntimeError("Unexpected installation directory (junction or link)")
    return base

def copy_install(root, sid):
    marker = root / ".allrise-install.json"
    if marker.is_symlink():raise RuntimeError('Unexpected installation marker (link)')
    if root.exists() and any(root.iterdir()):
        try:
            if json.loads(marker.read_text(encoding="utf-8")) != {"app":"ALLRISE Trading Radar","sid":sid}:
                raise ValueError()
        except (OSError, ValueError):
            raise RuntimeError("Installation directory contains unknown files; refusing to overwrite.")
    if ROOT.resolve() == root.resolve():
        return
    root.mkdir(parents=True, exist_ok=True)
    for relative in FILES:
        source, target = ROOT / relative, root / relative
        if not source.is_file():
            raise RuntimeError("Incomplete distribution: " + relative)
        if target.resolve() != root.resolve() / relative:
            raise RuntimeError("Unexpected installation file (junction or link)")
    marker.write_text(json.dumps({"app":"ALLRISE Trading Radar","sid":sid}), encoding="utf-8")
    for relative in FILES:
        source, target = ROOT / relative, root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
            temp = Path(temporary.name)
        try:
            shutil.copyfile(source, temp)
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("Redirect refused")

def local_status():
    try:
        opener = build_opener(ProxyHandler({}), NoRedirect())
        with opener.open(URL+"api/local-monitor", timeout=2) as response:
            raw = response.read(150001)
        if len(raw) > 150000: return None
        value = json.loads(raw)
        if value.get("schemaVersion") != 1 or value.get("source") != "Binance Futures · локальный монитор":
            return None
        if not isinstance(value.get("pairs"), list) or not isinstance(value.get("errors"), list):
            return None
        age = (int(time.time()*1000)-value["completedAt"])//1000 if isinstance(value.get("completedAt"), int) else None
        fresh = value.get("status") in ("ok", "partial") and age is not None and -5 <= age <= 180
        return {"status": value.get("status"), "fresh": fresh, "ageSeconds": age,
                "pairs": len(value["pairs"]), "errors": len(value["errors"])}
    except (OSError, ValueError, TypeError, AttributeError):
        return None

def register(name, sid, root, exe, *, replace=False):
    with tempfile.TemporaryDirectory(prefix="allrise-") as folder:
        xmlfile = Path(folder) / "task.xml"
        xmlfile.write_bytes(task_xml(sid, exe, root))
        args = ["/Create", "/TN", name, "/XML", str(xmlfile)]
        if replace:
            args.append("/F")
        run_tool("schtasks.exe", args)
    assert_existing(name, sid, root)

def install(sid, name, root):
    previous = query(name)
    if previous.returncode == 0 and not is_ours(previous.stdout, sid, root):
        raise RuntimeError("An unrelated task has the same name; refusing to overwrite.")
    copy_install(root, sid)
    exe = Path(sys.executable).resolve()
    # Use the same installed interpreter without a console, if available.
    windowless = exe.with_name("pythonw.exe")
    if windowless.is_file():
        exe = windowless
    register(name,sid,root,exe,replace=previous.returncode==0)
    # Stop only the validated application task on an explicit reinstall.
    if previous.returncode == 0:
        run_tool("schtasks.exe", ["/End", "/TN", name], check=False)
        time.sleep(2)
    run_tool("schtasks.exe", ["/Run", "/TN", name])
    print("Autostart registered for the current Windows account. No administrator permissions requested.")
    for _ in range(15):
        status = local_status()
        if status is not None:
            print("Local monitor:", json.dumps(status)); break
        time.sleep(1)
    else:
        print("Task registered; local endpoint did not answer yet. Check STATUS-WINDOWS.cmd.")
    print("Dashboard:", URL)
    webbrowser.open(URL)

def main():
    parser = argparse.ArgumentParser(description="ALLRISE Windows 11 per-user task setup")
    parser.add_argument("action", choices=["install","status","stop","resume","uninstall"], nargs="?", default="install")
    args=parser.parse_args()
    if sys.platform != "win32":
        parser.error("Run this on Windows 10/11")
    if sys.version_info < (3,11):
        parser.error("Python 3.11 or newer is required")
    try:
        sid=current_sid(); name=task_name(sid); root=writable_root()
        if args.action == "install":
            install(sid,name,root)
        else:
            assert_existing(name,sid,root)
            if args.action == "stop":
                run_tool("schtasks.exe",["/Change","/TN",name,"/DISABLE"])
                run_tool("schtasks.exe",["/End","/TN",name],check=False)
                print("Autostart disabled; monitor stop requested. Local history retained.")
            elif args.action == "resume":
                run_tool("schtasks.exe",["/Change","/TN",name,"/ENABLE"])
                run_tool("schtasks.exe",["/Run","/TN",name])
                print("Autostart enabled and monitor start requested:",URL)
                webbrowser.open(URL)
            elif args.action == "uninstall":
                if input("Remove ONLY the ALLRISE scheduled task (files/history retained)? Type YES: ") != "YES":
                    print("Cancelled.");return 0
                run_tool("schtasks.exe",["/End","/TN",name],check=False)
                run_tool("schtasks.exe",["/Delete","/TN",name,"/F"])
                if query(name).returncode == 0:
                    raise RuntimeError("Task still exists")
                print("Scheduled task removed. Files and history retained.")
            enabled=parse_xml(assert_existing(name,sid,root).stdout).findtext("{"+NS+"}Settings/{"+NS+"}Enabled",default="true") if args.action!="uninstall" else None
            if enabled is not None:
                print("Autostart:",enabled)
                status=local_status()
                print("Local monitor:",json.dumps(status) if status is not None else "Not responding")
        return 0
    except (RuntimeError,OSError,KeyError,ValueError,subprocess.SubprocessError) as exc:
        print("ALLRISE setup:",exc,file=sys.stderr);return 1

if __name__ == "__main__":
    raise SystemExit(main())
