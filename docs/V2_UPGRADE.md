# 知学 AI V2 升级说明

## 本次新增

1. 课程列表服务端持久化 API。
2. PDF、DOCX、PPTX、TXT、MD 文档提取与索引入口。
3. FAISS Dense + BM25 混合检索，RRF 融合排序。
4. 可选 Cross-Encoder 重排序。
5. Precision@K、Recall@K、NDCG@K 评测指标。
6. LLM 模式状态和真实 API 连通性测试接口。
7. 前端展示运行模式、选择检索策略、显示 BM25 与 rerank 分数。

## 新增/调整 API

- `GET /api/courses`
- `POST /api/courses`，JSON：`{"name":"机器学习基础","description":"课程简介"}`
- `DELETE /api/courses/{name}`
- `GET /api/model/status`
- `POST /api/model/test`
- `POST /api/knowledge/search` 增加 `mode` 和 `rerank` 字段

## 检索说明

- `dense`：只使用 Embedding + FAISS。
- `bm25`：只按词项相关性排序，但阈值仍用向量余弦相似度判断。
- `hybrid`：Dense 与 BM25 使用 Reciprocal Rank Fusion 合并。
- `rerank=true`：需配置 `RERANKER_MODEL`，否则返回提示而不阻断基础检索。

## 课程隔离

课程名称经 SHA1 摘要映射到独立目录，每门课程独立保存 `knowledge.faiss`、`metadata.json` 和上传文件。课程列表 JSON 只保存名称和简介。当前版本未实现用户登录/教师学生权限，因此课程隔离是数据分区，不是多租户访问控制。

## 验证边界

后端语法编译检查通过。前端 npm build 和真实 API/FAISS 端到端测试尚未完成。请在目标机器安装依赖后按 README 验收。

## V3.1 课程 CRUD 补全

- `PUT /api/courses/{name}`：修改课程名称与简介；重命名时迁移该课程独立的 FAISS 索引、元数据和上传文件目录，并同步更新元数据中的课程名。
- 前端课程选择器旁提供新增、编辑、删除操作。
- `GET /api/health` 返回 API、存储检查状态与时间戳；`GET /api/model/status` 同时报告 Cross-Encoder 是否已配置。
- 删除课程只从课程清单移除，索引文件保留，避免误删；如需彻底清理，应由管理员手动备份后清理对应课程哈希目录。
