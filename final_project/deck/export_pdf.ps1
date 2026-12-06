# Export deck\slides.pptx to deck\slides.pdf with PowerPoint (Windows).
#
#   cd final_project
#   .\.venv\Scripts\python.exe deck\build_deck.py
#   .\deck\export_pdf.ps1            # add -Png <folder> to also write one PNG per slide
param([string]$Png = "")

$ErrorActionPreference = "Stop"
$deck = Join-Path $PSScriptRoot "slides.pptx"
$pdf = Join-Path $PSScriptRoot "slides.pdf"
$app = New-Object -ComObject PowerPoint.Application
try {
    $pres = $app.Presentations.Open($deck, $true, $false, $false)   # read-only, no window
    $pres.SaveAs($pdf, 32)                                           # 32 = ppSaveAsPDF
    if ($Png) {
        New-Item -ItemType Directory -Force $Png | Out-Null
        $i = 0
        foreach ($s in $pres.Slides) { $i++; $s.Export((Join-Path $Png ("slide{0:D2}.png" -f $i)), "PNG", 1600, 900) }
    }
    $pres.Close()
    Write-Output "wrote $pdf"
} finally {
    $app.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) | Out-Null
}
