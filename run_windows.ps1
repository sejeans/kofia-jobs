# 집 PC(Windows) 작업 스케줄러가 부르는 스크립트. run.sh 와 같은 일을 한다.
# 수집 후 data/ 가 바뀌었으면 GitHub 에 올린다. git push 는 이 PC 의 gh 로그인을 쓴다.
$ErrorActionPreference = 'Continue'
# python 은 UTF-8 로 출력한다. 이걸 안 맞추면 로그의 한글이 CP949 로 읽혀 깨진다.
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8
Set-Location $PSScriptRoot
New-Item -ItemType Directory -Force logs | Out-Null
$log = Join-Path $PSScriptRoot ("logs\{0:yyyy-MM}.log" -f (Get-Date))

function Write-Log([string]$msg) {
    Add-Content -Path $log -Value $msg -Encoding utf8
}

$py  = 'C:\Users\kingm\.local\bin\python.exe'
$git = 'C:\Program Files\Git\cmd\git.exe'

Write-Log ("===== {0:yyyy-MM-dd HH:mm:ss} =====" -f (Get-Date))
& $git pull -q --rebase origin main *>> $log
if ($LASTEXITCODE -ne 0) { Write-Log '[주의] git pull 실패, 그대로 진행' }

& $py -I crawl.py *>> $log
$rc = $LASTEXITCODE

if (& $git status --porcelain data/) {
    & $git add data/
    & $git -c user.name=kofia-jobs-bot -c user.email=kofia-jobs-bot@users.noreply.github.com `
        commit -q -m ("data: {0:yyyy-MM-dd HH:mm} 수집 (home-pc)" -f (Get-Date)) *>> $log
    & $git push -q origin main *>> $log
    if ($LASTEXITCODE -eq 0) { Write-Log 'push 완료' } else { Write-Log '[실패] git push' }
} else {
    Write-Log '변경 없음'
}
exit $rc
