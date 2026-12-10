# Android 接入

本版数据快照为 `v0.3.0`，JSON Schema/SQLite `user_version` 均为 2。`manifest-mobile.json` 对应 Android 的全国 gzip 快照。每条活动保留日期和地点，事件、行政区、坐标、精度、来源与索引使用 SQLite 查询列。全国生息网格保留多边形及调查信息。`manifest.json` 对应可追溯的全量归档，含报告原文和核验记录。Python 参考安装器使用归档清单。

## 下载与切换

1. 用户点按检查更新后，Android 优先读可信仓库 Release 的 `manifest-mobile.json`，收到 404 时读取 `manifest.json`。移动版清单的 `distribution` 为 `mobile_snapshot`，范围为 `jp`。
2. `assets.sqlite_gzip` 描述实际下载的 gzip，`assets.sqlite` 描述解压后的 SQLite。两者分别限制在 100 MiB 内，并分别验证字节数与 SHA-256。下载路径使用清单版本及受限文件名。
3. 只读打开临时数据库，检查 `PRAGMA application_id`、`PRAGMA user_version`、`PRAGMA quick_check`、必需表和 `metadata`。结构版本不兼容时保留当前数据库。
4. 在应用专属目录保存不可变新快照，完整校验后切换版本指针。读连接仍打开时保留旧文件。更新失败继续使用最后一个已验证版本。
5. 网络更新不上传用户坐标；熊铃发声和数据库更新独立运行。界面显示数据末日、查询时间、位置精度和覆盖状态。

## 查询

```sql
SELECT id, event_type, date_start, date_end, date_precision,
       location_precision, record_json
FROM activities
WHERE status = 'active'
  AND date_end >= ? AND date_start <= ?
  AND municipality_code = ?
ORDER BY date_start DESC, id;
```

- 半径筛选只使用带有效坐标的点。坐标误差未量化时显示“大致附近”，不要输出伪精确距离；面网格和纯行政区记录使用各自精度处理。
- 历史月份/年份/日期范围应按与查询窗口重叠判断；未知日期不补造月份。
- 查询结果应同时传达覆盖状态。已收录条数是来源报告数，不是熊数量或遭遇概率。`gap`、`partial`、`no_coverage` 和警报缺失不能表现为安全。
- 生息分布调查网格是环境省 2015–2018 年结果，且熊种未区分。网格未命中不表示当地没有熊。
- 统计字段、数据源署名、许可和精度从移动数据库读取。报告段落、原始字段和核验记录可通过全量归档复查。

## 集成验收边界

Python 仓库验证 JSON/SQLite 契约、下载完整性、原子替换、离线查询及回滚。Android 侧仍需实机验证 Schema v2 解析、实际网络下载、系统 SQLite 打开、分包合并策略、定位拒绝/过期处理与三语界面。
