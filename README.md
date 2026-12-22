# ikuuu 自动签到

## 原理

核心签到使用 Cookie 直接向 `https://ikuuu.top/user/checkin` 发送 POST 请求完成，无需浏览器
（域名会不定期更换，可用 `IKUUU_BASE_URL` 覆盖）。

Cookie 可通过**半自动刷新工具**获取：脚本打开浏览器、自动填表，你手动过人机验证，登录后自动提取 Cookie。配置好 GitHub Token 后，刷新的 Cookie 会**自动回写到 GitHub Actions Secret**，CI 端无需手动更新。

Cookie 失效时还支持**自动续期**：`auto_login.py` 用 Playwright 打开登录页，自动解出极验
（九宫格 CLIP 视觉模型；图标 / 文字点选 RapidOCR + 形状匹配）并登录拿新 Cookie，本机与 GitHub Actions 共用。
自动登录属于**与站点风控对抗**，违反 ikuuu 服务条款，存在封号风险；仅用于账号所有者维护自己的签到。

## 使用方式

### 方式一：半自动 Cookie 刷新 + 签到（推荐）

1. **安装依赖**（含 Playwright 浏览器）：
```bash
pip install -r requirements.txt
playwright install chromium
```

2. **配置账户**：在 `config.json` 中填入邮箱和密码：
```json
{
  "email": "your@email.com",
  "password": "your_password",
  "cookie": ""
}
```

3. **刷新 Cookie**（打开浏览器，手动过人机验证）：
```bash
python refresh_cookie.py
```

4. **运行签到**：
```bash
python checkin.py
```

### 方式二：纯手动获取 Cookie

1. **获取 Cookie**：在浏览器登录 ikuuu（默认 `ikuuu.top`），打开开发者工具（F12）→ Application → Cookies → `ikuuu.top`，复制所有 Cookie 拼成字符串（格式：`key1=value1; key2=value2`）

2. **配置 Cookie**：在 `config.json` 中填入 Cookie：
```json
{
  "cookie": "email=xxx; session=xxx; ..."
}
```

3. **安装依赖**：
```bash
pip install -r requirements.txt
```

4. **运行签到**：
```bash
python checkin.py
```

### 方式三：GitHub Actions 自动签到（推荐，支持 Cookie 自动续期）

1. **Fork 或推送**本仓库到 GitHub

2. **设置 Secrets**（Settings → Secrets and variables → Actions）：

   | Secret | 必需 | 说明 |
   |--------|------|------|
   | `IKUUU_COOKIE` | 首次可空 | 浏览器登录后的完整 Cookie |
   | `IKUUU_EMAIL` | 自动登录推荐 | 账号邮箱 |
   | `IKUUU_PASSWORD` | 自动登录推荐 | 账号密码（与邮箱同时配置才启用自动登录） |
   | `IKUUU_MAIL_AUTHCODE` | 可选 | 邮箱 IMAP 授权码；站点要求邮箱验证码时必需（见下方说明） |
   | `GH_PAT` | 可选（推荐） | Fine-grained PAT，本仓库 `Secrets: Read and write`；用于把新 Cookie 回写 `IKUUU_COOKIE` |

   Variables（可选）：`IKUUU_BASE_URL`（域名变更时覆盖，默认 `https://ikuuu.top`）、`IKUUU_MAIL_HOST`（IMAP 服务器）。

3. **启用 Actions**：仓库的 Actions 标签页 → 启用

4. 之后每天北京时间 06:00 自动签到

