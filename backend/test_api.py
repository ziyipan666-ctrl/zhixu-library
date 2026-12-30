import os, sys, tempfile
from pathlib import Path
os.environ['LIBRARY_DB']=str(Path(tempfile.mkdtemp())/'test.db')
sys.path.insert(0,str(Path(__file__).parent))
from fastapi.testclient import TestClient
from main import app, connect


def test_book_reviews_and_grounded_answers(monkeypatch):
    for name in ('DEEPSEEK_API_KEY', 'LLM_API_KEY'):
        monkeypatch.delenv(name, raising=False)
    guest, first, second = (TestClient(app) for _ in range(3))
    book_id = '9787020002207'
    route = f'/api/books/{book_id}/reviews'
    assert guest.get(route).status_code == 401
    for client, username in ((first, 'review-first'), (second, 'review-second')):
        assert client.post('/api/register', json={'name': username, 'password': 'Password123'}).is_success
    assert first.get(route).json()['rating'] == {'count': 0, 'average': None}
    assert first.put(route + '/me', json={'rating': 6, 'comment': '无效'}).status_code == 422
    assert first.put(route + '/me', json={'rating': 5, 'comment': '家族兴衰的部分很精彩。'}).is_success
    assert second.put(route + '/me', json={'rating': 3, 'comment': '前几回人物比较多。'}).is_success
    assert first.get(route).json()['rating'] == {'count': 2, 'average': 4.0}
    assert first.put(route + '/me', json={'rating': 4, 'comment': '家族兴衰的部分很精彩。'}).is_success
    assert first.get(route).json()['rating'] == {'count': 2, 'average': 3.5}
    result = first.post('/api/assistant/catalogue', json={
        'question': '红楼梦主要讲了一个什么故事，大家评分怎么样，能借吗？'
    }).json()
    assert result['items'][0]['id'] == book_id
    assert result['items'][0]['available'] == 3
    assert '贾宝玉' in result['details']['synopsis']
    assert result['details']['rating'] == {'count': 2, 'average': 3.5}
    follow = second.post('/api/assistant/catalogue', json={'question':'大家怎么看？','book_id':book_id}).json()
    assert follow['details']['review_question'] is True
    assert any('人物比较多' in item['text'] for item in follow['details']['sources'])
    from assistant import DeepSeek
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-key')

    def summarize(self, messages):
        assert 'review-second' not in messages[-1]['content']
        assert '人物比较多' in messages[-1]['content']
        return {'content': '有读者提到前几回出场人物较多 [1]。'}

    monkeypatch.setattr(DeepSeek, 'complete', summarize)
    response = first.post('/api/assistant/catalogue', json={'question':'大家怎么看？','book_id':book_id}).json()
    assert response['details']['interpretation'].endswith('[1]。')
    monkeypatch.setattr(DeepSeek, 'complete', lambda *args: {'content': '找不到实际来源 [99]。'})
    response = first.post('/api/assistant/catalogue', json={'question':'大家怎么看？','book_id':book_id}).json()
    assert response['details']['interpretation'] == ''
    assert second.delete(route + '/me').is_success
    remaining = first.get(route).json()
    assert remaining['mine']['rating'] == 4
    assert remaining['rating'] == {'count': 1, 'average': 4.0}
    assert len(remaining['items']) == 1


