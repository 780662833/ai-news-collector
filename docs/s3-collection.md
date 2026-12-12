# S3：单轮采集执行

## 目标

通过 `python main.py` 执行一轮采集，将统一新闻记录写入 SQLite，并为每个数据源记录独立的采集日志。

## 当前启用的数据源

- Google News RSS
- OpenAI 官方 RSS
- Google DeepMind 官方 RSS
- GitHub Repository Search API
- Hacker News Firebase API（Top Stories 前 20 条）
- arXiv RSS（cs.AI、cs.LG、cs.CL、cs.SE）

GDELT 因此前验证遇到 HTTP 429，暂不启用。

## 执行流程

1. 初始化 SQLite schema。
2. 生成本轮唯一 `run_id`。
3. 对每个数据源先提交一条 `running` 日志。
4. 在网络请求阶段获取数据并转换为 `NewsItem`。
5. 在该来源独立事务内写入新闻及 GitHub 快照。
6. 将日志更新为 `success`、`partial` 或 `failed`。
7. 一个来源失败不会阻止后续来源运行。

单来源写入事务失败时，该来源的新闻和快照整体回滚；失败日志在独立事务中保留。重复新闻按现有 URL 去重契约只更新 `last_seen_at`。

## 本地运行

```powershell
python -m pip install -r requirements.txt
python init_db.py
python main.py
```

数据库默认路径：`data/collector.db`。

退出码：
- `0`：所有来源均成功或部分成功（存在被拒绝条目但没有来源级故障）。
- `1`：至少一个来源采集失败。

## 验收范围

离线测试覆盖来源列表、采集适配器解析、新闻写入、GitHub 快照、重复计数、失败隔离和日志状态。在线服务可用性由用户本机单次运行结果确认。

本阶段不配置 Windows 任务计划程序，不生成日报，不抓取网页全文，也不自动发布内容。
