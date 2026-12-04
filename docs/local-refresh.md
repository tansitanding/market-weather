# 本机定时采集与独立发布

## 两条独立链路

- 数据：Codex 本机定时任务 → `scripts/refresh_local.py` → 数据校验 → `state` 分支的 `latest.json`、`tracking.json` 和 `health.json`。
- 网页：main 代码更新 → GitHub Actions 测试、构建、部署。现有工作流的原定时触发保留，但通过 collection_runner=codex_local 只附带一份备用快照，不执行行情采集。

生产网页优先读取 `https://raw.githubusercontent.com/tansitanding/market-weather/state/latest.json`。主通道失败、超时或返回异常格式时，读取随网页部署的备用版本，明确提示备用状态。缓存与备用版本不能覆盖更新的当前版本。页面可见且未在编辑私人计划时，每两分钟检查一次；重新切回页面立即检查。手动刷新读取结果，不需要 GitHub 令牌。

GitHub Raw/CDN 的缓存和网络会造成同步延迟；两分钟是页面检查间隔，不是数据到达承诺。页面保留发布与模块数据时间，超过24小时未发布时提醒。

## 命令

在仓库根目录执行，需要 Python 3.9+、Node.js 24+、Git、已登录并有仓库写入权限的 gh。当前脚本使用 macOS/Linux 文件锁。

```sh
python3 scripts/refresh_local.py                       # 采集与校验，不推送
python3 scripts/refresh_local.py --trigger schedule --publish
```

定时日历使用 config 中已核验的交易日历。节假日跳过，未知年份停止并报告，不按星期推测交易日。计划为北京时间交易日08:45、11:45、17:30；需要电脑开机、联网且 Codex 保持运行，不能保证关机期间执行或补跑。

## 发布约束

发布前恢复远端最新研究记录，执行采集与有边界的公开导出，再检查源模块成功情况、时间、JSON及前端契约。所有外部来源失败时拒绝发布，即使派生计算完成也不能当作新资料。部分来源成功时允许发布，但失败模块沿用原始数据日期并显示状态。

只推送 state 数据分支，不推送原始响应、私人浏览器计划或令牌。进程锁避免本机重叠；普通 push 拒绝远端并发冲突，不强制覆盖。成功摘要保存在 `.local/last-refresh.json`。`health.json` 记录最近成功发布的模块状态，不能据其存在推断最新定时任务已经成功。

采集成功但发布失败时，确认远端没有更新的版本后，可在一小时内使用 `--publish --publish-only` 复核后补发。否则重新采集。不要反复重发同一结果。

## Skill

维护源为 `tansitanding/skills` 的 `投资/market-weather-refresh/`。该 skill 整合合集中的来源核验、提取、研究分层和数据质量方法；本轮未接入 akshare 财务模型、xAI、FMP/13F 或 FinViz，也未改变交易研究规则。

## A股价格备用源

东方财富指数日线断连时，沪深300、上证及创业板价格可使用新浪日线回退；保留完整收盘限制与实际数据日期。新浪此接口没有成交额，volume 不换算为 amount，因此依赖成交额的市场温度仍可能沿用旧值。个股量价筛选仍依赖通过校验的东方财富复权日线，不以未复权或缺成交额数据顶替。单次网络超时10秒，最多尝试2次，减少不可用来源拖住整轮刷新。
