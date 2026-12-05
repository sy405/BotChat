@echo off
REM Bot Chat 服务端 · Windows 一键启动
REM 首次运行会自动创建虚拟环境并安装依赖（需已安装 Python 3.11+）
setlocal
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto RUN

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

:RUN
if not exist ".env" if exist ".env.example" copy ".env.example" ".env" >nul

echo [3/3] 启动 Bot Chat 服务端...
echo.
echo    本机访问: http://127.0.0.1:8765
echo    接口文档: http://127.0.0.1:8765/docs
echo    局域网内其他设备请用本机 IP 访问（如 http://192.168.x.x:8765）
echo.
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 0.0.0.0 --port 8765

pause
