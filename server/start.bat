@echo off
REM Bot Chat 服务端 · Windows 一键启动（0.2.0）
REM 首次运行自动创建虚拟环境、安装依赖、生成随机 SECRET_KEY（持久化到 .env）
setlocal EnableExtensions
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto ENV_READY

echo [1/3] 创建虚拟环境...
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m venv .venv
) else (
  python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
  echo [错误] 创建虚拟环境失败，请先安装 Python 3.11 及以上版本并加入 PATH。
  pause
  exit /b 1
)

echo [2/3] 安装依赖...
".venv\Scripts\python.exe" -m pip install --upgrade pip -q
".venv\Scripts\pip.exe" install -r requirements.txt
if errorlevel 1 (
  echo [错误] 依赖安装失败。
  pause
  exit /b 1
)

:ENV_READY
if not exist ".env" if exist ".env.example" (
  copy ".env.example" ".env" >nul
  for /f "usebackq delims=" %%S in (`powershell -NoProfile -Command "$b=New-Object byte[] 32; [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($b); ($b | ForEach-Object { $_.ToString('x2') }) -join ''"`) do set "SECRET=%%S"
  powershell -NoProfile -Command "(Get-Content -Raw '.env').Replace('CHANGE-ME-IN-PRODUCTION-USE-A-RANDOM-64-CHAR-STRING','%SECRET%') | Set-Content -NoNewline '.env'"
  echo 已生成 .env（含随机 SECRET_KEY）
)

echo [3/3] 启动 Bot Chat 服务端...
echo.
echo    本机访问: http://127.0.0.1:8765
echo    首次启动后初始化令牌: .setup-token（仅初始化前存在）
echo    用 POST /api/setup/owner 创建管理员，见 DEPLOYMENT.md
echo    公网部署必须使用 HTTPS/WSS 反代，不要直接暴露 8765
echo.

set "HOST=127.0.0.1"
if not "%BOTCHAT_HOST%"=="" set "HOST=%BOTCHAT_HOST%"
".venv\Scripts\python.exe" -m uvicorn app.main:app --host %HOST% --port 8765 --workers 1 --no-access-log
pause
