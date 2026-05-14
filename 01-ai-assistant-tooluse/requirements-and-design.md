# 通用 AI 助手 (Tool-Use) — 需求与设计文档

## 1. 项目概述

一句话定位：一个支持联网搜索、计算、天气查询等工具调用的对话助手，让 LLM 自主选择工具完成任务。

- **目标用户**：需要 AI 能实时获取外部信息并执行操作的终端用户
- **核心价值**：通过 Function Calling / Tool-Use 打破 LLM 知识截止日期和纯文本能力限制，将对话扩展为"思考+行动"循环

## 2. 功能需求

### MVP 核心功能

| 功能 | 描述 |
|------|------|
| 对话管理 | 多轮对话上下文维护，消息历史增删 |
| 工具注册与调度 | 开发者声明工具签名（名称、参数、描述），LLM 自主选择调用 |
| 联网搜索 | 调用搜索引擎 API（如 SerpAPI/Bing），返回结构化结果 |
| 计算器 | 四则运算 / 数学表达式求值（sandboxed eval） |
| 天气查询 | 通过位置查询实时天气（如 OpenWeatherMap） |
| 工具结果回填 | 工具返回结果自动注入下一轮对话供 LLM 总结 |

### 扩展功能

- 文件读写工具
- 图片生成工具（DALL-E / Stable Diffusion）
- 数据库查询工具
- 自定义工具插件热加载
- Token 用量统计与成本控制

## 3. 架构设计

```
┌─────────────────────────────────────────────────────┐
│                    用户界面                          │
│          (CLI / Web Chat / API)                     │
└──────────────┬──────────────────────────────────────┘
               │  HTTP / WebSocket
┌──────────────▼──────────────────────────────────────┐
│                 Orchestrator                        │
│   - 对话历史管理   - 工具路由   - 结果组装           │
└──────┬──────────────────────────────────┬───────────┘
       │                                  │
┌──────▼──────┐                  ┌────────▼────────┐
│  LLM 适配层  │                  │    工具注册表    │
│ - OpenAI    │                  │  name → handler  │
│ - Claude    │                  │  参数校验 schema  │
│ - 多模型切换 │                  │  超时 & 重试     │
└─────────────┘                  └────────┬────────┘
                                          │
                          ┌───────────────┼───────────────┐
                          │               │               │
                    ┌──────▼───┐   ┌──────▼───┐   ┌──────▼───┐
                    │ 搜索工具   │   │ 天气工具   │   │ 计算工具   │
                    │ SerpAPI   │   │ WeatherAPI│   │ math.js   │
                    └──────────┘   └──────────┘   └──────────┘
```

### 模块划分

- **Orchestrator**: 核心调度，负责消息组装、工具选择循环、结果格式化
- **LLM Adapter**: 统一 LLM 调用接口，封装不同厂商 API 差异
- **Tool Registry**: 以装饰器/注册模式管理工具函数，自动生成 OpenAI-style function schema
- **Executor**: 沙箱执行工具函数，超时控制、错误捕获
- **Memory**: 对话历史存储（内存 / Redis / SQLite）

## 4. 技术栈建议

| 层级 | 技术选型 |
|------|----------|
| 语言 | Python 3.11+ |
| LLM SDK | `openai` / `anthropic` |
| Web 框架 | FastAPI (后端) / Next.js (前端) |
| 工具执行 | `asyncio` + `concurrent.futures` 超时控制 |
| Schema 校验 | `pydantic` |
| 搜索 | `serpapi` / `googlesearch-python` |
| 天气 | `pyowm` / 直接 REST 调用 |
| 日志 | `loguru` |

## 5. 数据流

```
用户输入
  → Orchestrator 构建 messages 列表（含 system prompt）
  → LLM Adapter 调用 chat completion（含可用 tools）
  → LLM 返回 text OR tool_call（name + arguments）
  → 若为 text：直接回复用户
  → 若为 tool_call：
      → Tool Registry 查找 handler
      → Executor 沙箱执行工具
      → 结果作为 tool_result 追加到 messages
      → 再次调用 LLM（让 LLM 总结工具结果）
      → 循环直至 LLM 返回 text 或达到最大轮次
```

## 6. 关键设计决策

| 决策 | 选项 | 选择理由 |
|------|------|----------|
| 工具调用模式 | 同步 vs 流式 | MVP 用同步，简单可靠；后续可升级流式 SSE |
| 工具 Schema 生成 | 手动声明 vs 自省 | 使用 pydantic + 装饰器自动从函数签名生成，减少重复 |
| 工具执行沙箱 | subprocess vs 同进程 | MVP 同进程 + try/except，后续用 `nsjail` 或 Docker 隔离 |
| 对话存储 | 内存 vs 数据库 | MVP 用内存 dict / LRU cache；生产用 Redis |
| 工具调用轮次上限 | 固定值 | 设 5 轮防止无限循环，可配置 |
