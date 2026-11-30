# DevOps Git OAuth setup for Windows PowerShell 5.1+ and PowerShell 7.
#
# Served from the website as /setup-git.ps1 and kept in step with the guide.
# Run it with:
#   irm https://devops.kevinc.ltd/setup-git.ps1 -UseBasicParsing | iex
# It only writes the current user's global Git configuration for this site
# (credential.<site>.*). It never reads, prints or stores tokens and performs
# no network requests.
param(
    [string]$Server,
    [switch]$Desktop,
    [switch]$Headless,
    [switch]$NoHelper,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$defaultHost = 'https://devops.kevinc.ltd'

if ($PSVersionTable.PSVersion.Major -lt 5) {
    throw '需要 PowerShell 5.1 或更高版本。'
}
if ($Desktop -and $Headless) {
    throw '不能同时指定 -Desktop 和 -Headless。'
}
if ($Desktop) {
    # GitHub Desktop calls its own bundled GCM; leave the helper alone unless asked.
    $NoHelper = $true
}

$site = if ($Server) { $Server } elseif ($env:DEVOPS_HOST) { $env:DEVOPS_HOST } else { $defaultHost }
$site = $site.Trim().TrimEnd('/')
try {
    $uri = [Uri]$site
}
catch {
    throw "站点地址无法解析: $site"
}
if ($uri.Scheme -notin @('http', 'https') -or $uri.AbsolutePath -ne '/' -or
    $uri.Query -or $uri.Fragment -or $uri.UserInfo) {
    throw "站点地址只能是协议 + 主机名（可带端口）: $site"
}
$origin = "$($uri.Scheme)://$($uri.Authority)"

if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    throw '未找到 git，请先安装 Git for Windows 或 GitHub Desktop。'
}

try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Write-Warning '当前终端以管理员运行，配置会写入该管理员账号；建议在普通用户终端中执行。'
    }
}
catch {
    # Role checks are advisory only.
}

$mode = if ($Headless) { 'headless' } else { 'desktop' }

$gcm = $env:GCM_PATH
if ($gcm -and -not (Test-Path -LiteralPath $gcm)) {
    throw "GCM_PATH 指向的文件不存在: $gcm"
}
if (-not $gcm) {
    $found = Get-Command git-credential-manager -ErrorAction SilentlyContinue
    if ($found) { $gcm = $found.Source }
}
if (-not $gcm) {
    $found = Get-Command git-credential-manager-core -ErrorAction SilentlyContinue
    if ($found) { $gcm = $found.Source }
}

$helper = $null
if ($gcm -and -not $NoHelper) {
    $normalized = $gcm -replace '\\', '/'
    $helper = if ($normalized -match '\s') { '!"' + $normalized + '"' } else { $normalized }
}

function Invoke-GitConfig {
    if ($DryRun) {
        Write-Host ('git ' + ($args -join ' '))
        return
    }
    & git @args
    if ($LASTEXITCODE -ne 0) {
        throw ('git ' + ($args -join ' ') + ' 失败')
    }
}

$prefix = "credential.$origin"

Invoke-GitConfig config --global "${prefix}.provider" generic
Invoke-GitConfig config --global "${prefix}.oauthClientId" devops-gcm
Invoke-GitConfig config --global "${prefix}.oauthAuthorizeEndpoint" /oauth/authorize
Invoke-GitConfig config --global "${prefix}.oauthTokenEndpoint" /oauth/token
Invoke-GitConfig config --global "${prefix}.oauthRedirectUri" http://127.0.0.1
Invoke-GitConfig config --global "${prefix}.oauthScopes" 'git:read git:write'
Invoke-GitConfig config --global "${prefix}.oauthDefaultUserName" oauth2
Invoke-GitConfig config --global "${prefix}.oauthUseClientAuthHeader" 'false'

if ($helper) {
    # Reset inherited helpers for this host only; rerunning does not duplicate.
    if ($DryRun) {
        Write-Host "git config --global --unset-all ${prefix}.helper"
    }
    else {
        # A missing key exits non-zero on first run; that is expected and the
        # next Invoke-GitConfig re-reads $LASTEXITCODE from its own call.
        & git config --global --unset-all "${prefix}.helper" 2>$null
    }
    Invoke-GitConfig config --global --add "${prefix}.helper" $helper
}

if ($mode -eq 'headless') {
    Invoke-GitConfig config --global "${prefix}.oauthDeviceEndpoint" /oauth/device/code
    Invoke-GitConfig config --global "${prefix}.oauthAuthModes" devicecode
}
else {
    Invoke-GitConfig config --global "${prefix}.oauthAuthModes" browser
}

if (-not $gcm) {
    Write-Warning '未找到 Git Credential Manager（GCM），credential helper 保持原样。'
    Write-Warning 'Git for Windows 2.29+ 自带 manager；GitHub Desktop 使用自带 GCM，Desktop 内克隆不受影响。'
}
elseif ($NoHelper) {
    Write-Warning "已跳过 credential helper（-Desktop / -NoHelper）：$gcm"
}

if ($DryRun) {
    Write-Host ''
    Write-Host '--dry-run：以上命令未执行。'
    return
}

$modeLabel = if ($mode -eq 'headless') { '无桌面会话（设备码）' } else { '桌面（浏览器回调）' }
$gcmLabel = if ($gcm) { $gcm } else { '未找到' }
$storeLabel = 'GCM 默认（Windows 凭据管理器）'

Write-Host ''
Write-Host 'DevOps Git 配置完成：'
Write-Host "  站点    $origin"
Write-Host "  模式    $modeLabel"
Write-Host "  GCM     $gcmLabel"
Write-Host "  凭据    $storeLabel"
Write-Host ''
Write-Host "下一步：git clone $origin/git/<owner>/<repo>.git"
if ($mode -eq 'headless') {
    Write-Host "首次克隆会在终端显示设备码，用另一台设备打开 $origin/oauth/device 确认。"
}
else {
    Write-Host '第一次拉取或推送会打开浏览器；GitHub Desktop 还需在 Advanced 中勾选 Use Git Credential Manager。'
}
