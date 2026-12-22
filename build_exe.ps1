# 指语连心：只在独立目录构建免解压预览版。
[CmdletBinding()]
param([switch]$Preview)

$ErrorActionPreference = "Stop"
if (!$Preview) { throw "仅支持 -Preview；不会写入正式版本。" }
$out = Join-Path $PSScriptRoot "Windows"
if (Test-Path -LiteralPath $out) { throw "Windows 目录已存在。请先保留旧目录，并在新的隔离目录构建。" }
Push-Location $PSScriptRoot
$name = "指语连心"
$build = Join-Path $PSScriptRoot ("build/" + [guid]::NewGuid().ToString("N"))
$published=$false
$previousPythonPath=$env:PYTHONPATH
try {
    # 本机旧 packaging 引用了 Python 3.13 不再提供的 distutils。
    # 只给当前构建及其子进程使用 setuptools 随附的 packaging。
    $pkg = python -B -c "import setuptools,pathlib;print(pathlib.Path(setuptools.__file__).parent/'_vendor'/'packaging')"
    if ($pkg -and (Test-Path -LiteralPath $pkg)) {
        $compat = Join-Path $build "compat"
        New-Item -ItemType Directory -Path $compat -Force | Out-Null
        Copy-Item -LiteralPath $pkg -Destination $compat -Recurse
        $env:PYTHONPATH = "$compat;$previousPythonPath"
    }
    python -B -c "import setuptools; from PyInstaller.__main__ import run; run()" --version
    if ($LASTEXITCODE) { throw "请先安装 PyInstaller：python -m pip install pyinstaller" }
    New-Item -ItemType Directory -Path $build -Force | Out-Null
    # 模板保留六项服务的提示词和说明，不打包本机凭据、地址和模型名。
    $template = Join-Path $build "api.json"
    $config = Get-Content -LiteralPath "api.template.json" -Raw -Encoding UTF8 | ConvertFrom-Json
    $config.default_api_key = ""
    $config.default_ollama_endpoint = ""
    foreach ($entry in $config.ai_services.PSObject.Properties) {
        foreach ($key in "model","endpoint","api_key") {
            $entry.Value | Add-Member -Force -NotePropertyName $key -NotePropertyValue ""
        }
    }
    [IO.File]::WriteAllText($template, ($config | ConvertTo-Json -Depth 40), [Text.UTF8Encoding]::new($false))
    # 解包一次，运行时直接读同一份无损角色数据。
    $avatar = Join-Path $build "female.bin"
    $srcStream = [IO.File]::OpenRead((Join-Path $PSScriptRoot 'web/avatar/female.bin.gz'))
    try {
        $gzip = [IO.Compression.GZipStream]::new($srcStream,[IO.Compression.CompressionMode]::Decompress)
        try {
            $raw = [IO.File]::Create($avatar)
            try { $gzip.CopyTo($raw) } finally { $raw.Dispose() }
        } finally { $gzip.Dispose() }
    } finally { $srcStream.Dispose() }
    $options = @("--onedir","--windowed","--noconfirm","--name",$name,
        "--distpath","$build/dist","--workpath","$build/work","--specpath",$build,
        "--hidden-import","app.server","--noupx",
        "--paths","$PSScriptRoot/vendor","--hidden-import","llama_cpp","--hidden-import","diskcache",
        "--add-binary","$PSScriptRoot/vendor/llama_cpp/lib/*.dll;llama_cpp/lib",
        "--add-data","$PSScriptRoot/model/assistant/*.gguf;model/assistant",
        "--add-data","$PSScriptRoot/model/assistant/LICENSE;model/assistant",
        "--add-data","$PSScriptRoot/model/assistant/LLAMA-*.txt;model/assistant",
        "--exclude-module","transformers","--exclude-module","onnxruntime",
        "--exclude-module","matplotlib","--exclude-module","pandas",
        "--exclude-module","IPython","--exclude-module","pytest",
        "--exclude-module","jupyterlab","--exclude-module","playwright",
        "--exclude-module","PyQt5","--exclude-module","PySide6",
        "--exclude-module","cv2","--exclude-module","scipy","--exclude-module","torchvision",
        "--exclude-module","polars","--exclude-module","pyarrow","--exclude-module","onnx",
        "--exclude-module","lxml","--exclude-module","hf_xet","--exclude-module","pygit2",
        "--exclude-module","tokenizers","--exclude-module","peft","--exclude-module","gguf",
        "--collect-data","customtkinter","--add-data","$template;.",
        "--add-data","$PSScriptRoot\web;web",
        "--add-data","$PSScriptRoot\test\*.mp4;test",
        "--hidden-import","uvicorn.loops.asyncio","--hidden-import","uvicorn.protocols.http.h11_impl",
        "--hidden-import","uvicorn.lifespan.on",
        "--add-data","$avatar;web/avatar",
        "--add-binary","$PSScriptRoot\desktop_app\portrait.dll;desktop_app",
        "--add-data","$PSScriptRoot\model\*.pt;model",
        "--add-data","$PSScriptRoot\model\model_runtime.py;model",
        "--log-level","WARN","launcher.py")
    python -B -c "import setuptools; from PyInstaller.__main__ import run; run()" @options
    $bundle = Join-Path $build "dist/$name"
    if ($LASTEXITCODE -or !(Test-Path -LiteralPath "$bundle/$name.exe")) { throw "构建失败，保留原版。" }
    if ((Get-ChildItem -Path "$bundle/_internal/model/*.pt").Count -ne 7) { throw "权重缺失" }
    if (!(Test-Path -LiteralPath "$bundle/_internal/web/avatar/female.bin")) { throw "角色数据缺失" }
    foreach($f in "signlink-qwen2.5-q8_0.gguf","LLAMA-NOTICE.txt","LICENSE") {
        $asset=Join-Path $bundle "_internal/model/assistant/$f"
        if((Get-FileHash -LiteralPath $asset).Hash -ne (Get-FileHash -LiteralPath (Join-Path $PSScriptRoot "model/assistant/$f")).Hash){throw "AI 资源不一致：$f"}
    }
    # Windows 资源扫描可能短暂占用新文件。失败时保留构建目录，不丢掉产物。
    $bundle=(Resolve-Path -LiteralPath $bundle).Path
    $parent=(Resolve-Path -LiteralPath $PSScriptRoot).Path
    if ($bundle -ne [IO.Path]::GetFullPath((Join-Path $build "dist/$name")) -or $out -ne (Join-Path $parent "Windows")) {throw "发布路径异常"}
    for ($i=0; $i -lt 20; $i++) {
        if (Test-Path -LiteralPath $out) {throw "输出目录已被使用"}
        try {
            Move-Item -LiteralPath $bundle -Destination $out -ErrorAction Stop
            $published=$true
            break
        } catch {
            if ($i -eq 19) {throw}
            Start-Sleep -Milliseconds 500
        }
    }
    Get-FileHash -LiteralPath (Join-Path $out "$name.exe")
} finally {
    $env:PYTHONPATH=$previousPythonPath
    if ($published -and (Test-Path -LiteralPath $build)) {
        $actual = (Resolve-Path -LiteralPath $build).Path
        $parent = Join-Path $PSScriptRoot "build"
        if ((Split-Path -Parent $actual) -eq $parent -and (Split-Path -Leaf $actual) -match '^[0-9a-f]{32}$') {
            Remove-Item -LiteralPath $actual -Recurse -Force
        }
    }
    Pop-Location
}
