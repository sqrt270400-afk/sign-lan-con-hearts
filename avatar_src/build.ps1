# Zig 0.13.0, Windows x64 and wasm32. No GPU or online runtime required.
param([string]$Zig='zig')
$ErrorActionPreference='Stop'
$Zig=(Get-Command $Zig).Source
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $cache=Join-Path (Get-Location) '.review/female-3d/zig-cache'
    $env:ZIG_GLOBAL_CACHE_DIR=$cache
    $env:ZIG_LOCAL_CACHE_DIR=$cache
    $options=@('cc','-O3','-ffast-math','-s','-fno-stack-protector','-nostdlib','-ffreestanding','-fno-strict-aliasing','avatar_src/portrait.c')
    & $Zig @options -target wasm32-freestanding '-Wl,--no-entry' '-Wl,--export=buffer' '-Wl,--export=load' '-Wl,--export=render' -o web/avatar/portrait.wasm
    if ($LASTEXITCODE) {throw "WASM build failed"}
    & $Zig @options -target x86_64-windows-gnu -shared -o desktop_app/portrait.dll
    if ($LASTEXITCODE) {throw "DLL build failed"}
    Get-FileHash web/avatar/portrait.wasm,desktop_app/portrait.dll
} finally { Pop-Location }
