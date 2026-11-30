# Android 接入

首版包含独立 SQLite 数据库和可复用的读取约定。接入先用 `v0.1.0` 全包 `manifest.json`，样本范围见 [DATA_COVERAGE.md](DATA_COVERAGE.md)。

## 下载与切换

1. 通过数据仓库 GitHub Release 的固定标签获取 `manifest.json`。后续检查更新可使用可信仓库的 `releases/latest/download/manifest.json`。使用清单的包范围、版本、递增序号与数据结构版本。初次接入可将同一 SQLite 资产作为 APK 内置文件。
2. 用固定标签同目录中的 `assets.sqlite.file` 下载。远端地址由可信仓库与受限资产文件名构造。先校验文件名、允许下载的最大字节数和版本，再写临时文件并校验字节数、SHA-256。
3. 用只读方式检查临时文件的 `PRAGMA application_id`、`PRAGMA user_version`、`PRAGMA quick_check`、数据表和 `metadata`，确认当前范围和版本。哈希用于发现文件损坏，更新来源仍依赖可信仓库与 HTTPS。
4. 在应用专属目录保存不可变的新版本文件，完成校验后切换当前版本指针。仍有读连接时保留旧文件。失败时继续打开上个已校验版本，用户离线查询走本地文件，缓存目录至少保留一个回退版本。
5. 核心发声和数据更新分开运行。数据库更新请求不含用户位置。应用界面可单列数据末日、版本和查询位置的精度及获取时间。

参考安装器的状态目录和 App 内实现可以不同。需要验证线上的清单文件与 SQLite 文件按同一版本可下载。

## 查询

行政区聚合首先按县或市町村代码筛选。可直接绑定下列 SQL 的起止日和市町村代码，再通过 `record_json` 读取原始日期和来源。

```sql
SELECT id, event_type, date_start, date_end, date_precision, record_json
FROM activities
WHERE status = 'active'
  AND date_end >= ? AND date_start <= ?
  AND municipality_code = ?
ORDER BY date_start DESC, id;
```

- 3/5/10/20 公里距离查询使用同一时间筛选，选择保留原始点的报告。可在 App 内计算球面距离。已知用户定位误差和报告误差时，区分整个误差区间在阈值内和可能重叠的候选。误差无法定量时只提示大致附近，面积记录以行政区统计。参考实现给出这些状态，可据此设计注意提示。
- 月、年及范围精度只知道一个日期区间。先判断是否与查询窗口重叠，再区分确定包含和部分重叠。做按月统计时不能为只有年份的记录指定月份。
- 同一辖区覆盖可能为样本、不完整或有已知缺口。半径跨市县时，应保留各辖区覆盖差异。建议把一年、五年、十年等区间的已收录数与覆盖状态一起展示。
- 分布层查看调查期、网格和状态。警报按发布状态、生效时间、撤回时间与复核时间查询。首版警报覆盖缺失；示例查询返回 `unknown`。Python 示例的 2 天复核窗口只用于演示有效性语义，正式 App 应按具体官方来源的更新约定选择窗口。
- 文案用 `translations` 或 Android 本地资源。报告原文、来源及 CC BY 4.0 署名从数据库读取。

## 集成验收

在 Android 上进一步验证真实 HTTPS 下载、离线缓存、前后台读写、设备初次加载、版本更新、损坏包回退、定位和三语交互。仓库的 Python 回归测试覆盖相同的数据契约，测试报告记录了实际执行的平台与边界。参见 [TEST_REPORT.md](TEST_REPORT.md)。
