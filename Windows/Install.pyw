import os,sys,subprocess,tempfile,shutil,platform
from pathlib import Path
import tkinter as tk
from tkinter import messagebox
def install(base,check=False):
    if sys.version_info[:2]!=(3,14) or platform.machine().lower() not in ('amd64','x86_64') or sys.maxsize<2**32:
        raise ValueError('需要 Python 3.14 标准版 Windows x64')
    src=Path(__file__).resolve().parent
    base.mkdir(exist_ok=True,parents=True)
    dest=Path(tempfile.mkdtemp(prefix='release-',dir=base))
    for f in ('guard_core.py','guard_ib.py','guard.pyw','guard_test.py'):
        shutil.copyfile(src/f,dest/f)
    py=dest/'env/Scripts/python.exe'
    with (base/'install.log').open('w',encoding='utf8') as out:
        def run(*args,env=None):
            subprocess.run([str(x) for x in args],cwd=dest,check=True,stdout=out,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW,env=env)
        run(sys.executable,'-I','-m','venv',dest/'env')
        run(py,'-I','-m','pip','--isolated','install','--disable-pip-version-check','--only-binary=:all:','--require-hashes','-r',src/'requirements.txt')
        run(py,'-I','-m','pip','check')
        run(py,'-I','-c',"import pandas_market_calendars as cal; assert not cal.get_calendar('NYSE').schedule('2026-12-14','2026-12-14').empty")
        run(py,'-I','guard_test.py')
        env=dict(os.environ,OG_DIR=str(dest),OG_ICON=str(base if check else ''))
        run(Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe','-NoProfile','-NonInteractive','-Command',r"""
$ErrorActionPreference='Stop'
$folder=if($env:OG_ICON){$env:OG_ICON}else{[Environment]::GetFolderPath('Desktop')}
$path=Join-Path $folder '期权保护助手 V2 分享版.lnk'
$sh=New-Object -ComObject WScript.Shell
$l=$sh.CreateShortcut($path)
$l.TargetPath=Join-Path $env:OG_DIR 'env\Scripts\pythonw.exe'
$l.WorkingDirectory=$env:OG_DIR
$l.Arguments='-I "guard.pyw"'
$l.Save()
if(!(Test-Path -LiteralPath ($sh.CreateShortcut($path).TargetPath))){throw 'Shortcut failed'}
""",env=env)
if __name__=='__main__':
    base=Path(os.environ['LOCALAPPDATA'])/'OptionGuardV2'
    root=tk.Tk();root.withdraw()
    if messagebox.askokcancel('安装期权保护助手 V2','将联网从 PyPI 安装依赖并进行离线自检。不会连接券商或下单。请先关闭旧版。'):
        try:
            root.deiconify();root.title('期权保护助手 V2')
            tk.Label(root,text='正在下载依赖并检查程序，请等待完成提示…',padx=30,pady=30).pack()
            root.update()
            install(base)
            messagebox.showinfo('完成','自检通过。请双击桌面“期权保护助手 V2 分享版”。')
        except Exception as e:messagebox.showerror('安装未完成',str(e)+'\n请检查网络和日志 '+str(base/'install.log'))
