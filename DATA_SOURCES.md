# 来源索引

机器可读目录为 [data/sources.json](data/sources.json)。资源获取时间、快照 SHA-256、已处理行定位值及隔离问题记录在 [data/inputs.json](data/inputs.json)；允许再分发的输入快照在 `data/raw/`。来源索引保留完整条款和署名信息。

| 编号 | 发布机构/分发方式 | 本版用途 |
| --- | --- | --- |
| `akita.pref.kumadas` | 秋田县公开数据 CKAN | 「クマダス」月更 CSV；本版快照覆盖 2022-04-10 至 2026-11-30，筛出 23,418 条ツキノワグマ记录，其中 1 条字段冲突隔离。 [官方 CKAN 数据集与 CC BY 4.0 标记](https://ckan.pref.akita.lg.jp/dataset/050008_shizenhogoka_003) |
| `yamanashi.pref.sightings` | 山梨县森林环境部自然共生推进课 | 官方 FY2020–FY2026 CSV 与独立滚动最近一个月 CSV。FY2025 有 6 行隔离。 [官方目录](https://catalog.dataplatform-yamanashi.jp/dataset/kuma1) |
| `tokyo.metro.sightings` | 东京都环境局 | 2026-06-10 发布的官方 TOKYOくまっぷ CSV，996 条，报告日期止于 2026-06-08。 [官方资料页](https://www.kankyo.metro.tokyo.lg.jp/nature/animals_plants/bear/data) |
| `saitama.pref.sightings` | 埼玉县，透过 Sharp9110 开放数据 JSON | 仅下载平台标为 CC BY 的埼玉县来源记录；457 条。平台文档说明来源筛选和字段语义，并提醒记录可能不准确、不要频繁轮询。 [县数据集目录](https://opendata.pref.saitama.lg.jp/datasets/2290) · [公开 JSON 与许可说明](https://public.sharp9110.com/view/allposts/bear) · [字段规范](https://public.sharp9110.com/view/spec/bear) |
| `nagaoka.city.bear` | 长冈市 | FY2014、FY2015 全量官方 CSV，166 条。 [官方 CSV 索引](https://www.city.nagaoka.niigata.jp/shisei/cate10/bousai/03.html) |
| `moe.biodic.bear2019` | 环境省生物多样性中心 | 2015–2018 全国调查中官方查询返回的 9,355 个阳性 5km 网格。 [官方地理门户](https://geoportal.env.go.jp/datasets/c9496d832e564920a49a4127d903977c_0/about) · [官方元数据](https://www.arcgis.com/sharing/rest/content/items/c9496d832e564920a49a4127d903977c/info/metadata/metadata.xml?format=default&output=html) |

山梨县市町村代码、埼玉县数据的六位行政代码，以及来源时间和地点精度均按其原始资料或政府代码表验证。埼玉县来源使用原五位代码作为本项目行政区键，六位原码保存在 `original.administrative_code`。坐标小数位数不等于位置误差。

## 已登记但尚无可再分发记录

- 神奈川县：已登记县官方熊信息页，但尚未核实具体可再利用数据资源及许可。 [县官方信息页](https://www.pref.kanagawa.jp/docs/t4i/cnt/f3813/)
- 群马县：县内熊出没地图已公开，但目前未在目录中找到可直接再分发的机器可读数据和明确许可；仅保留来源索引。 [县官方地图说明](https://www.pref.gunma.jp/site/houdou/650808.html)
- 富山县：县级实时「クマっぷ」地图可查询报告，尚未核实可下载数据及再利用许可；仅保留来源索引。 [县官方地图](https://www.pref.toyama.jp/1709/kurashi/kankyoushizen/shizen/yaseiseibutsu/kumap.html)
- 山梨县官方警报：已登记县通知页；没有独立的警报数据流。 [县官方信息页](https://www.pref.yamanashi.jp/shizen/kuma2.html)
