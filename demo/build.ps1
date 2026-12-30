$ErrorActionPreference = 'Stop'
Push-Location -LiteralPath $PSScriptRoot
try {
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework/v4.0.30319/csc.exe'
    $null = New-Item -ItemType Directory -Force -Path 'portable'
    $tables = '../course/指标'
    $scores = @("/resource:$tables/南平.csv,nanping.csv", "/resource:$tables/特拉华河.csv,trenton.csv")
    & $compiler /nologo /target:winexe /platform:anycpu /optimize+ /codepage:65001 /reference:System.Windows.Forms.dll /reference:System.Drawing.dll /reference:System.Core.dll /resource:model.gz,model.gz /resource:extra.gz,extra.gz @scores /out:portable/南平流量预报.exe Inference.cs Delaware.cs Window.cs Charts.cs Scores.cs Checks.cs
    if ($LASTEXITCODE -ne 0) { throw 'Compile failed' }
    $exe = (Resolve-Path -LiteralPath 'portable/南平流量预报.exe').Path
    $qa = Join-Path $PSScriptRoot 'check'
    $test = Start-Process -FilePath $exe -WorkingDirectory (Split-Path -Parent $exe) -WindowStyle Hidden -ArgumentList '--self-test', ('"'+$qa+'"') -Wait -PassThru
    if ($test.ExitCode -ne 0) {
        Get-Content -LiteralPath (Join-Path $qa 'error.txt') -Encoding utf8
        throw 'Windows demo test failed'
    }
    & 'python' -B -X utf8 'validate.py'
    if ($LASTEXITCODE -ne 0) { throw 'Numerical verification failed' }
    & 'python' -B -X utf8 'extra_validate.py'
    if ($LASTEXITCODE -ne 0) { throw 'Trenton verification failed' }
} finally {
    Pop-Location
}
