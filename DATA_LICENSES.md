# 数据授权与署名

代码采用 [MIT](LICENSE)。发布数据仅使用来源索引标记为 `allowed`、并记录许可和署名的资源。每个 JSON/SQLite 快照和发布清单均包含机器可读来源。再分发派生数据时应保留来源链接、许可和“已抽取、转换或整理”的说明。

- 山梨县 CSV：依据山梨县开放数据条款中适用的 CC BY 4.0 条件使用。年度文件及最近一个月文件分别索引。 [数据目录](https://catalog.dataplatform-yamanashi.jp/dataset/kuma1) · [县使用条款](https://www.pref.yamanashi.jp/opendata/kiyaku.html)
- 东京都 CSV：依据东京都开放数据目录的 CC BY 4.0 条款使用；署名保留东京都环境局、数据名称和本项目加工说明。 [官方 CSV 页](https://www.kankyo.metro.tokyo.lg.jp/nature/animals_plants/bear/data) · [东京都开放数据条款](https://portal.data.metro.tokyo.lg.jp/terms/)
- 埼玉县记录：Sharp9110 只将原始许可为 CC BY 的数据列入开放数据下载，并将下载数据按 CC BY 4.0 提供。本版再筛选 `PrefectureCode=11` 且逐条核对原始署名为埼玉县。分发平台同时提醒内容可能存在错误，因此本项目保留其原文、原始 ID 和不确定性说明。 [开放数据页](https://public.sharp9110.com/view/allposts/bear) · [来源和许可列表](https://public.sharp9110.com/exdata/bear/source.html) · [数据规范](https://public.sharp9110.com/view/spec/bear)
- 长冈市 CSV：依据长冈市官网开放数据条款下的 CC BY 4.0 条件使用。 [官方数据入口](https://www.city.nagaoka.niigata.jp/shisei/cate10/bousai/03.html) · [市使用条款](https://www.city.nagaoka.niigata.jp/shisei/cate10/riyou_kiyaku.html)
- 环境省 2019 熊类分布调查：依据环境省生物多样性中心服务条款和对应元数据要求署名，元数据说明可按 CC BY 4.0 兼容方式使用。 [官方数据页](https://geoportal.env.go.jp/datasets/c9496d832e564920a49a4127d903977c_0/about) · [元数据](https://www.arcgis.com/sharing/rest/content/items/c9496d832e564920a49a4127d903977c/info/metadata/metadata.xml?format=default&output=html) · [服务条款](https://www.biodic.go.jp/copyright/terms_of_service.html)
- 秋田县「クマダス」CSV：官方 CKAN 页面标注 Creative Commons Attribution 4.0。只抽取`ツキノワグマ`记录，保留原始日文字段、报告 ID、快照日期和县级署名；一条相互矛盾的行不进入发布记录。 [官方 CKAN 数据集与许可](https://ckan.pref.akita.lg.jp/dataset/050008_shizenhogoka_003) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

许可文本见 [Creative Commons Attribution 4.0 International](https://creativecommons.org/licenses/by/4.0/)。`index_only` 来源只有资料索引；未确认其具体许可前，不得把其数据加入公共包。
