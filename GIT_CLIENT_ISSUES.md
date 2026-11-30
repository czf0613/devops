# Git 接入的两个缺口：无头环境 OAuth 与请求体 gzip

状态：**均已修复并部署**（2026-11-30，提交 `83ed567`，网站 release `20261130T071508Z-83ed567-26e9f8`）。
来源：2026-11-30 在构建机（Ubuntu 24.04，无桌面会话）接入本平台 Git 仓库时实测。

- 第 1–7 节：无桌面会话的服务器无法完成 Git OAuth 授权 → 服务端开放 `devops-gcm` 设备码，并发布一键配置脚本。
- 第 8 节：请求体超过 1 KB 的 `clone` / `fetch` 全部失败 → 网关补传 `Content-Encoding` 给 CGI。

修复后新增/修改的入口：

| 位置 | 内容 |
| --- | --- |
| `gateway/nginx.conf` | git location 显式 `fastcgi_param HTTP_CONTENT_ENCODING $http_content_encoding;`；`/setup-git.sh`、`/setup-git.ps1` 精确 location（缺失 404，不回落 SPA） |
| `server/src/devops_server/git_oauth.py` | `/oauth/device/code` 去掉 `devops-cli` 白名单，改由 `CLIENTS` + `validate_scope` 校验；设备码审计按 client 分流 |
| `website/public/setup-git.sh`、`setup-git.ps1` | 随网站发布的一键配置脚本（桌面 / 无头 / `--dry-run`） |
| `website/src/views/GuideView.vue` | 一键命令替代逐行粘贴；手动配置折叠保留；新增无头章节 |
| `website/src/views/OAuthDeviceView.vue` | 设备码页按 `client_name` 显示 Git 客户端，补齐 git scope 文案 |
| `gateway/configure-gcm.sh` | 改为 `setup-git.sh` 的薄封装，避免两份实现漂移 |
| 测试 | `server/tests/test_cli_oauth.py`（GCM 设备码全流程与拒绝路径）、`test_git_setup_scripts.py`、`test_deploy.py`、`verify_git_gateway.py`（多分支 gzip clone） |

## 1. 现象

在没有桌面会话的服务器上，任何 Git 操作都无法完成授权：

```sh
git clone https://devops.kevinc.ltd/git/<owner>/<repo>.git
# Username for 'https://devops.kevinc.ltd':   ← 一直停在交互式提示
```

按 GuideView 的说明配好 GCM 后，错误依次是：

| 配置 | 结果 |
| --- | --- |
| 仅指南里的 `credential.<host>.oauth*` | `fatal: Must specify at least one OAuthAuthenticationModes (Parameter 'modes')` |
| 加 `oauthAuthenticationModes=browser` | 同上——无桌面会话时 Browser 模式被过滤掉，过滤后为空 |
| 加 `oauthAuthenticationModes=devicecode` + `oauthDeviceEndpoint=/oauth/device/code` | `fatal: unauthorized_client` |

## 2. 根因

Git 凭据的唯一合法来源是**浏览器回调授权**，而设备码只服务 CLI 的 API 作用域：

| 位置 | 行为 |
| --- | --- |
| `git_oauth.py` `CLIENTS` | 只注册两个客户端：`devops-gcm`（git:read/git:write）、`devops-cli`（api:read/api:write） |
| `git_oauth.py` `/oauth/device/code` | 原实现硬性要求 `client_id == "devops-cli"`，其余一律 `unauthorized_client` |
| `git_oauth.py` `/oauth/authorize` | 要求 `response_type=code` + PKCE S256 |
| `git_oauth.py` `validate_callback` | 只接受 `http://127.0.0.1:<port>`，无 path/query |
| `git_oauth.py` `basic_token` | Git 只认 HTTP Basic：用户名必须 `oauth2`，密码必须是 64 位 token |
| `git_oauth.py` `mint_token` | `devops-gcm` 的 token 与 grant 同寿（30 天），CLI 只有 1 小时 |
| `main.py` | `/oauth/device/code` 已在机器请求豁免清单里，网关侧无需改动 |

即：**设备码流程在协议层已经完整，只是被客户端白名单挡住**；而 Git 需要的作用域又只挂在被挡住的客户端上。

