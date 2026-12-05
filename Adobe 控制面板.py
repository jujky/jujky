#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Adobe 网络管控面板 (终极独立版)
"""
import ctypes
import os
import subprocess
import sys
import tempfile
import threading
from datetime import datetime, timedelta
import tkinter as tk
from tkinter import messagebox
import json
import hashlib
import fnmatch

# ================= 基础常量与路径 =================
GROUP = "BlockAdobeAuto"
RULE_PREFIX = "AdobeBlock-"
TASK_BLOCK = "BlockAdobeNetwork"
TASK_UNBLOCK = "ScheduledAdobeUnblock"

def get_current_dir():
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

CURRENT_DIR = get_current_dir()
LOG_FILE = os.path.join(CURRENT_DIR, "block_adobe.log")
WHITELIST_FILE = os.path.join(CURRENT_DIR, "whitelist.json")

# ================= 后台逻辑库 (原先的 block_adobe.py) =================
PS_HEADER = (
    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8\r\n"
    "$ErrorActionPreference = 'SilentlyContinue'\r\n"
)

PS_DISCOVER = PS_HEADER + r"""
$candidates = New-Object 'System.Collections.Generic.HashSet[string]' ([StringComparer]::OrdinalIgnoreCase)
try {
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue | Where-Object { $_.ExecutablePath } | ForEach-Object {
        [void]$candidates.Add($_.ExecutablePath)
    }
} catch {}
$dirs = New-Object System.Collections.ArrayList
if ($env:ProgramFiles) { [void]$dirs.Add((Join-Path $env:ProgramFiles 'Adobe')) }
$pf86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
if ($pf86) { [void]$dirs.Add((Join-Path $pf86 'Adobe')) }
if ($env:CommonProgramFiles) { [void]$dirs.Add((Join-Path $env:CommonProgramFiles 'Adobe')) }
if ($env:LOCALAPPDATA) { [void]$dirs.Add((Join-Path $env:LOCALAPPDATA 'Adobe')) }
foreach ($d in $dirs) {
    if ($d -and (Test-Path -LiteralPath $d)) {
        try {
            Get-ChildItem -LiteralPath $d -Recurse -Filter *.exe -File -ErrorAction SilentlyContinue |
                ForEach-Object { [void]$candidates.Add($_.FullName) }
        } catch {}
    }
}
$result = New-Object System.Collections.ArrayList
foreach ($p in $candidates) {
    try {
        $sig = Get-AuthenticodeSignature -LiteralPath $p -ErrorAction SilentlyContinue
        if ($sig -and $sig.Status -eq 'Valid' -and $sig.SignerCertificate -and $sig.SignerCertificate.Subject -match 'Adobe') {
            [void]$result.Add([PSCustomObject]@{ Path = $p; Signer = $sig.SignerCertificate.Subject })
        }
    } catch {}
}
ConvertTo-Json -InputObject @($result) -Compress
"""

PS_QUERY_RULES = PS_HEADER + r"""
$rules = Get-NetFirewallRule -Group 'BlockAdobeAuto' -ErrorAction SilentlyContinue
$out = New-Object System.Collections.ArrayList
foreach ($r in $rules) {
    $app = $r | Get-NetFirewallApplicationFilter -ErrorAction SilentlyContinue
    if ($app -and $app.Program) {
        [void]$out.Add([PSCustomObject]@{ Name = $r.DisplayName; Path = $app.Program })
    }
}
ConvertTo-Json -InputObject @($out) -Compress
"""

PS_CLEANUP = PS_HEADER + r"""
$rules = Get-NetFirewallRule -Group 'BlockAdobeAuto' -ErrorAction SilentlyContinue
$n = 0
foreach ($r in $rules) {
    Remove-NetFirewallRule -Name $r.Name -ErrorAction SilentlyContinue
    $n++
}
Write-Output "Removed $n rules"
"""

def run_ps(script):
    fd, tmp = tempfile.mkstemp(suffix=".ps1", prefix="adobe_ui_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8-sig", newline="\r\n") as f:
            f.write(script)
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = subprocess.SW_HIDE
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", tmp],
            capture_output=True, timeout=300, creationflags=0x08000000, startupinfo=si
        )
        return proc.returncode, proc.stdout.decode('utf-8', errors='replace'), proc.stderr.decode('gbk', errors='replace')
    finally:
        try: os.unlink(tmp)
        except OSError: pass

def norm_path(p):
    return os.path.normcase(os.path.normpath(p))

def parse_json_list(raw):
    raw = raw.strip()
    if not raw or raw == "null": return []
    data = json.loads(raw)
    if data is None: return []
    if isinstance(data, dict): return [data]
    return data

def load_whitelist():
    default = {"paths": [], "names": [], "globs": []}
    if not os.path.exists(WHITELIST_FILE): return default
    try:
        data = json.loads(open(WHITELIST_FILE, 'r', encoding='utf-8').read())
        for k in default:
            if not isinstance(data.get(k), list): data[k] = []
        return data
    except: return default

def is_whitelisted(path, wl):
    norm = norm_path(os.path.abspath(path))
    for p in wl["paths"]:
        if norm_path(os.path.abspath(p)) == norm: return True
    name = os.path.basename(path)
    for n in wl["names"]:
        if os.path.normcase(n) == os.path.normcase(name): return True
    for g in wl["globs"]:
        if fnmatch.fnmatch(norm, os.path.normcase(g)): return True
    return False

def rule_name_for(path):
    h = hashlib.sha1(norm_path(path).encode("utf-8")).hexdigest()[:16]
    return f"{RULE_PREFIX}{h}"

def build_plan(targets, actual_rules):
    desired = {norm_path(p): p for p in targets}
    actual_by_path = {}
    for r in actual_rules:
        actual_by_path.setdefault(norm_path(r["Path"]), []).append(r)
    to_add = []
    to_remove = []
    for norm, path in desired.items():
        matches = actual_by_path.get(norm, [])
        if not matches:
            to_add.append((rule_name_for(path), path))
    for norm, rules in actual_by_path.items():
        if norm not in desired:
            for r in rules: to_remove.append(r["Name"])
    return to_add, to_remove

def build_apply_script(to_add, to_remove):
    lines = ["[Console]::OutputEncoding = [System.Text.Encoding]::UTF8", "$ok=0; $fail=0"]
    for name in to_remove:
        q = name.replace("'", "''")
        lines.append(f"Remove-NetFirewallRule -DisplayName '{q}' -ErrorAction SilentlyContinue | Out-Null")
    for name, path in to_add:
        qn = name.replace("'", "''")
        qp = path.replace("'", "''")
        lines.append(
            f"try {{ New-NetFirewallRule -DisplayName '{qn}' -Group '{GROUP}' "
            f"-Direction Outbound -Program '{qp}' -Action Block -Profile Any -ErrorAction Stop | Out-Null; $ok++ }} "
            f"catch {{ $fail++ }}"
        )
    lines.append('Write-Output "OK=$ok FAIL=$fail"')
    return "\r\n".join(lines)

def core_sync():
    """执行同步逻辑"""
    wl = load_whitelist()
    rc, out, err = run_ps(PS_DISCOVER)
    if rc != 0: return False, f"扫描失败: {err}"
    
    targets = [x["Path"] for x in parse_json_list(out) if not is_whitelisted(x["Path"], wl)]
    rc, out, err = run_ps(PS_QUERY_RULES)
    if rc != 0: return False, f"查询规则失败: {err}"
    
    actual = parse_json_list(out)
    to_add, to_remove = build_plan(targets, actual)
    
    if not to_add and not to_remove:
        return True, f"无需更新 (现有 {len(actual)} 条规则)"
        
    rc, out, err = run_ps(build_apply_script(to_add, to_remove))
    if rc != 0: return False, f"应用规则失败: {err}"
    return True, f"同步成功 (新增 {len(to_add)}，删除 {len(to_remove)})"

def core_unblock():
    ps = f"""
    $ErrorActionPreference = 'SilentlyContinue'
    if (Get-ScheduledTask -TaskName '{TASK_BLOCK}') {{
        Stop-ScheduledTask -TaskName '{TASK_BLOCK}'
        Unregister-ScheduledTask -TaskName '{TASK_BLOCK}' -Confirm:$false
    }}
    {PS_CLEANUP}
    """
    rc, out, err = run_ps(ps)
    return rc == 0

# ================= 系统权限与计划任务 =================
def is_admin():
    try: return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except: return False

def run_as_admin():
    ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, " ".join(sys.argv), None, 1)
    sys.exit(0)

def get_task_exec_cmd():
    """获取当前程序的执行命令，用于注册计划任务"""
    exe = sys.executable
    if getattr(sys, 'frozen', False):
        # 如果是打包后的 exe，直接执行 exe
        return f'"{exe}"'
    else:
        # 如果是脚本，避免黑框使用 pythonw.exe
        if exe.lower().endswith("python.exe"):
            pyw = exe[:-10] + "pythonw.exe"
            if os.path.exists(pyw): exe = pyw
        return f'"{exe}" "{os.path.abspath(__file__)}"'

# ================= GUI 界面 =================
class AdobePanel(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Adobe 网络管控面板")
        self.geometry("450x520")
        self.resizable(False, False)
        
        self.font_title = ("Microsoft YaHei", 16, "bold")
        self.font_normal = ("Microsoft YaHei", 11)
        self.font_log = ("Consolas", 10)
        
        self.setup_ui()
        self.refresh_status()
        
    def setup_ui(self):
        frame_status = tk.Frame(self, pady=15)
        frame_status.pack(fill=tk.X)
        self.lbl_status = tk.Label(frame_status, text="检测状态中...", font=self.font_title, fg="gray")
        self.lbl_status.pack()
        self.lbl_schedule = tk.Label(frame_status, text="", font=self.font_normal, fg="blue")
        self.lbl_schedule.pack(pady=5)
        
        frame_btns = tk.Frame(self, pady=5)
        frame_btns.pack(fill=tk.X)
        
        self.btn_block = tk.Button(frame_btns, text="开启拦截 (阻止 Adobe 联网)", font=self.font_normal, 
                                   bg="#ffcccc", activebackground="#ff9999", height=2, command=self.action_block)
        self.btn_block.pack(fill=tk.X, padx=40, pady=5)
        
        self.btn_unblock = tk.Button(frame_btns, text="立即解封 (恢复网络)", font=self.font_normal, 
                                     bg="#ccffcc", activebackground="#99ff99", height=2, command=self.action_unblock)
        self.btn_unblock.pack(fill=tk.X, padx=40, pady=5)
        
        frame_schedule = tk.LabelFrame(self, text=" 定时解封功能 ", font=self.font_normal, pady=10)
        frame_schedule.pack(fill=tk.X, padx=40, pady=10)
        
        frame_input = tk.Frame(frame_schedule)
        frame_input.pack()
        tk.Label(frame_input, text="在", font=self.font_normal).pack(side=tk.LEFT)
        self.entry_mins = tk.Entry(frame_input, width=5, font=self.font_normal)
        self.entry_mins.insert(0, "60")
        self.entry_mins.pack(side=tk.LEFT, padx=5)
        tk.Label(frame_input, text="分钟后自动解封", font=self.font_normal).pack(side=tk.LEFT)
        
        self.btn_schedule = tk.Button(frame_schedule, text="设定定时", font=self.font_normal, command=self.action_schedule)
        self.btn_schedule.pack(pady=5)
        
        self.btn_cancel_schedule = tk.Button(frame_schedule, text="取消定时", font=self.font_normal, command=self.action_cancel_schedule)
        self.btn_cancel_schedule.pack(pady=2)
        
        frame_log = tk.Frame(self)
        frame_log.pack(fill=tk.BOTH, expand=True, padx=20, pady=5)
        self.text_log = tk.Text(frame_log, height=5, font=self.font_log, bg="#f0f0f0", state=tk.DISABLED)
        self.text_log.pack(fill=tk.BOTH, expand=True)
        
    def log(self, msg):
        self.text_log.config(state=tk.NORMAL)
        self.text_log.insert(tk.END, f"[{datetime.now().strftime('%H:%M:%S')}] {msg}\n")
        self.text_log.see(tk.END)
        self.text_log.config(state=tk.DISABLED)

    def refresh_status(self):
        ps = "([array](Get-NetFirewallRule -Group 'BlockAdobeAuto' -ErrorAction SilentlyContinue)).Count"
        rc, out, _ = run_ps(ps)
        count = int(out.strip()) if out.strip().isdigit() else 0
        
        if count > 0:
            self.lbl_status.config(text=f"状态：拦截生效中 (共 {count} 条规则)", fg="#cc0000")
        else:
            self.lbl_status.config(text="状态：未拦截 (网络通畅)", fg="#008800")
            
        ps2 = f"$t = Get-ScheduledTask -TaskName '{TASK_UNBLOCK}' -ErrorAction SilentlyContinue; if ($t) {{ $t.Triggers.StartBoundary }}"
        _, out2, _ = run_ps(ps2)
        out2 = out2.strip()
        if len(out2) > 10:
            try:
                dt = datetime.strptime(out2[:19], "%Y-%m-%dT%H:%M:%S")
                self.lbl_schedule.config(text=f"⏰ 已设定 {dt.strftime('%H:%M:%S')} 自动解封", fg="#0055cc")
            except: self.lbl_schedule.config(text="")
        else:
            self.lbl_schedule.config(text="")
        self.after(3000, self.refresh_status)

    def run_async(self, func, *args):
        threading.Thread(target=func, args=args, daemon=True).start()

    def action_block(self):
        self.log("正在扫描并开启拦截...")
        self.run_async(self._do_block)
        
    def _do_block(self):
        # 1. 立即执行一次同步
        ok, msg = core_sync()
        self.log(f"扫描结果: {msg}")
        if not ok: return
        
        # 2. 注册定时计划任务
        cmd = get_task_exec_cmd()
        ps = f"""
        $action = New-ScheduledTaskAction -Execute '{cmd}' -Argument '--sync'
        $trigger = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 20)
        $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Highest
        $settings = New-ScheduledTaskSettingsSet -Hidden -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew
        Register-ScheduledTask -TaskName "{TASK_BLOCK}" -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
        """
        run_ps(ps)
        self.log("✅ 定时监控任务已开启。")

    def action_unblock(self):
        self.log("正在解除拦截...")
        self.run_async(self._do_unblock)

    def _do_unblock(self):
        if core_unblock():
            self.log("✅ 解封完成，规则已清空。")
        else:
            self.log("❌ 解封失败，请查看日志。")

    def action_schedule(self):
        try: mins = int(self.entry_mins.get().strip())
        except:
            messagebox.showerror("错误", "请输入有效数字")
            return
        self.log(f"正在设定 {mins} 分钟后解封...")
        self.run_async(self._do_schedule, mins)

    def _do_schedule(self, mins):
        target = datetime.now() + timedelta(minutes=mins)
        cmd = get_task_exec_cmd()
        ps = f"""
        $action = New-ScheduledTaskAction -Execute '{cmd}' -Argument '--unblock'
        $trigger = New-ScheduledTaskTrigger -Once -At "{target.strftime('%Y-%m-%dT%H:%M:%S')}"
        $principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Highest
        Register-ScheduledTask -TaskName "{TASK_UNBLOCK}" -Action $action -Trigger $trigger -Principal $principal -Force | Out-Null
        """
        rc, _, err = run_ps(ps)
        if rc == 0: self.log(f"✅ 成功，将在 {target.strftime('%H:%M:%S')} 自动解封。")
        else: self.log(f"❌ 失败: {err}")

    def action_cancel_schedule(self):
        self.log("正在取消定时...")
        self.run_async(self._do_cancel_schedule)

    def _do_cancel_schedule(self):
        run_ps(f"Unregister-ScheduledTask -TaskName '{TASK_UNBLOCK}' -Confirm:$false -ErrorAction SilentlyContinue")
        self.log("✅ 定时任务已取消。")

# ================= 入口 =================
if __name__ == "__main__":
    # 拦截计划任务的后台调用
    if "--sync" in sys.argv:
        if not is_admin(): run_as_admin()
        core_sync()
        sys.exit(0)
    elif "--unblock" in sys.argv:
        if not is_admin(): run_as_admin()
        core_unblock()
        # 解封后顺便把自己删掉
        run_ps(f"Unregister-ScheduledTask -TaskName '{TASK_UNBLOCK}' -Confirm:$false -ErrorAction SilentlyContinue")
        sys.exit(0)

    # 正常 UI 启动
    if not is_admin():
        run_as_admin()
    else:
        app = AdobePanel()
        app.mainloop()