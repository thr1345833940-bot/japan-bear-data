# 来源索引

机器可读目录为 [data/sources.json](data/sources.json)。已使用资源的获取时间、上游字节哈希、选录哈希及原始行或网格标识在 [data/inputs.json](data/inputs.json)。`data/raw/` 保留可再利用的原始节选。CSV 节选写成 UTF-8，GeoJSON 保留原服务给出的图形坐标。

| 编号 | 发布机构 | 本版用途 |
| --- | --- | --- |
| `yamanashi.pref.sightings` | 山梨県 森林環境部 自然共生推進課 | 2026 财年 CSV。下载时目录最后更新于 2026-11-27，说明排除直近一个月。原文把坐标称作目击附近的目安。详见 [官方目录](https://catalog.dataplatform-yamanashi.jp/dataset/kuma1)。 |
| `nagaoka.city.bear` | 長岡市 | 2014、2015 两财年 UTF-8 CSV。库内用发布方报告序号与财年组成来源身份。详见 [官方 CSV 索引](https://www.city.nagaoka.niigata.jp/shisei/cate10/bousai/03.html)。 |
| `moe.biodic.bear2019` | 環境省 生物多様性センター | 2015–2018 财年调查，选取 4 个标记有分布信息的 5 公里网格。详见 [官方环境地理门户](https://geoportal.env.go.jp/datasets/c9496d832e564920a49a4127d903977c_0/about) 和 [官方元数据](https://www.arcgis.com/sharing/rest/content/items/c9496d832e564920a49a4127d903977c/info/metadata/metadata.xml?format=default&output=html)。 |

山梨县 27 个市町村的 5 位代码按官方代码表录入，校验数字独立。长冈市的市代码按政府统计地域代码及发布方条目确认。参见 [山梨县市町村代码](https://www.pref.yamanashi.jp/documents/63300/s060507syozaitikodo.pdf) 和 [日本政府统计地域代码](https://www.e-stat.go.jp/municipalities/cities/areacode)。

## 后续来源

- 东京。目前收录下载页索引。官方开放数据目录 `t000009d2000000060` 在核验时返回 403，记录级许可待核实。 [東京都環境局](https://www.kankyo.metro.tokyo.lg.jp/nature/animals_plants/bear/data)
- 埼玉。开放数据目录 `2290` 在核验时返回 403。 [埼玉县信息页](https://www.pref.saitama.lg.jp/a0508/tyouzyu/kumatyui.html)
- 神奈川。县发布 PDF，后续可核验逐文件许可和机器可读性。 [神奈川县信息页](https://www.pref.kanagawa.jp/docs/t4i/cnt/f3813/)
- 山梨最新通知。目录中的 CSV 与县信息页的更新时效不同，警报数据仍待独立接入。 [山梨县信息页](https://www.pref.yamanashi.jp/shizen/kuma2.html)
