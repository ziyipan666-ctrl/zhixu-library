"""Per-account reviews and rating statistics for catalogue books."""
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field


PAGE_SIZE = 12


class ReviewInput(BaseModel):
    rating: int = Field(strict=True, ge=1, le=5)
    comment: str = Field(default="", max_length=1200)


def rating_summary(db, book_id):
    row = db.execute(
        "SELECT COUNT(*) AS count, AVG(rating) AS average FROM book_reviews WHERE book=?",
        (book_id,),
    ).fetchone()
    return {"count": row["count"], "average": round(row["average"], 1) if row["count"] else None}


def recent_comments(db, book_id, limit):
    return [dict(row) for row in db.execute(
        """SELECT r.user AS user_id, u.name AS author, r.rating, r.comment, r.updated_at
           FROM book_reviews r JOIN users u ON u.id=r.user
           WHERE r.book=? AND r.comment<>''
           ORDER BY r.updated_at DESC, r.user DESC LIMIT ?""",
        (book_id, limit),
    )]


def setup_reviews(app, connect, current):
    with connect() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS book_reviews(
            book TEXT NOT NULL REFERENCES books(id) ON DELETE CASCADE,
            user INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            rating INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
            comment TEXT NOT NULL CHECK(length(comment)<=1200),
            updated_at TEXT NOT NULL,
            PRIMARY KEY(book,user)
        );
        CREATE INDEX IF NOT EXISTS book_reviews_recent ON book_reviews(book,updated_at DESC,user DESC);
        """)

    router = APIRouter(prefix="/api/books")

    def require_book(db, book_id):
        if not db.execute("SELECT 1 FROM books WHERE id=?", (book_id,)).fetchone():
            raise HTTPException(404, "图书不存在。")

    @router.get("/{book_id}/reviews")
    def list_reviews(book_id: str, request: Request, offset: int = Query(default=0, ge=0)):
        user = current(request)
        with connect() as db:
            require_book(db, book_id)
            ratings = rating_summary(db, book_id)
            mine = db.execute(
                "SELECT rating,comment FROM book_reviews WHERE book=? AND user=?", (book_id, user["id"])
            ).fetchone()
            rows = db.execute(
                """SELECT r.user AS user_id,u.name AS author,r.rating,r.comment,r.updated_at
                   FROM book_reviews r JOIN users u ON u.id=r.user WHERE r.book=? AND r.comment<>''
                   ORDER BY r.updated_at DESC,r.user DESC LIMIT ? OFFSET ?""",
                (book_id, PAGE_SIZE + 1, offset),
            ).fetchall()
        return {
            "rating": ratings, "mine": dict(mine) if mine else None,
            "items": [dict(row) for row in rows[:PAGE_SIZE]],
            "next_offset": offset + PAGE_SIZE if len(rows) > PAGE_SIZE else None,
        }

    @router.put("/{book_id}/reviews/me")
    def save_review(book_id: str, data: ReviewInput, request: Request):
        user = current(request)
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            require_book(db, book_id)
            db.execute(
                """INSERT INTO book_reviews(book,user,rating,comment,updated_at) VALUES(?,?,?,?,?)
                   ON CONFLICT(book,user) DO UPDATE SET rating=excluded.rating,
                   comment=excluded.comment,updated_at=excluded.updated_at""",
                (book_id, user["id"], data.rating, data.comment.strip(), datetime.now(timezone.utc).isoformat()),
            )
        return {"ok": True}

    @router.delete("/{book_id}/reviews/me")
    def delete_review(book_id: str, request: Request):
        user = current(request)
        with connect() as db:
            require_book(db, book_id)
            db.execute("DELETE FROM book_reviews WHERE book=? AND user=?", (book_id, user["id"]))
        return {"ok": True}

    app.include_router(router)