def test_assistant_catalogue_and_reservations(monkeypatch):
    from assistant import DeepSeek

    for name in ('DEEPSEEK_API_KEY', 'LLM_API_KEY'):
        monkeypatch.delenv(name, raising=False)
    guest, reader, other, admin = (TestClient(app) for _ in range(4))
    assert guest.post('/api/assistant/catalogue', json={'question':'观测'}).status_code == 401
    assert reader.post('/api/register', json={'name':'assistant-reader','password':'Password123'}).is_success
    assert other.post('/api/register', json={'name':'assistant-other','password':'Password123'}).is_success
    assert admin.post('/api/login', json={'name':'admin','password':'Admin123!'}).is_success
    book = {'id':'assistant-demo','title':'观测入门','author':'示例作者','publisher':'示例出版社',
            'date':'20260101','price':10,'stock':1}
    assert admin.post('/api/saveBook', json=book).is_success

    def lookup(client, question):
        response = client.post('/api/assistant/catalogue', json={'question':question})
        assert response.is_success, response.text
        return response.json()

    result = lookup(reader, '有没有观测入门的书可以借？')
    assert result['mode'] == 'local-search'
    assert result['items'][0]['id'] == book['id']
    assert result['items'][0]['available'] == 1
    assert not reader.get('/api/state').json()['loans']
    assert other.post('/api/hold', json={'id':book['id']}).is_success
    assert lookup(reader, '观测入门')['items'][0]['available'] == 0
    assert lookup(other, '观测入门')['items'][0]['available'] == 1
    assert not reader.post('/api/borrow', json={'id':book['id']}).is_success
    assert other.post('/api/borrow', json={'id':book['id']}).is_success
    assert lookup(other, '观测入门')['items'][0]['available'] == 0
    assert lookup(reader, '无匹配主题甲乙')['items'] == []

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'test-key')
    def tool(self, messages, tools, choice):
        assert tools[0]['function']['name'] == 'searchBooks'
        assert choice['function']['name'] == 'searchBooks'
        return {'tool_calls':[{'function':{'name':'searchBooks','arguments':'{"keyword":"观测入门"}'}}]}
    monkeypatch.setattr(DeepSeek, 'complete', tool)
    assert lookup(reader, '能查一下那本书吗')['mode'] == 'tool-search'


def test_assistant_documents_and_analysis(monkeypatch):
    import base64

    for name in ('DEEPSEEK_API_KEY', 'LLM_API_KEY'):
        monkeypatch.delenv(name, raising=False)
    first, second = TestClient(app), TestClient(app)
    for client, name in ((first, 'paper-one'), (second, 'paper-two')):
        assert client.post('/api/register', json={'name':name,'password':'Password123'}).is_success
    data = base64.b64encode('独立资料第一页\f量子缓存评估采用命中率和回源流量。'.encode()).decode()
    route = '/api/assistant/documents'
    document = first.post(route, json={'name':'notes.txt','data':data}).json()
    assert document['pages'] == 2
    assert second.get(route).json() == []
    assert second.delete(route + '/' + document['id']).status_code == 404
    assert second.post('/api/assistant/papers', json={'question':'量子缓存命中率'}).json()['sources'] == []
    paper = first.post('/api/assistant/papers', json={'question':'量子缓存命中率'}).json()
    assert paper['sources'][0]['page'] == 2
    assert first.delete(route + '/' + document['id']).is_success
    assert first.get(route).json() == []
    result = first.post('/api/assistant/analysis', json={'task':'统计 borrowed','csv':'borrowed\n2\n6','notes':''})
    assert result.is_success
    assert result.json()['trace'][1]['result']['mean'] == 4
    assert not first.post('/api/assistant/analysis', json={'task':'统计','csv':'','notes':''}).is_success

def test_full_flow():
    admin=TestClient(app);reader=TestClient(app);other=TestClient(app)
    assert reader.get('/api/state').status_code==401
    assert admin.post('/api/login',json={'name':'admin','password':'Admin123!'}).status_code==200
    assert reader.post('/api/register',json={'name':'testreader','password':'Password123'}).status_code==200
    assert other.post('/api/register',json={'name':'other','password':'Password123'}).status_code==200
    book={'id':'test-isbn','title':'测试图书','author':'作者','publisher':'出版社','date':'20260101','price':10,'stock':1}
    assert reader.post('/api/saveBook',json=book).status_code==403
    assert admin.post('/api/saveBook',json=book).status_code==200
    assert reader.post('/api/borrow',json={'id':book['id']}).status_code==200
    assert reader.post('/api/borrow',json={'id':book['id']}).status_code==400
    assert other.post('/api/borrow',json={'id':book['id']}).status_code==400
    loan=reader.get('/api/state').json()['loans'][0]
    assert other.post('/api/return',json={'id':loan['id']}).status_code==400
    assert other.get('/api/state').json()['loans']==[]
    assert admin.post('/api/saveBook',json={**book,'stock':0}).status_code==400
    assert reader.post('/api/deleteSelf',json={}).status_code==400
    assert reader.post('/api/renew',json={'id':loan['id']}).status_code==200
    assert reader.post('/api/renew',json={'id':loan['id']}).status_code==400
    assert reader.post('/api/return',json={'id':loan['id']}).status_code==200
    assert other.post('/api/borrow',json={'id':book['id']}).status_code==200
    assert reader.post('/api/deleteSelf',json={}).status_code==200
    assert reader.get('/api/state').status_code==401
    assert other.post('/api/ask',json={'question':'推荐图书'}).status_code==200
    with connect() as c: assert c.execute('SELECT stock FROM books WHERE id=?',(book['id'],)).fetchone()[0]==1

