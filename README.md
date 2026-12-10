# Japan Bear Data

独立した日本熊类活动报告与生息分布数据库。`v0.3.0` 将真实记录扩展到 26,674 条，并纳入环境省 2015–2018 年全国 5 公里分布网格 9,355 个阳性单元。数据同时提供 JSON 交换包和 SQLite 查询包；原文、来源、许可、位置精度和覆盖缺口一并保留。

## 本版数据范围

| 来源 | 收录 | 日期或调查期 | 主要限制 |
| --- | ---: | --- | --- |
| 秋田县官方「クマダス」CSV | 23,417 | 2022-04-10–2026-11-30 | 1 条物种与“野猪/鹿群”字段冲突记录隔离；坐标误差未量化 |
| 山梨县官方 CSV | 1,638 | 2020 财年–2026-11-30 | 2025 财年 6 行因日期冲突或未命名字段被隔离；坐标误差未量化 |
| 东京都官方 CSV | 996 | 2023-04-01–2026-06-08 | 快照发布于 2026-06-10，之后为已知缺口 |
| 埼玉县 CC BY 开放记录 | 457 | 2024-04-11–2026-11-10 | 通过公开数据服务取得；平台提示数据可能不准确，点位误差未量化 |
| 新潟县长冈市官方 CSV | 166 | 2014、2015 财年 | 2015 财年一条分类冲突保留为“其他” |
| 环境省生息分布 | 9,355 个阳性 5km 网格 | 2015–2018 财年调查 | 熊种未区分；未列网格不代表没有熊 |

详细区间见 [DATA_COVERAGE.md](DATA_COVERAGE.md)，机器可读定义见 `data/coverage.json`。秋田、埼玉、东京、山梨及长冈市有本版报告；神奈川、群马、富山和北海道空知目前仅登记来源线索，尚无核实许可的可再分发记录。官方警报数据也未接入，全国历史活动报告尚未建设。

## 获取数据

全量 `manifest.json` 的 JSON 和 SQLite 保留完整报告原文与来源核验记录。`manifest-mobile.json` 对应 Android 的全国 gzip 数据包，保留各条报告的日期、行政区、事件类型、定位精度、出处及全国生息网格。区域报告包不重复携带全国网格。

| 清单 | 内容 |
| --- | --- |
| `manifest.json` | 全部来源、地区报告、全国生息分布和覆盖 |
| `manifest-mobile.json` | Android 压缩快照，保留逐条查询和完整网格 |
| `manifest-jp05.json` | 秋田县报告 |
| `manifest-jp11.json` | 埼玉县报告 |
| `manifest-jp13.json` | 东京都报告 |
| `manifest-jp15.json` | 长冈市报告 |
| `manifest-jp19.json` | 山梨县报告 |
| `manifest-jp-history.json` | 历史活动报告 |
| `manifest-jp-recent.json` | 秋田县、山梨县近期报告 |
| `manifest-jp-habitat.json` | 环境省全国 5km 阳性网格 |

下载与离线查询约定见 [ANDROID_INTEGRATION.md](ANDROID_INTEGRATION.md)。数据规范为 JSON Schema 2020-12 v2；SQLite `user_version` 为 2。

## 本地构建

需要 Python 3.11 或以上。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m bear_data validate
python -m unittest discover -s tests -v
python -m bear_data build-release --expected-tag v0.3.0
# 单独构建 Android 数据包
python -m bear_data build-mobile
for f in dist/manifest*.json; do python -m bear_data verify-pack "$f" || exit 1; done
```

## 数据解释

`complete` 只描述已处理的具体官方或获准开放数据快照，不代表该区域所有熊活动均被发现。`partial` 表示存在已知未处理记录；`gap` 表示该时间段没有已核实数据源。报告数量是收录数量，不是熊数量或遭遇概率。精度不足或数据覆盖缺失时，不提供虚假距离或安全等级。

- [来源索引](DATA_SOURCES.md) · [授权与署名](DATA_LICENSES.md) · [数据规范](DATA_SCHEMA.md)
- [复核规程](VALIDATION_GUIDE.md) · [同步与发布](UPDATE_PIPELINE.md)
- [进度与续作](PROGRESS.md) · [测试记录](TEST_REPORT.md) · [更新记录](CHANGELOG.md)

## 日本語

Japan Bear Data は、自治体のクマ活動記録と環境省の生息分布調査を扱う独立データセットです。v0.3.0 は確認済みの活動記録26,674件と、全国の陽性5kmメッシュ9,355件を収録します。対象期間、出典、位置精度、未収録期間は各パッケージの manifest に記録します。未掲載記録はクマの不在を意味しません。

## English

Japan Bear Data is an independent dataset of published bear activity reports and official distribution surveys. Version 0.3.0 contains 26,674 activity reports and 9,355 positive national 5-km survey cells. Manifests document sources, location precision, exclusions, and coverage gaps. Missing records do not establish bear absence.
