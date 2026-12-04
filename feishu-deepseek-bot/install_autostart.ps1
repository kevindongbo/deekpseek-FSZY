# 注册开机/登录自动启动的计划任务：崩了自动重启，宿主程序关掉也不影响。
# 用法：右键「使用 PowerShell 运行」，或在当前目录执行：
#   powershell -ExecutionPolicy Bypass -File .\install_autostart.ps1

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$exe = Join-Path $root ".venv\Scripts\pythonw.exe"
$taskName = "FeishuDeepSeekBot"

if (-not (Test-Path $exe)) {
    Write-Host "找不到 $exe" -ForegroundColor Red
    Write-Host "先执行：python -m venv .venv; .\.venv\Scripts\python.exe -m pip install -r requirements.txt" -ForegroundColor Yellow
    exit 1
}

$action = New-ScheduledTaskAction -Execute $exe -Argument "main.py" -WorkingDirectory $root
$trigger = New-ScheduledTaskTrigger -AtLogOn
$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RestartCount 999 `
    -RestartInterval (New-TimeSpan -Minutes 1) `
    -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew

Register-ScheduledTask -TaskName $taskName `
    -Action $action -Trigger $trigger -Settings $settings `
    -Description "飞书 DeepSeek 对话机器人（长连接）" -Force | Out-Null

Start-ScheduledTask -TaskName $taskName
Start-Sleep -Seconds 3

$p = Get-ScheduledTask -TaskName $taskName | Get-ScheduledTaskInfo
Write-Host ""
Write-Host "已注册计划任务：$taskName" -ForegroundColor Green
Write-Host "上次运行结果：$($p.LastTaskResult)   下次运行：$($p.NextRunTime)"
Write-Host "日志：$root\logs\bot.log"
Write-Host ""
Write-Host "查看状态： Get-ScheduledTask FeishuDeepSeekBot | Get-ScheduledTaskInfo"
Write-Host "停止    ： Stop-ScheduledTask FeishuDeepSeekBot"
Write-Host "卸载    ： Unregister-ScheduledTask FeishuDeepSeekBot -Confirm:`$false"
