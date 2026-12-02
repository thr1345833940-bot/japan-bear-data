# Android 接入

本版数据快照为 `v0.3.0`，JSON Schema/SQLite `user_version` 均为 2。全量 `manifest.json` 包含全部报告和全国环境省生息网格。地区报告包为节省重复存储不携带全国网格；`manifest-jp-habitat.json` 单独提供此层。当前参考安装器按完整快照原子安装，不提供多包 SQLite 合并。全量包实测约 85 MiB JSON、168 MiB SQLite；秋田地区包约 61 MiB JSON、110 MiB SQLite。当前包未压缩，在 App 有分包与合并能力前，不应默认自动下载全量数据；应让用户知晓下载量和存储需求。

## 下载与切换

1. 从固定 Git 标签或可信仓库 Release 获取清单，读取 `manifest_version`、`schema_version`、版本序号和范围。全量数据可作为完整离线包，但不建议默认随 APK 内置或首次自动下载；优先让用户按地区选择活动报告包，并单独决定是否下载全国生息层。App 需明确解决地区包与生息包的查询/合并策略。
2. 用可信仓库和清单中的受限文件名构造同目录资产 URL。校验允许的最大文件大小、清单字节数、SHA-256 和下载版本。当前允许资产上限为 256 MiB；如新地区快照超过限制，应先拆包或采用经验证的压缩分发，不能静默放宽客户端限制。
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
- 所有报告原文、数据源署名、许可和数据精度由数据库读取；UI 本地文案仍应使用 Android 资源文件。

## 集成验收边界

Python 仓库验证 JSON/SQLite 契约、下载完整性、原子替换、离线查询及回滚。Android 侧仍需实机验证 Schema v2 解析、实际网络下载、系统 SQLite 打开、分包合并策略、定位拒绝/过期处理与三语界面。
