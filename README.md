# Japan Bear Data

独立的日本熊类活动报告与生息分布数据库。首版 `v0.1.0` 是供接入验证的试点数据包，包含 17 条自治体报告和 4 个环境省调查网格。每条记录保留原始日文、出处、定位到原文件的索引及精度信息。日语、简体中文、英语共享同一套实体 ID。

## 获取数据

发布到 GitHub 后，在仓库的 **Releases** 选择 `v0.1.0`。下载 `manifest.json` 和它在 `assets.sqlite.file` 标出的 SQLite 文件。需要交换或批量分析时，可下载同一清单标出的 JSON。其他清单提供山梨县、新潟县、历史报告、近期报告和生息分布子包。

| 清单 | 内容 |
| --- | --- |
| `manifest.json` | 试点全包 |
| `manifest-jp19.json` | 山梨县报告与调查样本 |
| `manifest-jp15.json` | 新潟县长冈市历史样本 |
| `manifest-jp-history.json` | 历史活动报告 |
| `manifest-jp-recent.json` | 近期活动报告 |
| `manifest-jp-habitat.json` | 官方调查网格 |

离线使用时，把清单与它引用的资产放在同一目录。程序接入见 [ANDROID_INTEGRATION.md](ANDROID_INTEGRATION.md) 和 [DATA_SCHEMA.md](DATA_SCHEMA.md)。

## 本地构建和验证

需要 Python 3.11 或以上。验证和构建依赖 `jsonschema`。参考安装器与离线查询仅使用 Python 标准库。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m bear_data validate
python -m unittest discover -s tests -v
python -m bear_data build-release --expected-tag v0.1.0
python -m bear_data verify-pack dist/manifest.json
python -m bear_data install dist/manifest.json --cache .cache/client
python -m bear_data query --cache .cache/client --region 19364 --from 2026-04-01 --to 2026-10-31
python -m bear_data label --cache .cache/client region 19364 en
```

带坐标的查询应填写设备报告的位置精度。`--region` 与坐标同时给出时，只用于解释行政区覆盖和警报，不裁掉半径跨行政区的结果。

```sh
python -m bear_data query --cache .cache/client --region 19 \
  --center 35.4645 138.33895 --radius-km 5 --accuracy-m 300 \
  --from 2026-04-01 --to 2026-10-31
```

## 覆盖与维护

山梨县样本包括 2026 年 4 月至 10 月的 9 条报告。长冈市样本来自 2014 和 2015 财年文件。分布层包含 2015–2018 财年调查中的山梨县 4 个约 5 公里网格。当前开放数据 CSV 有发布滞后，试点包也只选录了少量记录。没有记录或警报的数据区间应显示覆盖状态，报告数量和点位用于历史参考。参见 [DATA_COVERAGE.md](DATA_COVERAGE.md)。

- [来源索引](DATA_SOURCES.md) · [数据授权](DATA_LICENSES.md)
- [复核规程](VALIDATION_GUIDE.md) · [国际化](I18N_GUIDE.md)
- [同步与发布](UPDATE_PIPELINE.md) · [进度与接手](PROGRESS.md)
- [测试记录](TEST_REPORT.md) · [版本记录](CHANGELOG.md)

## 日本語

自治体のクマ類出没報告と環境省の分布調査を扱う独立データベースです。試行版には山梨県・長岡市の報告17件と山梨県内の分布メッシュ4件を収録しています。対象期間、位置の精度と出典は同梱の JSON・SQLite で確認できます。

## English

An independent exchange dataset for Japanese bear activity reports and official distribution surveys. The pilot release includes 17 published reports and four survey cells. The release manifests document source attribution, coverage, schema compatibility and SHA-256 checksums.
