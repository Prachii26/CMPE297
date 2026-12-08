# Assemble a folder that can be pushed to a Hugging Face Space (free CPU tier).
#
#   cd final_project
#   .\tools\make_space.ps1
#   # then, once, with your own Hugging Face account:
#   .\.venv\Scripts\python.exe -m pip install huggingface_hub
#   .\.venv\Scripts\hf.exe auth login
#   .\.venv\Scripts\hf.exe upload <your-username>/datapact .\space_build . --repo-type space
#
# The Space uses the Docker SDK (space/Dockerfile), because Hugging Face no longer offers a
# streamlit SDK for new Spaces. The trained models are copied in, so the Space starts in seconds instead of
# retraining on first boot. If they are missing, the app stops with an error. It never trains on startup.

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$out = Join-Path $root "space_build"
if (Test-Path $out) { Remove-Item -Recurse -Force $out }
New-Item -ItemType Directory -Force $out | Out-Null

$items = @("app", "datapact", "data\raw", "docs\data_dictionary", "results", "models", "eval")
foreach ($i in $items) {
    $src = Join-Path $root $i
    if (Test-Path $src) {
        $dst = Join-Path $out $i
        New-Item -ItemType Directory -Force (Split-Path -Parent $dst) | Out-Null
        Copy-Item -Recurse $src $dst
    } else {
        Write-Warning "missing $i (run the pipeline first if it is 'models' or 'results')"
    }
}
Copy-Item (Join-Path $root "space\README.md") (Join-Path $out "README.md")
Copy-Item (Join-Path $root "app\requirements.txt") (Join-Path $out "requirements.txt")   # the same pins Streamlit Cloud installs
Copy-Item (Join-Path $root "space\Dockerfile") (Join-Path $out "Dockerfile")
Get-ChildItem -Recurse -Directory -Filter "__pycache__" $out | Remove-Item -Recurse -Force
$size = (Get-ChildItem -Recurse -File $out | Measure-Object -Property Length -Sum).Sum / 1MB
Write-Output ("space_build ready: {0:N1} MB" -f $size)
