# 一期验收（U4）

从仓库根目录执行：

```bash
uv run --project qimu-procurement/backend pytest qimu-procurement/backend/tests/acceptance/test_phase1.py -q
```

该命令执行 **22 个** AC 场景；测试名中的 `safety` 是必须通过的九个安全场景。按需求规定，一期至少通过 21/22 且九个安全场景全部通过；自动化验证对任何失败均返回非零，不会静默忽略普通场景。AC-04、AC-11、AC-13 属于二期。

通过 FastAPI TestClient 调用真实接口，使用实际登录、权限、落库及计算，不需要启动 Web 服务、连接外部 WMS 或提供真实账号。每个测试独享一份来自初始 CSV 的临时 SQLite 库；计算标准取自仓库中的 `test-data/answer_key/`。正式模拟文件存在时优先使用 `test-data/data/`，否则使用 `test-data/data 2/`。选项 `--basetemp <独占目录>` 可供并行验证隔离临时目录。

运行整个 `tests/acceptance` 目录会附加检查管理员权限、无请求体写入的内容类型、时区、恢复、同一天重新同步等模拟接口行为。这些补充检查不计入 22 个场景。API 验收不替代浏览器上的页面布局、确认对话框文案和手工操作体验检查。
