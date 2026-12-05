# 猫眼 IMAX GT 排片自动监控（GitHub Actions + 微信推送）

自动监控 **儒意影城（哈东IMAXGT双激光店原万达影城）** 的 **《复仇者联盟5》**（`2026-12-21` 及以后）**仅限 IMAX GT 厅** 排片，每 5 分钟云端自动巡检一次，关电脑也能运行，一旦开场立即推送微信通知并附上猫眼直达购票链接。

---

## 三步零基础部署指南

### 第 1 步：微信扫码拿一个推送 Token（约 30 秒）
1. 用电脑或手机浏览器打开 **[PushPlus 官网](https://www.pushplus.plus/)**，微信扫码登录（顺便关注它的公众号用于接收微信通知）。
2. 在个人中心 / 发送消息页面复制你的 **`token`**。
   > 如果你平时习惯用 **Server酱**，也可以改用 Server酱的 `SendKey`（二选一即可，下面第 2 步对应填 `SERVERCHAN_KEY`）。

### 第 2 步：在 GitHub 建一个 Public 仓库并上传文件（约 2 分钟）
1. 登录 GitHub，点击右上角 `+` → `New repository`：
   - 仓库名随便填（例如 `maoyan-monitor`）。
   - **重要**：权限请选择 **Public（公开）**。公开仓库使用 GitHub Actions **完全免费、不限分钟数**；你的微信推送 Token 会存在 GitHub Secrets 里，**别人完全看不到**，不用担心泄露。
     *(如果你一定要建 Private 私有仓库，免费账户每月有 2000 分钟额度，请把 `.github/workflows/monitor.yml` 里的 `*/5 * * * *` 改成 `*/15 * * * *`)*。
2. 把本目录下的 4 个文件上传到仓库（可以用网页端 `Add file -> Upload files`，**注意 `.github/workflows/monitor.yml` 必须保持在 `.github/workflows/` 目录下**，不能放错到根目录）：
   - `monitor.py`
   - `state.json`
   - `.github/workflows/monitor.yml`
   - `README.md`
3. 进入仓库的 **Settings** → 左侧 **Secrets and variables** → **Actions** → 点击 **New repository secret**：
   - **Name**：`PUSHPLUS_TOKEN`
   - **Secret**：粘贴第 1 步复制的 token，点 `Add secret` 保存。
   *(若用 Server酱，则 Name 填 `SERVERCHAN_KEY`)*。

### 第 3 步：手动发一条测试推送验证成功（约 15 秒）
1. 点击仓库顶部的 **Actions** 标签页（如果是首次使用，点一下绿色的启用 Workflows 按钮）。
2. 在左侧选择 **Maoyan IMAX GT Monitor** → 点击右侧 **Run workflow**。
3. 勾选 **`发送一条测试推送到微信，验证云端抓取与推送是否正常`**（`test_notify`），再点绿色的 **Run workflow**。
4. 等待约 10–20 秒运行变绿后，你的微信就会收到一条包含当前已有排片日期的测试消息——至此彻底完成，关掉电脑和浏览器即可坐等通知！

---

## 常见问题

- **如果 GitHub 云端运行报错“被拦截/非 JSON”怎么办？**
  GitHub Actions 的服务器位于海外，少数时候猫眼可能会拦截海外机房 IP。运行一次 `test_notify` 即可立刻验证：如果云端报错（或连续失败 3 次微信会收到失败告警），把报错信息告诉我，我可以直接在你的本地 Windows 电脑配置一个完全相同的静默后台定时任务。
- **收到一次通知后还会重复骚扰吗？**
  不会。每通知一个新日期（如 `2026-12-21`），脚本会自动把它记录到 `state.json`，后续每 5 分钟巡检不会对已通知过的日期重复刷屏；如果再放出 `2026-12-22` 的 IMAX GT 厅，则会再次提醒。
