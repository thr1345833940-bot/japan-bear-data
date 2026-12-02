# 数据规范 v2

交换格式为 UTF-8 JSON，JSON Schema Draft 2020-12。版本 2 增加了原始行政区代码、来源署名、平台外部记录 ID、观察状况标记及时间精度字段；`original.sex_raw`、`group_status_raw`、`animal_count_raw` 保留来源特有原始值。移动端资产为标准 SQLite，`application_id=0x4A424431`，`user_version=2`；表结构见 [schemas/sqlite-v2.sql](schemas/sqlite-v2.sql)。

| 实体 | 主键 | 主要内容 |
| --- | --- | --- |
| `activities` | 稳定报告 ID | 来源、事件代码、物种代码、事件时间及精度、行政区、地点精度、原文、验证和修订 |
| `habitat` | 来源 ID 与网格 ID | 调查年份、调查方法、物种、网格分辨率、结果、WGS84 多边形 |
| `alerts` | 警报 ID | 发布/生效/撤回日期、状态、行政区域和核验日期 |
| `sources` | 来源 ID | 发布机构、资源 URL、再利用许可、署名、来源快照哈希 |
| `regions` | 行政代码 | `JP`、两位都道府县代码、五位市区町村代码 |
| `coverage` | 覆盖条目 ID | 区域、闭合日期区间、数据层、事件类型、状态及来源 |
| `translations` | 类型、实体 ID、语言 | 本地化文本、翻译状态、来源和修订日期 |

## 时间与位置

- `when.precision` 支持 `datetime`、`date`、`month`、`year`、`range` 和 `unknown`。有时区的时间戳使用 UTC 偏移。原始 `date`、`time` 与 `time_accuracy` 分开保存；只有原始来源明确提供时间到分钟/秒才标记 `exact`；秋田县「クマダス」时间原文精确到分钟，按 JST 保存。源数据的特殊时间哨兵可能表示未知时间，日期统计不得把它当成午夜事件。
- SQLite 的 `date_start`、`date_end` 是用于筛选的闭合日期边界，按日本标准时间派生。月份、年份和范围精度不会补成某一天的某个时刻。
- `location.precision` 支持 `exact`、`approximate`、`grid`、`place`、`municipality`、`prefecture` 和 `unknown`。只有点精度类型带经纬度；`uncertainty_m=null` 表示误差边界未知。坐标异常时保留 `original.coordinates`，并从空间查询中移除该点。
- 环境省网格使用 WGS84 经度、纬度顺序 GeoJSON Polygon，名义分辨率 5km。点位先预筛网格外接矩形，再检查多边形。未列网格不是熊类不存在的证据。
- 秋田县时间原文只精确到分钟，使用日本标准时区 `+09:00`；来源数量字段为 0 时保留原文，规范化数量为空（避免把不可能的零头数当作实际数量）。埼玉县来源的六位原始行政代码（含校验位）保存为 `original.administrative_code`，五位代码用于标准化行政区关联。市町村名和补充地名保留原文。

## 身份、出处与状态

- `source_key` 使用来源内稳定 ID：山梨县与长冈市使用“资源 ID + 官方行号”，东京都使用 CSV 行号，埼玉县使用 Sharp9110 `PostId`，秋田县使用「クマダス」报告 ID。原始来源 ID 放在 `source_report_id`，来源行在 `source_locator` 精确定位。
- `source_row_sha256` 标识标准化所依据的原始行；`sources.resources.snapshot_sha256` 校验原始节选或组合快照。`data/inputs.json` 中 `excluded_rows` 列明被隔离的行号、原因和 SHA-256，输入内容改变时验证失败。
- `original` 保存日文原始字段、坐标字符串、地点误差说明、来源署名/外部 ID 及数据源特有标记。翻译和标准化字段不会覆盖原文。
- `review.status` 区分 `collected`、`normalized`、`rules_checked`、`source_verified`、`cross_checked` 和 `needs_review`。对照原始发布材料不代表完成独立来源交叉验证。
- `status` 包含 `active`、`withdrawn`、`duplicate`；重复关联只指向包内有效的规范记录。修订要保留理由、证据和旧行哈希。
- `coverage.status=complete` 只表示指定许可数据文件和范围已全部处理；不代表自然事件探测完整。`partial`、`sample` 与 `gap` 保留已知缺口和节选事实。

## 版本兼容

`schema_version=2`，`manifest_version=1`。SQLite 的 `record_json` 保留完整的嵌套字段，单列只存可筛选字段。使用端应先检查清单声明的结构版本，再检查文件名、字节数、SHA-256、`application_id`、`user_version` 和 `quick_check`。事件/物种代码保持语言无关，显示名称从翻译表回退到原文。
