from config import LLM_PROVIDER, LLM_API_KEY, LLM_BASE_URL, LLM_MODEL

async def generate(system: str, user: str) -> str:
    if LLM_PROVIDER not in {"openai", "mock"}:
        raise RuntimeError(f"不支持的 LLM_PROVIDER={LLM_PROVIDER}，仅允许 openai 或 mock")
    if LLM_PROVIDER == "openai":
        if not (LLM_API_KEY and LLM_MODEL):
            raise RuntimeError("LLM_PROVIDER=openai 时，请在 backend/.env 中配置 LLM_API_KEY 和 LLM_MODEL")
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)
        try:
            response = await client.chat.completions.create(
                model=LLM_MODEL,
                messages=[{"role":"system","content":system},{"role":"user","content":user}],
                temperature=0.4,
            )
        except Exception as exc:
            raise RuntimeError(f"真实 LLM API 调用失败（{type(exc).__name__}）：{exc}") from exc
        return response.choices[0].message.content or "模型没有返回文本。"
    # A predictable offline mode so students can run the project before configuring a model.
    return "【本地演示模式】\n\n" + user[:5000] + "\n\n当前使用本地演示模式，尚未连接真实大语言模型。配置 backend/.env 中的 LLM_PROVIDER、LLM_API_KEY 和 LLM_MODEL 后即可启用模型生成。请结合课程资料核对答案。"


async def stream_generate(system: str, user: str, history: list[dict] | None = None):
    """Yield model output incrementally; compatible with OpenAI-style chat APIs."""
    if LLM_PROVIDER not in {"openai", "mock"}:
        raise RuntimeError(f"不支持的 LLM_PROVIDER={LLM_PROVIDER}，仅允许 openai 或 mock")
    if LLM_PROVIDER == "openai":
        if not (LLM_API_KEY and LLM_MODEL):
            raise RuntimeError("LLM_PROVIDER=openai 时，请在 backend/.env 中配置 LLM_API_KEY 和 LLM_MODEL")
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=LLM_API_KEY, base_url=LLM_BASE_URL)
        try:
            messages = [{"role":"system", "content":system}]
            messages.extend(history or [])
            messages.append({"role":"user", "content":user})
            stream = await client.chat.completions.create(
                model=LLM_MODEL,
                messages=messages,
                temperature=0.4, stream=True,
            )
            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta and delta.content:
                    yield delta.content
        except Exception as exc:
            raise RuntimeError(f"真实 LLM 流式 API 调用失败（{type(exc).__name__}）：{exc}") from exc
        return
    demo = "【本地演示模式】\n\n" + user[:5000] + "\n\n当前使用本地演示模式，尚未连接真实大语言模型。配置 backend/.env 中的 LLM_PROVIDER、LLM_API_KEY 和 LLM_MODEL 后即可启用模型生成。请结合课程资料核对答案。"
    # Simulate incremental output in offline mode so the UI can be tested without an API key.
    for i in range(0, len(demo), 12):
        yield demo[i:i+12]
