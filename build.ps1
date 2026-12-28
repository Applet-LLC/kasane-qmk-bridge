<#
.SYNOPSIS
  Builds dist\kasane-qmk-bridge-<ver>-win-x64.zip (the exe) and dist\kasane-qmk-bridge-<ver>-src.zip (the matching source; required by the GPL).
.DESCRIPTION
  Needs Python and PyInstaller. Uses .venv when there is one (python -m venv .venv; .venv\Scripts\python -m pip install pyinstaller), otherwise python on PATH.
  Runs the tests first. Also writes dist\kasane-qmk-bridge-<ver>-SHA256SUMS.txt. Nothing is uploaded anywhere.
.PARAMETER Sign
  Signs the exe before it is zipped (signtool from the Windows SDK, and the certificate named by -CertSubject). Stops when it cannot sign.
#>
param(
    [switch] $Sign,
    [string] $CertSubject = 'Applet LLC',
    [string] $TimestampUrl = 'http://timestamp.globalsign.com/tsa/r45standard'
)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location $root

$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python)) { $python = 'python' }

& $python -I -m unittest discover -s tests
if ($LASTEXITCODE -ne 0) { throw 'tests failed' }

$ver = (Select-String -Path (Join-Path $root 'src\kasane_qmk_bridge\__init__.py') -Pattern '__version__ = "([^"]+)"').Matches[0].Groups[1].Value
$work = Join-Path $root 'build'
$dist = Join-Path $root 'dist'
New-Item -ItemType Directory -Force -Path $dist | Out-Null
Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue

# -I keeps a planted module in the current directory from being imported
# OpenSSL is left out: the bridge does not use it, and the OpenSSL 1.1 license is not compatible with the GPL
& $python -I -m PyInstaller --noconfirm --onefile --exclude-module _hashlib --exclude-module _ssl --name kasane-qmk-bridge --paths (Join-Path $root 'src') --distpath (Join-Path $work 'exe') --workpath (Join-Path $work 'tmp') --specpath $work (Join-Path $root 'src\run_bridge.py')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed' }
$exe = Join-Path $work 'exe\kasane-qmk-bridge.exe'

$contents = & $python -I -c "import sys; from PyInstaller.archive.readers import CArchiveReader; print('\n'.join(CArchiveReader(sys.argv[1]).toc))" $exe
if ($LASTEXITCODE -ne 0) { throw 'could not list the contents of the exe' }
if ($contents -match 'libcrypto|libssl') { throw 'the exe contains OpenSSL' }

if ($Sign) {
    $signtool = Get-ChildItem (Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin\*\x64\signtool.exe') -ErrorAction SilentlyContinue |
        Sort-Object { [version]$_.Directory.Parent.Name } -Descending | Select-Object -First 1
    if (-not $signtool) { throw 'signtool.exe not found (install the Windows SDK)' }
    & $signtool.FullName sign /v /a /n $CertSubject /tr $TimestampUrl /td sha256 /fd sha256 $exe
    if ($LASTEXITCODE -ne 0) { throw 'signing failed' }
    & $signtool.FullName verify /pa $exe
    if ($LASTEXITCODE -ne 0) { throw 'the signature does not verify' }
}

$stage = Join-Path $work "kasane-qmk-bridge-$ver-win-x64"
New-Item -ItemType Directory -Force -Path $stage | Out-Null
Copy-Item $exe $stage
foreach ($f in 'LICENSE','README.md','THIRD-PARTY-NOTICES','CHANGELOG.md') { Copy-Item (Join-Path $root $f) $stage }
$licenses = Join-Path $stage 'licenses'
New-Item -ItemType Directory -Force -Path $licenses | Out-Null
$pythonLicense, $pyinstallerLicense = & $python -I -c "import sys, importlib.metadata as m; d = m.distribution('pyinstaller'); print(sys.base_prefix + r'\LICENSE.txt'); print(next(d.locate_file(f) for f in d.files if f.name == 'COPYING.txt'))"
if ($LASTEXITCODE -ne 0) { throw 'the license texts were not found' }
Copy-Item $pythonLicense (Join-Path $licenses 'PYTHON-LICENSE.txt')
Copy-Item $pyinstallerLicense (Join-Path $licenses 'PYINSTALLER-COPYING.txt')
$exeZip = Join-Path $dist "kasane-qmk-bridge-$ver-win-x64.zip"
Remove-Item $exeZip -ErrorAction SilentlyContinue
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $exeZip

$src = Join-Path $work "kasane-qmk-bridge-$ver-src"
New-Item -ItemType Directory -Force -Path $src | Out-Null
foreach ($f in 'LICENSE','README.md','THIRD-PARTY-NOTICES','CHANGELOG.md','pyproject.toml','build.ps1','.gitignore') { Copy-Item (Join-Path $root $f) $src }
foreach ($d in 'src','schema','tests') { Copy-Item (Join-Path $root $d) (Join-Path $src $d) -Recurse -Exclude '__pycache__' }
Get-ChildItem $src -Recurse -Directory -Force | Where-Object Name -in '__pycache__','.mypy_cache' | Remove-Item -Recurse -Force
$srcZip = Join-Path $dist "kasane-qmk-bridge-$ver-src.zip"
Remove-Item $srcZip -ErrorAction SilentlyContinue
Compress-Archive -Path (Join-Path $src '*') -DestinationPath $srcZip

$sums = Join-Path $dist "kasane-qmk-bridge-$ver-SHA256SUMS.txt"
Get-FileHash $exeZip, $srcZip -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLowerInvariant())  $(Split-Path $_.Path -Leaf)" } | Set-Content $sums -Encoding ascii

"Built: $exeZip"
"Built: $srcZip"
"Built: $sums"
if (-not $Sign) { Write-Warning 'The exe is NOT signed. Use -Sign for a release.' }
