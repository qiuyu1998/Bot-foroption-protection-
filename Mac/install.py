from pathlib import Path
import os,sys,subprocess,shutil,tempfile,platform,traceback
from tkinter import Tk,messagebox
root=Tk();root.withdraw()
def run():
    if sys.platform!='darwin' or platform.machine()!='arm64' or sys.version_info[:2]!=(3,14):
        raise ValueError('请使用 Apple 芯片原生模式及 Python.org 3.14 标准版。')
    src=Path(__file__).resolve().parent
    target=Path.home()/'Library'/'Application Support'/'OptionGuard'
    target.mkdir(mode=0o700,parents=True,exist_ok=True)
    apps=Path.home()/'Applications'
    apps.mkdir(exist_ok=True)
    app=apps/'期权保护助手.app'
    mark=target/'installed.txt'
    if app.exists() and not mark.exists():raise ValueError('应用程序里已有同名程序，请先检查。')
    import fcntl
    store=target/'protection_data'
    store.mkdir(exist_ok=True)
    lock=(store/'app.lock').open('a+b')
    try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise ValueError('请先关闭旧版助手。')
    os.umask(0o077)
    dest=Path(tempfile.mkdtemp(prefix='release-',dir=target))
    for name in ['guard.pyw','guard_core.py','guard_ib.py','guard_test.py','使用说明.html']:
        shutil.copyfile((src.parent if name.endswith('.html') else src)/name,dest/name)
    py=dest/'env/bin/python3'
    log=target/'install.log'
    with log.open('w') as out:
        def execute(*args):
            subprocess.run([str(x) for x in args],check=True,cwd=dest,stdout=out,stderr=subprocess.STDOUT)
        execute(sys.executable,'-I','-m','venv',dest/'env')
        execute(py,'-I','-m','pip','--isolated','install','--disable-pip-version-check','--only-binary=:all:','--require-hashes','-r',src/'requirements.txt')
        execute(py,'-I','-m','pip','check')
        execute(py,'-I','-c',"import pandas_market_calendars as cal; assert not cal.get_calendar('NYSE').schedule('2026-12-14','2026-12-14').empty")
        execute(py,'-I',dest/'guard_test.py')
    (target/'launch').write_text('#!/bin/sh\ncd "$HOME/Library/Application Support/OptionGuard/'+dest.name+'" || exit 1\nexec /usr/bin/caffeinate -i ./env/bin/python3 -I guard.pyw\n')
    script="""set base to POSIX path of (path to home folder) & "Library/Application Support/OptionGuard/"
do shell script "/bin/sh " & quoted form of (base & "launch") & " >> " & quoted form of (base & "session.log") & " 2>&1 < /dev/null &"
"""
    if not app.exists():subprocess.run(['/usr/bin/osacompile','-o',str(app),'-e',script],check=True)
    mark.write_text(dest.name)
    desktop=Path.home()/'Desktop'/'期权保护助手.app'
    try:
        if not desktop.exists():desktop.symlink_to(app,target_is_directory=True)
    except OSError:pass
    lock.close()
    messagebox.showinfo('安装及自检通过','已安装到个人应用程序文件夹。即将打开离线演示。\n下次双击桌面“期权保护助手”即可。\n安装不会连接券商或开启实盘。')
    subprocess.run(['/usr/bin/open',str(app)],check=True)
try:
    if messagebox.askokcancel('安装期权保护助手','将安装至当前用户的应用程序文件夹，从 PyPI 联网安装依赖并离线自检。\n无需输入券商密码，不会下单。请等待自检结束。'):run()
except Exception as exc:
    traceback.print_exc()
    messagebox.showerror('安装未完成',str(exc)+'\n请检查 ~/Library/Application Support/OptionGuard/install.log')
    sys.exit(1)
