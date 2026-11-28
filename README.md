# 知学 AI：课程学习助手 Web 项目（Embedding + FAISS 语义检索版）

面向课程学习的 AI 助手：Vue 3 + Vite 前端、FastAPI 后端、Agent、RAG 和可选 MCP Server。此版本将原来的 TF-IDF 检索升级为 **sentence-transformers 中文 Embedding + FAISS 向量索引**，支持语义相近但用词不同的课程问题检索。

## 项目结构

```text
course-ai-assistant/
├── backend/
│   ├── main.py
│   ├── config.py                 # 模型、设备与存储配置
│   ├── llm.py                    # Mock / OpenAI-compatible LLM
│   ├── api/routes.py             # 问答、PDF、检索状态、学习材料、CSV、报告 API
│   ├── agent/agent.py            # RAG 课程问答与学习材料生成
│   ├── rag/knowledge.py         # PDF解析、分块、Embedding、FAISS检索
│   ├── tool_registry/tools.py
│   └── storage/papers/           # PDF、FAISS索引及元数据
├── frontend/                     # Vue 3 + Vite
├── mcp_server/server.py          # 可选的 MCP stdio server
├── scripts/start.sh
└── docs/ROADMAP.md
```

## 环境要求

- Python 3.11（推荐）
- Node.js 20+ 与 npm
- 首次使用需要下载 Embedding 模型，建议可访问 Hugging Face 的网络环境；也可将 `EMBEDDING_MODEL` 设置为本地模型目录。

## 启动后端

```bash
cd backend
python -m venv .venv
# macOS/Linux
source .venv/bin/activate
# Windows PowerShell: .venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
cp .env.example .env
uvicorn main:app --reload --port 8000
```

后端：`http://localhost:8000`；API 文档：`http://localhost:8000/docs`。

首次调用上传 PDF 或语义检索时，会下载 `BAAI/bge-small-zh-v1.5` 模型。下载完成后，模型缓存由 sentence-transformers/Hugging Face 管理。FAISS 索引与文档片段保存在 `backend/storage/papers/courses/<课程标识>/knowledge.faiss` 和 `metadata.json`；每门课程有独立的索引、元数据和 PDF 文件目录。

## 启动前端

另开终端：

```bash
cd frontend
npm install
npm run dev
```

打开 `http://localhost:5173`。也可在项目根目录执行 `bash scripts/start.sh`（需要依赖已安装）。

## 启用真实大模型（可选）

编辑 `backend/.env`：

```env
LLM_PROVIDER=openai
LLM_API_KEY=在本机填写你的API密钥
LLM_BASE_URL=https://api.openai.com/v1
LLM_MODEL=填写你账户实际可用的模型名
```

不配置时使用 Mock 演示模式；Mock 不是实际的大模型推理。不要把 API Key 提交到 Git。

## 语义检索配置

```env
EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
EMBEDDING_DEVICE=
EMBEDDING_BATCH_SIZE=32
```

- `EMBEDDING_MODEL`：Sentence Transformers 模型名或本地模型目录。中文课程资料默认使用 `BAAI/bge-small-zh-v1.5`。
- `EMBEDDING_DEVICE`：留空自动选择设备；也可按环境设为 `cpu`、`cuda` 或 `mps`（需对应依赖与硬件支持）。
- `EMBEDDING_BATCH_SIZE`：文档向量化批大小。
- 文档向量与查询向量均进行 L2 归一化，使用 `FAISS IndexFlatIP` 内积检索，结果分数可视为余弦相似度。
- 同名 PDF 再次上传会替换旧片段并重建向量索引；索引保存在本地，后端重启后仍可使用。

### 检索可视化、阈值与课程隔离

- 左侧课程选择器决定当前课程；PDF 上传时必须携带课程名，索引写入 `storage/papers/courses/<课程哈希>/`，不同课程互不检索。
- 顶部可设置相似度阈值（-1 到 1，界面提供常用档位）。检索结果低于阈值时会过滤；阈值越高通常越严格，但不保证一定更准确。
- “课程知识库”页面提供语义检索实验台，展示命中文档、片段编号、相似度分数条与文本预览。
- `GET /api/knowledge/status?course=深度学习基础` 查看当前课程索引状态。
- `POST /api/knowledge/search` JSON 示例：`{"query":"神经网络如何训练","course":"深度学习基础","top_k":8,"threshold":0.25}`。
- `POST /api/chat` 支持 `message`、`course`、`threshold`，问答会在所选课程中检索并返回来源及相似度。

### RAG 检索效果评测

前端“RAG 检索评测”页面支持输入 JSON 评测集并运行。每条用例需要 `query`，并至少提供 `expected_filename` 或 `expected_text`，例如：

```json
[
  {"query":"神经网络的定义是什么？","expected_filename":"深度学习基础.pdf"},
  {"query":"卷积如何提取特征？","expected_text":"卷积"}
]
```

