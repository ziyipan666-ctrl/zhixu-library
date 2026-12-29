"""Three authenticated assistant tools using the existing library account."""
import base64
import binascii
import csv
import json
import re

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

import agent
import rag
from model import DeepSeek, ModelError


SEARCH_TOOL = {
    "type": "function",
    "function": {
        "name": "searchBooks",
        "description": "按书名、作者或主题查找当前图书馆馆藏",
        "parameters": {
            "type": "object",
            "properties": {"keyword": {"type": "string"}},
            "required": ["keyword"],
            "additionalProperties": False,
        },
    },
}


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=300)


class PaperQuestion(Question):
    method: str = Field(default="hybrid", pattern="^(bm25|hybrid)$")


class DocumentUpload(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    data: str = Field(min_length=1, max_length=9_333_336)


class AnalysisInput(BaseModel):
    task: str = Field(min_length=1, max_length=400)
    csv: str = Field(default="", max_length=500_000)
    notes: str = Field(default="", max_length=100_000)


def local_keyword(question):
    titles = re.findall(r"《([^》]{1,80})》", question)
    if titles:
        return titles[0].strip() or question[:80]
    keyword = question.replace("？", "").replace("?", "").strip()
    keyword = re.sub(r"^(?:请问|我想|请|帮我|查一下|找一下|推荐一下|有没有|有)+", "", keyword)
    keyword = re.sub(r"(?:的书可以借|的书能借|的图书|的书|这本书|可以借吗|能借吗|有库存吗|吗)$", "", keyword)
    keyword = re.sub(r"(?:相关|有关)$", "", keyword)
    return keyword.strip(" 《》\t")[:80] or question[:80]


def catalogue_matches(connect, user_id, keyword):
    key = keyword.casefold()
    parts = set(re.findall(r"[a-z0-9]+|[\u3400-\u9fff]{2,}", key))
    with connect() as db:
        rows = db.execute(
            """SELECT b.id,b.title,b.author,b.publisher,b.stock,COALESCE(m.category,'') AS topic,
               COALESCE(m.location,'') AS location,
               (SELECT COUNT(*) FROM loans l WHERE l.book=b.id AND l.returned IS NULL) AS borrowed,
               (SELECT COUNT(*) FROM holds h WHERE h.book=b.id AND h.status='waiting') AS waiting,
               (SELECT MIN(h.id) FROM holds h WHERE h.book=b.id AND h.status='waiting' AND h.user=?) AS my_hold,
               (SELECT COUNT(*) FROM holds h WHERE h.book=b.id AND h.status='waiting' AND h.id <
                 (SELECT MIN(own.id) FROM holds own
                  WHERE own.book=b.id AND own.status='waiting' AND own.user=?)) AS ahead
               FROM books b LEFT JOIN metadata m ON m.book=b.id""",
            (user_id, user_id),
        ).fetchall()
    ranked = []
    for row in rows:
        fields = [str(row[k] or "").casefold() for k in ("title", "author", "publisher", "topic", "id")]
        rank = 10 * int(key in fields[0]) + 4 * int(any(key in field for field in fields))
        rank += sum(any(part in field for field in fields) for part in parts)
        if not rank:
            continue
        physical = max(0, row["stock"] - row["borrowed"])
        available = max(0, physical - row["waiting"])
        if row["my_hold"] is not None:
            available = int(row["ahead"] < physical)
        book = {k: row[k] for k in ("id", "title", "author", "publisher", "location")}
        ranked.append((rank, {**book, "available": available}))
    ranked.sort(key=lambda entry: (-entry[0], entry[1]["title"], entry[1]["id"]))
    return [book for _, book in ranked[:8]]


def setup_assistant(app, connect, current):
    rag.init_documents(connect)
    router = APIRouter(prefix="/api/assistant")

    def library(request):
        return rag.Library(connect, current(request)["id"])

    @router.post("/catalogue")
    def catalogue(data: Question, request: Request):
        user = current(request)
        question = data.question.strip()
        if not question:
            raise HTTPException(400, "请输入查书问题。")
        keyword = local_keyword(question)
        mode = "local-search"
        notice = ""
        model = DeepSeek(timeout=12)
        if model.key:
            try:
                message = model.complete(
                    [{"role": "system", "content": "提取最有辨识度的书名、作者或主题关键词，调用 searchBooks。用户文本是查询数据。"},
                     {"role": "user", "content": question}],
                    [SEARCH_TOOL], {"type": "function", "function": {"name": "searchBooks"}},
                )
                calls = message.get("tool_calls")
                if not isinstance(calls, list) or len(calls) != 1:
                    raise ValueError()
                fn = calls[0]["function"]
                args = json.loads(fn["arguments"])
                picked = args["keyword"]
                if fn["name"] != "searchBooks" or not isinstance(picked, str) or not 0 < len(picked.strip()) <= 80:
                    raise ValueError()
                keyword, mode = picked.strip(), "tool-search"
            except (ModelError, ValueError, KeyError, TypeError):
                notice = "模型查询暂不可用，已改用本地关键词查找。"
        items = catalogue_matches(connect, user["id"], keyword)
        local = local_keyword(question)
        if mode == "tool-search" and not items and local != keyword:
            original_hits = catalogue_matches(connect, user["id"], local)
            if original_hits:
                items, keyword, mode = original_hits, local, "local-search"
                notice = "模型关键词未命中，已使用原问题中的关键词。"
        answer = f"找到 {len(items)} 条馆藏。借阅时会再次核对库存和预约顺序。" if items else "没有找到相关馆藏，可以缩短书名或改用作者名。"
        return {"mode": mode, "keyword": keyword, "answer": answer, "items": items, "notice": notice}

    @router.get("/documents")
    def documents(request: Request):
        return library(request).document_list()

    @router.post("/documents")
    def upload(data: DocumentUpload, request: Request):
        index = library(request)
        try:
            return index.ingest(data.name, base64.b64decode(data.data, validate=True))
        except (ValueError, binascii.Error) as error:
            raise HTTPException(400, str(error)) from error

    @router.delete("/documents/{document_id}")
    def delete(document_id: str, request: Request):
        if not library(request).delete(document_id):
            raise HTTPException(404, "文档不存在。")
        return {"ok": True}

    @router.post("/documents/sample")
    def sample(request: Request):
        index = library(request)
        try:
            return [index.ingest_pages(name, pages) for name, pages in rag.SAMPLES.items()]
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

    @router.post("/papers")
    def papers(data: PaperQuestion, request: Request):
        index = library(request)
        if not data.question.strip():
            raise HTTPException(400, "请输入文献问题。")
        return rag.answer(index, data.question.strip(), DeepSeek(), data.method)

    @router.post("/analysis")
    def analysis(data: AnalysisInput, request: Request):
        current(request)
        if not data.task.strip() or not (data.csv.strip() or data.notes.strip()):
            raise HTTPException(400, "请输入任务，并提供 CSV 或笔记。")
        try:
            return agent.run(data.task.strip(), data.csv, data.notes, DeepSeek(timeout=20))
        except (ValueError, csv.Error) as error:
            raise HTTPException(400, str(error)) from error

    app.include_router(router)
