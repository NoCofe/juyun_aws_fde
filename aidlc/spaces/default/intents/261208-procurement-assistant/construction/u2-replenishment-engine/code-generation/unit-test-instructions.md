# 单元测试说明：U2 u2-replenishment-engine

## 测试框架

- pytest（通过 uv 临时提供，不需要本单元的 `pyproject.toml`）
- Python 3.12，只用标准库

## 运行本单元的测试（从工作区根目录执行）

```bash
uv run --no-project --python 3.12 --with pytest python -m pytest -o pythonpath=qimu-procurement/backend qimu-procurement/backend/tests/engine -q
```

## 测试范围（Minimal 策略：每条规则 1 个，加标准答案对照）

| 测试 | 覆盖 |
|-|-|
| 补货判断（含等于最低库存） | R-01、FR2.1 |
| 补货量 | R-02、FR2.2 |
| 在途合并（WMS + 本系统） | R-14、FR2.10 |
| 覆盖率四舍五入 4 位 | R-06 |
| 起订额选取和下一条 | R-04、FR2.4、FR3.4、AC-22 |
| 数据过期判断 | R-15 |
| 6 家供应商对照 `expected_po_summary.csv` | FR4.2、FR14.3、AC-01、AC-09、AC-16 |
| 14 行对照 `expected_po_lines.csv` | FR4.1、FR4.2、AC-02 |
| 凑不够：明光灯饰差 3,570、三个选项、不出方案 | R-08、FR2.8、AC-06 |
| 停产商品只在 `excluded` | R-09、FR2.9、AC-07 |
| 不补货原因：在途足够、已有本系统采购单在途 | FR3.3、AC-10、AC-15 |
| 同样输入结果相同 | FR2.11、NFR2 |

## 覆盖率目标

mvp 方案的 80% 行覆盖率下限由 Build and Test 在组装后的完整测试套件上测量；本命令不设覆盖率阈值。

## 模拟和测试数据

不使用模拟库。测试数据由 `tests/engine/fixtures.py` 从 `test-data/` 的 CSV 读取（优先 `test-data/data/`，不存在时读 `test-data/data 2/`），金额转成 `Decimal`。
