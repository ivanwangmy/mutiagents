# EduMAIS Benchmark（第一轮：单智能体教学能力评估）

本目录与第一轮任务文档 `benchmark素材/第一轮.md` 对应，只做**单 Agent 基线评测**，不修改 Alex / Mia / Ethan 的 System Prompt、调度逻辑或业务代码。

## 原则

- 官方仓库只读 cloned 到 `upstream/`，不修改其中任何文件。
- 通过 `adapters/edumais_adapter.py` 调用真实 Agent：真实 `system_prompt` + 真实模型配置，不复制 Prompt 调用普通模型。
- 不创建/写入生产业务会话；不向业务数据库写测试数据。
- API Key 只从 `backend/.env` 读取，不写入代码、Git 或结果文件。
- 官方指标与 EduMAIS 自建指标分表保存；Ethan 不参与官方教学评分。
- 未获成本确认前不运行全集；当前结果一律标注为抽样/部分运行。

## 目录

```text
benchmarks/
├── README.md
├── requirements.txt
├── configs/                 评测配置
├── adapters/                EduMAIS 真实 Agent 适配器
├── runners/                 MRBench / MathTutorBench / Ethan runner
├── evaluators/              官方指标封装、自建规则指标、报告生成
├── datasets/                Ethan 独立角色测试集及说明
├── results/
│   ├── raw/                 每个样本输入、原始输出、模型/提示词版本
│   ├── processed/           汇总指标
│   └── reports/             六份交付报告
├── scripts/                 运行入口
└── upstream/                官方仓库（只读）
```

## 运行

用后端 venv 运行（保留全部业务依赖），并把 `benchmarks/.venv` 中额外安装的 `jinja2` 通过 `PYTHONPATH` 挂入；不修改后端环境：

```bash
cd D:/eduagents/multi-agent-classroom
export PYTHONPATH="D:/eduagents/multi-agent-classroom/benchmarks/.venv/Lib/site-packages"
backend/.venv/Scripts/python.exe benchmarks/scripts/run_benchmark.py --phase smoke --agents alex,mia,ethan --tag smoke
backend/.venv/Scripts/python.exe benchmarks/scripts/run_benchmark.py --phase all --agents alex,mia --tag baseline
backend/.venv/Scripts/python.exe benchmarks/scripts/run_benchmark.py --phase reports --tag baseline
```

Windows PowerShell 可先执行 `$env:PYTHONPATH="D:/eduagents/multi-agent-classroom/benchmarks/.venv/Lib/site-packages"`。

`--phase smoke` 只做少量调用验证；`--phase all` 包含 MRBench 生成、MathTutorBench 本地任务抽样、Ethan 独立测试。任何未加 `--limit` 的运行仍受配置中的抽样上限保护，不会自动跑完整官方数据集。

## 已确认的环境限制

- MRBench 官方仓库提供数据集与人工标注规范，未发现可直接执行的自动评分程序；本轮只生成可人工标注的响应，不给出自造总分。
- MathTutorBench 的本地 JSON 任务使用官方 `Task.compute_metrics`；HuggingFace/GSM8K 任务与 Reward Model 本轮标记为未运行。
- 后端虚拟环境缺少 `datasets` 包。为不破坏现有环境，runner 在导入官方 task 代码前注入占位模块，仅阻断 HuggingFace 数据集加载；本地 JSON 任务不受影响。
- 适配器使用单轮直连模型路径，保留真实 Prompt/模型/Token/版本记录，但不进入课堂工具、知识检索和记忆闭环；该限制会在技术审计报告中明确记录。
