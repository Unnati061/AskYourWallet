"""Uncertainty is NULL/Needs Review; explicit Other is a confirmed choice."""
from unittest.mock import AsyncMock, patch
from app.services.transaction import resolve_category, parse_csv_statement

async def test_uncertainty_is_not_other():
    with patch('app.services.transaction.categorize_with_model',return_value=None), patch('app.services.transaction.categorize_merchant_with_llm',new=AsyncMock(return_value='Other')):
        assert await resolve_category('zzzzunknown123') is None
        assert await resolve_category('zzzzunknown123',explicit_category='Other')=='Other'

def test_import_never_calls_llm_and_marks_unknown_pending():
    with patch('app.services.transaction.categorize_merchant_with_llm',new=AsyncMock()) as llm:
        rows=parse_csv_statement(b'Date,Description,Amount\n2026-01-01,zzzzunknown123,-25\n')
        assert rows[0]['category'] is None
        llm.assert_not_called()

async def test_review_queue_correction_and_explicit_other(auth_client):
    with patch('app.services.transaction.categorize_merchant_with_llm',new=AsyncMock(return_value='Other')):
        pending=await auth_client.post('/api/transactions',json=dict(date='2026-01-01',description='zzzzunknown123',amount='25',type='expense'))
    assert pending.status_code==201,pending.text
    assert pending.json()['category'] is None
    tid=pending.json()['id']
    other=await auth_client.post('/api/transactions',json=dict(date='2026-01-01',description='deliberately other',amount='10',type='expense',category='Other'))
    assert other.status_code==201
    queue=await auth_client.get('/api/transactions',params={'needs_review':True,'size':1})
    assert queue.status_code==200
    assert queue.json()['total']==1
    assert queue.json()['items'][0]['id']==tid
    assert (await auth_client.get('/api/transactions',params={'category':'Other'})).json()['total']==1
    assert (await auth_client.get('/api/transactions',params={'needs_review':False})).json()['total']==1
    # Chat's category alias follows the same owner-scoped NULL filter.
    assert (await auth_client.get('/api/transactions',params={'category':'Needs Review'})).json()['total']==1
    fixed=await auth_client.put(f'/api/transactions/{tid}',json={'category':'Groceries'})
    assert fixed.status_code==200
    assert fixed.json()['category']=='Groceries'
    assert (await auth_client.get('/api/transactions',params={'needs_review':True})).json()['total']==0
    # Choosing Other also resolves review, and survives a description edit.
    fixed=await auth_client.put(f'/api/transactions/{tid}',json={'description':'new description','category':'Other'})
    assert fixed.json()['category']=='Other'
    assert (await auth_client.get('/api/transactions',params={'category':'Other'})).json()['total']==2

async def test_import_returns_review_count(auth_client):
    response=await auth_client.post('/api/transactions/import',files={'file':('review.csv',b'Date,Description,Amount\n2026-01-01,zzzzunknown123,-12\n2026-01-02,Costco Pharmacy,-25\n','text/csv')})
    assert response.status_code==201,response.text
    assert response.json()['needs_review_count']==1
    assert response.json()['imported_count']==2
    assert (await auth_client.get('/api/transactions',params={'needs_review':True})).json()['total']==1

async def test_pending_spending_is_not_confirmed_other_budget(auth_client):
    await auth_client.post('/api/transactions/import',files={'file':('review.csv',b'Date,Description,Amount\n2026-01-01,zzzzunknown123,-25\n','text/csv')})
    await auth_client.post('/api/transactions',json=dict(date='2026-01-01',description='confirmed other',amount='10',type='expense',category='Other'))
    budget=await auth_client.post('/api/budgets',json=dict(category='Other',monthly_limit='50',month=1,year=2026))
    assert budget.status_code==201,budget.text
    status=await auth_client.get('/api/budgets/status',params={'month':1,'year':2026})
    assert status.json()[0]['actual_spent']=='10.00'
    dashboard=await auth_client.get('/api/dashboard',params={'month':1,'year':2026})
    assert dashboard.status_code==200,dashboard.text
    breakdown={r['category']:r['amount'] for r in dashboard.json()['category_breakdown']}
    assert breakdown=={'Needs Review':'25.00','Other':'10.00'}

async def test_review_filter_remains_owner_scoped(auth_client):
    await auth_client.post('/api/transactions/import',files={'file':('review.csv',b'Date,Description,Amount\n2026-01-01,zzzzunknown123,-12\n','text/csv')})
    other=await auth_client.post('/api/auth/signup',json={'email':'another-review@example.com','password':'testpassword123','full_name':'Another reviewer'})
    assert other.status_code==201,other.text
    response=await auth_client.get('/api/transactions',params={'needs_review':True},headers={'Authorization':f"Bearer {other.json()['access_token']}"})
    assert response.status_code==200
    assert response.json()['total']==0
