#!/bin/sh
# DevOps Git OAuth setup for macOS, Linux, WSL and Git Bash.
#
# Served from the website as /setup-git.sh and kept in step with the guide.
# It only writes the current user's global Git configuration for this site
# (credential.<site>.*) plus credential.credentialStore in headless mode. It
# never reads, prints or stores tokens and performs no network requests.
set -eu

DEFAULT_HOST=https://devops.kevinc.ltd
BUNDLED_GCM='/Applications/GitHub Desktop.app/Contents/Resources/app/git/libexec/git-core/git-credential-manager'

usage() {
    cat <<'EOF'
用法: setup-git.sh [站点地址] [选项]

  站点地址       默认 https://devops.kevinc.ltd，也可用环境变量 DEVOPS_HOST
  --desktop      桌面模式：浏览器回调授权，且不改动 credential helper
  --headless     无桌面模式：设备码授权 + 明文凭据文件
  --helper       同时为本站域名配置命令行 Git 的 GCM helper
  --no-helper    只写 OAuth 参数，不改动 credential helper
  --dry-run      只打印 git config 命令，不修改任何配置
  -h, --help     显示本帮助

脚本只修改当前用户全局 Git 配置中本站域名的配置；无头模式额外设置
credential.credentialStore。不会读取、输出或保存 Token。
EOF
}

warn() { printf '警告: %s\n' "$*" >&2; }
fail() { printf '错误: %s\n' "$*" >&2; exit 1; }

host=${DEVOPS_HOST:-$DEFAULT_HOST}
mode=auto
skip_helper=false
dry_run=false

while [ "$#" -gt 0 ]; do
    case $1 in
        --host)
            [ "$#" -ge 2 ] || fail '--host 缺少站点地址'
            host=$2
            shift
            ;;
        --host=*) host=${1#*=} ;;
        --desktop)
            mode=desktop
            skip_helper=true
            ;;
        --headless) mode=headless ;;
        --helper) skip_helper=false ;;
        --no-helper) skip_helper=true ;;
        --dry-run) dry_run=true ;;
        -h|--help)
            usage
            exit 0
            ;;
        http://*|https://*) host=$1 ;;
        *.*|*:*|localhost*)
            fail "站点地址必须以 http:// 或 https:// 开头: $1"
            ;;
        *) fail "未知参数: $1（--help 查看用法）" ;;
    esac
    shift
done

# Accept only an origin: scheme + host, optional port, no path/query/userinfo.
host=${host%/}
case $host in
    http://*|https://*) ;;
    *) fail "站点地址必须以 http:// 或 https:// 开头: $host" ;;
