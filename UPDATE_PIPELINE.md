# 同步与数据发布

## 山梨县候选同步

```sh
python -m bear_data sync --source yamanashi.pref.sightings --out .cache/yamanashi
python -m bear_data sync --source yamanashi.pref.sightings --input /path/to/fy2026.csv --out .cache/replay
```

同步读取 FY2026 年度 CSV 和单独发布的“最近一个月” CSV，分别生成新增、可能修订、源端消失、行异常及 SHA-256 报告。`--input` 重放时替换第一个（年度）Feed，滚动月 Feed 从仓库固定快照读取，保证测试离线可复现。GitHub Actions 每周二 11:33 日本时间生成候选，产物保留 14 天。

## 秋田县候选同步

```sh
python -m bear_data sync --source akita.pref.kumadas --out .cache/akita
```

该任务获取县官方 CKAN 月更 CSV（CP932，单文件上限 8 MiB），只解析ツキノワグマ记录，并以官方报告 ID 对比目前审核版本。工作流每月生成候选；不自动采纳、不自动发布。若上游资源字段或文件编码改变，解析会失败并保留现有数据。每次接纳更新需检查新增、修改、上游消失项及隔离异常，并更新快照标题、SHA-256、覆盖截止日和最近缺口。

最近月 Feed 是滚动窗口：一条报告可能在后续出现在年度 CSV 中并从滚动月 Feed 消失。候选报告按资源分组，核对跨资源迁移后再处理；不能把“从滚动文件消失”直接解释为撤回。同步流程不自动写正式数据或发布包。

## 接纳一批数据

1. 检查原始发布机构、下载条款和准确的资源版本。来源授权不明时仅登记为 `index_only`。
2. 保存获准再分发的原始快照、采集时间和 SHA-256。多页 GIS 查询记录服务器总数、每页参数、唯一记录数和合并文件哈希。
3. 更新 `data/sources.json`、`data/inputs.json`、地区/翻译文件与 `data/coverage.json`。输入清单列明完整行定位值；无法安全标准化的行以 `excluded_rows` 记录 locator、原因及源行 SHA-256。校验要求隔离清单与实际异常完全一致。
4. 日期字段冲突不猜测。异常坐标保留原文并从空间计算中排除；未验证行政区降级为地点/都道府县层级。保留每条报告的官方或平台代理 ID。
5. 运行验证、回归、包构建和 `verify-pack`。更新测试报告、版本号、覆盖范围、缺口、授权署名及下一步。

## 构建和检查

```sh
python -m bear_data validate
python -m unittest discover -s tests -v
python -m bear_data build-release --expected-tag v0.3.0
for f in dist/manifest*.json; do python -m bear_data verify-pack "$f" || exit 1; done
```

构建生成全量包、具备报告覆盖的地区包、各数据层包。地区报告包不会复制全国生息网格；全量 `manifest.json` 和独立 `manifest-jp-habitat.json` 均含该图层。SQLite 更新按整快照原子替换。要把多个分包合并成应用数据库，App 端需另行实现；当前参考安装器不提供跨包合并。

数据包清单包括结构版本、发布序号、范围、逐层计数、SHA-256、覆盖日期/状态、来源和许可。当前单个下载资产硬上限为 256 MiB；全量 SQLite 快照实测约 168 MiB。超过上限时优先拆分数据层/地区或验证压缩分发，不应直接删除校验或无限放宽上限。校验失败时不得覆盖上个可用版本。

## 发布

正式发布用语义版本标签触发 `.github/workflows/release.yml`，例如 `v0.3.0`。工作流在标签提交上重新执行测试、构建和各包校验后发布 GitHub Release。不要在原始来源 Feed 未复核、覆盖说明未更新或 Actions 未通过时创建正式标签。
