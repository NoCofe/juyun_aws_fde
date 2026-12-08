# 单元测试说明：U1 u1-backend-core

## 测试框架

- pytest、FastAPI `TestClient`（httpx），依赖由 `qimu-procurement/backend/pyproject.toml` 声明，`uv sync --project qimu-procurement/backend` 安装
- 每个测试使用独立的 SQLite 文件，放在 `qimu-procurement/backend/.pytest-tmp/` 下
- 测试通过环境变量设置 `QM_DEMO_PASSWORD`（`tests/conftest.py` 内设定测试值，不写真实密码）

## 运行本单元的测试（从工作区根目录执行）

```bash
uv run --project qimu-procurement/backend pytest qimu-procurement/backend/tests/core qimu-procurement/backend/tests/identity qimu-procurement/backend/tests/masterdata -q
```

## 测试范围（Minimal 策略）

| 测试 | 覆盖 |
|-|-|
| 建表齐全、金额读回为 Decimal | FR14.1、NFR2 |
| 导入行数和关键值 | FR14.1、FR14.3 |
| 恢复初始数据 | FR13.3 |
| OPEN 在途合计、导入后增加 | FR10.2、ADR-004 |
| 同步时间取最早一行、检查日独立 | FR3.2、FR10.4 |
| 登录成功（Cookie 和 Bearer） | FR1.1 |
| 密码错误、未登录 401 | FR1.1、NFR1 |
| 退出后会话失效 | NFR1 |
| 供应商访问权限 | FR1.3、FR1.6 |
| 非 JSON 写请求 400、错误格式 | C4 通用约定 |

## 覆盖率目标

mvp 方案的 80% 行覆盖率下限由 Build and Test 在组装后的完整测试套件上测量；本命令不设覆盖率阈值。

## 模拟和测试数据

不模拟数据库，直接用临时 SQLite 文件。测试数据来自 `test-data/`（优先 `test-data/data/`，不存在时读 `test-data/data 2/`）。
