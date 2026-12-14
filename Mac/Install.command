#!/bin/bash
cd "$(dirname "$0")" || exit 1
PY=/Library/Frameworks/Python.framework/Versions/3.14/bin/python3.14
if [ ! -x "$PY" ]; then
  /usr/bin/osascript -e 'display dialog "请先安装 Python 3.14.11 官方 macOS 标准版，再双击 Install.command。" buttons {"知道了"} default button 1'
  /usr/bin/open 'https://www.python.org/downloads/release/python-31411/'
  exit 1
fi
echo "正在准备期权保护助手，请在弹窗确认安装。"
exec /usr/bin/arch -arm64 "$PY" -I install.py
