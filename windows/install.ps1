# Per-user installation. No elevated shell, system PATH changes or background service.
[CmdletBinding()]
param([string]$Python = 'python', [string]$WebViewSdkDirectory, [string]$BuildDirectory)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$root = Split-Path -LiteralPath $PSScriptRoot
$local = [Environment]::GetFolderPath('LocalApplicationData')
if ((Split-Path -Leaf $local) -like '#!sandbox.*') { throw 'Use the normal Windows user environment to install Quilt.' }
$destination = Join-Path $local 'Programs\Quilt'
$app = Join-Path $destination 'Quilt.exe'
$marker = Join-Path $destination 'quilt-desktop.install'
$identity = 'quilt-wiki: personal Windows installation'
$apps = [Environment]::GetFolderPath('Programs')
$oldShortcut = Join-Path $apps 'Quilt Local.lnk'
$shortcut = Join-Path $apps 'Quilt.lnk'
$program = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Quilt.Desktop'
$wsh = New-Object -ComObject WScript.Shell
$pythonPath = & $Python -I -B -c 'import sys, tkinter; sys.version_info >= (3, 11) or sys.exit(1); print(sys.executable)'
if ($LASTEXITCODE -ne 0) { throw 'Python 3.11+ with Tcl/Tk is required.' }
$bin = Join-Path $HOME '.local\bin'
$archive = Join-Path $bin 'quilt.pyz'
if (Test-Path -LiteralPath $destination) {
    $info = Get-Item -LiteralPath $destination
    if (($info.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        -not (Test-Path -LiteralPath $marker) -or (Get-Content -LiteralPath $marker -Raw).Trim() -ne $identity) {
        throw "The destination already belongs to another installation: $destination"
    }
}
if ((Test-Path -LiteralPath $shortcut) -and $wsh.CreateShortcut($shortcut).TargetPath -ne $app) {
    throw 'Another Quilt shortcut exists. No changes were made.'
}
if ((Test-Path -LiteralPath $program) -and (Get-ItemProperty -LiteralPath $program).InstallLocation -ne $destination) {
    throw 'Another Quilt application is already registered.'
}
if (Get-Process -Name Quilt -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $app }) {
    throw 'Close Quilt before reinstalling.'
}

$build = if ($BuildDirectory) { $BuildDirectory } else { Join-Path $root 'build\windows' }
& (Join-Path $PSScriptRoot 'build.ps1') -OutputDir $build -WebViewSdkDirectory $WebViewSdkDirectory
& $pythonPath -I (Join-Path $root 'install.py') --bin $bin
if ($LASTEXITCODE -ne 0) { throw 'Could not install Quilt CLI.' }
[IO.Directory]::CreateDirectory($destination) | Out-Null
[IO.File]::WriteAllText($marker, $identity)
foreach ($file in @('Microsoft.Web.WebView2.Core.dll', 'Microsoft.Web.WebView2.WinForms.dll',
                     'WebView2Loader.dll', 'WebView2-LICENSE.txt', 'WebView2-NOTICE.txt', 'Quilt.exe')) {
    Copy-Item -LiteralPath (Join-Path $build $file) -Destination $destination -Force
}
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'uninstall.ps1') -Destination $destination -Force
[IO.File]::WriteAllLines((Join-Path $destination 'runtime.txt'), [string[]]@($pythonPath, $archive))
# Windows can keep the previous icon when an upgrade reuses the same EXE path.
$artwork = Join-Path $PSScriptRoot 'Quilt.ico'
$iconHash = (Get-FileHash -LiteralPath $artwork -Algorithm SHA256).Hash.Substring(0, 16)
$icon = Join-Path $destination "Quilt-$iconHash.ico"
Copy-Item -LiteralPath $artwork -Destination $icon -Force
$link = $wsh.CreateShortcut($shortcut)
$link.TargetPath = $app
$link.WorkingDirectory = $destination
$link.IconLocation = "$icon,0"
$link.Description = 'Quilt - local project wiki'
$link.Save()
$saved = $wsh.CreateShortcut($shortcut)
if ($saved.TargetPath -ne $app -or ($saved.IconLocation -replace ',\s*0$', '') -ne $icon) {
    throw 'Could not create Start menu shortcut with the current icon.'
}
if ((Test-Path -LiteralPath $oldShortcut) -and
    $wsh.CreateShortcut($oldShortcut).TargetPath -eq (Join-Path $bin 'Quilt Local.cmd')) {
    Remove-Item -LiteralPath $oldShortcut
}

$engine = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
$uninstall = Join-Path $destination 'uninstall.ps1'
New-Item -Path $program -Force | Out-Null
$properties = @{
    DisplayName = 'Quilt'
    DisplayIcon = "$icon,0"
    DisplayVersion = (Get-Item -LiteralPath $app).VersionInfo.ProductVersion
    InstallLocation = $destination
    # Only this process may run the script, even under Restricted or Mark-of-the-Web.
    UninstallString = '"' + $engine + '" -NoProfile -ExecutionPolicy Bypass -File "' + $uninstall + '"'
}
foreach ($key in $properties.Keys) {
    New-ItemProperty -LiteralPath $program -Name $key -Value $properties[$key] -PropertyType String -Force | Out-Null
}
foreach ($key in @('NoModify', 'NoRepair')) {
    New-ItemProperty -LiteralPath $program -Name $key -Value 1 -PropertyType DWord -Force | Out-Null
}
# Drop icons of earlier artwork, with the same rule as uninstall.ps1. A locked file just stays.
foreach ($old in (Get-ChildItem -LiteralPath $destination -Filter 'Quilt-*.ico' -File)) {
    if ($old.Name -eq (Split-Path -Leaf $icon) -or $old.Name -notmatch '^Quilt-[0-9A-F]{16}\.ico$' -or
        ($old.Attributes -band [IO.FileAttributes]::ReparsePoint)) { continue }
    $oldHash = Get-FileHash -LiteralPath $old.FullName -Algorithm SHA256 -ErrorAction SilentlyContinue
    if ($oldHash -and $old.Name -eq "Quilt-$($oldHash.Hash.Substring(0, 16)).ico") {
        Remove-Item -LiteralPath $old.FullName -ErrorAction SilentlyContinue
    }
}
Write-Output "Installed $app"
Write-Output "Start menu: $shortcut"
