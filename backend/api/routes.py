from fastapi import APIRouter, UploadFile, File, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from pathlib import Path
import shutil, pandas as pd, json, hashlib, os, sqlite3
from datetime import datetime, timezone
from config import PAPERS_DIR, DATASETS_DIR, REPORTS_DIR, LLM_PROVIDER, LLM_MODEL, LLM_BASE_URL, LLM_API_KEY
from rag.knowledge import index_file, list_documents, search, index_status, evaluate_retrieval, _paths
from agent.agent import answer_question, create_study_material, stream_answer_question
from tool_registry.tools import analyze_csv, save_report

router = APIRouter(prefix="/api")
class ChatMessage(BaseModel):
    role: str = Field(pattern="^(user|assistant)$")
    content: str = Field(min_length=1, max_length=12000)

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=8000)
    course: str = "通用课程"
    threshold: float = Field(default=0.25, ge=-1, le=1)
    history: list[ChatMessage] = Field(default_factory=list, max_length=20)
class MaterialRequest(BaseModel):
    topic: str = Field(min_length=1, max_length=300)
    kind: str = "summary"
    level: str = "初学者"
    course: str = "通用课程"
    threshold: float = Field(default=0.25, ge=-1, le=1)
class ReportRequest(BaseModel):
    title: str
    content: str
class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    course: str = "通用课程"
    top_k: int = Field(default=6, ge=1, le=30)
    threshold: float = Field(default=0.25, ge=-1, le=1)
    mode: str = "hybrid"
    rerank: bool = False

class CourseRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=500)

