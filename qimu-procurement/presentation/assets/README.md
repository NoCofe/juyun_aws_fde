# 可观测性截图

部署并跑过一轮对话后截图，按下面的文件名放在本目录，幻灯片「上线可观测性」页会自动显示；缺少的图显示「截图待补」。

| 文件名 | 截什么 |
|-|-|
| `cloudwatch-genai.png` | CloudWatch 控制台 GenAI Observability：Agent 列表或会话列表，能看到 Session 编号 |
| `trace-detail.png` | 单条轨迹详情：模型调用和工具调用的 span、耗时、token |
| `agent-runs-page.png` | Web「运行记录」页的会话轨迹（`/agent-runs/<会话编号>`） |

截图前确认画面里没有令牌、密码和访问密钥。
