@echo off
chcp 65001 >/dev/null
cd /d "%~dp0"
title Polo Assistant Bot
echo ============================================
echo   Polo Assistant Bot запускается...
echo   Не закрывайте это окно, пока бот работает.
echo   Чтобы остановить бота - просто закройте окно.
echo ============================================
echo.
"C:\Users\Рашит\AppData\Roaming\kimi-desktop\daimon-share\daimon\runtime\python\.venv\Scripts\python.exe" bot.py
echo.
echo Бот остановлен.
pause
