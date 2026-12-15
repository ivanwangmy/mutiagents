# Benchmark 数据说明

- `upstream/mrbench/`：官方仓库克隆，只读。第一轮使用 `MRBench/MRBench_V1.json`（192 条对话，八维人工标注）。
- `upstream/mathtutorbench/`：官方仓库克隆，只读。第一轮 runner 只使用本地 JSON 任务；HuggingFace/GSM8K 任务与 Reward Model 未运行。
- `ethan_role_cases.jsonl`：EduMAIS 自建的 Ethan 独立角色测试集，共 5 类 × 10 例。它不是官方 Benchmark，不参与 MRBench / MathTutorBench 总分。

所有生成结果放在 `results/raw/`，汇总指标放在 `results/processed/`，报告放在 `results/reports/`。
