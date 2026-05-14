# 项目 10：MCP 服务器

## 1. 项目概述

实现一套 MCP（Model Context Protocol）服务器，为 AI 助手提供标准化的文件系统、数据库、API 网关等工具，使 AI 能够通过统一协议安全地操作外部资源。

- **目标用户**：AI 应用开发者、需要为 AI 集成外部工具的团队
- **核心价值**：通过标准协议解耦 AI 与工具，实现工具的热插拔和安全管理

---

## 2. 功能需求

### MVP 核心功能

| 模块 | 功能 | 说明 |
|------|------|------|
| 协议实现 | MCP 协议核心 | 实现 JSON-RPC 基础的 MCP 协议，支持 `tools/list`、`tools/call`、`resources/list`、`resources/read` |
| 文件系统工具 | 文件读写 | `read_file`、`write_file`、`list_directory`、`search_files` |
| 数据库工具 | SQL 查询 | `query_database`、`list_tables`、`describe_table` |
| HTTP 工具 | API 请求 | `http_get`、`http_post`，支持自定义 headers |
| Shell 工具 | 命令执行 | `run_command`（带沙箱和超时） |
| 工具注册 | 动态注册 | 工具可按模块注册，支持启动时扫描和运行时注册 |
| 安全鉴权 | 权限控制 | 工具级别白名单、操作审批机制 |

### 扩展功能

- 流式传输（Streamable HTTP）
- 工具调用进度通知
- 资源订阅（resource subscription）
- Prompt 模板管理
- 多传输层支持（Stdio / SSE / WebSocket）
- 插件系统（第三方工具扩展）
- 审计日志

---

## 3. 架构设计

### 系统架构（文本描述）

```
┌────────────────────────────────────────────────────────────┐
│                    AI Client (Host)                        │
│   ┌─────────────┐  ┌──────────┐  ┌──────────────────┐    │
│   │ Claude      │  │ VS Code  │  │ Custom App       │    │
│   └──────┬──────┘  └────┬─────┘  └────────┬─────────┘    │
│          │               │                 │              │
└──────────┼───────────────┼─────────────────┼──────────────┘
           │      MCP Protocol (JSON-RPC over Stdio/SSE)
           ▼               ▼                 ▼
┌────────────────────────────────────────────────────────────┐
│                    MCP Server                               │
│                                                             │
│  ┌─────────────────────────────────────────────────────┐  │
│  │              Transport Layer                        │  │
│  │  StdioServer  │  SSEServer  │  WebSocketServer     │  │
│  └──────────────────────┬──────────────────────────────┘  │
│                         ▼                                  │
│  ┌─────────────────────────────────────────────────────┐  │
│  │           Protocol Handler (JSON-RPC)               │  │
│  │  tools/list │ tools/call │ resources/list │ ...    │  │
│  └──────────────────────┬──────────────────────────────┘  │
│                         ▼                                  │
│  ┌─────────────────────────────────────────────────────┐  │
│  │               Tool Registry                         │  │
│  │   ┌──────────┐ ┌──────────┐ ┌──────────┐          │  │
│  │   │  File    │ │  DB      │ │  HTTP    │  ...     │  │
│  │   │  Tools   │ │  Tools   │ │  Tools   │          │  │
│  │   └──────────┘ └──────────┘ └──────────┘          │  │
│  └──────────────────────┬──────────────────────────────┘  │
│                         ▼                                  │
│  ┌─────────────────────────────────────────────────────┐  │
│  │            Security & Auth Layer                    │  │
│  │  Permission Check │ Rate Limit │ Audit Log │ Sandbox│  │
│  └─────────────────────────────────────────────────────┘  │
└────────────────────────────────────────────────────────────┘
```

### 模块划分

1. **Transport Layer** — 传输层抽象，支持 Stdio、SSE、WebSocket 等
2. **Protocol Handler** — MCP 协议消息解析与路由（JSON-RPC）
3. **Tool Registry** — 工具注册中心，管理工具定义、参数 schema、调度执行
4. **Tool Implementations** — 各工具的具体实现（文件、数据库、HTTP 等）
5. **Security Layer** — 权限检查、速率限制、沙箱隔离、审计日志
6. **Configuration Manager** — 服务器配置、工具白名单、环境变量管理

---

## 4. 技术栈建议

| 层级 | 技术选型 | 说明 |
|------|----------|------|
| 语言 | TypeScript / Python | TypeScript 适合生态集成（VS Code），Python 适合 AI 场景 |
| 协议框架 | 自实现 / `@modelcontextprotocol/sdk` | 官方 SDK 提供基础协议实现 |
| 运行时 | Node.js 18+ / Python 3.11+ | 取决于语言选择 |
| 序列化 | JSON-RPC | MCP 协议标准 |
| 安全沙箱 | containerized execution / deno | 命令执行需要隔离 |
| 测试 | Vitest / pytest | 协议实现需要严格测试 |
| 文档生成 | OpenAPI / MCP schema 自动生成 | 便于工具发现 |

---

## 5. 数据流

### 核心交互流程：工具调用

```
Client 发送工具调用请求
        │
        ▼
Transport Layer 接收 → 解析为 JSON-RPC Request
        │
        ▼
Protocol Handler 路由 → 匹配到 tools/call
        │
        ▼
Tool Registry 查找工具定义 → 校验参数 schema
        │
        ▼
Security Layer → 权限检查 → 速率限制 → 记录审计日志
        │
        ▼
Tool Implementation 执行
        │
        ├── 同步结果 → 返回 JSON-RPC Response
        └── 流式结果 → 返回多个 JSON-RPC Notification（progress）
```

### 工具注册流程

```
Server 启动 → Configuration Manager 加载配置
        │
        ▼
Tool Registry 扫描内置工具模块 → 解析工具 schema
        │
        ▼
动态加载插件目录中的第三方工具（可选）
        │
        ▼
暴露 tools/list 端点 → Client 发现可用工具
        │
        ▼
Client 按需调用 tools/call
```

---

## 6. 关键设计决策

| 决策 | 选项 | 选择理由 |
|------|------|----------|
| 语言选择 | **TypeScript** | MCP 官方 SDK 对 TS 支持最好，VS Code / Claude Desktop 生态原生对接 |
| 传输协议默认 | **Stdio** | 本地场景最安全、最简，无需网络配置 |
| 流式 vs 非流式 | **两者都支持** | 短工具用同步，长任务用流式推送进度 |
| 工具 schema 格式 | **JSON Schema** | MCP 协议标准，兼容 OpenAPI |
| 安全策略 | **白名单 + 审批制** | 默认拒绝所有，工具需要显式授权，重要操作需要用户二次确认 |
| 命令执行沙箱 | **容器级隔离** | Shell 工具风险最高，需在容器或受限环境中执行 |
| 配置方式 | **配置文件（JSON/YAML）+ 环境变量** | 支持静态配置和运行时覆盖 |

---

## 7. 开发路线图

1. **P0** — MCP 协议核心（JSON-RPC 消息处理）+ Transport Layer（Stdio）
2. **P1** — File Tools + DB Tools + Tool Registry（含 schema 校验）
3. **P2** — Security Layer（权限 + 审计）+ HTTP Tools
4. **P3** — 流式传输 + 插件系统 + WebSocket Transport
