# aiops

OpsEval 公开子集的最小离线评测。支持选择题（含多选）和小范围开放题，不调用模型 API，不包含上游题库、标准答案或运行结果。需要 Python 3.10+；评分器仅使用标准库。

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
- 输出是固定公开快照上的本地选择题结果，不可与官方全量榜单直接比较。真实模型对比请另记模型、版本、提示词及样本选择。模型调用和 Agent 排障不在此版范围内。
- [上游 GitHub](https://github.com/NetManAIOps/OpsEval-Datasets) / [FSE 2025 论文](https://netman.aiops.org/wp-content/uploads/2025/04/OpsEval_FSE_0421.pdf)。上游各处的许可标记不同，确认适用许可前不要再分发题库。

## 开放题评测

第一版仅纳入 `Log Analysis.json` 中可保守识别的文本问答；跳过含选择项、答案形似选项字母或字段无效的记录。它是固定子集，不代表完整 OpsEval 开放题。

```bash
python opseval_open.py export --data-dir .work/OpsEval/data --split dev > .work/open-questions.jsonl
# 用独立答题流程填 .work/open-candidates.jsonl，每行 {"id":"<题目 id>","answer":"文本回答"}
python opseval_open.py prepare-judge --data-dir .work/OpsEval/data --split dev --candidates .work/open-candidates.jsonl > .work/open-judge.jsonl
# 按 docs/open-rubric.md 人审或评审模型填 .work/open-ratings.jsonl
python opseval_open.py score --data-dir .work/OpsEval/data --split dev --candidates .work/open-candidates.jsonl --ratings .work/open-ratings.jsonl
```

答题导出不包含参考答案；只有裁判输入包含参考答案，请保持两路分离，裁判输入不要提交到公开仓库。分维度均分只针对已评分题，同时报告覆盖率及缺失的回答和评分，不用零分补齐。这里采用 [项目自定义三维评分规范](docs/open-rubric.md)，参考 OpsEval 的三个维度，但**不是论文的官方 FAE-Score 实现**。本工具不会替你调用答题或裁判模型。

## 用本地模型生成预测

先启动兼容 `POST /v1/chat/completions` 的本地模型服务，例如 [llama.cpp](https://github.com/ggml-org/llama.cpp) 的 `llama-server`。以下用 [Qwen2.5-0.5B-Instruct GGUF](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/tree/9217f5db79a29953eb74d5343926648285ec7e67) 的 Q4_K_M 文件，模型与运行日志均放在 `.work/`：

```bash
llama-server -m .work/qwen2.5-0.5b-instruct-q4_k_m.gguf --alias qwen2.5-0.5b-q4km --host 127.0.0.1 --port 8080 -c 4096 -np 1 -t 4
```

另开终端，先跑 dev：

```bash
python opseval.py export --data-dir .work/OpsEval/data --split dev > .work/questions.jsonl
python opseval_run.py --questions .work/questions.jsonl --mode mc --model qwen2.5-0.5b-q4km > .work/predictions.jsonl
python opseval.py score --data-dir .work/OpsEval/data --split dev --predictions .work/predictions.jsonl
```

开放题用 `opseval_open.py export` 的输出及 `--mode open`，重定向到 `.work/open-candidates.jsonl`。参考答案仍只供裁判使用；运行器不接受裁判输入，只连接数字回环地址，不使用代理、不跟随重定向。请使用本地推理服务，而不是转发题目的网关。模型输出原样评分（只去掉首尾空白）；请求失败不输出半批结果。运行摘要在 stderr，可另存日志，并注意其中因长度上限结束的计数。

首轮实测：llama.cpp [b13718](https://github.com/ggml-org/llama.cpp/releases/tag/b13718)、Qwen2.5-0.5B-Instruct Q4_K_M、CPU、零样本、温度 0。选择题上限 24 tokens：dev **5/30（16.7%）**，17 错、8 个无效输出、0 缺失。另生成 5 道开放题的候选回答，但都触及 256-token 上限，未评分。这个小样本是工程基线，不是模型选型结论；未运行真实模型的 test 评估。
