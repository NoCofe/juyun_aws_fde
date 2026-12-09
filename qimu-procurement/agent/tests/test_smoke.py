"""冒烟测试：确认测试命令能运行、依赖能导入（不调用 Bedrock 或网络）。"""

import importlib


def test_dependencies_import() -> None:
    for name in ("strands", "bedrock_agentcore.runtime", "mcp"):
        assert importlib.import_module(name) is not None