esac
case ${host#*://} in
    ''|*/*|*' '*|*@*|*'?'*|*'#'*) fail "站点地址只能是协议 + 主机名（可带端口）: $host" ;;
esac

command -v git >/dev/null 2>&1 || fail '未找到 git，请先安装 Git。'

if [ "$(id -u)" = 0 ] && [ "${DEVOPS_ALLOW_ROOT:-}" != 1 ]; then
    fail '当前是 root 用户，配置会写入 root。确需如此请设置 DEVOPS_ALLOW_ROOT=1 后重试。'
fi

detect_mode() {
    kernel=$(uname -s 2>/dev/null || printf unknown)
    case $kernel in
        Darwin) printf 'desktop\n' ;;
        Linux)
            release=$(uname -r 2>/dev/null || printf '')
            case $release in
                *icrosoft*|*WSL*) printf 'desktop\n' ;;
                *)
                    if [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ] ||
                        [ -n "${DBUS_SESSION_BUS_ADDRESS:-}" ]; then
                        printf 'desktop\n'
                    else
                        printf 'headless\n'
                    fi
                    ;;
            esac
            ;;
        *) printf 'desktop\n' ;;
    esac
}

if [ "$mode" = auto ]; then
    mode=$(detect_mode)
fi

gcm=''
if [ -n "${GCM_PATH:-}" ]; then
    [ -x "$GCM_PATH" ] || fail "GCM_PATH 指向的文件不可执行: $GCM_PATH"
    gcm=$GCM_PATH
fi
if [ -z "$gcm" ]; then
    for candidate in git-credential-manager git-credential-manager.exe git-credential-manager-core; do
        if command -v "$candidate" >/dev/null 2>&1; then
            gcm=$(command -v "$candidate")
            break
        fi
    done
fi
if [ -z "$gcm" ] && [ -x "$BUNDLED_GCM" ]; then
    gcm=$BUNDLED_GCM
fi

apply() {
    if [ "$dry_run" = true ]; then
        printf 'git'
        for value in "$@"; do
            if [ -z "$value" ]; then
                printf " ''"
            else
                printf ' %s' "$value"
            fi
        done
        printf '\n'
    else
        git "$@"
    fi
}

prefix="credential.$host"

# Git for Windows resolves `manager` through its own search path, which is more
# robust than pinning a mingw path; every other platform needs the executable.
helper=''
if [ -n "$gcm" ] && [ "$skip_helper" = false ]; then
    case $(uname -s 2>/dev/null || printf unknown) in
        MINGW*|MSYS*|CYGWIN*)
            if [ -z "${GCM_PATH:-}" ]; then
                helper=manager
            else
                helper=$gcm
            fi
            ;;
        *) helper=$gcm ;;
    esac
    case $helper in
        *' '*) helper="!\"$helper\"" ;;
    esac
fi

apply config --global "$prefix.provider" generic
apply config --global "$prefix.oauthClientId" devops-gcm
apply config --global "$prefix.oauthAuthorizeEndpoint" /oauth/authorize
apply config --global "$prefix.oauthTokenEndpoint" /oauth/token
apply config --global "$prefix.oauthRedirectUri" http://127.0.0.1
apply config --global "$prefix.oauthScopes" 'git:read git:write'
apply config --global "$prefix.oauthDefaultUserName" oauth2
apply config --global "$prefix.oauthUseClientAuthHeader" false

if [ -n "$helper" ]; then
    # Reset inherited helpers for this host only; rerunning does not duplicate.
    apply config --global --replace-all "$prefix.helper" ''
    apply config --global --add "$prefix.helper" "$helper"
fi

plaintext=false
if [ "$mode" = headless ]; then
    apply config --global "$prefix.oauthDeviceEndpoint" /oauth/device/code
    apply config --global "$prefix.oauthAuthModes" devicecode
    if [ -z "${GCM_CREDENTIAL_STORE:-}" ]; then
        apply config --global credential.credentialStore plaintext
        plaintext=true
    fi
else
    apply config --global "$prefix.oauthAuthModes" browser
fi

if [ -z "$gcm" ]; then
    warn '未找到 Git Credential Manager（GCM），credential helper 保持原样。'
    warn '  macOS: brew install --cask git-credential-manager'
    warn '  Linux: 用发行版包安装 git-credential-manager'
    warn '  Windows: Git for Windows 2.29+ 自带 manager，请在 Git Bash 中重试'
    warn 'GitHub Desktop 使用自带 GCM，Desktop 内克隆不受影响。'
elif [ "$skip_helper" = true ]; then
    printf '提示: 已跳过 credential helper（--desktop / --no-helper）。\n'
fi

# git 认证成功后会 credential approve 给链上每个 helper，所以"只加一条本站 helper"
# 挡不住系统 helper：macOS 自带 Git 默认 credential.helper=osxkeychain，它把 token
# 写成钥匙串的 internet password 条目（按 host + port + protocol 索引），而 Docker
# 的 credsStore 读的正是同一个槽位——一次 Git 授权就可能顶掉 docker login。
# 空值条目会把已累积的 helper 列表重置为空，所以必须按顺序模拟整条链，才能看出
# osxkeychain 是否仍然生效（只写 credential.<host>.helper=store 是不够的）。
effective_helpers=''
while IFS= read -r entry; do
    if [ -z "$entry" ]; then
        effective_helpers=''
    else
        effective_helpers="$effective_helpers $entry"
    fi
done <<EOF
$(
    git config --get-all credential.helper 2>/dev/null || true
    git config --get-all "$prefix.helper" 2>/dev/null || true
)
EOF
case $effective_helpers in
    *osxkeychain*)
        warn '本站的 helper 链里仍有 macOS 自带的 osxkeychain。'
        warn 'git 会把凭据交给链上每个 helper，而该钥匙串条目与 Docker 的 credsStore'
        warn '共用同一个槽位，每次 Git 授权都可能顶掉 docker login。'
        warn '改用 GCM: 装好后重跑本脚本并加 --helper'
        warn '或改用明文文件（必须先重置继承项，只加 store 不够）:'
        warn "  git config --global --replace-all $prefix.helper ''"
        warn "  git config --global --add $prefix.helper store"
        ;;
esac

if [ "$dry_run" = true ]; then
    printf '\n--dry-run：以上命令未执行。\n'
    exit 0
fi

if [ "$mode" = headless ]; then
    mode_label='无桌面会话（设备码）'
else
    mode_label='桌面（浏览器回调）'
fi
if [ -n "$gcm" ]; then
    gcm_label=$gcm
else
    gcm_label='未找到'
fi
if [ "$plaintext" = true ]; then
    store_label='明文文件（权限 0600）'
elif [ -n "$helper" ]; then
    store_label='GCM 默认（系统凭据库）'
else
    store_label='未改动（沿用现有 helper）'
fi

printf '\nDevOps Git 配置完成：\n'
printf '  站点    %s\n' "$host"
printf '  模式    %s\n' "$mode_label"
printf '  GCM     %s\n' "$gcm_label"
printf '  凭据    %s\n' "$store_label"
printf '\n下一步：git clone %s/git/<owner>/<repo>.git\n' "$host"
if [ "$mode" = headless ]; then
    printf '首次克隆会在终端显示设备码，用另一台设备打开 %s/oauth/device 确认。\n' "$host"
else
    printf '第一次拉取或推送会打开浏览器；GitHub Desktop 还需在 Advanced 中勾选 Use Git Credential Manager。\n'
fi