仓库提供 `docs/eval_dataset.example.json` 模板。后端 `POST /api/knowledge/evaluate` 返回 Hit Rate@K、MRR、平均相似度及逐题检索结果。**评测集需要根据真实课程资料人工标注**；示例中的文件名和文本必须按你的知识库修改。Hit Rate 和 MRR 衡量检索是否命中标注的相关来源，不直接等价于最终回答的事实正确率。

## 主要功能

1. AI 课程问答：按当前课程隔离检索，支持相似度阈值并返回来源与分数。
2. 课程知识库：PDF 文本提取、重叠分块、中文语义向量化、FAISS 持久化检索和结果可视化。
3. RAG 检索评测：Hit Rate@K、MRR、平均相似度、逐题命中明细。
3. 学习材料：知识点总结、练习题、复习卡片、7 天学习计划。
4. CSV 描述统计、Markdown 学习报告。
5. 可选 MCP 工具服务器。

## 注意事项

- 扫描版 PDF 需要 OCR；空文本 PDF 会提示解析失败。
- 首次加载 Embedding 模型需要联网；如果模型下载失败，可先手动下载模型并将 `EMBEDDING_MODEL` 配置为本地路径。
- 重新上传 PDF 时会重建当前本地 FAISS 索引，适合课程级小中型知识库；超大知识库可后续改为增量索引与后台任务队列。
- 当前按课程名隔离知识库，但没有用户登录和多租户隔离，不建议直接暴露到公网。

## V2 升级内容（本次）

- **课程管理 API**：新增 `GET/POST /api/courses` 和 `DELETE /api/courses/{name}`，课程名称持久化到 `backend/storage/papers/courses.json`。前端创建课程时同步写入后端。
- **多格式资料入库**：支持 PDF、DOCX、PPTX、TXT、Markdown。扫描版 PDF 仍需 OCR；复杂版式、表格和图片中的文字可能需要专门解析/OCR。
- **混合检索**：默认使用 FAISS 语义召回 + 内置 BM25 词项召回，通过 RRF 合并；支持 `dense`、`bm25`、`hybrid` 三种模式。相似度阈值仍以余弦相似度分数过滤。
- **可选 Cross-Encoder 重排序**：在 `.env` 配置 `RERANKER_MODEL` 后，检索实验台勾选重排序。首次加载模型可能下载权重；未配置时不启用。
- **检索评测扩展**：新增 Precision@K、Recall@K、NDCG@K 展示；指标仍依赖人工标注的 `expected_filename` 或 `expected_text`，当前每题按一个相关目标计算。
- **真实 API 状态诊断**：顶部显示真实 API / 本地演示模式；增加“测试 API”按钮与 `/api/model/status`、`/api/model/test`。真实 API 请求异常会明确报错，不应被当作成功答案。

### 真实 API 配置

在 `backend/.env` 中配置服务商支持的 OpenAI-compatible 参数：

```env
LLM_PROVIDER=openai
LLM_API_KEY=你的密钥
LLM_BASE_URL=https://你的服务商提供的/v1
LLM_MODEL=服务商支持的模型名
```

重启 FastAPI 后，查看前端模式标识，并点击“测试 API”。如果仍显示“本地演示模式”，说明后端读取到的配置不是完整真实 API 配置。请确认 `.env` 位于 `backend/` 目录、变量名正确且重启了后端。切勿将密钥填写到前端代码或提交到 Git。

### 可选重排序配置

```env
RERANKER_MODEL=BAAI/bge-reranker-base
```

重排序模型需要额外下载和内存；低配置机器可先不启用。Embedding 模型用于向量召回，Reranker 用于对候选文本重新排序，两者不可混为一谈。

### 重要说明

本次对后端 Python 文件进行了语法编译检查。当前执行环境未完成 npm 依赖安装，因此没有完成 Vue 生产构建，也没有在真实模型服务、真实 FAISS 索引和跨平台环境中完成端到端验证。首次使用仍需按依赖安装步骤部署并测试。

## 学生学习中心

V3 学生学习中心提供课程维度的学习统计、学习目标、活动记录和最近学习时间线。详细接口与数据说明见 `docs/STUDENT_CENTER.md`。当前使用 `demo-student` 演示身份，正式多用户部署前必须接入认证和权限校验。

### 课程 CRUD 与索引隔离

课程管理支持新增、编辑（名称/简介）和删除。课程重命名会迁移对应课程哈希目录，保留 `knowledge.faiss`、`metadata.json` 和上传文件；删除课程仅从课程列表移除，不自动删除索引数据。每门课程独立存储索引，检索请求必须携带当前课程名称。

课程文档支持 PDF、DOCX、PPTX、TXT、MD；检索支持 BM25、Embedding、RRF 混合检索以及可选 Cross-Encoder 重排序。RAG 评测页可通过标注预期文件名或文本的 JSON 问题集计算 Hit Rate、MRR、Precision、Recall、NDCG 等指标。

### 流式问答

AI 学习问答支持 SSE 流式输出：后端检索课程资料后逐段推送生成内容，前端实时显示回答和参考资料。接口为 `POST /api/chat/stream`。真实模型需在 `backend/.env` 配置 OpenAI 兼容 API；未配置时使用分段演示文本。详细说明见 `docs/STREAMING_CHAT.md`。
