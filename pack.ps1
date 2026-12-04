# pack.ps1: repackage the blpapi-expert skill into a fresh .skill bundle.
#
# Run from the repository root:
#     .\pack.ps1
#
# What it does:
#   1. Copies blpapi-expert/ to a temp staging folder.
#   2. Excludes any *.zip files anywhere in the tree (defensive: test
#      fixtures and build leftovers should never end up in the bundle).
#   3. Forces OneDrive to materialize every text/script file before zipping
#      so cloud placeholders don't sneak into the bundle.
#   4. Runs Compress-Archive on the staged folder.
#   5. Renames the resulting .zip to blpapi-expert.skill at the repo root.
#   6. Wipes the staging folder.
#
# Why a staging folder: Compress-Archive doesn't support file exclusion
# patterns, and OneDrive cloud placeholders confuse it if you zip from
# the live source folder. Staging is the simplest workaround.

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$src      = Join-Path $repoRoot "blpapi-expert"
$stage    = Join-Path $env:TEMP "blpapi-expert-stage"
$dest     = Join-Path $repoRoot "blpapi-expert.skill"

if (-not (Test-Path $src)) {
    throw "Source folder not found: $src"
}

# claude.ai rejects a skill whose SKILL.md description is over 1024
# characters. Fail here instead of at upload time.
$skillMd = Get-Content -Raw -Encoding UTF8 (Join-Path $src "SKILL.md")
if ($skillMd -notmatch "(?m)^description:\s*'(.*)'\s*$") {
    throw "SKILL.md: no single-quoted description line found in the frontmatter."
}
$descLen = $Matches[1].Replace("''", "'").Length
if ($descLen -gt 1024) {
    throw "SKILL.md description is $descLen characters; claude.ai allows at most 1024."
}

# Force OneDrive materialization on the source tree so we don't zip
# cloud placeholders. attrib -P +U is the OneDrive "always keep on this
# device" flag, equivalent to right-click "Always keep on this device".
attrib -P +U "$src\*" /S 2>&1 | Out-Null

# Clean any prior staging and rebuild
if (Test-Path $stage) { Remove-Item -Recurse -Force $stage }
$null = New-Item -ItemType Directory -Path $stage

# robocopy /E = include empty dirs; /XF "*.zip" = exclude zip files
# anywhere in the tree (excludes top-level test fixtures and leftover
# build zips).
robocopy $src "$stage\blpapi-expert" /E /XF "*.zip" | Out-Null

# robocopy exit codes 0-7 all mean success (1 = "files were copied");
# 8+ means at least one copy failed. Fail loudly on the latter only.
if ($LASTEXITCODE -ge 8) {
    throw "robocopy failed with exit code $LASTEXITCODE"
}

# Sanity check: the staged copy should have files in it.
$stagedCount = (Get-ChildItem -Recurse -File "$stage\blpapi-expert").Count
if ($stagedCount -lt 10) {
    throw "Staging produced only $stagedCount files, something is wrong."
}

# Compress-Archive uses .zip extension only; rename after the fact.
$tempZip = "$dest.zip"
if (Test-Path $tempZip) { Remove-Item -Force $tempZip }
if (Test-Path $dest)    { Remove-Item -Force $dest }

# Use \* so the zip's top-level entries are SKILL.md, references/, assets/, etc.
# claude.ai's upload UI rejects archives with a wrapper directory at the top.
Compress-Archive -Path "$stage\blpapi-expert\*" -DestinationPath $tempZip -Force
Rename-Item $tempZip $dest

# Verify and report
$item = Get-Item $dest
$sizeKb = [Math]::Round($item.Length / 1024, 1)
Write-Host "OK: $($item.Name), ${sizeKb} KB ($stagedCount files)"

# Wipe staging
Remove-Item -Recurse -Force $stage

# Explicit success. Without this, robocopy's exit code 1 (a success
# code) leaks out as the script's exit code and looks like a failure.
exit 0
