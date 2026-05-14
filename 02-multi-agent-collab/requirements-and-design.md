# 多智能体协作系统 — 需求与设计文档

## 1. 项目概述

一句话定位：设计两个以上 Agent（如 Planner、Executor、Reviewer）协作完成复杂任务，展示 Multi-Agent 架构设计与 Agent 间通信。

- **目标用户**：需要拆解复杂任务并分步骤执行的开发者 / 研究者
- **核心价值**：将单 Agent 难以处理的复杂任务分解为多角色协作流程，提高任务完成质量和可解释性

## 2. 功能需求

### MVP 核心功能

| 功能 | 描述 |
|------|------|
| Agent 角色定义 | 预定义 Planner/Executor/Reviewer 等角色，各有独立 system prompt |
| 任务分解 | Planner 将用户请求拆解为子任务 DAG |
| 子任务执行 | Executor 逐一执行子任务，调用工具或生成代码 |
| 结果审查 | Reviewer 检查 Executor 输出质量，标记通过/驳回 |
| 循环迭代 | 驳回后 Executor 重做，最多 N 轮 |
| 结果聚合 | 全部子任务通过后，Planner 汇总输出最终答案 |

### 扩展功能

- 动态角色注册（用户自定义 Agent）
- Agent 间辩论 / 投票机制
- 可视化的任务 DAG 看板
- Agent 运行日志审计
- 子任务并行调度
- 记忆共享（Agent 间上下文传递）

## 3. 架构设计

```
                        ┌─────────────┐
                        │   用户请求   │
                        └──────┬──────┘
                               │
                    ┌──────────▼──────────┐
                    │     Orchestrator    │
                    │   - 任务生命周期管理  │
                    │   - 消息路由         │
                    │   - 状态持久化        │
                    └──────────┬──────────┘
                               │
          ┌────────────────────┼────────────────────┐
          │                    │                    │
    ┌─────▼──────┐     ┌──────▼──────┐     ┌──────▼─────┐
    │  Planner   │     │  Executor   │     │  Reviewer  │
    │ - 分解任务  │────▶│ - 执行步骤  │────▶│ - 质量审查  │
    │ - 编排 DAG │     │ - 调工具   │     │ - 通过/驳回 │
    └────────────┘     └─────────────┘     └────────────┘
                              │                    │
                              │    驳回，附原因      │
                              ◄────────────────────┘
```

### 模块划分

- **Orchestrator**: 接收用户请求，调度 Agent 工作流，维护全局状态
- **Planner Agent**: 分析任务、拆分子任务、输出 DAG（JSON 格式步骤列表）
- **Executor Agent**: 根据 DAG 步骤生成并执行具体操作（代码/工具调用/文本）
- **Reviewer Agent**: 根据质量准则（正确性、完整性、风格）审查 Executor 输出
- **Message Bus**: Agent 间通信管道，支持 publish/subscribe
- **State Store**: 持久化任务状态、中间结果、最终输出

## 4. 技术栈建议

| 层级 | 技术选型 |
|------|----------|
| 语言 | Python 3.11+ |
| LLM SDK | `openai` / `anthropic` |
| Agent 框架基础 | 自建（轻量）或参考 LangGraph / CrewAI 设计 |
| 通信 | asyncio.Queue / Redis PubSub |
| 状态存储 | SQLite / PostgreSQL |
| 任务 DAG | 简单 dict 表示，无需额外 DAG 库 |
| API 层 | FastAPI |
| 日志追踪 | `structlog` + `trace_id` |

## 5. 数据流

```
1. 用户提交请求 → Orchestrator 创建 Task (含 trace_id)
2. Orchestrator 调用 Planner Agent
     → Planner 分析并输出 [Step1, Step2, Step3]
3. Orchestrator 按序（或并行）派发子任务给 Executor
4. Executor 执行子任务：
     a. 生成回复文本或调用工具
     b. 输出  (result, artifacts)
5. Reviewer 审查 Executor 输出：
     a. 通过 → 标记子任务完成
     b. 驳回 → 附原因，Executor 重试（最多 N 次）
6. 全部子任务完成后，Orchestrator 调用 Planner 汇总结果
7. 返回最终答案给用户
```

## 6. 关键设计决策

| 决策 | 选项 | 选择理由 |
|------|------|----------|
| Agent 间通信 | 直接函数调用 vs 消息队列 | MVP 用直接调用（同步）；并发场景升级为消息队列 |
| 任务 DAG 表示 | 图数据库 vs JSON | JSON 步骤列表足够，简单可序列化 |
| 审查严格度 | 硬性 N 轮驳回上限 | 设 3 轮上限+1 轮强制通过，防止无限循环 |
| Agent 共享上下文 | 全部历史 vs 摘要 | 传递完整历史会快速膨胀token，MVP 用完整历史，后续切换为摘要+压缩 |
| 角色划分粒度 | 固定角色 vs 动态角色 | MVP 固定 Planner/Executor/Reviewer 三个角色，后续支持用户自定义 |
