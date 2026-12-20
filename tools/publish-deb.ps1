param(
    [Parameter(Mandatory = $true)]
    [string] $DebPath,
    [string] $CommitMessage = "Publish Debian package",
    [string[]] $KeepVersions = @(),
    [switch] $KeepPreviousVersions
)

$ErrorActionPreference = "Stop"
$repo = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot "..")).Path
git -C $repo pull --ff-only origin main
if ($LASTEXITCODE -ne 0) {
    throw "Unable to synchronize the Rrubb repository"
}
$deb = (Resolve-Path $DebPath).Path

if ([IO.Path]::GetExtension($deb) -ne ".deb") {
    throw "The input file must have a .deb extension"
}

$pool = Join-Path $repo "pool"
New-Item -ItemType Directory -Force -Path $pool | Out-Null
$destination = Join-Path $pool ([IO.Path]::GetFileName($deb))
if ([IO.Path]::GetFullPath($deb) -ne [IO.Path]::GetFullPath($destination)) {
    Copy-Item -LiteralPath $deb -Destination $destination -Force
}

$fileName = [IO.Path]::GetFileName($deb)
if ($fileName -notmatch '^([a-z0-9][a-z0-9+.-]*)_.+\.deb$') {
    throw "The .deb filename must begin with its Debian package identifier"
}
$packageName = $Matches[1]
if (-not $KeepPreviousVersions) {
    $packagePattern = '^' + [regex]::Escape($packageName) + '_.*\.deb$'
    $preservedVersionPrefixes = @($KeepVersions | ForEach-Object { $packageName + "_" + $_ + "_" })
    Get-ChildItem -LiteralPath $pool -File |
        Where-Object {
            $candidate = $_
            $candidate.Name -match $packagePattern -and
            -not ($preservedVersionPrefixes | Where-Object { $candidate.Name.StartsWith($_, [System.StringComparison]::Ordinal) }) -and
            [IO.Path]::GetFullPath($candidate.FullName) -ne [IO.Path]::GetFullPath($destination)
        } |
        ForEach-Object {
            Remove-Item -LiteralPath $_.FullName
            Write-Output "Removed previous $packageName package $($_.Name)"
        }
}

$builder = Join-Path $PSScriptRoot "build-apt-index.py"
python $builder $repo
if ($LASTEXITCODE -ne 0) {
    throw "APT index generation failed"
}

git -C $repo add -- "pool" "metadata" "depictions" "Packages" "Packages.gz" "Packages.bz2" "Release" "tools/publish-deb.ps1" "AGENTS.md"
if ($LASTEXITCODE -ne 0) {
    throw "git add failed"
}
git -C $repo diff --cached --check
if ($LASTEXITCODE -ne 0) {
    throw "The staged release contains whitespace errors"
}
git -C $repo diff --cached --quiet
if ($LASTEXITCODE -eq 0) {
    Write-Output "No repository changes were created"
    exit 0
}

$identityName = git -C $repo config user.name
$identityEmail = git -C $repo config user.email
if ([string]::IsNullOrWhiteSpace($identityName)) {
    git -C $repo config user.name "Codex"
}
if ([string]::IsNullOrWhiteSpace($identityEmail)) {
    git -C $repo config user.email "codex@users.noreply.github.com"
}

git -C $repo commit -m $CommitMessage
if ($LASTEXITCODE -ne 0) {
    throw "git commit failed"
}

for ($attempt = 1; $attempt -le 6; $attempt++) {
    git -C $repo push origin main
    if ($LASTEXITCODE -eq 0) {
        Write-Output "Published $destination"
        Write-Output "Refresh https://rrubb-121.github.io/Rrubb/ in Sileo after Pages finishes"
        exit 0
    }
    if ($attempt -eq 6) {
        throw "git push failed after six attempts"
    }
    Start-Sleep -Seconds 4
}