**补充修正**：客户端配置键是 `oauthAuthModes`（GCM 2.1+ / 3.x 的 git-config 键），`oauthAuthenticationModes` 会被静默忽略。实测之所以仍走到 `unauthorized_client`，是因为键名被忽略后 GCM 默认 `All` 模式、且已配置 `oauthDeviceEndpoint`，DeviceMode 仍然可用——键名错误被服务端拒绝掩盖了。

## 3. 影响

- 构建机、CI、容器等无浏览器环境无法直接 `clone` / `fetch` / `push`。
- 修复前只能人工在别的机器点一次授权，再把 token 手工装到目标机。

## 4. 已实施：为 `devops-gcm` 开放设备码

### 4.1 服务端

1. `/oauth/device/code` 去掉 `devops-cli` 硬限制：`validate_client` 保证客户端已注册，`validate_scope` 按 `CLIENTS[client_id][1]` 判断子集，`devops-gcm` 请求 `git:read git:write` 自然通过；未注册客户端仍 `invalid_client`，越权 scope 仍 `invalid_scope`。
2. Token 寿命**无需改动**：`mint_token` 已按 client 分流，`authenticate_git` 已对 `devops-gcm` 每天节流续期 30 天。设备码换来的授权与浏览器授权完全同寿，并由 `test_gcm_device_flow_issues_git_credentials_with_a_separate_audit_trail` 钉住（`expires_in=2592000`、read/write 均 204、不能再当 API Bearer）。
3. 审计按 client 分流：`device_audit()` 让 `devops-gcm` 写 `git_oauth.approve/created`，`devops-cli` 保持 `cli_oauth.*`。

### 4.2 前端

`OAuthDeviceView.vue` 按 `request.client_name` 显示「DevOps CLI」或「Git 客户端」，并复用 consent 页的 `git:read` / `git:write` 文案。`test/oauth-device.test.ts` 覆盖 GCM 文案。

### 4.3 客户端配置（一键脚本）

网站根目录发布 `setup-git.sh` / `setup-git.ps1`。用户命令：

```sh
curl -fsSL https://devops.kevinc.ltd/setup-git.sh | sh -s https://devops.kevinc.ltd
```

```powershell
$env:DEVOPS_HOST='https://devops.kevinc.ltd'; irm https://devops.kevinc.ltd/setup-git.ps1 -UseBasicParsing | iex
```

脚本无桌面（Linux 无 `DISPLAY`、非 WSL）时自动写：

```sh
git config --global credential.<origin>.oauthDeviceEndpoint /oauth/device/code
git config --global credential.<origin>.oauthAuthModes devicecode
git config --global credential.credentialStore plaintext
```

桌面模式写 `oauthAuthModes browser` 且不写 device 端点；`--desktop` 只写 OAuth 参数（GitHub Desktop 自带 GCM），`--dry-run` 只打印命令。凭据明文文件权限 0600，可用 `GCM_CREDENTIAL_STORE` 覆盖。

### 4.4 验收

- 无头机上仅凭设备码完成首次授权，之后 `GIT_TERMINAL_PROMPT=0 git ls-remote <repo>` 成功；
- 授权页展示的权限与实际 `scope` 一致；
- 未审批、拒绝、过期都不产生可用 grant；
- 浏览器回调授权与既有测试不回归。

上述服务端 / 前端部分已由本地测试覆盖；真实无头机 + GCM 的端到端操作仍需在部署后人工执行一次（首次授权必须能显示设备码）。

## 5. 旧临时绕过（已不需要，保留备查）

不改服务端时曾用「别处人工授权 + 安装 token」绕过：生成 PKCE → 浏览器完成 `/oauth/authorize` → 换 64 位 token → 目标机写 0600 凭据文件并把 helper 设为 `store`（不要同时保留 GCM 全路径 helper，它失败会终止凭据链）。现在无头机应直接用 `--headless`。

## 6. 不建议的方向

- **新增 PAT 或兼容密码**：违反 `AGENTS.md` 中「不新增 Cookie / 兼容密码的 Git 回退」的边界。
- **放宽 loopback 校验**：会削弱 PKCE 与回调地址的绑定，与「严格 loopback」的设计相悖。
- **改成 `fastcgi_pass_request_headers on`**：会把客户端可伪造的 `HTTP_REMOTE_USER` 等变量带进 CGI，破坏鉴权边界。

