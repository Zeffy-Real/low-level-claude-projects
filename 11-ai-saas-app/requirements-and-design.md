# 项目 11：AI SaaS 全栈应用

## 1. 项目概述

从零搭建完整的 AI SaaS 全栈应用（以 AI 简历优化器为例），包含前端界面、后端 API、LLM 集成与用户系统，验证 AI SaaS 的完整技术链路。

- **目标用户**：求职者、HR 专业人士
- **核心价值**：利用 AI 自动优化简历/模拟面试，提供即时、个性化的职业发展辅助

---

## 2. 功能需求

### MVP 核心功能

| 模块 | 功能 | 说明 |
|------|------|------|
| 用户系统 | 注册/登录 | 邮箱 + 密码 / Google OAuth |
| 用户系统 | 用量管理 | Free Tier（每月 5 次）/ Pro Tier（无限） |
| 简历优化 | 上传简历 | 支持 PDF/DOCX/TXT 解析 |
| 简历优化 | AI 优化 | 根据目标职位自动重写简历内容 |
| 简历优化 | 导出结果 | 导出优化后的 PDF/DOCX |
| 面试模拟 | 生成问题 | 根据简历和目标岗位生成面试题 |
| 面试模拟 | 回答评分 | AI 对用户回答进行评估和反馈 |

### 扩展功能

- 多语言简历优化
- ATS（Applicant Tracking System）评分预测
- 批量简历优化（企业版）
- 支付集成（Stripe）
- API 开放给第三方
- 历史版本管理

---

## 3. 架构设计

### 系统架构（文本描述）

```
┌─────────────────────────────────────────────────────────────┐
│                   Frontend (Next.js)                        │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐ │
│  │  Landing │  │ Dashboard│  │ Resume   │  │ Interview│ │
│  │  Page    │  │          │  │ Editor   │  │ Simulator│ │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘ │
│                    │              │               │         │
│              ┌─────┴──────────────┴───────────────┴──┐    │
│              │         API Client (axios/swr)        │    │
│              └─────────────────┬─────────────────────┘    │
└────────────────────────────────┼──────────────────────────┘
                                 │ HTTP / WebSocket
┌────────────────────────────────┼──────────────────────────┐
│            Backend (Next.js API Routes / FastAPI)          │
│                                │                           │
│  ┌─────────────────────────────▼──────────────────────┐  │
│  │               API Gateway / Router                 │  │
│  └──┬──────────┬──────────┬──────────┬────────────┬───┘  │
│     │          │          │          │            │       │
│  ┌──▼──┐  ┌────▼────┐ ┌──▼──┐  ┌───▼────┐  ┌────▼───┐  │
│  │Auth │  │ Resume  │ │Intrv│  │ User   │  │ Billing│  │
│  │     │  │ Service │ │Svc  │  │ Service│  │ Service│  │
│  └──┬──┘  └────┬────┘ └──┬──┘  └───┬────┘  └────┬───┘  │
│     │          │         │         │             │       │
│  ┌──▼──────────▼─────────▼─────────▼─────────────▼───┐  │
│  │              LLM Integration Layer                 │  │
│  │   Prompt Templates │ Response Parser │ Cache       │  │
│  └──────────────────────┬────────────────────────────┘  │
└─────────────────────────┼───────────────────────────────┘
                          │
┌─────────────────────────▼───────────────────────────────┐
│                    External Services                     │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌────────┐ │
│  │  OpenAI  │  │  Supabase│  │  Stripe  │  │  Resend│ │
│  │  /Claude │  │  (DB +   │  │(Payment) │  │ (Email)│ │
│  │          │  │   Auth)  │  │          │  │        │ │
│  └──────────┘  └──────────┘  └──────────┘  └────────┘ │
└─────────────────────────────────────────────────────────┘
```

### 模块划分

1. **Frontend App** — Next.js 全栈应用，包含页面路由、组件库、状态管理
2. **Auth Module** — 用户认证（JWT / Session）、OAuth 集成
3. **Resume Service** — 简历解析（PDF/DOCX）、结构化存储、AI 优化逻辑
4. **Interview Service** — 面试题生成、回答评估、评分逻辑
5. **User Service** — 用户管理、用量追踪、订阅管理
6. **Billing Service** — 支付集成、定价计划、订单管理
7. **LLM Integration Layer** — Prompt 模板管理、模型调用、响应解析、缓存

