<#
.SYNOPSIS
  Builds dist\kasane-qmk-bridge-<ver>-win-x64.zip (the exe) and dist\kasane-qmk-bridge-<ver>-src.zip (the matching source; required by the GPL).
.DESCRIPTION
  Needs Python and PyInstaller (python -m pip install pyinstaller). Runs the tests first. Nothing is uploaded anywhere.
#>
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root

python -I -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw 'tests failed' }

$ver = (Select-String -Path (Join-Path $root 'src\kasane_qmk_bridge\__init__.py') -Pattern '__version__ = "([^"]+)"').Matches[0].Groups[1].Value
$work = Join-Path $root 'build'
$dist = Join-Path $root 'dist'
New-Item -ItemType Directory -Force -Path $dist | Out-Null
Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue

# -I keeps a planted module in the current directory from being imported
python -I -m PyInstaller --noconfirm --onefile --name kasane-qmk-bridge --paths (Join-Path $root 'src') --distpath (Join-Path $work 'exe') --workpath (Join-Path $work 'tmp') --specpath $work (Join-Path $root 'src\run_bridge.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }

$stage = Join-Path $work "kasane-qmk-bridge-$ver-win-x64"
New-Item -ItemType Directory -Force -Path $stage | Out-Null
Copy-Item (Join-Path $work 'exe\kasane-qmk-bridge.exe') $stage
foreach ($f in 'LICENSE','README.md','THIRD-PARTY-NOTICES','CHANGELOG.md') { Copy-Item (Join-Path $root $f) $stage }
$exeZip = Join-Path $dist "kasane-qmk-bridge-$ver-win-x64.zip"
Remove-Item $exeZip -ErrorAction SilentlyContinue
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $exeZip

$src = Join-Path $work "kasane-qmk-bridge-$ver-src"
New-Item -ItemType Directory -Force -Path $src | Out-Null
foreach ($f in 'LICENSE','README.md','THIRD-PARTY-NOTICES','CHANGELOG.md','pyproject.toml','build.ps1') { Copy-Item (Join-Path $root $f) $src }
foreach ($d in 'src','schema','tests') { Copy-Item (Join-Path $root $d) (Join-Path $src $d) -Recurse -Exclude '__pycache__' }
Get-ChildItem $src -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
$srcZip = Join-Path $dist "kasane-qmk-bridge-$ver-src.zip"
Remove-Item $srcZip -ErrorAction SilentlyContinue
Compress-Archive -Path (Join-Path $src '*') -DestinationPath $srcZip

"Built: $exeZip"
"Built: $srcZip"
