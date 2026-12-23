param(
    [Parameter(Mandatory = $true)]
    [string[]] $DebPath,
    [string] $CommitMessage = "Publish Debian package",
    [string[]] $KeepVersions = @(),
    [switch] $KeepPreviousVersions,
    [ValidateSet("自用", "插件", "self-use", "plugins")]
    [string] $Category = "自用",
    [switch] $DryRun
)

$ErrorActionPreference = "Stop"
$publisher = Join-Path $PSScriptRoot "publish.py"
if (-not (Test-Path -LiteralPath $publisher -PathType Leaf)) {
    $publisher = Join-Path $env:USERPROFILE ".codex/tools/rrubb/publish.py"
}
$arguments = @("-B", $publisher, "--message", $CommitMessage, "--category", $Category)
foreach ($file in $DebPath) {
    $absolute = (Resolve-Path -LiteralPath $file).Path
    $arguments += @("--deb", $absolute)
}
foreach ($version in $KeepVersions) { $arguments += @("--keep-version", $version) }
if ($KeepPreviousVersions) { $arguments += "--keep-previous-versions" }
if ($DryRun) { $arguments += "--dry-run" }

# Preserve package-specific edits from callers that still use an existing checkout.
$root = Split-Path $PSScriptRoot -Parent
if (Test-Path -LiteralPath (Join-Path $root ".git")) {
    $package = [IO.Path]::GetFileName($DebPath[0]).Split('_')[0]
    if ($package -notmatch '^[a-z0-9][a-z0-9.+-]+$') { throw "Invalid package file name" }
    $fields = @{ metadata = "--metadata-file"; depictions = "--depiction-file" }
    $hasEdits = $false
    foreach ($folder in $fields.Keys) {
        $relative = "$folder/$package.json"
        $filePath = Join-Path $root $relative
        if (-not (Test-Path -LiteralPath $filePath -PathType Leaf)) { continue }
        $changed = git --no-optional-locks -C $root status --porcelain -- $relative
        if ($LASTEXITCODE -ne 0) { throw "Cannot inspect package edits" }
        if ($changed) {
            $arguments += @($fields[$folder], $filePath)
            $hasEdits = $true
        }
    }
    if ($hasEdits) {
        $base = git -C $root rev-parse HEAD
        if ($LASTEXITCODE -ne 0) { throw "Cannot read base commit" }
        $arguments += @("--base", $base)
    }
}
& python @arguments
if ($LASTEXITCODE -ne 0) { throw "Rrubb publication failed ($LASTEXITCODE)" }
