# Only the desktop shell is removed. The CLI, existing projects and all user data stay in place.
$ErrorActionPreference = 'Stop'
$expected = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Programs\Quilt'
$program = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\Quilt.Desktop'
$app = Join-Path $expected 'Quilt.exe'
$marker = Join-Path $expected 'quilt-desktop.install'
if ($PSScriptRoot -ne $expected -or
    ((Get-Item -LiteralPath $expected).Attributes -band [IO.FileAttributes]::ReparsePoint) -or
    (Get-Content -LiteralPath $marker -Raw).Trim() -ne 'quilt-wiki: personal Windows installation' -or
    (Get-ItemProperty -LiteralPath $program).InstallLocation -ne $expected) {
    throw 'Unknown Quilt installation.'
}
Add-Type -AssemblyName System.Windows.Forms
# Follow the Windows display language. The file stays ASCII for PowerShell 5.1.
$german = (Get-UICulture).TwoLetterISOLanguageName -eq 'de'
if (Get-Process -Name Quilt -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $app }) {
    [Windows.Forms.MessageBox]::Show($(if ($german) { 'Bitte schliesse Quilt vor der Deinstallation.' }
        else { 'Close Quilt before uninstalling it.' }), 'Quilt') | Out-Null
    exit 1
}
$result = [Windows.Forms.MessageBox]::Show(
    $(if ($german) { 'Quilt Desktop deinstallieren? Projektwikis, Einstellungen und Codex-Befehle bleiben erhalten.' }
      else { 'Uninstall Quilt Desktop? Project wikis, settings and Codex commands stay in place.' }),
    'Quilt', 'YesNo', 'Question')
if ($result -ne 'Yes') { exit 0 }
$shortcut = Join-Path ([Environment]::GetFolderPath('Programs')) 'Quilt.lnk'
$wsh = New-Object -ComObject WScript.Shell
if ((Test-Path -LiteralPath $shortcut) -and $wsh.CreateShortcut($shortcut).TargetPath -eq $app) {
    Remove-Item -LiteralPath $shortcut
}
# Remove only Quilt icons whose contents match their installer-generated names.
foreach ($icon in (Get-ChildItem -LiteralPath $expected -Filter 'Quilt-*.ico' -File)) {
    if ($icon.Name -notmatch '^Quilt-[0-9A-F]{16}\.ico$' -or
        ($icon.Attributes -band [IO.FileAttributes]::ReparsePoint)) { continue }
    # A locked icon just stays, as in install.ps1. It must not stop the uninstall halfway.
    $iconHash = Get-FileHash -LiteralPath $icon.FullName -Algorithm SHA256 -ErrorAction SilentlyContinue
    if ($iconHash -and $icon.Name -eq "Quilt-$($iconHash.Hash.Substring(0, 16)).ico") {
        Remove-Item -LiteralPath $icon.FullName -ErrorAction SilentlyContinue
    }
}
foreach ($name in @('Quilt.exe','Microsoft.Web.WebView2.WinForms.dll','Microsoft.Web.WebView2.Core.dll',
                    'WebView2Loader.dll','WebView2-LICENSE.txt','WebView2-NOTICE.txt',
                    'runtime.txt','quilt-desktop.install','uninstall.ps1')) {
    $file = Join-Path $expected $name
    if (Test-Path -LiteralPath $file -PathType Leaf) { Remove-Item -LiteralPath $file }
}
Remove-Item -LiteralPath $program
if (-not (Get-ChildItem -LiteralPath $expected -Force)) { [IO.Directory]::Delete($expected, $false) }