def test_validation():
    client=TestClient(app)
    assert client.post('/api/register',json={'name':'x','password':'123'}).status_code==422
    assert client.post('/api/login',json={'name':'admin','password':'wrongpass'}).status_code==401

def test_holds_policy_and_catalogue():
    a=TestClient(app);first=TestClient(app);second=TestClient(app)
    a.post('/api/login',json={'name':'admin','password':'Admin123!'})
    for client,name in [(first,'queuefirst'),(second,'queuesecond')]:
        assert client.post('/api/register',json={'name':name,'password':'Password123'}).status_code==200
    b={'id':'queue-book','title':'预约测试','author':'测试','publisher':'测试','date':'20260101','price':20,'stock':1}
    assert a.post('/api/saveBook',json=b).status_code==200
    assert a.post('/api/saveMeta',json={'id':b['id'],'category':'计算机','location':'三层 C01','summary':'测试简介'}).status_code==200
    assert first.post('/api/favorite',json={'id':b['id']}).status_code==200
    assert b['id'] in first.get('/api/state').json()['favorites']
    assert second.get('/api/state').json()['favorites']==[]
    assert first.post('/api/hold',json={'id':b['id']}).status_code==200
    assert first.post('/api/hold',json={'id':b['id']}).status_code==400
    h=first.get('/api/state').json()['holds'][0]
    assert h['position']==1 and h['ready']
    assert second.post('/api/cancelHold',json={'id':h['id']}).status_code==403
    assert second.post('/api/borrow',json={'id':b['id']}).status_code==400
    assert second.post('/api/hold',json={'id':b['id']}).status_code==200
    assert first.post('/api/borrow',json={'id':b['id']}).status_code==200
    loan=first.get('/api/state').json()['loans'][0]
    assert first.post('/api/renew',json={'id':loan['id']}).status_code==400
    assert first.post('/api/return',json={'id':loan['id']}).status_code==200
    assert second.get('/api/state').json()['holds'][0]['ready']
    assert second.post('/api/borrow',json={'id':b['id']}).status_code==200
    assert second.get('/api/state').json()['holds']==[]
    assert second.post('/api/saveRules',json={'loan_days':14,'max_loans':2,'renewal_limit':0}).status_code==403
    assert a.post('/api/saveRules',json={'loan_days':14,'max_loans':2,'renewal_limit':0}).status_code==200
    b['id']='policy-book'
    a.post('/api/saveBook',json=b)
    assert second.post('/api/borrow',json={'id':b['id']}).status_code==200
    loan=second.get('/api/state').json()['loans'][0]
    from datetime import date, timedelta
    assert loan['due']==(date.today()+timedelta(days=14)).isoformat()
    assert second.post('/api/renew',json={'id':loan['id']}).status_code==400
    assert a.get('/api/export?kind=books').status_code==200
    assert '计算机' in a.get('/api/export?kind=books').text
    assert second.get('/api/export?kind=loans').status_code==403
    assert second.post('/api/password',json={'old_password':'wrong','new_password':'NewPassword123'}).status_code==400
    assert second.post('/api/password',json={'old_password':'Password123','new_password':'NewPassword123'}).status_code==200
    assert second.get('/api/state').status_code==401
    assert second.post('/api/login',json={'name':'queuesecond','password':'NewPassword123'}).status_code==200
