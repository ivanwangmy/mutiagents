# 教学互动验证记录

此目录是 2026-12-07 本机隔离评测的可提交副本，只包含合成学生输入、真实模型公开回答、脱敏调用诊断、用量账本、冻结条件和测试结果。不包含 API Key、本机环境、完整提示词、数据库或真实学生资料。

- `results.json`：所有已运行结果，包括预算中断任务的部分公开回答。
- `runtime.json`、`freeze.json`：运行端点标识、输入、标准与文件哈希；不是模型密钥。
- `budget.json`、`exit.json`、`summary.json`：20 请求 / 30 万 token 新预算、实际消耗及完整性核验。
- `regression.xml`：489 项模拟回归结果，不代表真实模型通过质量验收。

真实执行完成3次任务、1次中断、2次未启动；实际11次请求、135,322 token。主动互动和利用反馈有实例，重复追问、冗长与数学表述问题仍存在，整体未通过。

完整解释见 [真实验收报告](../../TEACHING_INTERACTION_REAL_ACCEPTANCE.md) 和 [全部公开回答](../../TEACHING_INTERACTION_REAL_OUTPUTS.md)。原始 SQLite 和运行日志保留于本机 `backend/data/`，不提交到仓库。其他历史报告引用的本地原始数据也未随本目录发布。
