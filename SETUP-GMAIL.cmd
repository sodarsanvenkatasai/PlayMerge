@echo off
setlocal
cd /d "%~dp0"
echo Configure PlayMerge email for this Windows account.
echo Enter the Gmail sender and its 16-character Google app password.
echo Never enter your ordinary Gmail password here.
powershell.exe -NoProfile -Command "$ErrorActionPreference='Stop'; $email=(Read-Host 'Sender email').Trim(); if ($email -notmatch '^[^@\s]+@[^@\s]+\.[^@\s]+$'){throw 'Invalid sender address'}; $pass=Read-Host 'Google app password (no spaces)' -AsSecureString; if($pass.Length -ne 16){throw 'Expected 16 characters'}; $dir=Join-Path $env:LOCALAPPDATA 'PlayMerge'; New-Item -ItemType Directory -Force -Path $dir | Out-Null; $cred=[System.Management.Automation.PSCredential]::new($email,$pass); $cred | Export-Clixml -LiteralPath (Join-Path $dir 'gmail.xml'); Write-Host 'Saved. Refresh PlayMerge and verify your email in Settings.'"
pause
