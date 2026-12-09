# Registers the scheduled task "Wadi2D viewer online": at logon and every minute after, keep_online.py starts the
# viewer server and its tunnel if either is not running. Run again to update the task; remove it with
#   Unregister-ScheduledTask -TaskName "Wadi2D viewer online" -Confirm:$false
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$pythonw = Join-Path (Split-Path -Parent (Split-Path -Parent $here)) ".venv\Scripts\pythonw.exe"
$action = New-ScheduledTaskAction -Execute $pythonw -Argument ('"' + (Join-Path $here "keep_online.py") + '"') -WorkingDirectory $here
$every = (New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)).Repetition
$logon = New-ScheduledTaskTrigger -AtLogOn -User "$env:USERDOMAIN\$env:USERNAME"
$logon.Repetition = $every
$now = New-ScheduledTaskTrigger -Once -At (Get-Date).AddSeconds(10) -RepetitionInterval (New-TimeSpan -Minutes 1)
$settings = New-ScheduledTaskSettingsSet -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 5) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -Hidden
$principal = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName "Wadi2D viewer online" -Action $action -Trigger @($logon, $now) -Settings $settings `
    -Principal $principal -Description "Starts the Wadi2D web viewer server and its Cloudflare tunnel when missing (W116 online/)." -Force
