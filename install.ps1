<#
.SYNOPSIS
  Install the best free agent skills for the CAD and BIM apps on this PC.

.DESCRIPTION
  1. Finds the CAD/BIM apps installed on this PC (Revit, AutoCAD, Archicad, Blender...).
  2. Finds the AI agents installed (Claude Code, Cherry Studio, Codex, Cursor, Gemini CLI...).
  3. Shows the skills it would install from this week's catalogue and asks you first.
  4. Downloads each skill from its author's GitHub repo at the exact commit in the
     catalogue, checks its fingerprint, and copies it into each agent's skills folder.

  Run it again with -Update every week or so to get the new picks.
  Only folders it installed itself are ever replaced or removed.

.EXAMPLE
  irm https://raw.githubusercontent.com/ayoubmep/archiskills/main/install.ps1 | iex
.EXAMPLE
  .\install.ps1 -All            # every pick for each app, not only the #1
.EXAMPLE
  .\install.ps1 -Update         # refresh what is installed to this week's picks
.EXAMPLE
  .\install.ps1 -Uninstall      # remove everything this script installed
#>
[CmdletBinding()]
param(
    [string]$Catalog = "https://raw.githubusercontent.com/ayoubmep/archiskills/main/catalog.json",
    [string[]]$Apps,          # limit to these app ids, e.g. -Apps revit,blender
    [string[]]$Agents,        # limit to these agent ids, e.g. -Agents claude-code
    [switch]$All,             # install every pick per app (default: the best installable one)
    [switch]$Update,          # same as install, then removes skills no longer picked
    [switch]$Uninstall,
    [switch]$List,            # only show what was found and what would be installed
    [switch]$Yes,             # do not ask for approval
    [switch]$DryRun,
    [switch]$Schedule,        # check for new picks every Monday (asks before changing anything)
    [switch]$Unschedule
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Home_ = [Environment]::GetFolderPath("UserProfile")
$StateDir = Join-Path $Home_ ".archiskills"
$Manifest = Join-Path $StateDir "installed.json"

# Same skip rules as tools/rank.py: change both together.
$SkipParts = @(".git", "__pycache__", "__pypackages__")
$SkipFiles = @("metadata.json")

function Say($t, $c = "Gray") { Write-Host $t -ForegroundColor $c }

# ------------------------------------------------------------------ agents
function Get-Agents {
    $a = @(
        @{ id = "claude-code"; name = "Claude Code";    home = "$Home_\.claude";              dirs = @("$Home_\.claude\skills") },
        @{ id = "cherry";      name = "Cherry Studio";  home = "$env:APPDATA\CherryStudio";   dirs = @("$env:APPDATA\CherryStudio\Data\Skills", "$env:APPDATA\CherryStudio\Data\Agents\.claude\skills") },
        @{ id = "codex";       name = "Codex";          home = "$Home_\.codex";               dirs = @("$Home_\.agents\skills") },
        @{ id = "cursor";      name = "Cursor";         home = "$Home_\.cursor";              dirs = @("$Home_\.cursor\skills") },
        @{ id = "gemini-cli";  name = "Gemini CLI";     home = "$Home_\.gemini";              dirs = @("$Home_\.gemini\skills") },
        @{ id = "copilot";     name = "GitHub Copilot"; home = "$Home_\.copilot";             dirs = @("$Home_\.copilot\skills") },
        @{ id = "opencode";    name = "OpenCode";       home = "$Home_\.config\opencode";     dirs = @("$Home_\.config\opencode\skills") },
        @{ id = "windsurf";    name = "Windsurf";       home = "$Home_\.codeium\windsurf";    dirs = @("$Home_\.codeium\windsurf\skills") }
    )
    $found = @($a | Where-Object { Test-Path -LiteralPath $_.home })
    # Cursor also reads ~/.claude/skills: do not install twice when Claude Code is there
    if (($found | Where-Object { $_.id -eq "claude-code" }) -and ($found | Where-Object { $_.id -eq "cursor" })) {
        $found = @($found | Where-Object { $_.id -ne "cursor" })
        Say "  Cursor reads Claude Code's skills folder, so it gets them from there." DarkGray
    }
    if ($Agents) { $found = @($found | Where-Object { $Agents -contains $_.id }) }
    return $found
}

# ------------------------------------------------------------------ apps
function Get-InstalledPrograms {
    $keys = @("HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*",
              "HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*",
              "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*")
    $names = foreach ($k in $keys) {
        Get-ItemProperty -Path $k -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName } | ForEach-Object { $_.DisplayName }
    }
    return @($names | Sort-Object -Unique)
}

