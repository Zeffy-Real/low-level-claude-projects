# RAG 知识库助手 — 需求与设计文档

## 1. 项目概述

一句话定位：基于本地文档构建 RAG 问答系统，支持向量检索、重排序、引用溯源，让用户用自然语言查询私有知识库。

- **目标用户**：需要对大量本地文档（PDF/Word/Markdown）进行智能问答的个人或团队
- **核心价值**：将非结构化文档转化为可检索的知识库，答案可追溯原始来源，消除 LLM 幻觉

## 2. 功能需求

### MVP 核心功能

| 功能 | 描述 |
|------|------|
| 文档上传与解析 | 支持 PDF / TXT / Markdown / Word 格式解析 |
| 文本分块 | 智能分块（按段落/语义/固定大小），保留块元数据（来源、页码） |
| Embedding 生成 | 调用 Embedding API 将块转为向量 |
| 向量存储 | 写入向量数据库，支持 CRUD |
| 语义检索 | 查询向量化 → ANN 检索 Top-K |
| 重排序 | 对检索结果用 Cross-Encoder 二次排序 |
| 生成回答 | 将 Top-N 块作为 context 注入 LLM 生成答案 |
| 引用溯源 | 答案末尾附带源文档名和页码 |

### 扩展功能

- 增量更新（监听文件变更自动重索引）
- 多租户隔离
- 混合检索（向量 + BM25 关键词）
- 检索结果高亮
- 多轮对话上下文检索
- 文档层级目录导航

## 3. 架构设计

```
                        ┌───────────────────┐
                        │    用户界面        │
                        │  (Web 问答 / API)  │
                        └─────────┬─────────┘
                                  │
          ┌───────────────────────┼───────────────────────┐
          │                       │                       │
    ┌─────▼──────┐         ┌──────▼──────┐         ┌─────▼──────┐
    │  Ingestion  │         │  Retrieval   │         │  Generation │
    │   Pipeline  │         │  Pipeline    │         │  Pipeline   │
    ├─────────────┤         ├──────────────┤         ├────────────┤
    │ 文档解析    │         │ Query向量化  │         │ Context 组装 │
    │ 分块        │         │ 向量检索     │         │ LLM 生成答案 │
    │ Embedding   │         │ 重排序       │         │ 引用格式化   │
    │ 写入向量库  │         │ 结果返回     │         │ 返回结果     │
    └─────────────┘         └──────────────┘         └────────────┘
                                  │
                                  ▼
                    ┌─────────────────────────┐
                    │      向量数据库          │
                    │  (Chroma/Pinecone)      │
                    │  collection: chunks     │
                    │  metadata: src, page    │
                    └─────────────────────────┘
```

### 模块划分

- **Ingestion Pipeline**: 文档解析器（按类型分发）、分块策略、Embedding 生成、批量写入
- **Retrieval Pipeline**: 查询向量化、ANN 检索、重排序器、结果去重与合并
- **Generation Pipeline**: Prompt 模板、Context 窗口管理、LLM 调用、引用格式化
- **Vector Store**: 封装向量数据库操作，支持切换底层引擎
- **Document Store**: 原始文档存储与管理（文件系统 + 元数据库）

## 4. 技术栈建议

| 层级 | 技术选型 |
|------|----------|
| 语言 | Python 3.11+ |
| 文档解析 | `python-docx` / `PyMuPDF` / `markdown-it` / `unstructured` |
| 分块 | `langchain-text-splitters` 或自建策略 |
| Embedding | `text-embedding-3-small` (OpenAI) / `bge-small-zh` (本地) |
| 向量数据库 | ChromaDB (MVP 本地) → Pinecone / Qdrant (生产) |
| 重排序 | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| LLM | OpenAI / Claude API |
| Web 框架 | FastAPI + Streamlit (快速原型) |
| 任务队列 | `Celery` / `arq` (异步索引) |

## 5. 数据流

### 索引流程
```
上传文档
  → Ingestion Pipeline
      → 文档解析器提取纯文本 + 元数据（文件名、页码）
      → 分块器按策略切割（如 512 tokens, 128 overlap）
      → Embedding 模型为每块生成向量
      → 写入向量数据库（vector + metadata + chunk_id）
```

### 查询流程
```
用户提问
  → Retrieval Pipeline
      → 查询文本 Embedding 化为向量
      → 向量数据库 ANN 检索 Top-K（如 K=20）
      → 重排序器对 20 条结果打分，取 Top-N（如 N=5）
  → Generation Pipeline
      → 按 Prompt 模板组装 {query, context[N]}
      → 调用 LLM 生成回答
      → 格式化引用：[来源文件名，第 X 页]
      → 返回 {answer, sources: [{file, page, snippet}]}
```

## 6. 关键设计决策

| 决策 | 选项 | 选择理由 |
|------|------|----------|
| 向量数据库选型 | ChromaDB vs Pinecone | MVP 用 ChromaDB 免部署，后续按需迁移 Pinecone |
| 分块策略 | 固定大小 vs 语义分块 | MVP 用固定大小（512 tokens, 128 overlap），简单高效；后续升级语义分块 |
| 重排序必要性 | 需要 vs 不需要 | 需要。ANN Top-K 中常有噪声，Cross-Encoder 重排序可显著提升精度 |
| Embedding 选择 | 云端 vs 本地 | MVP 用 OpenAI API 快速开发；如有离线需求换成 `bge` 系列 |
| 引用溯源粒度 | 文档级 vs 段落级 | 段落级引用，精确到页码和原文片段，提升可信度 |
