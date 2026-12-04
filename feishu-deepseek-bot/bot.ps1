# 临时停止/启动机器人（计划任务方式）
$taskName = "FeishuDeepSeekBot"

switch ($args[0]) {
    "stop"   { Stop-ScheduledTask -TaskName $taskName; Write-Host "已停止" -ForegroundColor Yellow }
    "start"  { Start-ScheduledTask -TaskName $taskName; Write-Host "已启动" -ForegroundColor Green }
    "status" {
        try {
            $t = Get-ScheduledTask -TaskName $taskName
            $i = $t | Get-ScheduledTaskInfo
            Write-Host "状态：$($t.State)   上次结果：$($i.LastTaskResult)   下次运行：$($i.NextRunTime)"
            Get-CimInstance Win32_Process -Filter "Name like '%pythonw%'" |
                Select-Object ProcessId, CreationDate | Format-Table -AutoSize
        } catch { Write-Host "没找到计划任务 $taskName" -ForegroundColor Red }
    }
    "log"    {
        $f = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "logs\bot.log"
        if (Test-Path $f) { Get-Content $f -Tail 40 -Encoding UTF8 } else { Write-Host "还没有日志" }
    }
    default  { Write-Host "用法: .\bot.ps1 start|stop|status|log" }
}
