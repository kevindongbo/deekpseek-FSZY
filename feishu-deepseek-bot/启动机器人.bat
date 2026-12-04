@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo 首次运行，正在创建虚拟环境...
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
)
if not exist ".env" (
    echo 没找到 .env，请先: copy .env.example .env 然后填写三个密钥
    pause
    exit /b 1
)
.\.venv\Scripts\python.exe main.py
pause
