@echo off
chcp 65001 >/dev/null
title Установка токена бота
echo ============================================
echo   Сохранение токена в переменную окружения
echo   BOT_TOKEN (только для вашей учётной записи)
echo ============================================
echo.
echo 1. Скопируйте токен у @BotFather в Telegram
echo 2. Вставьте его ниже (правая кнопка мыши = вставить)
echo 3. Нажмите Enter
echo.
set /p TOKEN=Токен: 
if "%TOKEN%"=="" (
    echo.
    echo ОШИБКА: токен пустой. Ничего не сохранено.
    pause
    exit /b 1
)
setx BOT_TOKEN "%TOKEN%" >/dev/null
if errorlevel 1 (
    echo.
    echo ОШИБКА: не удалось сохранить переменную.
    pause
    exit /b 1
)
echo.
echo Готово! Токен сохранён в переменную BOT_TOKEN.
echo.
echo ВАЖНО: если окно бота уже было открыто - закройте его
echo и запустите start-bot.bat заново (новое окно увидит
echo переменную).
echo.
pause