## 7. 涉及文件

| 文件 | 说明 |
| --- | --- |
| `server/src/devops_server/git_oauth.py` | 设备码客户端白名单、审计分流 |
| `server/tests/test_git_oauth.py`、`test_cli_oauth.py` | 授权与设备码测试 |
| `website/public/setup-git.sh`、`setup-git.ps1` | 客户端一键配置脚本 |
| `website/src/views/GuideView.vue`、`OAuthDeviceView.vue` | 接入说明与设备码权限文案 |
| `gateway/nginx.conf`、`gateway/configure-gcm.sh` | CGI 请求头转发、脚本入口封装 |

## 8. 附带发现（更严重）：请求体超过 1 KB 的 fetch / clone 全部失败

### 8.1 现象

多分支仓库无法正常克隆：

```sh
git clone https://devops.kevinc.ltd/git/<owner>/<repo>.git
# fatal: expected 'packfile'
```

### 8.2 实测矩阵

| 操作 | 结果 |
| --- | --- |
| `git clone`（仓库 27 个分支） | 失败 `expected 'packfile'` |
| `git clone --depth 1 --single-branch` | 成功 |
| `git clone --filter=blob:none` | 服务端不支持 filter（警告）后仍失败 |
| `git fetch origin`（默认通配 refspec） | 失败 `expected 'packfile'` |
| `git fetch origin <2 个分支>` | 成功 |
| `git fetch origin <3 个分支>` | 成功 |
| `git fetch origin <5 个分支>` | 失败 `expected 'packfile'` |
| `git -c protocol.version=0 clone` | 失败 `the remote end hung up unexpectedly` |
| 逐个分支单独 `fetch`（12 个，共 15 MB） | 全部成功 |

### 8.3 根因

1. Git 客户端对 upload-pack 请求体做按需 gzip：`remote-curl.c` 中 `else if (use_gzip && 1024 < rpc->len)`；`gzip_request` 只在 fetch 的两个路径（`fetch_git` / `stateless_connect`）置 1，push 不压缩，所以 push 不受影响。
2. `git http-backend` 只在 CGI 环境存在 `HTTP_CONTENT_ENCODING=gzip` 时解压（`http-backend.c` 的 `run_service`）。
3. `nginx.conf` 的 git location 设置了 `fastcgi_pass_request_headers off;`，`Content-Encoding` 没有传给 CGI，http-backend 把 gzip 字节当 pkt-line 解析。

实测证据：失败请求的 trace 里有 `=> Send header: Content-Encoding: gzip`，响应体是 pkt-line 的 ref 列表而不是 `PACK`；≤3 个 ref 的请求不带 gzip，同一接口立即恢复正常。

**补充修正**：`GIT_PROTOCOL` 并不是缺失项。`nginx.conf` 早已显式 `fastcgi_param GIT_PROTOCOL $http_git_protocol;`，http-backend 的 `setenv(..., 0)` 不会覆盖它，子进程直接继承，protocol v2 一直生效——这也解释了为什么 `protocol.version=0` 会换一种报错。真正缺的只有 `HTTP_CONTENT_ENCODING`，不需要再传 `HTTP_GIT_PROTOCOL`。

### 8.4 修复

在 `gateway/nginx.conf` 的 git location 内、`CONTENT_LENGTH` 之后补一行，保持 `fastcgi_pass_request_headers off`：

```nginx
fastcgi_param HTTP_CONTENT_ENCODING $http_content_encoding;
```

头不存在时值为空，http-backend 视为未压缩，不影响小请求。

### 8.5 验收

- 多分支仓库（请求体必然 > 1 KB）`git clone` 成功；
- 5 个以上分支的 `git fetch origin` 成功；
- gzip / 非 gzip 两条请求路径都有测试覆盖：`verify_git_gateway.py` 新增 24 个长名分支的全量 clone 断言，原有单分支 clone 覆盖非 gzip 路径；
- 现有鉴权、推送保护、LFS 流程不回归（`verify_git_gateway.py` 全量）。
