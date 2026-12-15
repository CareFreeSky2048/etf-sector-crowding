# A股行业 ETF 板块拥挤度监控

每日盘后自动抓取 **32 个主流 A 股行业 ETF 对应新浪财经板块**的主力资金净流入（`r0_net` / `r0_ratio`），单板块初始即回填约 **600 个交易日（约 2.5 年）**历史数据，**直接满载完整的 250 日滚动分位基线**，并生成可直接部署到 **GitHub Pages**（也可本地双击 `docs/index.html` 打开）的静态交互式看板。

## 指标口径

1. **数据源**：新浪财经板块历史资金流接口（`vip.stock.finance.sina.com.cn/.../MoneyFlow.ssl_bkzj_zjlrqs`）。主口径采用 **`r0_net`**（主力/特大单净流入额）与 **`r0_ratio`**（主力净流入占比），并同步归档 `netamount`（全资金主动净流入额）。
2. **滚动均值**：
   $$M_t^{(w)} = \frac{1}{w}\sum_{k=0}^{w-1} F_{t-k}$$
   默认 `w = 20` 个交易日（主口径），看板内置一键切换 `w = 10` 个交易日（短周期敏感度）。
3. **历史分位数**：取 $M_t^{(w)}$ 在过去 **$L = 250$ 个交易日**内的**平均秩经验分位数**（0%–100%，与 `pandas.Series.rolling(250).rank(pct=True) * 100` 一致）。
   * 若某板块本地 CSV 少于 320 行（首次运行或新加板块），脚本自动翻页拉取约 **600 个交易日**，使过去整整一年的曲线每一点都具备满额 250 日分位基线。
   * 后续日常增量运行仅抓取最近 **30 个交易日**并按 `date` 非破坏式合并，即使偶发漏跑也能自动补齐。
4. **维度互补**：同时支持切换**主力净流入额（亿元）**与**主力净流入占比（%）**，后者可剔除大盘总成交额放缩干扰。

## 目录结构

```text
etf-sector-crowding/
├── .github/workflows/update_crowding.yml  # GitHub Actions 工作流（支持 cron-job.org 与手动触发）
├── config/
│   ├── sectors.json                       # 32 个新浪板块 ID 与代表 ETF 映射（可自由增删）
│   ├── shs_dividend.json                  # 007751 / 931157 沪港深红利低波四维拥挤度配置
│   └── microcap.json                      # 小微盘拥挤度与流动性监控公开配置
├── scripts/
│   ├── fetch_and_build.py                 # 行业板块自动回填/增量抓取、分位数计算与静态数据构建
│   ├── fetch_shs_dividend.py              # 007751 / 931157 专属四维拥挤度抓取与静态数据构建
│   ├── fetch_microcap.py                  # 小微盘拥挤度与流动性抓取与静态数据构建
│   └── run_local.ps1                      # Windows 本地运行与一键推送脚本
├── data/
│   ├── history/<code>.csv                 # 各板块逐日资金流永久归档（按日期去重合并）
│   ├── latest_summary.csv                 # 最新一日汇总排行（UTF-8 BOM，Excel 可直接打开）
│   ├── fetch_meta.json                    # 最近一次同步状态与样本统计
│   ├── shs_dividend/                      # 007751 / 931157 原始缓存与每日四维序列 CSV
│   └── microcap/                          # 小微盘原始缓存、市值分层与每日四维序列 CSV
└── docs/                                  # GitHub Pages 发布目录（零外部 CDN 依赖）
    ├── index.html                         # 主站：32 个行业 ETF 板块拥挤度
    ├── styles.css
    ├── app.js
    ├── dashboard_data.json
    ├── dashboard_data.js
    ├── shs-dividend/                      # 子页面：007751 / 931157 沪港深红利成长低波拥挤度
    │   ├── index.html                     # 部署后路径：/etf-sector-crowding/shs-dividend/
    │   ├── styles.css
    │   ├── app.js
    │   ├── dashboard_data.json
    │   └── dashboard_data.js
    └── microcap/                          # 子页面：小微盘拥挤度与流动性监控
        ├── index.html                     # 部署后路径：/etf-sector-crowding/microcap/
        ├── styles.css
        ├── app.js
        ├── dashboard_data.json
        └── dashboard_data.js
```

---

## 第一步：推送到 GitHub 并开启 GitHub Pages

1. 在 GitHub 新建一个仓库（例如 `etf-sector-crowding`，公开仓库可免费启用 GitHub Pages）。
2. 在本项目目录下提交并推送（会连带已回填好的 600 日历史 CSV 和看板一并推送）：

```powershell
cd c:\Users\32461\Desktop\AI_Cowork\etf-sector-crowding
git add .
git commit -m "init: etf sector crowding monitor (sina 600d history)"
git remote add origin https://github.com/<你的用户名>/etf-sector-crowding.git
git push -u origin main
```

