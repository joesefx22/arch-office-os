param(
    [Parameter(Mandatory=$true)]
    [ValidateSet("core","cad","3d","bim","parametric")]
    [string]$Profile,
    [string]$TargetConfig = "$env:USERPROFILE\.gemini\antigravity\mcp_config.json",
    [switch]$Apply
)

$map = @{
    "core"       = "00_core_office_mode.json"
    "cad"        = "01_cad_mode.json"
    "3d"         = "02_3d_blender_viz_mode.json"
    "bim"        = "03_bim_revit_freecad_mode.json"
    "parametric" = "04_parametric_sketchup_max_mode.json"
}

$profilePath = Join-Path $PSScriptRoot $map[$Profile]
$incoming = Get-Content $profilePath -Raw | ConvertFrom-Json

# Preserve any existing non-arch MCP servers in Antigravity config
$mergedServers = [ordered]@{}
if (Test-Path $TargetConfig) {
    $existing = Get-Content $TargetConfig -Raw | ConvertFrom-Json
    if ($existing.mcpServers) {
        foreach ($prop in $existing.mcpServers.PSObject.Properties) {
            if ($prop.Name -notlike "arch-*") {
                $mergedServers[$prop.Name] = $prop.Value
            }
        }
    }
}

foreach ($prop in $incoming.mcpServers.PSObject.Properties) {
    $mergedServers[$prop.Name] = $prop.Value
}

$finalJson = ([ordered]@{ mcpServers = $mergedServers } | ConvertTo-Json -Depth 10)
$localCopy = Join-Path $PSScriptRoot "active_profile.local.json"
[IO.File]::WriteAllText($localCopy, $finalJson, [Text.UTF8Encoding]::new($false))

if ($Apply) {
    [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($TargetConfig))
    if (Test-Path $TargetConfig) {
        $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
        Copy-Item $TargetConfig "$TargetConfig.bak_$stamp"
        Write-Host "Backup created: $TargetConfig.bak_$stamp" -ForegroundColor Yellow
    }
    [IO.File]::WriteAllText($TargetConfig, $finalJson, [Text.UTF8Encoding]::new($false))
    Write-Host "✅ Applied profile '$Profile' directly to: $TargetConfig" -ForegroundColor Green
    Write-Host "Restart/Reload MCP in Antigravity to activate the new hands." -ForegroundColor Cyan
} else {
    Write-Host "✅ Preview saved to mcp_profiles\active_profile.local.json" -ForegroundColor Green
    Write-Host "To apply directly to Antigravity, re-run with -Apply" -ForegroundColor Cyan
}