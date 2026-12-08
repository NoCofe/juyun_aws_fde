# 二期：Amazon Nova 与 Bedrock AgentCore

已实现可部署的意图分类 Runtime 和 Web 后端调用端。**本地验收不创建 AWS 资源，也不调用真实 Nova。**
默认未配置 Runtime ARN 时，应用使用确定性中文解析；不会替换成其他模型。

## 安全边界

Web 后端先校验一期登录和角色。明确的只读问题和允许的草稿操作在本地处理。
遇到含糊的只读问题，后端可以向 AgentCore 发送经固定词表提取的意图特征；
不发送会话、用户编号、供应商名称、采购单号、金额或业务记录。
Nova 只返回枚举类别，不能执行工具，也不能生成金额、规则答案、链接或授权写操作。
真正的数据读取仍由一期服务按用户权限进行。
一次 Runtime 调用使用独立随机会话；运行时不持久化对话。

## 本地测试（无 AWS 帐号）

从仓库根目录：

```sh
uv run --project qimu-procurement/agentcore --locked pytest qimu-procurement/agentcore/tests -q
uv run --project qimu-procurement/backend --locked pytest qimu-procurement/backend/tests/cloud -q
```

Standalone 运行时提供 `GET /ping`、`POST /invocations`，默认端口 8080。
合约参考 [AWS 自定义 FastAPI Runtime](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/getting-started-custom.html)
与 [InvokeAgentRuntime SDK](https://docs.aws.amazon.com/boto3/latest/reference/services/bedrock-agentcore/client/invoke_agent_runtime.html)。

## AWS 培训账户部署（需授权后执行）

1. 确认 AWS 账号、`us-east-1`、本账户 Nova Lite 访问权限及专用执行角色。
   按 [AgentCore 执行角色指南](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-permissions.html)
   限定 ECR 拉取、日志写入；只授予调用区域内 `amazon.nova-lite-v1:0` 的 Bedrock 权限。
   不给 Runtime 采购 REST API、MCP、数据库或 WMS 权限。运行时入站使用 IAM/SigV4，不公开匿名接口。
2. 用已审批的 ECR 目标构建 ARM64，推送后记录不可变 SHA-256 镜像 URI。
   使用 `runtime-stack.yaml`，对指定镜像和已有执行角色创建 CloudFormation 变更集；
   审查后再执行，不需要创建宽权限角色。部署模板参考
   [AWS::BedrockAgentCore::Runtime](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-bedrockagentcore-runtime.html)。
3. 将输出 `RuntimeArn` 写入采购后端的 `QM_AGENTCORE_RUNTIME_ARN`，
   `QM_AGENTCORE_REGION=us-east-1`，后端角色只允许对目标 Runtime 调用 `bedrock-agentcore:InvokeAgentRuntime`。
   使用受管身份或训练账号的安全登录方式，不把密钥写入文件或聊天。
4. 先通过 CLI/SDK 验证 Runtime 只返回已知的读取意图，再用 B01、B02、M01 复验
   越权拒绝、本人确认、经理待审批和响应时间。不要把本地 mock 的成绩当作 AWS 延迟。
   未经身份联调不要向 Quick 或外部客户端开放真实数据。

## 试用成本测算（仅新增推理层）

举例：28 人 × 20 次/日 × 22 日 = 12,320 次月问答。保守假设每次均调用 Nova、
400 输入 token、20 输出 token、2 vCPU × 5 秒、2 GB × 65 秒（含空闲期）。
按 AWS 公示的 [AgentCore 计费](https://aws.amazon.com/bedrock/agentcore/pricing/)
和 [Nova Lite 示例价](https://aws.amazon.com/blogs/machine-learning/effective-cost-optimization-strategies-for-amazon-bedrock/)：
以 ARM v2 消费价约算 CPU 4.37 美元、内存 7.52 美元、模型约 0.35 美元，总计约 **12.24 美元/月**。
这不是 AWS 完整试用账单，未计采购网站主机、数据库、ECR、日志、网络、Quick 许可及税费；
以拟部署地区的实际用量、架构和预算告警验证全栈是否低于 100 美元/月。