---

## 4. 技术栈建议

| 层级 | 技术选型 | 说明 |
|------|----------|------|
| 前端框架 | Next.js 14+ (App Router) | 全栈 React，SSR/SSG 支持好 |
| UI 组件 | shadcn/ui + Tailwind CSS | 美观、可定制、开发效率高 |
| 状态管理 | React Query (TanStack Query) | 服务端状态缓存、自动重验证 |
| 后端语言 | TypeScript (Next.js API Routes) | 前后端统一语言，减少上下文切换 |
| 数据库 | PostgreSQL (via Supabase) | 关系型数据库，自带 Auth 和 Storage |
| ORM | Prisma | 类型安全、Schema 优先 |
| LLM SDK | Anthropic SDK / OpenAI SDK | 模型调用 |
| 认证 | NextAuth.js (Auth.js) | 支持多种 OAuth Provider |
| 支付 | Stripe | 订阅管理成熟方案 |
| 文件存储 | AWS S3 / Supabase Storage | 简历文件存储 |
| 部署 | Vercel | Next.js 原生部署平台 |

---

## 5. 数据流

### 核心交互流程：简历优化

```
用户上传简历（PDF/DOCX）
        │
        ▼
Frontend → POST /api/resume/optimize
        │
        ▼
Resume Service:
  ① 解析文件 → 提取文本 + 结构化字段（experience, education, skills）
  ② 存储原始版本到 DB
  ③ 调用 LLM Integration Layer
        │
        ▼
LLM Integration:
  ① 加载 Prompt Template（简历优化模板）
  ② 填入：原始内容 + 目标岗位 + 用户偏好
  ③ 调用 LLM（OpenAI / Claude）
  ④ 解析响应 → 结构化优化建议
  ⑤ 写入缓存（相同输入命中缓存）
        │
        ▼
Resume Service:
  ④ 保存优化版本到 DB
  ⑤ 返回优化结果给前端
        │
        ▼
Frontend 展示 diff 对比 → 用户确认/编辑 → 导出 PDF
```

### 用户用量检查流程

```
用户发起请求 → API Route Middleware:
  ① 解析 JWT → 获取用户 ID
  ② 查询 User Service → 本月使用次数
  ③ 检查 Free Tier 限额（5 次/月）
        │
  未超限 → 继续处理 → 请求完成后 +1 count
  已超限 → 返回 402 Payment Required → 引导升级
```

---

## 6. 关键设计决策

| 决策 | 选项 | 选择理由 |
|------|------|----------|
| 架构模式 | **Monorepo (Next.js + API Routes)** | MVP 阶段避免微服务复杂度，单一部署单元迭代更快 |
| 前端渲染策略 | **混合 SSR + Client** | Landing 页用 SSR 优化 SEO，编辑器用客户端渲染提升交互 |
| LLM 调用策略 | **流式响应 (Streaming)** | 减少用户等待感知，逐 token 显示优化结果 |
| Prompt 管理 | **版本化模板 + A/B 测试** | Prompt 是 AI 产品的核心逻辑，需要版本管理和效果对比 |
| 文件解析方 | **Server-side 解析** | 避免前端解析库体积过大，同时统一格式处理逻辑 |
| 用量限制 | **服务端硬限制 + 前端软限制** | 前端显示剩余次数提示，服务端强制执行额度检查 |
| 数据库选择 | **PostgreSQL 而非 MongoDB** | 用户、账单、版本管理强关联数据，关系型更合适 |

---

## 7. 开发路线图

1. **P0** — Next.js 项目初始化 + 用户认证（NextAuth）+ Landing Page
2. **P1** — 简历上传/解析 + AI 优化核心流程 + Dashboard
3. **P2** — 面试模拟模块 + 用量限制 + Free/Pro Tier
4. **P3** — Stripe 支付集成 + 企业版 + 批量优化 + 开放 API
