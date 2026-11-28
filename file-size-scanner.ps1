# requires this command before running:
# powershell.exe -ExecutionPolicy Bypass -File ".\file-size-scanner.ps1"
#

Get-ChildItem -Path . -File -Recurse -Force -ErrorAction SilentlyContinue |
    Where-Object { $_.Length -gt 600MB } |
    Sort-Object Length -Descending |
    Select-Object @{ Name = "Size_MB"; Expression = { [math]::Round($_.Length / 1MB, 2) } },
                  LastWriteTime,
                  FullName |
    Export-Csv -Path "C:\Users\devin\Documents\scripts\LargeFiles.csv" -NoTypeInformation