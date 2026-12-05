# ATLAS release gates on a clean Windows runner, run against the installer that will be published:
#   1. fresh install of the new version, then `--self-check` (new database at the current schema);
#   2. silent uninstall: the program is removed, the data folder is kept (documented behaviour);
#   3. upgrade: install the previous published version, let it create its database, add known
#      records, install the new version over it, then `--self-check` proves the database is at the current schema,
#      a pre-upgrade backup was written when the schema changed, and every known record is still there;
#   4. final silent uninstall.
# Exit code 0 only when every gate passes. Writes reports to $OutDir.
#   pwsh tests/release/install-gates.ps1 -Setup <new setup.exe> -PreviousTag atlas-v0.7.0 -Version 1.0.0 -OutDir <dir>
param(
  [Parameter(Mandatory)] [string] $Setup,
  [Parameter(Mandatory)] [string] $PreviousTag,
  [Parameter(Mandatory)] [string] $Version,
  [Parameter(Mandatory)] [string] $OutDir
)
$ErrorActionPreference = 'Stop'
New-Item -ItemType Directory -Force $OutDir | Out-Null
$Data = Join-Path $env:APPDATA 'app.atlascopilot.desktop'
$Db = Join-Path $Data 'atlas.db'

function Say($m) { Write-Host "== $m" }
function Fail($m) { Write-Host "GATE FAILED: $m"; exit 1 }

function Get-Installed {
  $keys = Get-ChildItem 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall' -ErrorAction SilentlyContinue |
    ForEach-Object { Get-ItemProperty $_.PSPath } | Where-Object { $_.DisplayName -like 'ATLAS Co-Pilot*' }
  return $keys | Select-Object -First 1
}

# Registry paths may be wrapped in quotes (Tauri's NSIS installer quotes InstallLocation) and
# UninstallString may carry arguments: take the first quoted part, or the whole value.
function Unquote([string] $v) {
  if (-not $v) { return $v }
  if ($v -match '^\s*"([^"]+)"') { return $Matches[1] }
  return $v.Trim()
}

function Stop-Atlas {
  Get-Process | Where-Object { $_.Path -and $_.Path -like '*ATLAS Co-Pilot*' } | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep -Seconds 2
}

function Install-Atlas($exe, $expectVersion) {
  Say "install $exe (expect $expectVersion)"
  $p = Start-Process $exe -ArgumentList '/S' -Wait -PassThru
  if ($p.ExitCode -ne 0) { Fail "installer exited with $($p.ExitCode)" }
  Stop-Atlas
  $k = Get-Installed
  if (-not $k) { Fail 'no uninstall entry after installing' }
  if ($k.DisplayVersion -ne $expectVersion) { Fail "installed version is '$($k.DisplayVersion)', expected $expectVersion" }
  $dir = Unquote $k.InstallLocation
  if (-not $dir) { $dir = Split-Path (Unquote $k.UninstallString) }
  $bin = Get-ChildItem $dir -Filter *.exe | Where-Object { $_.Name -notmatch 'uninstall' } | Select-Object -First 1
  if (-not $bin) { Fail "no program found in $dir" }
  Say "installed $($k.DisplayVersion) at $dir ($($bin.Name))"
  return $bin.FullName
}

function Uninstall-Atlas($bin) {
  $k = Get-Installed
  if (-not $k) { Fail 'nothing to uninstall' }
  $u = Unquote $k.UninstallString
  Say "uninstall with $u /S"
  Start-Process $u -ArgumentList '/S' -Wait | Out-Null
  # The NSIS uninstaller re-launches itself from a temporary copy, so wait for the result.
  for ($i = 0; $i -lt 60 -and ((Test-Path $bin) -or (Get-Installed)); $i++) { Start-Sleep -Seconds 1 }
  if (Test-Path $bin) { Fail "program still present after uninstall: $bin" }
  if (Get-Installed) { Fail 'uninstall entry still present' }
  if (-not (Test-Path $Db)) { Fail "the data folder was removed by a silent uninstall ($Db); documented behaviour is to keep it" }
  Say 'uninstalled: program and entry removed, data folder kept'
}

