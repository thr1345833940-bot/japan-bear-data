# 数据规范 v1

交换格式为 UTF-8 JSON，采用 JSON Schema 2020-12。移动端资产为标准 SQLite 文件，应用标识 `PRAGMA application_id = 0x4A424431`（十进制 1245856817），`PRAGMA user_version = 1`。建表语句使用普通索引和 SQLite 标准列类型，读取端可直接使用 Android 系统 SQLite。规范文件为 [JSON Schema](schemas/dataset.schema.json) 和 [SQLite 建表语句](schemas/sqlite-v1.sql)。

| 实体 | 主键 | 主要内容 |
| --- | --- | --- |
| `activities` | 稳定报告 ID | 原始报告索引与日文、事件时间及精度、地区、位置精度、种类、状态和修订记录 |
| `habitat` | 来源 ID 与网格 ID | 调查起止年、调查方法、物种分类、网格名义分辨率、结果、面几何和出处 |
| `alerts` | 警报 ID | 发布日期、生效起止日期、撤回日期、发布状态、受影响地区、核验日期 |
| `sources` | 来源 ID | 发布机构、再利用许可、署名、政策、资源 URL、来源快照哈希 |
| `regions` | 行政代码 | `JP`、两位都道府县代码、五位市区町村代码，保留前导零 |
| `coverage` | 覆盖条目 ID | 区域、闭合日期区间、数据层、事件类别、完整性、来源 |
| `translations` | 类型、实体 ID、语言 | 文本、翻译状态、来源、修订日期 |

## 时间与位置

- `when.precision` 支持 `datetime`、`date`、`month`、`year`、`range` 和 `unknown`。时间戳附带 UTC 偏移。事件的原始时间字段可以保留「未明」等表述；时间范围不会补成一天的某个时刻。发生日期未知时两个值均为空。
- SQLite 的 `date_start` 和 `date_end` 是为筛选派生的日本标准时间闭合日期边界。例如 `2024-02` 派生为 2 月 1 日至 2 月 29 日。查询需要区分整个事件范围被包含与仅部分重叠。报告发表日期仍由独立字段表示。
- `location.precision` 支持 `exact`、`approximate`、`grid`、`place`、`municipality`、`prefecture`、`unknown`。只有点类型携带经纬度，`uncertainty_m` 为已知误差半径，`null` 表示误差上限未知。地理编码结果使用 `geocoded`，保留匹配方法和原地名。
- 环境省网格使用 WGS84 经度、纬度顺序的 GeoJSON Polygon。SQLite 外接矩形可用于预筛，再查实际多边形。网格观测是调查期内的信息，空白网格与没有申报的网格需要依覆盖解释。
- 纯地名及行政区记录按行政区统计。没有点坐标时，不构造伪精确半径。

## 身份及状态

- `source_key` 表示项目采用的来源内身份。可信原始报告 ID 独立存在，公开文件处理序号可只保留在 `source_locator`。
- `source_row_sha256` 标识参与标准化的原始字段，文件的完整快照 SHA-256 在 `sources.resources`。数据包清单中的 SHA-256 用于校验下载文件。
- `status` 包含 `active`、`withdrawn` 和 `duplicate`。默认统计包含活动状态。跨来源关系经复核后记录 `duplicate_of`，指向同一数据包内的活动记录。
- `revision` 从 1 开始，每次变更追加修订序号、日期、理由、证据地址和之前的行哈希。来源验证状态独立于是否仍有效。
- `layer` 用 `recent`、`history` 表示活动记录的归档阶段。移动阶段时保持 ID，并随新版本发布整个快照。生息分布和官方警报分别保有自己的年份和生效字段。

## SQLite 与版本

`metadata` 包含 `release_version`、`release_sequence`、`release_profile`、`scope_id`、`released_at` 和 `layers_json`。复核、原文等嵌套字段从 `record_json` 获取，可筛选的字段使用独立列。事件和物种枚举值稳定，显示词通过翻译表查找。

清单的版本、范围、各层内容摘要及完整性校验见 [UPDATE_PIPELINE.md](UPDATE_PIPELINE.md)。面向 Android 的 SQL 和下载示例见 [ANDROID_INTEGRATION.md](ANDROID_INTEGRATION.md)。