class EvalCase(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    expected_filename: str | None = None
    expected_text: str | None = None
class EvalRequest(BaseModel):
    course: str = "通用课程"
    top_k: int = Field(default=5, ge=1, le=30)
    threshold: float = Field(default=0.25, ge=-1, le=1)
    cases: list[EvalCase] = Field(min_length=1, max_length=200)


# Student learning center: persistent demo profile and course-scoped learning records.
STUDENT_DB = PAPERS_DIR / "student_center.sqlite3"
def _student_db():
    STUDENT_DB.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(STUDENT_DB)
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE IF NOT EXISTS goals (id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT NOT NULL, course TEXT NOT NULL, title TEXT NOT NULL, target_date TEXT, done INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS activities (id INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT NOT NULL, course TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, minutes INTEGER NOT NULL DEFAULT 0, score REAL, created_at TEXT NOT NULL)")
    conn.commit(); return conn
class StudyActivity(BaseModel):
    student_id: str = Field(default="demo-student", min_length=1, max_length=80)
    course: str = Field(default="通用课程", min_length=1, max_length=120)
    kind: str = Field(default="study", pattern="^(study|quiz|chat|review)$")
    title: str = Field(min_length=1, max_length=200)
    minutes: int = Field(default=0, ge=0, le=1440)
    score: float | None = Field(default=None, ge=0, le=100)
class StudyGoal(BaseModel):
    student_id: str = Field(default="demo-student", min_length=1, max_length=80)
    course: str = Field(default="通用课程", min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=200)
    target_date: str | None = None

@router.get("/student/dashboard")
def student_dashboard(student_id: str = "demo-student", course: str = "通用课程"):
    conn = _student_db()
    try:
        acts = conn.execute("SELECT * FROM activities WHERE student_id=? AND course=? ORDER BY id DESC LIMIT 30", (student_id, course)).fetchall()
        goals = conn.execute("SELECT * FROM goals WHERE student_id=? AND course=? ORDER BY done, id DESC", (student_id, course)).fetchall()
        totals = conn.execute("SELECT COUNT(*) sessions, COALESCE(SUM(minutes),0) minutes, AVG(score) avg_score FROM activities WHERE student_id=? AND course=? AND kind IN ('study','review','quiz')", (student_id, course)).fetchone()
        quiz = conn.execute("SELECT COUNT(*) n, AVG(score) avg FROM activities WHERE student_id=? AND course=? AND kind='quiz' AND score IS NOT NULL", (student_id, course)).fetchone()
        return {"student_id":student_id,"course":course,"stats":{"sessions":totals['sessions'],"minutes":totals['minutes'],"hours":round(totals['minutes']/60,1),"avg_score":round(quiz['avg'],1) if quiz['avg'] is not None else None,"quiz_count":quiz['n']},"goals":[dict(x) for x in goals],"activities":[dict(x) for x in acts]}
    finally: conn.close()

@router.post("/student/activities")
def add_student_activity(req: StudyActivity):
    conn=_student_db()
    try:
        cur=conn.execute("INSERT INTO activities(student_id,course,kind,title,minutes,score,created_at) VALUES(?,?,?,?,?,?,?)",(req.student_id,req.course,req.kind,req.title,req.minutes,req.score,datetime.now(timezone.utc).isoformat()))
        conn.commit(); return {"id":cur.lastrowid,"saved":True}
    finally: conn.close()

@router.post("/student/goals")
def add_student_goal(req: StudyGoal):
    conn=_student_db()
    try:
        cur=conn.execute("INSERT INTO goals(student_id,course,title,target_date,created_at) VALUES(?,?,?,?,?)",(req.student_id,req.course,req.title,req.target_date,datetime.now(timezone.utc).isoformat()))
        conn.commit(); return {"id":cur.lastrowid,"saved":True}
    finally: conn.close()

@router.patch("/student/goals/{goal_id}/complete")
def complete_student_goal(goal_id: int, student_id: str = "demo-student"):
    conn=_student_db()
    try:
        cur=conn.execute("UPDATE goals SET done=1 WHERE id=? AND student_id=?",(goal_id,student_id)); conn.commit()
        if not cur.rowcount: raise HTTPException(404,"目标不存在")
        return {"id":goal_id,"done":True}
    finally: conn.close()

@router.get("/health")
def health():
    return {"status":"ok", "app":"Course AI Assistant", "checks":{"api":"ok", "storage":"ok"}, "timestamp":datetime.now(timezone.utc).isoformat()}

COURSE_FILE = PAPERS_DIR / "courses.json"
def _read_courses():
    defaults = [{"name": n, "description": ""} for n in ["大数据与人工智能", "Python 程序设计", "深度学习基础", "Linux 系统管理", "通用课程"]]
    try:
        saved = json.loads(COURSE_FILE.read_text(encoding="utf-8"))
        by_name = {x["name"]: x for x in defaults}
        by_name.update({x["name"]: x for x in saved if isinstance(x, dict) and x.get("name")})
        return list(by_name.values())
    except Exception: return defaults

def _write_courses(items):
    COURSE_FILE.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")

@router.get("/courses")
def get_courses(): return {"items": _read_courses()}

@router.post("/courses")
def create_course(req: CourseRequest):
    items = _read_courses()
    if any(x["name"].casefold() == req.name.strip().casefold() for x in items): raise HTTPException(409, "课程名称已存在")
    item = {"name": req.name.strip(), "description": req.description.strip()}
    items.append(item); _write_courses(items); return item

@router.put("/courses/{name}")
def update_course(name: str, req: CourseRequest):
    """Update a course and preserve its independent FAISS index when renamed."""
    items = _read_courses()
    old = next((x for x in items if x["name"] == name), None)
    if old is None:
        raise HTTPException(404, "课程不存在")
    new_name = req.name.strip()
    if any(x["name"].casefold() == new_name.casefold() and x["name"] != name for x in items):
        raise HTTPException(409, "课程名称已被其他课程使用")
    if name == "通用课程" and new_name != name:
        raise HTTPException(400, "系统默认课程名称不能修改")
    if new_name != name:
        from rag.knowledge import _paths, normalize_course, _cache
        import json as _json
        import shutil as _shutil
        old_name, old_folder, *_ = _paths(name)
        new_name_norm, new_folder, *_ = _paths(new_name)
        # Remove the empty directory created by _paths if it does not contain data.
        if new_folder != old_folder and new_folder.exists() and not any(new_folder.iterdir()):
            new_folder.rmdir()
        if old_folder.exists() and old_folder != new_folder:
            if new_folder.exists():
                raise HTTPException(409, "目标课程索引目录已存在，请先检查存储目录")
            _shutil.move(str(old_folder), str(new_folder))
            meta = new_folder / "metadata.json"
            if meta.exists():
                data = _json.loads(meta.read_text(encoding="utf-8"))
                data["course"] = new_name
                for row in data.get("items", []): row["course"] = new_name
                meta.write_text(_json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        _cache.pop(normalize_course(name)[1], None)
        _cache.pop(normalize_course(new_name)[1], None)
    updated = {"name": new_name, "description": req.description.strip()}
    items[items.index(old)] = updated
    _write_courses(items)
    return updated

@router.delete("/courses/{name}")
def delete_course(name: str):
    items = _read_courses()
    if name in {"通用课程"}: raise HTTPException(400, "系统默认课程不能删除")
    kept = [x for x in items if x["name"] != name]
    if len(kept) == len(items): raise HTTPException(404, "课程不存在")
    _write_courses(kept)
    return {"deleted": name, "note": "课程资料索引暂不自动删除，避免误删；可在存储目录中按课程标识单独清理。"}

@router.get("/model/status")
def model_status():
    configured = LLM_PROVIDER == "openai" and bool(LLM_API_KEY and LLM_MODEL)
    return {"provider": LLM_PROVIDER, "mode": "real_api" if configured else "mock", "model": LLM_MODEL or None,
            "base_url": LLM_BASE_URL, "api_key_configured": bool(LLM_API_KEY),
            "ready": configured, "reranker_configured": bool(os.getenv("RERANKER_MODEL", "")),
            "warning": None if configured else "当前不是完整真实 API 配置；问答将使用本地演示模式。"}

@router.post("/model/test")
async def model_test():
    if LLM_PROVIDER != "openai" or not (LLM_API_KEY and LLM_MODEL):
        raise HTTPException(400, "真实 API 未配置完整。请检查 LLM_PROVIDER=openai、LLM_API_KEY 和 LLM_MODEL。")
    try:
        from llm import generate
        answer = await generate("你是连通性测试助手。", "只回复 OK")
        return {"success": True, "provider": LLM_PROVIDER, "model": LLM_MODEL, "response_preview": answer[:100]}
    except Exception as e: raise HTTPException(502, f"真实模型 API 调用失败：{e}")

@router.post("/chat")
async def chat(req: ChatRequest):
    try: return await answer_question(req.message, req.course, req.threshold)
    except Exception as e: raise HTTPException(500, str(e))

@router.post("/chat/stream")
async def chat_stream(req: ChatRequest):
    """Server-Sent Events: metadata, incremental tokens, then completion."""
    async def event_stream():
        import asyncio
        try:
            async for event in stream_answer_question(req.message, req.course, req.threshold, [m.model_dump() for m in req.history[-12:]]):
                payload = json.dumps(event, ensure_ascii=False)
                yield f"data: {payload}\n\n"
        except Exception as exc:
            payload = json.dumps({"type":"error", "data":str(exc)}, ensure_ascii=False)
            yield f"data: {payload}\n\n"
    return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"Cache-Control":"no-cache", "X-Accel-Buffering":"no", "Connection":"keep-alive"})

@router.post("/papers/upload")
async def upload_paper(file: UploadFile = File(...), course: str = Query("通用课程", min_length=1, max_length=120)):
    if not file.filename or Path(file.filename).suffix.lower() not in {".pdf", ".docx", ".pptx", ".txt", ".md"}: raise HTTPException(400,"支持 PDF、DOCX、PPTX、TXT、MD 课程资料")
    safe = Path(file.filename).name
    if len(safe) > 180: raise HTTPException(400,"文件名过长")
    name, folder, index_path, meta_path, uploads = _paths(course)
    uploads.mkdir(parents=True, exist_ok=True)
    path = uploads / safe
    with path.open("wb") as out: shutil.copyfileobj(file.file, out)
    try: info = index_file(path, course=name)
    except Exception as e:
        path.unlink(missing_ok=True); raise HTTPException(400, f"PDF 解析或向量化失败：{e}")
    return {"status":"indexed", **info}

@router.get("/papers")
def papers(course: str | None = None): return {"items":list_documents(course)}
@router.get("/knowledge/status")
def knowledge_status(course: str = "通用课程"): return index_status(course)
@router.post("/knowledge/search")
def knowledge_search(req: SearchRequest):
    items = search(req.query, top_k=req.top_k, course=req.course, threshold=req.threshold, mode=req.mode, rerank=req.rerank)
    return {"course":req.course,"query":req.query,"top_k":req.top_k,"threshold":req.threshold,"mode":req.mode,"rerank":req.rerank,"count":len(items),"items":items}
@router.post("/knowledge/evaluate")
def knowledge_evaluate(req: EvalRequest):
    try: return evaluate_retrieval(req.course, [c.dict() for c in req.cases], req.top_k, req.threshold)
    except Exception as e: raise HTTPException(400, f"检索评测失败：{e}")

@router.post("/study-material")
async def study_material(req: MaterialRequest):
    if req.kind not in {"summary","quiz","flashcards","plan"}: raise HTTPException(400,"不支持的学习材料类型")
    try: return await create_study_material(req.kind, req.topic, req.level, req.course, req.threshold)
    except Exception as e: raise HTTPException(500,str(e))

@router.post("/datasets/upload")
async def upload_dataset(file: UploadFile = File(...)):
    if not file.filename or Path(file.filename).suffix.lower() != ".csv": raise HTTPException(400,"目前只支持 CSV 文件")
    path = DATASETS_DIR / Path(file.filename).name
    with path.open("wb") as out: shutil.copyfileobj(file.file,out)
    try: df = pd.read_csv(path)
    except Exception as e:
        path.unlink(missing_ok=True); raise HTTPException(400,f"CSV 读取失败：{e}")
    return {"filename":path.name,"rows":len(df),"columns":list(df.columns)}
@router.get("/datasets")
def datasets(): return {"items":[{"filename":p.name,"bytes":p.stat().st_size} for p in sorted(DATASETS_DIR.glob("*.csv"))]}
@router.get("/datasets/{filename}/analyze")
def dataset_analysis(filename: str):
    try: return analyze_csv(filename)
    except FileNotFoundError as e: raise HTTPException(404,str(e))
    except Exception as e: raise HTTPException(400,str(e))
@router.post("/reports")
def create_report(req: ReportRequest): return save_report(req.title, req.content)
@router.get("/reports")
def reports(): return {"items":[{"filename":p.name,"bytes":p.stat().st_size} for p in sorted(REPORTS_DIR.glob("*.md"), key=lambda x:x.stat().st_mtime, reverse=True)]}
@router.get("/reports/{filename}")
def download_report(filename: str):
    path = (REPORTS_DIR / Path(filename).name).resolve()
    if not path.is_relative_to(REPORTS_DIR.resolve()) or not path.exists(): raise HTTPException(404,"报告不存在")
    return FileResponse(path, media_type="text/markdown", filename=path.name)