> **配了 `IKUUU_EMAIL` + `IKUUU_PASSWORD` 后**：Cookie 失效时 Actions 会自动登录（Playwright + Chromium），
> 解出极验拿到新 Cookie 并继续签到。极验题型随机：九宫格交给 CLIP 模型（约 85MB，首次运行下载，之后命中 Actions 缓存），
> 图标 / 文字点选交给 `gt4_word.py`（RapidOCR + 形状匹配）；单题没解对会在同一页面点「刷新验证」换题继续
> （每轮登录最多 6 题），仍失败则换全新会话重试（最多 12 次）。
>
> **`IKUUU_MAIL_AUTHCODE`（可选）**：iKuuu 自 2026-09 起，来自陌生 IP 的登录可能要求向账号邮箱发送
> **8 位验证码**。若触发而未配置授权码，日志会明确提示 `请配置 IKUUU_MAIL_AUTHCODE`。配置后脚本用 IMAP
> 自动读取并回填：需在邮箱设置里开启 IMAP 并生成**授权码**（QQ / 163 / 126 叫「授权码」，Gmail 叫「应用专用密码」，
> **不是**邮箱登录密码）。收信邮箱默认与 `IKUUU_EMAIL` 相同，不同时再配 `IKUUU_MAIL_USER`（Secret）；
> 常见邮箱自动识别 IMAP 服务器，识别不到用仓库 Variable `IKUUU_MAIL_HOST` 指定。
> 2026-12-22 实测 Actions 登录未触发该步骤，可先不配。
>
> **`GH_PAT`（可选，推荐）**：Actions 内置的 `github.token` 无权调用 Secrets API，回写必报 403。
> 不配 `GH_PAT` 时自动登录照常可用，但新 Cookie 只对当次运行有效，次日需重新自动登录（约 1–2 分钟）；
> 配了 `GH_PAT` 才会把新 Cookie 写回 `IKUUU_COOKIE`，次日直接纯 Cookie 签到。
>
> 只配 `IKUUU_COOKIE` 时：行为与以前一致——纯 Cookie 签到，过期后在 Actions 里报失败。

### 方式四：半自动刷新 + 自动回写 Secret（最省心）

把"手动复制 Cookie 到 GitHub 配置页"那一步也省掉：本地刷新 Cookie 后，脚本自动调 GitHub API 把新 Cookie 写入 `IKUUU_COOKIE` Secret，CI 端下次签到自动生效。

**一次性配置：**

1. **创建 GitHub Token**：
   - Classic PAT：勾选 `repo` scope
   - 或 Fine-grained PAT：对本仓库授予 `Actions` (Read and write) 权限
   - 在 https://github.com/settings/tokens 创建

2. **设置环境变量**（不要写进 config.json 明文）：
```bash
# Windows CMD
set GH_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxx

# PowerShell
$env:GH_TOKEN = "ghp_xxxxxxxxxxxxxxxxxxxx"

# Linux/macOS
export GH_TOKEN=ghp_xxxxxxxxxxxxxxxxxxxx
```

3. **配置 config.json**（仓库可由 git remote 自动推断，owner/repo 可省略）：
```json
{
  "email": "your@email.com",
  "github": {
    "owner": "viceren",
    "repo": "ikuuu-auto-checkin",
    "token_env": "GH_TOKEN",
    "auto_sync": false,
    "secret_name": "IKUUU_COOKIE"
  }
}
```

> **安全建议**：密码**不要**写进 `config.json`（明文落盘）。改为设置环境变量：
> ```bash
> # Windows CMD
> set IKUUU_PASSWORD=your_password
>
> # PowerShell
> $env:IKUUU_PASSWORD = "your_password"
>
> # Linux/macOS
> export IKUUU_PASSWORD=your_password
> ```
> 或者干脆不配密码——脚本会只填邮箱，密码由你在浏览器里手输。

4. **先自检**（不启动浏览器、不消耗登录，验证 token 与权限是否真的就绪）：
```bash
python sync_secret.py --check
```
```
========================================================
   GitHub 回写链路预检
========================================================

  · 目标仓库: viceren/ikuuu-auto-checkin
  · PyNaCl 依赖: 已安装
  · Token 有效，仓库可访问 ✓
  · 可读取 Actions 公钥（key_id=568250167242549743）✓
  · 具备写入 Secret 的权限 ✓

  ✓ GitHub 回写链路就绪
========================================================
```
若 token 失效/权限不足，会明确指出原因（如 `Token 无效（401）`）并给出修复建议。
这一步能避免"点完验证码才发现推不上去"。

5. **运行刷新**：
```bash
python refresh_cookie.py
```
脚本会在**启动浏览器之前**先做一次链路预检，有问题时提前告警；
登录成功后询问是否回写，确认后 Cookie 自动同步到 GitHub Secret。
设置 `"auto_sync": true` 可跳过确认直接推送。

6. **也可单独推送**已存在 config.json 中的 Cookie：
```bash
python sync_secret.py
```

### 方式五：本机运行（与 Actions 同一套自动登录能力）

> 与 Actions 共用 `captcha_solver.py` + `gt4_word.py`，区别只是跑在本机。
> ⚠️ 自动登录是**与站点风控对抗**，违反 ikuuu 服务条款，存在封号风险；仅用于账号所有者维护自己的签到。

