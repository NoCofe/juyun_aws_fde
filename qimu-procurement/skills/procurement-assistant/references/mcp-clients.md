# 栖木采购 MCP：本地客户端配置

## 服务和短期凭据

按项目 README 启动已初始化的后端。本机试用时仅绑定 `127.0.0.1`，端点为
`http://127.0.0.1:8000/mcp`（端口按实际配置）。服务使用官方 Python SDK 的
[Streamable HTTP](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports)
传输，返回 JSON，不开启 SSE GET 或有状态传输会话。

服务端从 `QM_MCP_SIGNING_KEY` 读取至少 32 字符的独立高熵密钥；没设置有效密钥时不启用 MCP。
请私下生成随机密钥并放入服务端环境或不提交的配置，不能把密钥发给客户端。默认仅允许
`localhost`、`127.0.0.1` 和 `[::1]` 主机；明确部署的主机（含非默认端口时的端口号）配置到
`QM_MCP_ALLOWED_HOSTS`（逗号分隔，运行时环境变量）。客户端若发送 `Origin`，
必须在 `QM_MCP_ALLOWED_ORIGINS` 的精确来源列表内（逗号分隔，包含协议和非默认端口）。
未添加来源时拒绝任何带 `Origin` 的请求。Host/Origin 配置变更后重启服务。

先在栖木采购网页登录本人账号，从网页面板取得**只读 MCP 令牌**。REST 签发接口
`POST /api/v1/mcp-token` 仅供受信任应用用原登录会话调用，需
`Content-Type: application/json`，不需要请求体；不要让第三方客户端调用登录或签发接口。
MCP 令牌有效期最多一小时且不会超过原会话；原会话注销、过期、账号停用或角色变化时旧令牌失效。
客户端仅将只读令牌放在 `Authorization: Bearer …` 中，不使用 URL、Cookie、原登录令牌、
OAuth 提供者密钥或服务签名密钥。不要把令牌写进项目、聊天消息、命令参数或日志；
使用操作系统密钥链或由受信任环境向客户端注入，过期后重新取得。

## 线上地址

部署到 AWS 后（见 [部署说明](../../../deploy/README.md)），MCP 随后端经 CloudFront 用 HTTPS 提供：
`https://<CloudFront 域名>/mcp`，例如 `https://d1234abcd.cloudfront.net/mcp`。域名在部署时由
`deploy/scripts/01-web-stack.sh` 打印，也保存在 SSM 参数 `/qimu/web/domain`。部署脚本按这个域名写入
后端的 `QM_MCP_ALLOWED_HOSTS`（主机白名单）和 `QM_AGENT_TOOL_URL`（Agent 调用工具的地址），
不需要手工配置。令牌仍从线上网页登录后在「MCP 客户端连接」取得，只读，最长一小时；
线上地址只用 HTTPS，不要改用 EC2 地址或 HTTP。下文示例里的本机地址换成线上地址即可。

知识工具 `procurement_knowledge(query)` 接受不超过 240 字的简短主题，例如「什么是再订货点？」。
返回已核实的回答和出处，或说明没有依据；模拟案例会明确标注，不能当作真实客户数据或本公司制度。
它不打开用户提供的链接，也不查询真实客户或账户。业务查询工具仍遵守原有角色和供应商权限。

## Kiro IDE / Kiro CLI

在工作区的 `.kiro/settings/mcp.json`（只对本工作区生效）或用户级 `~/.kiro/settings/mcp.json` 中添加
远程服务器，令牌用 `${QIMU_MCP_TOKEN}` 引用环境变量，不写实际值：

```json
{
  "mcpServers": {
    "qimu-procurement": {
      "url": "https://<CloudFront 域名>/mcp",
      "headers": { "Authorization": "Bearer ${QIMU_MCP_TOKEN}" },
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

- 本机试用时把 `url` 换成 `http://127.0.0.1:8000/mcp`（Kiro 只允许 localhost 使用 HTTP）。
- 在启动 Kiro 的受信任环境设置 `QIMU_MCP_TOKEN`。Kiro 只展开已批准的环境变量：首次保存配置时
  按提示批准，或在 Kiro 设置里搜索「Mcp Approved Env Vars」加入 `QIMU_MCP_TOKEN`。
- 这个配置文件不要提交令牌；令牌过期（最长一小时）后重新取得并更新环境变量，再重连服务器。
- `autoApprove` 保持为空，每次工具调用由用户确认；只读令牌看不到也调不了生成草稿等写工具。
- 把本 skill 目录放到工作区 `.kiro/skills/procurement-assistant/`（保留 `references/`），在 Kiro 里
  试问「今天该补哪些货？」「多少钱的采购单要经理批？」。
  详见 [Kiro MCP 配置](https://kiro.dev/docs/mcp/configuration/)。

## Codex CLI / IDE

在支持 Streamable HTTP 的 Codex 本地客户端配置中添加：

```toml
[mcp_servers.qimu_procurement]
url = "http://127.0.0.1:8000/mcp"
bearer_token_env_var = "QIMU_MCP_TOKEN"
enabled_tools = ["replenishment_overview", "replenishment_plan", "pending_approvals", "procurement_policy", "procurement_knowledge"]
```

在启动客户端的受信任环境设置 `QIMU_MCP_TOKEN`，不要把令牌内容写进 TOML。
如果使用 Codex skill，把本 skill 目录安装到客户端支持的技能位置，保留 `references/`。
用 `codex mcp list` 检查注册，再用本人账号试查。详见 [Codex MCP 官方配置](https://developers.openai.com/codex/mcp)。

## Claude Code

在本机受信任的 MCP 配置中使用变量引用，不存实际令牌：

```json
{
  "mcpServers": {
    "qimu-procurement": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp",
      "headers": { "Authorization": "Bearer ${QIMU_MCP_TOKEN}" }
    }
  }
}
```

从已注入该变量的环境运行 Claude Code，在 `/mcp` 检查连接。此示例针对本地 Claude Code，
不等同于 claude.ai 网页的远程连接器或 Claude Desktop 的安装验证。
详见 [Claude Code MCP 官方文档](https://code.claude.com/docs/en/mcp#environment-variable-expansion-in-mcpjson)。

## AWS Quick（原 Quick Suite）

AWS Quick **桌面端本地连接器**支持 Streamable HTTP URL 和保存为秘密的请求头。尝试
`Create → Local connector → Remote`，设为同一台设备能访问的 MCP URL，
将 `Authorization` 值设置成 `Bearer <只读 MCP 令牌>` 并标记为秘密。到期需要手动更换。
用只读补货查询测试，不应发现采购写操作。参见
[AWS Quick 本地连接器](https://docs.aws.amazon.com/quick/latest/userguide/integrations-connectors.html#mcp-servers)。

**Quick 云连接器尚不支持本项目当前这种预发短期凭据的接入方式**：本服务未提供 Quick 云
连接器需要的 OAuth 发现、签发与刷新服务。共享云连接还需要可达的受信 HTTPS 端点或合规 VPC
连通以及身份映射，不能用测试账号、关闭认证或共享通用令牌替代。参见
[AWS Quick 云 MCP 官方配置](https://docs.aws.amazon.com/quick/latest/userguide/mcp-integration.html)。
上述客户端配置按官方文档编写；本仓库验证覆盖官方 Python SDK 握手、列工具、调用和权限隔离，
不代表已在 Quick、Kiro、Codex 或 Claude 用户账号中配置、试用或完成 AWS 部署。
