# Build the Windows app from the .NET Framework compiler and the local WebView2 SDK.
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$OutputDir,
    [string]$WebViewSdkDirectory
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
if (-not $WebViewSdkDirectory) {
    $packageRoot = if ($env:NUGET_PACKAGES) { $env:NUGET_PACKAGES } else { Join-Path $HOME '.nuget\packages' }
    $WebViewSdkDirectory = Join-Path $packageRoot 'microsoft.web.webview2\1.0.4370.26'
}

$compiler = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$core = Join-Path $WebViewSdkDirectory 'lib\net462\Microsoft.Web.WebView2.Core.dll'
$forms = Join-Path $WebViewSdkDirectory 'lib\net462\Microsoft.Web.WebView2.WinForms.dll'
$loader = Join-Path $WebViewSdkDirectory 'runtimes\win-x64\native\WebView2Loader.dll'
$icon = Join-Path $PSScriptRoot 'Quilt.ico'
$manifest = Join-Path $PSScriptRoot 'Quilt.manifest'
$source = Join-Path $PSScriptRoot 'Quilt.cs'
foreach ($file in @($compiler, $core, $forms, $loader, $icon, $manifest, $source)) {
    if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Required build file missing: $file" }
}

$target = [System.IO.Directory]::CreateDirectory($ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDir)).FullName
$app = Join-Path $target 'Quilt.exe'
& $compiler /nologo /target:winexe /platform:x64 /optimize+ /codepage:65001 /warnaserror+ "/out:$app" "/win32icon:$icon" "/win32manifest:$manifest" /reference:System.dll /reference:System.Drawing.dll /reference:System.Windows.Forms.dll "/reference:$core" "/reference:$forms" $source
if ($LASTEXITCODE -ne 0) { throw "Quilt compilation failed ($LASTEXITCODE)" }

Copy-Item -LiteralPath $core, $forms, $loader -Destination $target -Force
foreach ($notice in @('LICENSE.txt', 'NOTICE.txt')) {
    Copy-Item -LiteralPath (Join-Path $WebViewSdkDirectory $notice) -Destination (Join-Path $target "WebView2-$notice") -Force
}
Write-Output $app
