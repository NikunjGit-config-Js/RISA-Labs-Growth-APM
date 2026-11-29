# Export the deck to PDF with the installed Microsoft PowerPoint.
param([string]$Root = (Split-Path -Parent $PSScriptRoot))
$src = Join-Path $Root 'presentation\RISA_Growth_Strategy.pptx'
$dst = Join-Path $Root 'presentation\RISA_Growth_Strategy.pdf'
$app = New-Object -ComObject PowerPoint.Application
try {
    $deck = $app.Presentations.Open($src, $true, $false, $false)
    $deck.SaveAs($dst, 32)
    $deck.Close()
} finally {
    if ($app.Presentations.Count -eq 0) { $app.Quit() }
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($app)
}
Write-Output "exported $dst"
