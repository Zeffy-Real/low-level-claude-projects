# 项目 06: AI 工作流引擎

## 1. 项目概述

- **一句话定位**：声明式定义 AI 工作流，将 LLM 调用、工具执行、条件分支编排为有向无环图（DAG），支持并行与循环。
- **目标用户**：需要构建复杂多步骤 AI 管线的开发者，如自动化报告生成、多步 RAG、Agent 协作流程。
- **核心价值**：将 AI 流程从"硬编码脚本"提升为"可声明、可观测、可复用"的 DAG 工作流。

## 2. 功能需求

### MVP 核心功能

| 功能 | 描述 |
|------|------|
| DAG 定义 | YAML/JSON 声明节点和边；支持 start/end 标记 |
| 节点类型 | LLM 节点、Tool 节点、Condition 节点、Code 节点 |
| 条件分支 | 基于 LLM 输出或变量值路由到不同下游 |
| 并行执行 | 无依赖关系的节点可同时运行 |
| 状态管理 | 节点间通过上下文对象传递数据 |
| 可观测性 | 节点执行状态、耗时、输入/输出快照 |
| 持久化 | 工作流定义和运行记录保存到数据库 |

### 扩展功能

- 循环/迭代节点（基于数组或直到条件满足）
- 子工作流嵌套
- 人工审批节点（暂停等待外部输入）
- 重试与错误处理策略
- Webhook 触发和回调
- 可视化编辑器

## 3. 架构设计

```
┌─────────────────────────────────────────────────────┐
│               API / CLI / Web 层                     │
│  创建工作流 / 触发运行 / 查询状态                   │
└────────────────────┬────────────────────────────────┘
                     │
┌────────────────────▼────────────────────────────────┐
│               Workflow Engine (核心引擎)             │
│                                                      │
│  ┌──────────────┐   ┌──────────────────────────┐    │
│  │   Scheduler   │   │    State Manager         │    │
│  │ 拓扑排序 +    │   │   上下文传播 + 变量存储   │    │
│  │ 并行调度      │   │                          │    │
│  └──────┬───────┘   └──────────────────────────┘    │
│         │                    ↑                       │
│  ┌──────▼────────────────────┴────────┐             │
│  │         Node Executor              │             │
│  │  ┌────┐ ┌────┐ ┌────────┐ ┌────┐  │             │
│  │  │LLM │ │Tool│ │Condition│ │Code│  │             │
│  │  └────┘ └────┘ └────────┘ └────┘  │             │
│  └───────────────────────────────────┘             │
└─────────────────────────────────────────────────────┘
```

### 模块划分

- **Workflow Parser**：加载 YAML/JSON 定义，校验 DAG（无环、节点类型合法、参数完整）。
- **Scheduler**：拓扑排序，确定执行顺序；对无依赖节点分配并行执行。
- **Node Executor**：根据节点类型分发执行：
  - LLM Node：调用 LLM API，注入 prompt 模板
  - Tool Node：调用注册的外部工具函数
  - Condition Node：评估表达式，返回 true/false 决定路由
  - Code Node：执行用户自定义脚本（JS/Python 沙箱）
- **State Manager**：维护全局上下文 Map，节点可读写；支持变量插值 `{{node.output.field}}`。
- **Observer**：发射事件（node_start, node_end, workflow_end），供日志、监控、回调消费。

## 4. 技术栈建议

| 层 | 建议 |
|----|------|
| 语言 | TypeScript (Node.js) |
| 运行时 | Node.js 20+ (worker_threads 做并行) |
| LLM SDK | @anthropic-ai/sdk |
| 序列化 | YAML + JSON Schema 校验 |
| 数据库 | SQLite (MVP) / PostgreSQL (生产) |
| 任务队列 | BullMQ (需要持久化排队时) |
| 测试 | Vitest |
| API 框架 | Hono / Fastify |

**关键依赖**：
- `zod` — 工作流定义运行时校验
- `ts-pattern` — 节点类型匹配
- `pino` — 结构化日志

## 5. 数据流

### 核心交互流程

```
用户提交工作流定义 YAML：

workflow:
  nodes:
    - id: summarize
      type: llm
      prompt: "总结以下内容：{{input.text}}"
    - id: translate
      type: llm
      prompt: "翻译成英文：{{summarize.output}}"
    - id: save
      type: tool
      tool: save_to_file
      depends_on: [translate]
  start: summarize
  end: save

执行流程：
 1. Parser 校验 → 生成 DAG 对象
 2. Scheduler 拓扑排序: [summarize] → [translate] → [save]
 3. Executor 串行执行各节点
 4. State Manager 传播每个节点的输出
 5. 执行结束后返回最终结果
```

### 并行场景

```yaml
- id: search_web
  type: tool
  tool: web_search
- id: search_db
  type: tool
  tool: db_query
- id: merge
  type: llm
  depends_on: [search_web, search_db]
  # search_web 和 search_db 并行执行
```

## 6. 关键设计决策

| 决策 | 选择 | 理由 |
|------|------|------|
| 工作流定义格式 | YAML 优于代码 DSL | 声明式、易读写、可版本控制、可可视化 |
| 并行模型 | 单进程 worker_threads | 避免分布式复杂度；I/O 密集型 AI 调用已可并行 |
| 上下文传递 | 显式引用 `{{node_id.output.field}}` | 清晰可追溯，易于调试 |
| 错误策略（MVP） | 节点失败 → 整个工作流失败 | 简化实现；后续支持重试/降级 |
| 持久化方式 | 运行时状态存内存 + 事件日志落库 | 保证性能，同时可回放审计 |