function Test-AppInstalled($detect, $programs) {
    $rx = $detect.windows_registry
    if ($rx) {
        $hit = $programs | Where-Object { $_ -match $rx } | Select-Object -First 1
        if ($hit) { return $hit }
    }
    foreach ($p in @($detect.windows_paths)) {
        if (-not $p) { continue }
        $expanded = [Environment]::ExpandEnvironmentVariables($p)
        $hit = Get-Item -Path $expanded -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($hit) { return $hit.FullName }
    }
    return $null
}

# ------------------------------------------------------------------ fingerprint
function Test-Skip([string]$rel) {
    $parts = $rel -split "/"
    foreach ($p in $parts) { if ($SkipParts -contains $p) { return $true } }
    return ($SkipFiles -contains $parts[-1])
}

function Get-SkillFiles([string]$dir, [bool]$isRoot) {
    $base = (Resolve-Path -LiteralPath $dir).Path.TrimEnd("\")
    $out = @{}
    Get-ChildItem -LiteralPath $base -Recurse -File -Force | ForEach-Object {
        $rel = $_.FullName.Substring($base.Length + 1) -replace "\\", "/"
        if (Test-Skip $rel) { return }
        if ($isRoot -and $rel -like ".github/*") { return }
        $out[$rel] = $_.FullName
    }
    return $out
}

function Get-SkillHash([hashtable]$files) {
    # Same algorithm as the skills CLI lock file (computedHash v2), see README.
    $keys = [string[]]@($files.Keys)
    [Array]::Sort($keys, [StringComparer]::Ordinal)
    $sha = [Security.Cryptography.SHA256]::Create()
    $utf8 = New-Object Text.UTF8Encoding($false)
    foreach ($k in $keys) {
        $data = [IO.File]::ReadAllBytes($files[$k])
        if ([Array]::IndexOf($data, [byte]0) -lt 0 -and [Array]::IndexOf($data, [byte]13) -ge 0) {
            $ms = New-Object IO.MemoryStream($data.Length)
            for ($i = 0; $i -lt $data.Length; $i++) {
                if ($data[$i] -eq 13 -and $i + 1 -lt $data.Length -and $data[$i + 1] -eq 10) { continue }
                $ms.WriteByte($data[$i])
            }
            $data = $ms.ToArray()
        }
        $head = $utf8.GetBytes($k) + [byte[]]@(0) + [Text.Encoding]::ASCII.GetBytes([string]$data.Length) + [byte[]]@(0)
        [void]$sha.TransformBlock($head, 0, $head.Length, $null, 0)
        [void]$sha.TransformBlock($data, 0, $data.Length, $null, 0)
    }
    [void]$sha.TransformFinalBlock([byte[]]@(), 0, 0)
    return (-join ($sha.Hash | ForEach-Object { $_.ToString("x2") }))
}

# ------------------------------------------------------------------ manifest
function Read-Manifest {
    if (Test-Path -LiteralPath $Manifest) {
        $m = Get-Content -LiteralPath $Manifest -Raw -Encoding UTF8 | ConvertFrom-Json
        return @($m.installed)
    }
    return @()
}

function Write-Manifest($items) {
    if ($DryRun) { return }
    New-Item -ItemType Directory -Force -Path $StateDir | Out-Null
    $obj = [ordered]@{ version = 1; updated = (Get-Date -Format "yyyy-MM-dd"); installed = @($items) }
    $json = $obj | ConvertTo-Json -Depth 6
    [IO.File]::WriteAllText($Manifest, $json, (New-Object Text.UTF8Encoding($false)))
}

function Remove-Installed($entry) {
    if ($DryRun) { Say "  would remove $($entry.dest)"; return }
    if (Test-Path -LiteralPath $entry.dest) { Remove-Item -LiteralPath $entry.dest -Recurse -Force }
    Say "  removed $($entry.dest)" DarkGray
}

# ------------------------------------------------------------------ weekly check
$TaskName = "ArchiSkills weekly update"
$ScriptUrl = "https://raw.githubusercontent.com/ayoubmep/archiskills/main/install.ps1"
function Register-Weekly {
    $cmd = "& ([scriptblock]::Create((Invoke-RestMethod '$ScriptUrl' -UseBasicParsing))) -Update"
    $action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument ("-NoProfile -ExecutionPolicy Bypass -Command `"" + $cmd + "`"")
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At "10:00"
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -DontStopIfGoingOnBatteries -AllowStartIfOnBatteries
    $principal = New-ScheduledTaskPrincipal -UserId ([Environment]::UserName) -LogonType Interactive -RunLevel Limited
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force | Out-Null
    Say "Every Monday at 10:00 a window will show the new picks and ask before updating. Undo with -Unschedule." Green
}
if ($Unschedule) {
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    Say "Weekly check removed."
    return
}
if ($Schedule) { Register-Weekly; return }

# ------------------------------------------------------------------ uninstall
if ($Uninstall) {
    $items = @(Read-Manifest)
    if (-not $items.Count) { Say "Nothing installed by ArchiSkills."; return }
    Say "This removes $($items.Count) skill folders installed by ArchiSkills:" Yellow
    $items | ForEach-Object { Say "  $($_.dest)" }
    if (-not $Yes -and -not $DryRun) {
        $ans = Read-Host "Remove them? [y/N]"
        if ($ans -notmatch "^(y|yes|o|oui)$") { Say "Nothing removed."; return }
    }
    foreach ($e in $items) { Remove-Installed $e }
    Write-Manifest @()
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    return
}

# ------------------------------------------------------------------ plan
Say ""
Say "ArchiSkills: the best free skills for your CAD and BIM apps" White
Say ""
if ($Catalog -match "^https?://") {
    $cat = Invoke-RestMethod -Uri $Catalog -UseBasicParsing
} else {
    $cat = Get-Content -LiteralPath $Catalog -Raw -Encoding UTF8 | ConvertFrom-Json
}
Say "Catalogue of $($cat.generated), ranked from GitHub (stars, recent stars, updates, issues)." DarkGray

Say ""
Say "Apps on this PC:" White
$programs = Get-InstalledPrograms
$plan = New-Object System.Collections.ArrayList
foreach ($prop in $cat.apps.PSObject.Properties) {
    $appId = $prop.Name; $app = $prop.Value
    if ($Apps -and ($Apps -notcontains $appId)) { continue }
    $where = Test-AppInstalled $app.detect $programs
    if (-not $where) { continue }
    Say ("  {0,-14} {1}" -f $app.name, $where) Green
    $picks = @($app.picks | Where-Object { $_.install -and -not $_.bundled })
    if (-not $All) { $picks = @($picks | Select-Object -First 1) }
    $picks = @($picks) + @($app.picks | Where-Object { $_.install -and $_.bundled })
    foreach ($p in $picks) { [void]$plan.Add([pscustomobject]@{ app = $appId; appName = $app.name; pick = $p }) }
    foreach ($p in @($app.picks | Where-Object { -not $_.install })) {
        Say ("      not installed: {0} ({1})" -f $p.repo, ($p.why -join "; ")) DarkGray
    }
}
if (-not $plan.Count) { Say "  none of the apps in the catalogue were found." Yellow; return }

Say ""
Say "AI agents on this PC:" White
$agentList = @(Get-Agents)
if (-not $agentList.Count) {
    Say "  none found (Claude Code, Cherry Studio, Codex, Cursor, Gemini CLI...). Install one first." Yellow
    return
}
$agentList | ForEach-Object { Say "  $($_.name)" Green }
$claudeDesktop = Test-Path -LiteralPath "$env:APPDATA\Claude"

Say ""
Say "Skills to install:" White
$total = 0
foreach ($item in $plan) {
    $p = $item.pick
    $n = @($p.skills).Count; $total += $n
    if ($p.bundled) {
        Say ("  {0}: {1} skill(s) from {2}  (bundled with ArchiSkills, {3}, updated {4})" -f $item.appName, $n, $p.repo, $p.licence, $p.pushed) Cyan
    } else {
        Say ("  {0}: {1} skill(s) from {2}  ({3}, {4} stars, updated {5}, score {6})" -f $item.appName, $n, $p.repo, $p.licence, $p.stars, $p.pushed, "$($p.score)") Cyan
    }
    $names = @($p.skills | ForEach-Object { $_.name })
    $show = ($names | Select-Object -First 8) -join ", "
    if ($names.Count -gt 8) { $show += " and $($names.Count - 8) more" }
    Say "      $show"
    foreach ($n_ in @($p.notes)) { if ($n_) { Say "      note: $n_" DarkYellow } }
}
Say ""
Say ("{0} skill(s) for {1} agent(s). Each comes from its author's repo at a pinned commit." -f $total, $agentList.Count)

if ($List) { return }
if (-not $Yes -and -not $DryRun) {
    $ans = Read-Host "Install them? [Y/n]"
    if ($ans -and $ans -notmatch "^(y|yes|o|oui)$") { Say "Nothing installed."; return }
}

# ------------------------------------------------------------------ install
$old = @(Read-Manifest)
$new = New-Object System.Collections.ArrayList
$work = Join-Path ([IO.Path]::GetTempPath()) ("archiskills-" + [guid]::NewGuid().ToString("N").Substring(0, 8))
New-Item -ItemType Directory -Force -Path $work | Out-Null
$failed = 0
try {
    foreach ($item in $plan) {
        $p = $item.pick
        $tgz = Join-Path $work (($p.repo -replace "/", "_") + ".tar.gz")
        $out = Join-Path $work ($p.repo -replace "/", "_")
        Say ""
        Say "$($p.repo) @ $($p.commit.Substring(0, 12))" White
        if (-not (Test-Path -LiteralPath $out)) {
            Invoke-WebRequest -Uri ("https://codeload.github.com/{0}/tar.gz/{1}" -f $p.repo, $p.commit) -OutFile $tgz -UseBasicParsing
            New-Item -ItemType Directory -Force -Path $out | Out-Null
            # links in the archive cannot be created without admin rights: they are skipped,
            # and the catalogue fingerprints never include them
            $eap = $ErrorActionPreference; $ErrorActionPreference = "Continue"
            & cmd.exe /c "tar.exe -xzf `"$tgz`" -C `"$out`" 2>nul"
            $ErrorActionPreference = $eap
            if (-not (Get-ChildItem -LiteralPath $out -Directory)) { Say "  could not unpack the archive" Red; $failed++; continue }
        }
        $top = (Get-ChildItem -LiteralPath $out -Directory | Select-Object -First 1).FullName
        foreach ($s in $p.skills) {
            $src = if ($s.path) { Join-Path $top ($s.path -replace "/", "\") } else { $top }
            if (-not (Test-Path -LiteralPath $src)) { Say "  $($s.name): not found in the archive" Red; $failed++; continue }
            $files = Get-SkillFiles $src (-not $s.path)
            $hash = Get-SkillHash $files
            if ($hash -ne $s.hash) { Say "  $($s.name): fingerprint does not match the catalogue, skipped" Red; $failed++; continue }
            foreach ($ag in $agentList) {
                foreach ($dir in $ag.dirs) {
                    $dest = Join-Path $dir $s.name
                    $mine = $old | Where-Object { $_.dest -eq $dest }
                    if ((Test-Path -LiteralPath $dest) -and -not $mine) {
                        Say "  $($s.name) -> $($ag.name): a folder with this name already exists and was not installed by ArchiSkills; left alone" DarkYellow
                        continue
                    }
                    if ($DryRun) { Say "  would install $($s.name) -> $dest"; continue }
                    if (Test-Path -LiteralPath $dest) { Remove-Item -LiteralPath $dest -Recurse -Force }
                    foreach ($rel in $files.Keys) {
                        $to = Join-Path $dest ($rel -replace "/", "\")
                        New-Item -ItemType Directory -Force -Path (Split-Path $to) | Out-Null
                        Copy-Item -LiteralPath $files[$rel] -Destination $to -Force
                    }
                    [void]$new.Add([pscustomobject]@{ app = $item.app; repo = $p.repo; commit = $p.commit; skill = $s.name; hash = $s.hash; agent = $ag.id; dest = $dest })
                }
            }
            if ($claudeDesktop -and -not $DryRun) {
                $zipDir = Join-Path $StateDir "claude-desktop"
                New-Item -ItemType Directory -Force -Path $zipDir | Out-Null
                $zip = Join-Path $zipDir ($s.name + ".zip")
                if (Test-Path -LiteralPath $zip) { Remove-Item -LiteralPath $zip -Force }
                Compress-Archive -Path (Join-Path $src "*") -DestinationPath $zip -Force
            }
            Say "  ok  $($s.name)" Green
        }
    }
} finally {
    Remove-Item -LiteralPath $work -Recurse -Force -ErrorAction SilentlyContinue
}

# keep entries from earlier runs that were not touched now
$touched = @($new | ForEach-Object { $_.dest })
$kept = @($old | Where-Object { $touched -notcontains $_.dest })
if ($Update) {
    $picked = @($plan | ForEach-Object { $r = $_.pick.repo; $_.pick.skills | ForEach-Object { "$r|$($_.name)" } })
    foreach ($e in $kept) {
        if ($picked -notcontains "$($e.repo)|$($e.skill)") { Remove-Installed $e }
    }
    $kept = @($kept | Where-Object { $picked -contains "$($_.repo)|$($_.skill)" })
}
Write-Manifest (@($kept) + @($new))

Say ""
if ($DryRun) { Say "Dry run: nothing was changed." Yellow; return }
Say ("Done: {0} skill folder(s) installed{1}." -f $new.Count, $(if ($failed) { ", $failed problem(s) above" } else { "" })) Green
if ($claudeDesktop) {
    Say "Claude Desktop: skills are added in its settings, not from a folder. Zips are ready in:" White
    Say "  $(Join-Path $StateDir 'claude-desktop')"
}
Say "Restart your agent so it loads the new skills."
if (-not $Update -and -not $Yes -and -not (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue)) {
    $ans = Read-Host "Check for new picks every Monday? It always asks before changing anything. [y/N]"
    if ($ans -match "^(y|yes|o|oui)$") { Register-Weekly } else { Say "OK. Run again with -Update whenever you want the new picks." }
}
