# W117: W106 HybridLumped's preview, then the four return periods one after another, each followed by its preview.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = "D:\Mojtaba\Renardet\Wadi2D\.venv\Scripts\python.exe"
$preview = "D:\Mojtaba\Renardet\Wadi2D\W116 web viewer prototype\preview.py"
$logs = Join-Path $here "logs"; New-Item -ItemType Directory -Force -Path $logs, (Join-Path $here "runs") | Out-Null
$w106 = "D:\Mojtaba\Renardet\Wadi2D\W106 Block 2 from the dock, gaps fixed\runs\HybridLumped"
function Stamp($text) { Add-Content (Join-Path $logs "run_all.txt") ("{0:yyyy-MM-dd HH:mm:ss} {1}" -f (Get-Date), $text) }
Stamp "preview W106 HybridLumped"
& $py $preview $w106 *> (Join-Path $logs "preview_W106_HybridLumped.txt"); Stamp "preview W106 exit $LASTEXITCODE"
foreach ($rp in 10, 50, 100, 500) {
    $name = "HybridLumped_${rp}yr"; $out = Join-Path $here "runs\$name"
    Stamp "run $name"
    & $py -m wadi2d.engine.cli run (Join-Path $here "jobs\$name.json") --out $out *> (Join-Path $logs "run_$name.txt")
    Stamp "run $name exit $LASTEXITCODE"
    & $py $preview $out *> (Join-Path $logs "preview_$name.txt"); Stamp "preview $name exit $LASTEXITCODE"
}
Stamp "all done"