原理：Cookie 失效时，`checkin.py` 自动调 `auto_login.py` → Playwright 打开登录页 → 填表 → 触发极验 → 按题型求解：
- **九宫格**（「选 N 个符合右图的图片」）：逐格截图，本地 CLIP 编码，在 9 格中找出最相似的 N 个；
- **图标 / 文字点选**（「请在下图依次点击」）：下载大图与 3 个题目小图，文字题用滑窗 OCR 找目标字，图标点选题用多尺度多角度形状匹配定位；
- 点完 3 个目标后再点「确定」，轮询校验结果；某题没解对就在同一页面点「刷新验证」换题继续，最多 6 轮。

全程模拟人类鼠标轨迹，通过后登录拿新 Cookie，写回 `config.json`（本机）和 GitHub Secret（配好 `GH_TOKEN` 时）。
若站点要求邮箱验证码（陌生 IP 触发），配置 `IKUUU_MAIL_AUTHCODE` 后由 `mail_code.py` 通过 IMAP 自动读取回填。

**1. 下载视觉模型（约 85MB，只需一次）**

```bash
mkdir -p models
curl -L -o models/clip_vit_b32_vision_int8.onnx \
  https://hf-mirror.com/Xenova/clip-vit-base-patch32/resolve/main/onnx/vision_model_int8.onnx
```

依赖：`pip install -r requirements.txt`（已含 onnxruntime、Pillow 与 rapidocr-onnxruntime）。

**2. 提供账号密码（只走环境变量，不要写进 config.json）**

```powershell
[Environment]::SetEnvironmentVariable("IKUUU_EMAIL","you@example.com","User")
[Environment]::SetEnvironmentVariable("IKUUU_PASSWORD","your_password","User")
```

**3. 自检**（不提交登录、不需要真实密码）：

```bash
python auto_login.py --dry-run
```

看到「极验已被自动解出」就说明链路通了。

**4. 注册每日任务**（右键以管理员身份运行）：

```bat
install_task.bat
```

> 如果 CLIP 在**九宫格**上判断不准，可切换更强的 provider（可选；图标/文字点选由 `gt4_word.py` 处理，不走 VLM）：
> - `IKUUU_VLM_PROVIDER=ollama` + `IKUUU_VLM_MODEL=qwen2.5vl:3b`（需装 Ollama，核显下较慢）
> - `IKUUU_VLM_PROVIDER=openai` + `IKUUU_VLM_MODEL` / `IKUUU_VLM_BASE_URL` / `IKUUU_VLM_API_KEY`（任意 OpenAI 兼容端点）
> - `IKUUU_VLM_PROVIDER=manual`（截图后终端输入编号，半自动兜底）

之后每天 06:00 自动签到，日志在 `logs\checkin.log`。也可随时手动跑 `run_checkin.bat`。

> 没有视觉模型时，可设 `IKUUU_VLM_PROVIDER=manual`：脚本截图后在终端等你输入格子编号，属于半自动兜底。

## 文件说明

| 文件 | 说明 |
|------|------|
| `checkin.py` | 签到主程序（Cookie 签到；Cookie 失效时调用 `auto_login` 自动续期） |
| `refresh_cookie.py` | 半自动 Cookie 刷新工具（Playwright，需手动过人机验证；登录后可自动回写 GitHub Secret） |
| `sync_secret.py` | GitHub Actions Secret 回写工具（用 PyNaCl 加密后通过 REST API 推送） |
| `find_domain.py` | 域名探测工具（域名变更时用真实浏览器解析发布页，实测可达性并推荐可用域名） |
| `auto_login.py` | 自动登录（Playwright + 极验解题）。Cookie 失效时由 `checkin.py` 调用；`--dry-run` 可自检极验能否被解出 |
| `captcha_solver.py` | 极验 v4 解题器：题型检测 / 九宫格 CLIP 匹配 / 图标、文字点选（交 `gt4_word.py`）/ 校验轮询 / 页内刷新换题 / 人类轨迹点击 |
| `gt4_word.py` | 图标点选 / 文字点选求解（文字题滑窗 OCR 定位目标字；图标点选题多尺度多角度形状匹配） |
| `mail_code.py` | 通过 IMAP 读取 iKuuu 登录验证码（陌生 IP 登录触发） |
| `run_checkin.bat` | 本机签到入口（写日志到 `logs\checkin.log`），供计划任务调用 |
| `install_task.bat` | 注册 Windows 计划任务（每天 06:00，管理员运行） |
| `config.json` | 本地配置文件（已加入 .gitignore，存账户/Cookie） |
| `config.example.json` | 配置示例 |
| `.github/workflows/checkin.yml` | GitHub Actions 自动签到配置 |
| `FEASIBILITY_ASSESSMENT.md` | 账号密码登录改造可行性评估 |
| `README.md` | 本文件 |

