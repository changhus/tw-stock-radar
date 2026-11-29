$ErrorActionPreference = "Continue"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

function Refresh-Path {
    $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                [System.Environment]::GetEnvironmentVariable("Path", "User")
}

Write-Host "=== 台股 AI 雷達：一鍵上傳與同步至 GitHub ===" -ForegroundColor Cyan

# 1. 檢查並自動安裝 Git 與 GitHub CLI (gh)
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "[1/6] 未偵測到 Git，正在透過 winget 自動安裝..." -ForegroundColor Yellow
    winget install --id Git.Git -e --source winget --accept-package-agreements --accept-source-agreements
    Refresh-Path
}
if (-not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Write-Host "[1/6] 未偵測到 GitHub CLI (gh)，正在透過 winget 自動安裝..." -ForegroundColor Yellow
    winget install --id GitHub.cli -e --source winget --accept-package-agreements --accept-source-agreements
    Refresh-Path
}

if (-not (Get-Command git -ErrorAction SilentlyContinue) -or -not (Get-Command gh -ErrorAction SilentlyContinue)) {
    Write-Host "❌ 剛安裝完 Git/gh，請關閉此視窗後「重新雙擊 deploy_to_github.bat」即可繼續！" -ForegroundColor Red
    exit 1
}

# 2. SpaceX 驗證閘門：上傳前必過 pytest
Write-Host "[2/6] 執行 SpaceX 自動化測試閘門 (pytest)..." -ForegroundColor Cyan
pytest -q
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ 測試未通過，已中止上傳以保護雲端排程。" -ForegroundColor Red
    exit 1
}

# 3. 檢查 GitHub 登入狀態
Write-Host "[3/6] 檢查 GitHub 登入狀態..." -ForegroundColor Cyan
& gh auth status 2>&1 | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Host "請在接下來的提示中按 Enter 開啟瀏覽器，輸入 8 碼驗證碼完成 GitHub 登入：" -ForegroundColor Yellow
    & gh auth login --web --git-protocol https
    if ($LASTEXITCODE -ne 0) {
        Write-Host "❌ GitHub 登入未完成。" -ForegroundColor Red
        exit 1
    }
}

$GhUser = (& gh api user --jq ".login").Trim()
if ($LASTEXITCODE -ne 0 -or -not $GhUser) {
    Write-Host "❌ 無法取得 GitHub 使用者名稱，請確認登入狀態。" -ForegroundColor Red
    exit 1
}
$RepoName = "tw-stock-radar"
$FullRepo = "$GhUser/$RepoName"
Write-Host "已登入 GitHub 帳號：$GhUser ｜ 目標儲存庫：$FullRepo" -ForegroundColor Green

# 4. 初始化 Git 並建立/推送 Repo
Write-Host "[4/6] 打包並推送程式碼（.env 已自動排除，不會上傳金鑰）..." -ForegroundColor Cyan
if (-not (Test-Path ".git")) {
    git init -b main
}
$gitName = git config user.name
if (-not $gitName) { git config user.name $GhUser }
$gitEmail = git config user.email
if (-not $gitEmail) { git config user.email "$GhUser@users.noreply.github.com" }

git add .
$pending = git status --porcelain
if ($pending) {
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm"
    git commit -m "chore: sync tw-stock-radar ($ts)"
}

$hasOrigin = (& git remote) -contains "origin"
if (-not $hasOrigin) {
    & gh repo view $FullRepo 2>&1 | Out-Null
    if ($LASTEXITCODE -eq 0) {
        & git remote add origin "https://github.com/$FullRepo.git"
        & git push -u origin main
    } else {
        & gh repo create $RepoName --public --source=. --remote=origin --push
    }
} else {
    & git push -u origin main
}
if ($LASTEXITCODE -ne 0) {
    Write-Host "❌ 推送至 GitHub 失敗，請將上方訊息貼給 Antigravity 排查。" -ForegroundColor Red
    exit 1
}

# 5. 自動將 .env 內的密鑰寫入 GitHub Secrets
Write-Host "[5/6] 同步本機 .env 密鑰至 GitHub Actions Secrets..." -ForegroundColor Cyan
if (Test-Path ".env") {
    Get-Content ".env" -Encoding UTF8 | ForEach-Object {
        $line = $_.Trim()
        if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
            $parts = $line.Split("=", 2)
            $k = $parts[0].Trim()
            $v = $parts[1].Trim().Trim('"').Trim("'")
            if ($k -in @("GROQ_API_KEY", "GEMINI_API_KEY", "RADAR_NOTIFY_URLS") -and $v) {
                & gh secret set $k --body $v --repo $FullRepo
                Write-Host "  ✅ 已設定 GitHub Secret: $k" -ForegroundColor Green
            }
        }
    }
}

# 6. 開啟 GitHub Pages (GitHub Actions 來源) 並觸發首次雲端測試
Write-Host "[6/6] 開啟 GitHub Pages 並觸發雲端排程實測..." -ForegroundColor Cyan
& gh api -X POST "repos/$FullRepo/pages" -f build_type=workflow 2>&1 | Out-Null
& gh api -X PUT "repos/$FullRepo/pages" -f build_type=workflow 2>&1 | Out-Null

& gh workflow run "daily_radar.yml" --repo $FullRepo -f use_ai=true -f run_label="雲端首次實測"
Write-Host ""
Write-Host "🎉 全部完成！" -ForegroundColor Green
Write-Host "  • GitHub 專案頁 ：https://github.com/$FullRepo" -ForegroundColor White
Write-Host "  • Actions 進度頁：https://github.com/$FullRepo/actions" -ForegroundColor White
Write-Host "  • 手機圖表日報網：https://$GhUser.github.io/$RepoName/" -ForegroundColor White
Write-Host "  （約 2~3 分鐘後，你的 Discord 就會收到第一封由雲端自動發出的台股 AI 雷達推播！）" -ForegroundColor Yellow