3. 打开仓库 **Settings → Pages**：
   * **Source**：`Deploy from a branch`
   * **Branch**：选择 `main`，文件夹选择 `/docs`，点击 **Save**。
   * 等待 1–2 分钟即可通过 `https://<你的用户名>.github.io/etf-sector-crowding/` 访问看板。

---

## 第二步：创建最小权限 GitHub Token（供 `cron-job.org` 调用）

1. 打开 GitHub 右上角头像 → **Settings** → 左侧最底部 **Developer settings** → **Personal access tokens** → **Fine-grained tokens** → **Generate new token**。
2. 关键项设置：
   * **Token name**：`cron-job-etf-crowding`
   * **Expiration**：按需选择（如 90 days 或 1 year，记得日历留提醒续期）
   * **Repository access**：选 **Only select repositories** → 只勾选 `etf-sector-crowding`
   * **Permissions → Repository permissions**：
     * **Actions**：改为 **`Read and write`**（Metadata 会自动保持 Read-only，其它全留 No access）
3. 点击 **Generate token** 并复制保存（形如 `github_pat_...`）。

---

## 第三步：在 `cron-job.org` 逐项填写定时任务

登录 [cron-job.org](https://console.cron-job.org/) → 点击 **CREATE CRONJOB**：

### COMMON 标签页
* **Title**：`A股行业ETF拥挤度每日更新`
* **URL**（把 `<你的用户名>` 和 `<仓库名>` 替换掉）：
  ```text
  https://api.github.com/repos/<你的用户名>/<仓库名>/actions/workflows/update_crowding.yml/dispatches
  ```
* **Execution schedule**：选 **Custom**
  * **Days of month**：全选（Every day）
  * **Days of week**：勾选 **Monday – Friday**
  * **Months**：全选（Every month）
  * **Hours**：`15`（或 `16`）
  * **Minutes**：`45`（或 `00`，建议 **15:45–16:00**，待收盘结算完成后触发）
* **Timezone**：**`Asia/Shanghai`**
* **Notify me when**：建议勾选 `execution of the cronjob fails`

> 法定节假日无需关闭：脚本按 `date` 去重合并，非交易日没有新数据时会自动跳过 commit。

### ADVANCED 标签页
* **Request method**：选择 **`POST`**
* **Headers**（逐条添加 5 行）：

| Key | Value |
| --- | --- |
| `Accept` | `application/vnd.github+json` |
| `Authorization` | `Bearer github_pat_替换为你的Token` |
| `X-GitHub-Api-Version` | `2022-11-28` |
| `Content-Type` | `application/json` |
| `User-Agent` | `cron-job-org` |

* **Request body**：
  ```json
  {"ref":"main"}
  ```

### 验证触发
* 点击 **TEST RUN**，返回 **`204 No Content`** 即代表触发成功。
* 前往 GitHub 仓库 **Actions** 页面确认 **Update Sector Crowding** 正常运行变绿，最后点 **CREATE** 保存。

---

## 第四步：本地运行与常用命令

```powershell
# 自动增量更新（新增板块会自动回填 600 日）；完成后双击 docs/index.html 即可离线查看
powershell -ExecutionPolicy Bypass -File scripts/run_local.ps1

# 强制全量重新翻页回填 600 日
powershell -ExecutionPolicy Bypass -File scripts/run_local.ps1 -FullBackfill

# 只补抓指定板块
powershell -ExecutionPolicy Bypass -File scripts/run_local.ps1 -Only "new_dzqj,hangye_ZJ66"

# 仅根据已有 CSV / 缓存重建主看板与红利低波子看板（不联网）
powershell -ExecutionPolicy Bypass -File scripts/run_local.ps1 -RebuildOnly

# 只更新行业板块、跳过 007751/931157 子看板
powershell -ExecutionPolicy Bypass -File scripts/run_local.ps1 -SkipShsDividend

# 只更新行业板块与红利低波、跳过小微盘子看板
powershell -ExecutionPolicy Bypass -File scripts/run_local.ps1 -SkipMicrocap

### 本地私有基金叠加（仅本机可见，永不推送至 GitHub）
如需在本地 `/microcap/` 页面叠加个人持仓基金净值与超额 Alpha，可在本地新建被 `.gitignore` 忽略的 `config/microcap.local.json`：
```json
{
  "fund_code": "XXXXXX",
  "display_label": "本地私密持仓"
}
```
运行 `scripts/fetch_microcap.py` 后仅会在本地生成 `docs/microcap/private_overlay.js`（同样被 `.gitignore` 忽略），且前端仅在 `file://` 或 `localhost` 环境下读取该文件。

# 本地更新完成后自动 commit & push 到 GitHub
powershell -ExecutionPolicy Bypass -File scripts/run_local.ps1 -Push
```

### 如何增删关注的行业板块
编辑 `config/sectors.json` 里的 `sectors` 数组，重新运行脚本即可自动拉取新板块近 600 个交易日历史并刷新看板。