## 常见问题

**Q: 签到突然全部失败，Cookie 也没到期，怎么回事？**
A: 大概率是**域名变更**——ikuuu 会不定期更换域名，旧域名会变成一个"最新域名"公告页
（脚本会明确提示 `当前域名已失效，返回的是"最新域名"公告页`，而不是笼统报 Cookie 失效）。
   - 运行 `python find_domain.py` 探测最新域名（用真实浏览器解析发布页，并实测可达性）
   - 更新 `IKUUU_BASE_URL`：本地设环境变量，CI 侧在仓库 Settings → Secrets and variables → **Variables** 里设置
   - **注意**：换域名后旧 Cookie 通常随之失效，需要在**新域名上重新登录**获取新 Cookie

**Q: 签到返回 "您似乎已经签到过了"**
A: 说明今天已经签到成功，无需重复操作。

**Q: 提示 Cookie 已失效怎么办？**
A: 本地：重新运行 `python refresh_cookie.py` 刷新；若已配置 GH_TOKEN，新 Cookie 会自动回写到 GitHub Secret。
   Actions：配置了 `IKUUU_EMAIL` / `IKUUU_PASSWORD` 时会在 Cookie 失效当天自动登录续期；未配置或自动登录失败时，
   需手动更新 `config.json` 或 GitHub Secrets 中的 `IKUUU_COOKIE`。

**Q: 如何获取 Cookie？**
A: 浏览器登录 ikuuu → F12 打开开发者工具 → Application（应用）标签 → 左侧 Cookies → `ikuuu.top` → 选中所有条目，拼成 `name1=value1; name2=value2` 格式的字符串。

**Q: Actions 自动登录是怎么解极验的？失败怎么办？**
A: 2026-04 起登录改为 **Geetest v4**，题型随机：九宫格语义点选（「选 N 个符合右图的图片」）、图标点选、文字点选
   （后两者都是「请在下图依次点击」）。CLIP 视觉模型只解九宫格；图标/文字点选由 `gt4_word.py` 用滑窗 OCR / 形状匹配定位后
   点击 3 个目标再点「确定」。实测拦截点是站点策略「必须作答」（有头 Chrome + 真实 GPU + 人类轨迹也一律出题），
   所以只能解题、无法绕过。
   单题未通过时，脚本会在同一页面点「刷新验证」换题继续（最多 6 轮）；仍不行则换全新会话重试（最多 12 次）。
   若 Actions 日志出现 `未读到验证码邮件` / `请配置 IKUUU_MAIL_AUTHCODE`，按方式三说明配置邮箱 IMAP 授权码；
   若提示 `极验图标/文字点选未通过`，属于识别误差，重跑一次即可（同一题型的识别率并非 100%，靠换题重试消化）。
   只想知道当前策略有没有变，跑 `python auto_login.py --dry-run` 即可。

**Q: Actions 日志报 `回写 GitHub Secret 失败 … HTTP 403` 或 `未回写 GitHub Secret：Actions 内置 token 无 Secrets 写权限`？**
A: Actions 内置的 `github.token` 不能调用 Secrets API，属预期行为。在仓库新增 Secret `GH_PAT`
   （Fine-grained PAT，本仓库 `Secrets: Read and write` 权限），工作流会优先使用它回写 `IKUUU_COOKIE`；
   不配也不影响签到，只是每天会重新自动登录一次。

**Q: GitHub Token 权限报错？**
A: 写入 Actions Secret 需要对仓库有写入权限。Classic PAT 至少勾选 `repo`；Fine-grained PAT 需授予 `Actions` (Read and write)
   （或 `Secrets: Read and write`，用于 Actions 内的 `GH_PAT`）。若仓库是 fork 来的，还需在 fork 仓库 Settings → Actions → General 开启 workflow 权限。

