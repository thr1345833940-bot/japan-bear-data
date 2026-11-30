# 同步与数据发布

## 运行近期数据同步

```sh
python -m bear_data sync --out .cache/sync
python -m bear_data sync --input /path/to/upstream.csv --out .cache/replay
```

同步读取山梨县 2026 财年 CSV，标准化后生成 `review-candidates.json`。报告包含来源快照哈希、新增候选、疑似修订、未再出现的已核验 ID 及行异常，均需结合原始资料复核。GitHub Actions 每周二 11:33 日本时间尝试获取，也支持手动运行，任务产物保留 14 天。同步工作流可读取仓库和生成工作流产物，数据包发布由版本标签触发。

对提供方处理序号重排，山梨适配器用自然字段身份和剔除处理序号的行指纹识别未变条目。若原始日期、时间、行政区或地名被更正，可能同时出现一条新增候选及一条未再出现项。应先复核其身份关系。一个来源的同身份同内容行视为重复候选，内容冲突的同身份候选全部隔离。来源停止返回一条记录时，请核对是否是撤回、财年切换或数据资源暂时不完整。

## 纳入下一批数据

1. 更新 `data/sources.json` 中的已核实 URL、条款、采集说明和资源编号。年度轮换前确认新文件的列定义和财年。
2. 准备 `data/raw/` 下的小型原始节选。将完整上游文件 SHA-256、节选 SHA-256、获取时间、所复核行写入 `data/inputs.json`，同时更新 `data/coverage.json` 与翻译。验证工具遇到新列、未知地区或核验哈希变化会拒绝构建。
3. 有前版本已发布数据时，保留可复核的原始版本。需要保留同资源不同时间的原始节选时，用新资源编号记录抓取版本并保留旧索引；一条活动只由一个基准原始行生成。
4. 需要更正或撤回时，在 `data/activity_overrides.json` 添加 `{"match_id": "<适配器生成的活动 ID>", "set": {...}}`。其中 `set` 要包含新修订号、日期、理由和证据。自然字段改变时可同时恢复原 `id` 与 `source_key`，从而保留已有客户端的身份关联。跨来源合并需确认指向仍有效的规范 ID。
5. 回顾原始索引及覆盖记录，更新测试报告与 `data/release.json`。递增版本号与整数 `sequence` 后提交。每轮同时记录数据缺口和未解决候选。

## 生成与发布快照

```sh
python -m bear_data validate
python -m unittest discover -s tests -v
python -m bear_data build-release --expected-tag v0.1.0
for f in dist/manifest*.json; do python -m bear_data verify-pack "$f" || exit 1; done
```

`build-release` 生成全包、有样本的各省级行政区分包，以及有覆盖条目的各层分包。也可用 `build --prefecture 19 --layer recent --out dist` 构建单个范围。清单中各层的 `content_sha256` 是跨发布对比用的内容摘要，另含该层条数、覆盖末日和复核日。源 CSV 仍有数据时滞，客户端应优先展示数据末日和覆盖状态。

将对应标签推送到本仓库后，发布工作流在同一提交上验证并创建 GitHub Release。手动运行可用于补跑标签。发布资产遵守下列约定。

| 项 | 约定 |
| --- | --- |
| 发布元数据 | `manifest_version`、`schema_version`、语义版本、递增 `sequence`、发布时间、`profile` |
| 包范围 | `scope_id`，如 `jp`、`jp19`、`jp-history` |
| 统计与署名 | 逐层记录数、覆盖日期与种类、质量说明、来源、条款、许可及署名 |
| 资产 | 同发布目录的 SQLite 和 JSON 文件名、字节数、SHA-256 |
| 格式 | 首版 `distribution=snapshot`，下载时用整包原子替换。二进制差分包留待数据量扩大后实现 |

如需单独处理较大的增量，保持此版清单支持全量包，新格式应声明基础包的版本与哈希，先在临时库应用再校验目标结果。首版的增量工具提供来源级新增及修订候选。

## 在专用账号首发

如果接手的是 Git bundle，先用 `git clone japan-bear-data.bundle japan-bear-data` 恢复提交历史和标签，再进入目录。克隆后的初始 `origin` 指向本地 bundle，可在确认其指向后改名为 `bundle-origin`。使用已经登录的 AI 专用账号建立独立仓库，`--public` 对应公共数据包供独立客户端直接下载。

```sh
gh auth status --hostname github.com
gh api user --jq .login
git remote -v
# 只有 origin 指向本地 bundle 时执行下一行。
git remote rename origin bundle-origin
gh repo create japan-bear-data --public --source . --remote origin --push
git push origin v0.1.0
```

检查发布工作流和 Releases 资产是否实际可下载。远端已有同名仓库时，先核实用途与权限，避免改动该账号原先的项目。