function Self-Check($bin, $name) {
  $report = Join-Path $OutDir "$name.json"
  $p = Start-Process $bin -ArgumentList '--self-check', "`"$report`"" -Wait -PassThru
  if (-not (Test-Path $report)) { Fail "${name}: no self-check report (exit $($p.ExitCode))" }
  $r = Get-Content $report -Raw | ConvertFrom-Json
  Get-Content $report -Raw | Write-Host
  if ($p.ExitCode -ne 0 -or -not $r.ok) { Fail "${name}: self-check reported problems: $($r.problems -join '; ')" }
  if ($r.app_version -ne $Version) { Fail "${name}: self-check ran version $($r.app_version), expected $Version" }
  return $r
}

# ---- 1. fresh install
if (Test-Path $Data) { Remove-Item -Recurse -Force $Data }
$bin = Install-Atlas $Setup $Version
$r = Self-Check $bin 'fresh-install'
if ($r.database_existed) { Fail 'fresh install: a database already existed' }
if ($r.schema_after -ne $r.schema_supported) { Fail 'fresh install: wrong schema' }
Say "fresh install OK: schema v$($r.schema_after), integrity $($r.integrity)"

# ---- 2. uninstall keeps data
Uninstall-Atlas $bin
Remove-Item -Recurse -Force $Data

# ---- 3. upgrade from the previous published version
$prevDir = Join-Path $env:RUNNER_TEMP 'previous'
New-Item -ItemType Directory -Force $prevDir | Out-Null
gh release download $PreviousTag -p 'ATLAS-Co-Pilot-Setup-x64.exe' -p 'SHA256SUMS.txt' -D $prevDir --clobber
if ($LASTEXITCODE -ne 0) { Fail "could not download $PreviousTag" }
$prevSetup = Join-Path $prevDir 'ATLAS-Co-Pilot-Setup-x64.exe'
$want = (Get-Content (Join-Path $prevDir 'SHA256SUMS.txt') | Where-Object { $_ -match 'ATLAS-Co-Pilot-Setup-x64.exe' }) -split '\s+' | Select-Object -First 1
$have = (Get-FileHash $prevSetup -Algorithm SHA256).Hash.ToLower()
if ($want -ne $have) { Fail "the $PreviousTag installer does not match its published checksum" }
$prevVersion = $PreviousTag -replace '^atlas-v', ''
$prevBin = Install-Atlas $prevSetup $prevVersion

Say "start $prevVersion once so it creates its own database"
$app = Start-Process $prevBin -PassThru
for ($i = 0; $i -lt 90 -and -not (Test-Path $Db); $i++) { Start-Sleep -Seconds 1 }
Start-Sleep -Seconds 5
Stop-Atlas
if (-not (Test-Path $Db)) { Fail "$prevVersion did not create a database in 90 s" }

Say 'add known records with the previous schema'
$seed = @"
import sqlite3, sys
c = sqlite3.connect(sys.argv[1])
v = c.execute('PRAGMA user_version').fetchone()[0]
print('previous schema', v)
c.execute("INSERT INTO projects(id, name, description, instructions, created_at, updated_at) VALUES ('gate-project','Garden','','Organic only','2026-11-01T00:00:00Z','2026-11-01T00:00:00Z')")
c.execute("INSERT INTO memories(id, project_id, kind, content, source, created_at, updated_at) VALUES ('gate-memory','gate-project','fact','Tomatoes are in bed three','user','2026-11-01T00:00:00Z','2026-11-01T00:00:00Z')")
c.execute("INSERT INTO todos(id, project_id, title, created_at, updated_at) VALUES ('gate-todo','gate-project','Water the tomatoes','2026-11-01T00:00:00Z','2026-11-01T00:00:00Z')")
c.execute("INSERT INTO conversations(id, project_id, title, created_at, updated_at) VALUES ('gate-conversation','gate-project','Planting','2026-11-01T00:00:00Z','2026-11-01T00:00:00Z')")
c.commit()
print(v)
"@
$seedFile = Join-Path $env:RUNNER_TEMP 'seed.py'
Set-Content -Path $seedFile -Value $seed -Encoding utf8
$prevSchema = (python -I $seedFile $Db | Select-Object -Last 1)
if ($LASTEXITCODE -ne 0) { Fail 'seeding the previous database failed' }

$bin = Install-Atlas $Setup $Version
$r = Self-Check $bin 'upgrade'
if ([int]$r.schema_before -ne [int]$prevSchema) { Fail "upgrade: schema before was $($r.schema_before), expected $prevSchema" }
if ($r.schema_after -ne $r.schema_supported) { Fail 'upgrade: not at the current schema' }
# Atlas backs the database up just before a migration (core/src/storage/mod.rs), so a backup is required only
# when the schema changed. 1.0.0 -> 1.1.0 keeps schema 11: nothing is migrated and no backup is written.
# (Owner-approved gate change, 2026-12-05.)
$migrated = [int]$r.schema_before -lt [int]$r.schema_after
if ($migrated -and -not $r.upgrade_backup) { Fail 'upgrade: schema migrated without a pre-upgrade backup' }
foreach ($pair in @(@('projects', 'gate-project'), @('memories', 'gate-memory'), @('todos', 'gate-todo'), @('conversations', 'gate-conversation'))) {
  if (-not ($r.ids.($pair[0]) -contains $pair[1])) { Fail "upgrade: $($pair[1]) is missing from $($pair[0])" }
}
$backupNote = if ($migrated) { "backup $($r.upgrade_backup)" } else { 'same schema: no migration, no backup needed' }
Say "upgrade OK: v$($r.schema_before) -> v$($r.schema_after), $backupNote, all known records present"

# ---- 4. final uninstall
Uninstall-Atlas $bin
Say 'ALL INSTALL GATES PASSED'
exit 0
