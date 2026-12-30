import {useEffect, useState} from 'react';
import './reviews.css';

export type Rating = {average: number | null; count: number};
type Review = {user_id: number; author: string; rating: number; comment: string; updated_at: string};
type OwnReview = Pick<Review, 'rating' | 'comment'>;
type ReviewPage = {rating: Rating; mine: OwnReview | null; items: Review[]; next_offset: number | null};

export function ratingLabel(rating: Rating) {
  return rating.average === null ? '暂无站内评分' : `${rating.average.toFixed(1)} / 5 · ${rating.count} 人评分`;
}

async function reviewRequest<T>(path: string, method = 'GET', data?: OwnReview): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: data ? {'Content-Type': 'application/json'} : undefined,
    body: data ? JSON.stringify(data) : undefined,
  });
  const value = await res.json();
  if (!res.ok) throw new Error(typeof value.detail === 'string' ? value.detail : '操作失败，请重试。');
  return value;
}

export function BookReviews({bookId}: {bookId: string}) {
  const base = '/api/books/' + encodeURIComponent(bookId) + '/reviews';
  const [page, setPage] = useState<ReviewPage | null>(null);
  const [rating, setRating] = useState(0);
  const [comment, setComment] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');

  function display(value: ReviewPage) {
    setPage(value);
    setRating(value.mine?.rating ?? 0);
    setComment(value.mine?.comment ?? '');
  }

  useEffect(() => {
    let active = true;
    reviewRequest<ReviewPage>(base).then(value => {
      if (active) display(value);
    }).catch(error => {if (active) setNotice(error.message)});
    return () => {active = false};
  }, [base]);

  async function change(method: 'PUT' | 'DELETE') {
    setBusy(true);
    setNotice('');
    try {
      await reviewRequest(base + '/me', method, method === 'PUT' ? {rating, comment} : undefined);
      display(await reviewRequest<ReviewPage>(base));
      setNotice(method === 'PUT' ? '已保存评价。' : '已删除你的评价。');
    } catch (error) {
      setNotice((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  async function loadMore(offset: number) {
    setBusy(true);
    try {
      const extra = await reviewRequest<ReviewPage>(base + '?offset=' + offset);
      setPage(previous => previous && {
        ...extra,
        items: [...previous.items, ...extra.items.filter(review => !previous.items.some(item => item.user_id === review.user_id))]
      });
    } catch (error) {
      setNotice((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return <section className="book-reviews" aria-label="评分与读后感">
    <div className="section-heading"><h3>评分与读后感</h3>
      {page && <span className="badge">{ratingLabel(page.rating)}</span>}</div>
    {notice && <p role="status" className="muted">{notice}</p>}
    {page && <>
      <form className="review-form" onSubmit={event => {
        event.preventDefault();
        if (rating) void change('PUT');
      }}>
        <fieldset disabled={busy}>
          <legend>我的评分</legend>
          <div className="review-stars">
            {[1,2,3,4,5].map(value => <button key={value} type="button" aria-label={`${value} 星`}
              aria-pressed={rating === value} className={rating >= value ? 'star-selected' : ''}
              onClick={() => setRating(value)}>★</button>)}
            <span>{rating ? `${rating} / 5` : '请选择星级'}</span>
          </div>
          <label>读后感（选填）
            <textarea maxLength={1200} rows={3} value={comment} onChange={event => setComment(event.target.value)}
              placeholder="你最想和下一位读者分享什么？"/>
          </label>
          <div className="detail-actions">
            <button type="submit" className="primary" disabled={!rating}>{page.mine ? '更新评价' : '发布评价'}</button>
            {page.mine && <button type="button" onClick={() => {
              if (confirm('删除你的评分和读后感？')) void change('DELETE');
            }}>删除我的评价</button>}
          </div>
        </fieldset>
      </form>
      {page.items.length === 0 && <p className="muted">还没有读者留下读后感。</p>}
      {page.items.map(item => <article key={item.user_id} className="book-review">
        <div><b>{item.author}</b> <span className="muted">{item.rating} 星 · {new Date(item.updated_at).toLocaleDateString('zh-CN')}</span></div>
        <p>{item.comment}</p>
      </article>)}
      {page.next_offset !== null && <button type="button" disabled={busy} onClick={() => void loadMore(page.next_offset!)}>加载更多读后感</button>}
    </>}
  </section>;
}
