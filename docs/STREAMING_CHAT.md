# 流式问答（SSE）

AI 学习问答现支持服务端流式输出。用户发送问题后，后端先完成课程知识库检索，再通过 Server-Sent Events（SSE）逐段返回模型生成内容；前端实时追加文本，无需等待整段回答完成。

## 接口

- `POST /api/chat/stream`
- 请求 JSON：`{"message":"什么是神经网络？","course":"深度学习基础","threshold":0.25}`
- 响应类型：`text/event-stream`

事件格式为 `data: {JSON}\n\n`，事件类型：

- `meta`：课程、检索模式、参考资料等元信息
- `token`：增量文本片段
- `done`：生成完成
- `error`：流式生成期间发生错误

## 模型配置

真实模型流式输出使用 OpenAI 兼容接口的 `stream=True`。在 `backend/.env` 中配置 `LLM_PROVIDER=openai`、`LLM_API_KEY`、`LLM_MODEL` 和对应 `LLM_BASE_URL`。未配置真实模型时，本地演示模式会分段模拟输出，用于验证前端流式交互；这不代表真实模型推理。

## 代理与部署

反向代理需关闭该接口的响应缓冲（例如 Nginx `proxy_buffering off;`），否则可能出现内容攒批后才显示的现象。生产环境还应设置请求超时和并发限制。
