@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo تشغيل الراصد والمقدم الذكي (مع دعم PWA كامل واختصار سطح المكتب)...
where py >nul 2>&1
if %errorlevel%==0 (
    py -3.13 server.py 2>nul || py server.py
) else (
    python server.py
)
pause
