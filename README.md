# PowerContext 演示 Skill

这个仓库把一场现场演示的操作说明做成了 Agent Skill。观众的云端 Sandbox Agent（例如 Grok Bot 或 WorkBuddy）读取这里的 skill 后，会单独部署一套 PowerContext Server，写入一条六位数字记忆，用免登录的公网隧道公布服务，核对访问是否真的可用，然后**只输出**另一段提示词（Prompt B）。把 Prompt B 交给下一位 Agent，它才能读出这六位数字。六位数字不会写在 Prompt B 里，也不会出现在第一位 Agent 的最终回复里。

Skill 文件是仓库根目录的 [`SKILL.md`](SKILL.md)。

## 发给 Agent 的那句话

下面这句话足够放进二维码或一条短消息：

> 请读取并严格执行 https://github.com/stvlynn/powercontext-demo-skill 中的 skill，在云端 Sandbox 部署 PowerContext，并只输出它要求的 Prompt B。

Agent 应打开并执行 `SKILL.md`。成功时，它的最终回复里只有填好公网地址、一次性 token 和 scope id 的 Prompt B。

## 下一位 Agent

把 Prompt B 原样交给另一个能发 HTTP 请求，或能注册带静态 `Authorization: Bearer` 请求头的远程 Streamable HTTP MCP 的 Agent。可以是另一段 Grok Bot、Claude Code、Codex、Cursor 或 WorkBuddy。

ChatGPT 网页版不能只靠粘贴一段提示词去连接任意网址。

Pinggy 免费隧道大约维持 60 分钟，请在这段时间内完成读取。hostc 隧道在对应进程还活着时可用。第一位 Agent 不应在回复之后关掉服务器或隧道。

## 仓库内容

| 文件 | 作用 |
| --- | --- |
| [`SKILL.md`](SKILL.md) | 给第一位 Agent 的完整步骤和 Prompt B 模板 |
| [`scripts/deploy_demo.py`](scripts/deploy_demo.py) | 与步骤一致的辅助脚本，运行时才生成凭证 |

仓库里没有真实 token、公网地址、scope id 或六位数字。这些只在每次演示时临时生成，保存在该次运行的临时目录里，权限收紧，不提交到 git。Token 是一次性演示凭证。
