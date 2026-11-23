# ==============================================================================
# WINDOWS-LISTENER FÜR RASPBERRY PI TOUCH-DISPLAY (Port 5050)
# ==============================================================================
$Port           = 5050
$PipelineScript = "V:\Hausmesse\PipelineV5\run_pipeline_v5.ps1"

$Listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Any, $Port)
$Listener.Start()

Write-Host "==========================================================" -ForegroundColor Cyan
Write-Host " Warte auf Signal vom Raspberry Pi Display (Port $Port)..." -ForegroundColor Cyan
Write-Host " (Beenden mit Strg + C)" -ForegroundColor Gray
Write-Host "==========================================================" -ForegroundColor Cyan

try {
    while ($true) {
        $Client = $Listener.AcceptTcpClient()
        $Stream = $Client.GetStream()
        $Reader = [System.IO.StreamReader]::new($Stream)
        $Writer = [System.IO.StreamWriter]::new($Stream)
        $Writer.AutoFlush = $true

        try {
            $Command = $Reader.ReadLine()
            Write-Host "`n[$(Get-Date -Format 'HH:mm:ss')] Signal vom Pi empfangen: $Command" -ForegroundColor Yellow

            if ($Command -eq "START") {
                & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $PipelineScript -SkipPiScan
                if ($LASTEXITCODE -eq 0) {
                    $Writer.WriteLine("OK")
                    Write-Host "-> Erfolg an Pi gemeldet." -ForegroundColor Green
                } else {
                    $Writer.WriteLine("ERR:Pipeline fehlgeschlagen (Exit-Code $LASTEXITCODE)")
                    Write-Host "-> Fehler an Pi gemeldet." -ForegroundColor Red
                }
            } else {
                $Writer.WriteLine("ERR:Unbekannter Befehl")
            }
        } catch {
            $Writer.WriteLine("ERR:$($_.Exception.Message)")
            Write-Host "FEHLER: $($_.Exception.Message)" -ForegroundColor Red
        } finally {
            $Reader.Dispose()
            $Writer.Dispose()
            $Client.Close()
        }
    }
} finally {
    $Listener.Stop()
}