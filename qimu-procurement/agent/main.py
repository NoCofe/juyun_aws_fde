"""AgentCore Runtime 的入口文件（agentcore.json 的 entrypoint）。

Runtime 容器里要监听 0.0.0.0:8080；本机开发用 `python -m qimu_agent.app`（默认只监听 127.0.0.1）。
"""

import os

from qimu_agent.app import main

if __name__ == "__main__":
    os.environ.setdefault("QM_AGENT_HOST", "0.0.0.0")  # noqa: S104 - Runtime 容器内必须监听全部地址
    main()
