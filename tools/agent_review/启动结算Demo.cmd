@echo off
chcp 65001 >nul
setlocal
for %%I in ("%~dp0..\..") do set "REVIEW_ROOT=%%~fI"
set "REVIEW_PYTHON=%REVIEW_ROOT%\.venv\Scripts\python.exe"
set "REVIEW_ENV=%REVIEW_ROOT%\backend\.env"
for /f "delims=" %%G in ('git -C "%REVIEW_ROOT%" rev-parse --path-format^=absolute --git-common-dir 2^>nul') do set "REVIEW_COMMON=%%G"
if defined REVIEW_COMMON (
    for %%I in ("%REVIEW_COMMON%\..") do set "REVIEW_MAIN=%%~fI"
)
if not exist "%REVIEW_PYTHON%" if defined REVIEW_MAIN set "REVIEW_PYTHON=%REVIEW_MAIN%\.venv\Scripts\python.exe"
if not exist "%REVIEW_ENV%" if defined REVIEW_MAIN set "REVIEW_ENV=%REVIEW_MAIN%\backend\.env"
if not exist "%REVIEW_PYTHON%" (
    echo 未找到项目 Python 环境，请按照运行与验收文档配置 .venv。
    pause
    exit /b 1
)
if not exist "%REVIEW_ROOT%\frontend\build\index.html" (
    echo 请先在 frontend 目录执行 npm run build。
    pause
    exit /b 1
)
cd /d "%REVIEW_ROOT%"
"%REVIEW_PYTHON%" -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8767/review-demo/index', timeout=2)" >nul 2>nul
if not errorlevel 1 (
    echo Demo 服务已在运行。
    echo 请打开 http://127.0.0.1:8767/demo/agent-review
    echo 如果链接之后失效，请重新双击此脚本。
    pause
    exit /b 0
)
echo 请打开 http://127.0.0.1:8767/demo/agent-review
echo 使用期间保留此窗口；按 Ctrl+C 停止服务。
if exist "%REVIEW_ENV%" (
    "%REVIEW_PYTHON%" tools\agent_review\demo_server.py --env-file "%REVIEW_ENV%"
) else (
    "%REVIEW_PYTHON%" tools\agent_review\demo_server.py
)
pause
