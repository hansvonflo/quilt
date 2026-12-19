@echo off
pushd "%~dp0" || exit /b 1
if exist ".git" (
  python -m quilt open
) else (
  python -m quilt open --example
)
if errorlevel 1 pause
popd
