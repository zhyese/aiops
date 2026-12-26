# aiops

OpsEval 公开子集的最小离线评测。只评选择题（含多选），不调用模型 API，不包含上游题库、标准答案或运行结果。需要 Python 3.10+；评分器仅使用标准库。

## 快速开始

在仓库根目录下载固定版本的数据（Git Bash / Linux / macOS）。数据保存在被 Git 忽略的 `.work/` 下：

```bash
mkdir -p .work
git clone https://huggingface.co/datasets/Junetheriver/OpsEval .work/OpsEval
git -C .work/OpsEval checkout --detach fb7630c77a60b26ea1ceb8c86d5909b920a2f057
python opseval.py export --data-dir .work/OpsEval/data --split dev > .work/questions.jsonl
```

也可以从[固定版本文件页](https://huggingface.co/datasets/Junetheriver/OpsEval/tree/fb7630c77a60b26ea1ceb8c86d5909b920a2f057/data)手动下载 JSON，保留 `data/dev/` 和 `data/test/` 目录结构。选模型或提示词用 `dev`；配置固定后，再把导出和评分命令中的 `--split` 同时换为 `test`。

导出结果一题一行，字段为 `id`、`domain`、`question`、`choices`。题干保留原文，可能已经包含选项；给模型组卷时不要重复附加。预测文件每行形如 `{"id":"<复制导出的 id>","answer":"A,C"}`。只填选项字母，别附推理或整段回答。下面用“始终选 A”生成一个无需模型的冒烟测试：

```bash
python -c 'import json,sys; [print(json.dumps(dict(id=json.loads(line)["id"], answer="A"))) for line in sys.stdin]' < .work/questions.jsonl > .work/predictions.jsonl
python opseval.py score --data-dir .work/OpsEval/data --split dev --predictions .work/predictions.jsonl
python -m unittest discover -s tests -v
```

## 口径

- 支持 `choices` 数组、独立字母列和可明确解析的逐行内嵌选项。开放题或无法确认选项的题、无效参考答案分别计入跳过，不悄悄加入评分分母。域名来自源文件名，不等于论文的任务标签。
- 多选以集合完全匹配为准，顺序无关，不给部分分。缺失或无效预测计入分母；未知或重复 ID 会报错。报告整体及分域正确、错误、缺失、无效计数和准确率。
- 输出是固定公开快照上的本地选择题结果，不可与官方全量榜单直接比较。真实模型对比请另记模型、版本、提示词及样本选择。开放问答评分、模型调用和 Agent 排障不在此版范围内。
- [上游 GitHub](https://github.com/NetManAIOps/OpsEval-Datasets) / [FSE 2025 论文](https://netman.aiops.org/wp-content/uploads/2025/04/OpsEval_FSE_0421.pdf)。上游各处的许可标记不同，确认适用许可前不要再分发题库。
