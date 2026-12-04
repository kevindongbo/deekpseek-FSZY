# 把本机运行副本同步进仓库镜像（不含密钥）
#
# 用法（在仓库根目录）：
#   pwsh -File tools\sync-from-local.ps1
#   pwsh -File tools\sync-from-local.ps1 -Commit "sync: attendance ui"
#
# 约定：
#   - 本机 D:\deepseek工作\<project> 是运行副本，本仓库是镜像
#   - 只新增/覆盖，不删除仓库里的文档（robocopy /E 不带 /PURGE）
#   - .env / .env.* / *.log / .state.json / node_modules / .venv 永不复制

param(
  [string]$SourceRoot = 'D:\deepseek工作',
  [string]$Commit = ''
)

$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot

$projects = @(
  @{ Name = 'attendance-board';     ExcludeDirs = @('node_modules', '.git');                 ExcludeFiles = @('.env', '.env.*', '*.log', '.state.json') },
  @{ Name = 'feishu-tasks';         ExcludeDirs = @('node_modules', '.git');                 ExcludeFiles = @('.env', '.env.*', '*.log', '.state.json') },
  @{ Name = 'task-stats';           ExcludeDirs = @('node_modules', '.git', '__pycache__');  ExcludeFiles = @('.env', '.env.*', '*.log', '.state.json') },
  @{ Name = 'feishu-deepseek-bot';  ExcludeDirs = @('.venv', '__pycache__', '.pytest_cache', 'logs'); ExcludeFiles = @('.env', '.env.*', '*.log', '.state.json') }
)

foreach ($project in $projects) {
  $source = Join-Path $SourceRoot $project.Name
  $target = Join-Path $repo $project.Name
  if (-not (Test-Path $source)) {
    Write-Host "skip $($project.Name) (missing $source)" -ForegroundColor DarkYellow
    continue
  }
  New-Item -ItemType Directory -Force -Path $target | Out-Null
  $roboArgs = @($source, $target, '/E', '/NFL', '/NDL', '/NJH', '/NJS', '/NP')
  if ($project.ExcludeDirs.Count) { $roboArgs += '/XD'; $roboArgs += $project.ExcludeDirs }
  if ($project.ExcludeFiles.Count) { $roboArgs += '/XF'; $roboArgs += $project.ExcludeFiles }
  & robocopy @roboArgs | Out-Null
  if ($LASTEXITCODE -ge 8) { throw "robocopy failed for $($project.Name) (exit $LASTEXITCODE)" }
  Write-Host "synced $($project.Name)" -ForegroundColor Green
}

Push-Location $repo
try {
  git status --short
  if ($Commit) {
    git add -A
    git commit -m $Commit
    git push
  }
} finally {
  Pop-Location
}
