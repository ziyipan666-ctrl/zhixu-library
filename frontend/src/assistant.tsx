import {useEffect, useState} from 'react';
import './assistant.css';

type Mode = 'catalogue' | 'papers' | 'analysis';
type Request = <T>(path: string, data?: unknown) => Promise<T>;
type Hit = {id: string; title: string; author: string; location: string; available: number};
type Catalogue = {answer: string; keyword: string; items: Hit[]; mode: string; notice?: string};
type LibraryDoc = {id: string; name: string; pages: number};
type Evidence = {source: number; name: string; page: number; text: string};
type PaperAnswer = {answer: string; sources: Evidence[]; mode: string; notice?: string};
type ToolResult = {tool: string; arguments: unknown; result: unknown};
type Analysis = {report: string; trace: ToolResult[]; mode: string; notice?: string};

const modes: {id: Mode; label: string}[] = [
  {id: 'catalogue', label: '馆藏查询'},
  {id: 'papers', label: '文献问答'},
  {id: 'analysis', label: '数据分析'},
];

function asBase64(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('无法读取文件。'));
    reader.onload = () => resolve(String(reader.result).split(',', 2)[1]);
    reader.readAsDataURL(file);
  });
}

export function Assistant({api, circulate}: {
  api: Request;
  circulate: (item: Hit) => Promise<boolean>;
}) {
  const [mode, setMode] = useState<Mode>('catalogue');
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState('');
  const [query, setQuery] = useState('');
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null);
  const [acted, setActed] = useState<string[]>([]);
  const [documents, setDocuments] = useState<LibraryDoc[]>([]);
  const [upload, setUpload] = useState<File | null>(null);
  const [paperQuestion, setPaperQuestion] = useState('');
  const [method, setMethod] = useState('hybrid');
  const [paper, setPaper] = useState<PaperAnswer | null>(null);
  const [task, setTask] = useState('');
  const [csv, setCsv] = useState('');
  const [notes, setNotes] = useState('');
  const [analysis, setAnalysis] = useState<Analysis | null>(null);

  const loadDocuments = async () => setDocuments(await api<LibraryDoc[]>('assistant/documents'));

  useEffect(() => {
    if (mode !== 'papers') return;
    let active = true;
    api<LibraryDoc[]>('assistant/documents')
      .then(value => {if (active) setDocuments(value)})
      .catch(error => {if (active) setStatus(error.message)});
    return () => {active = false};
  }, [api, mode]);

  async function run(label: string, operation: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true);
    setStatus(label);
    try {
      await operation();
      setStatus('');
    } catch (error) {
      setStatus((error as Error).message);
    } finally {
      setBusy(false);
    }
  }

  function download(report: string) {
    const url = URL.createObjectURL(new Blob([report], {type: 'text/markdown;charset=utf-8'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = '知序图书馆-分析报告.md';
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function loadText(file: File | undefined, limit: number, update: (value: string) => void) {
    if (!file) return;
    void run('正在读取文件…', async () => {
      if (file.size > limit * 4) throw new Error('文件过大。');
      const text = await file.text();
      if (text.length > limit) throw new Error('文件超出字符限制。');
      update(text);
    });
  }

  return <div className="assistant">
    <section className="page-heading">
      <div><h1>AI 助手</h1><p>查实时馆藏、按原文证据问答，或分析 CSV 和笔记。</p></div>
    </section>
    <nav className="toolbar assistant-modes" aria-label="助手功能">
      {modes.map(tab => <button key={tab.id} type="button" disabled={busy}
        aria-pressed={mode === tab.id} className={mode === tab.id ? 'primary' : ''}
        onClick={() => {setStatus(''); setMode(tab.id)}}>{tab.label}</button>)}
    </nav>
    {status && <p className="rule-note" role="status">{status}</p>}

    {mode === 'catalogue' && <section className="panel assistant-panel">
      <form onSubmit={e => {e.preventDefault(); void run('正在查询馆藏…', async () => {
        setCatalogue(null);
        setCatalogue(await api<Catalogue>('assistant/catalogue', {question: query}));
        setActed([]);
      })}}>
        <label>查书问题<textarea value={query} onChange={e => setQuery(e.target.value)}
          maxLength={300} required rows={2} placeholder="例如：《红楼梦》现在能借吗？"/></label>
        <div className="toolbar"><button className="primary" disabled={busy}>查找馆藏</button>
          <button type="button" disabled={busy} onClick={() => setQuery('《红楼梦》现在能借吗？')}>填入示例</button></div>
      </form>
      {catalogue && <div>
        <p className="rule-note">{catalogue.mode === 'tool-search' ? '模型工具调用' : '本地检索'} · 查询词：{catalogue.keyword}</p>
        <p>{catalogue.answer}</p>{catalogue.notice && <p className="muted">{catalogue.notice}</p>}
        {catalogue.items.map(item => <div key={item.id} className="task-row assistant-row">
          <div><b>{item.title}</b><p>{item.author} · {item.location || '待编目'} · {item.available ? `当前可借 ${item.available} 册` : '可预约'}</p></div>
          <button disabled={busy || acted.includes(item.id)} onClick={() => void run('正在核对借阅规则…', async () => {
            if (await circulate(item)) {
              setActed(previous => [...previous, item.id]);
              if (item.available > 0) setCatalogue(previous => previous && ({
                ...previous, items: previous.items.map(book => book.id === item.id ? {...book, available: book.available - 1} : book)
              }));
            }
          })}>{acted.includes(item.id) ? '已提交' : item.available ? '确认借阅' : '预约排队'}</button>
        </div>)}
      </div>}
    </section>}

    {mode === 'papers' && <div className="dashboard-columns assistant-columns">
      <section className="panel assistant-panel">
        <h2>我的文献</h2><p className="muted">支持文本 PDF、TXT、Markdown。每份文件不超过 7 MB。</p>
        <label>选择文档<input type="file" accept=".pdf,.txt,.md" onChange={e => setUpload(e.target.files?.[0] ?? null)}/></label>
        <div className="toolbar">
          <button disabled={busy || !upload} onClick={() => void run('正在导入文档…', async () => {
            if (!upload) return;
            if (upload.size > 7_000_000) throw new Error('文件不能超过 7 MB。');
            await api('assistant/documents', {name: upload.name, data: await asBase64(upload)});
            await loadDocuments();
          })}>导入文档</button>
          <button disabled={busy} onClick={() => void run('正在载入样例…', async () => {
            await api('assistant/documents/sample', {});
            await loadDocuments();
            setPaperQuestion('车辆协同缓存可以用哪些指标评价？');
            setPaper(null);
          })}>载入样例</button>
        </div>
        {documents.map(doc => <div key={doc.id} className="task-row assistant-row">
          <div><b>{doc.name}</b><p>{doc.pages} 页</p></div>
          <button disabled={busy} onClick={() => void run('正在移除文档…', async () => {
            if (!confirm(`移除《${doc.name}》？`)) return;
            const response = await fetch('/api/assistant/documents/' + encodeURIComponent(doc.id), {method: 'DELETE'});
            if (!response.ok) throw new Error('无法移除文档。');
            setPaper(null);
            await loadDocuments();
          })}>移除</button>
        </div>)}
      </section>
      <section className="panel assistant-panel">
        <form onSubmit={e => {e.preventDefault(); void run('正在检索文献证据…', async () => {
          setPaper(null);
          setPaper(await api<PaperAnswer>('assistant/papers', {question: paperQuestion, method}));
        })}}>
          <label>文献问题<textarea required maxLength={300} rows={3} value={paperQuestion}
            onChange={e => setPaperQuestion(e.target.value)} placeholder="例如：论文使用了哪些评价指标？"/></label>
          <div className="toolbar"><label>排序方式 <select value={method} onChange={e => setMethod(e.target.value)}>
            <option value="hybrid">BM25 + 覆盖率与短语</option><option value="bm25">BM25</option>
          </select></label><button className="primary" disabled={busy}>检索并回答</button></div>
        </form>
        {paper && <div><h3>{paper.mode === 'deepseek' ? '模型回答' : '检索结果'}</h3>
          <p className="assistant-text">{paper.answer}</p>
          {paper.notice && <p className="muted">{paper.notice}</p>}
          {paper.sources.map(source => <details key={source.source} className="assistant-detail">
            <summary>[{source.source}] {source.name} · 第 {source.page} 页</summary>
            <p>{source.text}</p>
          </details>)}
        </div>}
      </section>
    </div>}

    {mode === 'analysis' && <section className="panel assistant-panel">
      <form onSubmit={e => {e.preventDefault(); void run('正在执行分析工具…', async () => {
        setAnalysis(null);
        setAnalysis(await api<Analysis>('assistant/analysis', {task, csv, notes}));
      })}}>
        <button type="button" disabled={busy} onClick={() => {
          setCsv('branch,borrowed\n东区,42\n西区,67\n南区,110\n北区,59');
          setNotes('东区在周末活动期间增加了开放时段。\n南区记录覆盖开学首周。');
          setTask('统计 borrowed 的平均值和最大值。');
        }}>载入样例</button>
        <div className="dashboard-columns">
          <div><label>导入 CSV<input type="file" accept=".csv,text/csv" disabled={busy}
            onChange={e => loadText(e.target.files?.[0], 500000, setCsv)}/></label>
            <label>CSV 数据<textarea value={csv} onChange={e => setCsv(e.target.value)} maxLength={500000} rows={5} placeholder="粘贴含表头的 CSV"/></label></div>
          <div><label>导入笔记<input type="file" accept=".txt,.md,text/plain" disabled={busy}
            onChange={e => loadText(e.target.files?.[0], 100000, setNotes)}/></label>
            <label>文本笔记<textarea value={notes} onChange={e => setNotes(e.target.value)} maxLength={100000} rows={5} placeholder="粘贴需要检索的笔记"/></label></div>
        </div>
        <label>分析任务<textarea required value={task} onChange={e => setTask(e.target.value)} maxLength={400} rows={2}/></label>
        <div className="toolbar"><button className="primary" disabled={busy}>执行分析</button></div>
      </form>
      {analysis && <div>
        <div className="toolbar"><h3>{analysis.mode === 'deepseek' ? '模型报告' : '工具结果'}</h3>
          <button onClick={() => download(analysis.report)}>导出 Markdown</button></div>
        {analysis.notice && <p className="muted">{analysis.notice}</p>}
        <pre className="assistant-text">{analysis.report}</pre>
        {analysis.trace.map((result, index) => <details key={index} className="assistant-detail">
          <summary>{index + 1}. {result.tool}</summary>
          <pre className="assistant-text">{JSON.stringify(result.result, null, 2)}</pre>
        </details>)}
      </div>}
    </section>}
  </div>;
}
