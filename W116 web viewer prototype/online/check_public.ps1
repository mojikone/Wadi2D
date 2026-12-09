# Health check of the public address from this PC, past Cloudflare Access with the service token "claude-wadi2d"
# (its values in %USERPROFILE%\.cloudflared\wadi2d_claude_token.json, kept out of git). Prints the status, the
# cache status and the start of the body, never the token:  .\check_public.ps1 [-Path /api/stats] [-Show 300]
param([string]$Path = "/api/stats", [int]$Show = 300)
$ProgressPreference = "SilentlyContinue"  # the progress bar slows Invoke-WebRequest ten times
$t = Get-Content (Join-Path $env:USERPROFILE ".cloudflared\wadi2d_claude_token.json") -Raw | ConvertFrom-Json
$headers = @{ "CF-Access-Client-Id" = $t.client_id; "CF-Access-Client-Secret" = $t.client_secret }
$sw = [Diagnostics.Stopwatch]::StartNew()
try {
    $r = Invoke-WebRequest -Uri ("https://wadi2d.omanfp.com" + $Path) -Headers $headers -UseBasicParsing -MaximumRedirection 0 -TimeoutSec 60
    $status = [int]$r.StatusCode; $h = $r.Headers; $len = $r.RawContentLength
    $body = if ($r.Content -is [string]) { $r.Content } else { "<$len bytes>" }
} catch {
    $resp = $_.Exception.Response
    $status = if ($resp) { [int]$resp.StatusCode } else { -1 }; $h = if ($resp) { $resp.Headers } else { @{} }; $body = $_.Exception.Message; $len = 0
}
$ms = $sw.ElapsedMilliseconds
"$Path -> $status in $ms ms, $len bytes; cf-cache-status: $($h['cf-cache-status']); cache-control: $($h['Cache-Control']); location: $($h['Location'])"
$body.Substring(0, [Math]::Min($Show, $body.Length))
