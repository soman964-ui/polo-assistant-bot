$ErrorActionPreference = 'SilentlyContinue'
Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
  Where-Object { $_.CommandLine -match 'bot\.py' } |
  ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Sleep 1
$env:BOT_TOKEN = [Environment]::GetEnvironmentVariable('BOT_TOKEN','User')
Start-Process -FilePath 'cmd.exe' -ArgumentList '/k','start-bot.bat' -WorkingDirectory 'C:\Users\Рашит\Documents\kimi\tasks\2026-11-05\21-46-35-d50d42cf\polo-bot'
Start-Sleep 6
Get-CimInstance Win32_Process -Filter "Name like 'python%'" |
  Where-Object { $_.CommandLine -match 'bot\.py' } |
  Select-Object ProcessId | Format-List
