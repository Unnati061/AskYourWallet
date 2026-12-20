"""Synthetic receipt purposes: direction and confirmed categories stay separate."""
import io
import json
from unittest.mock import AsyncMock, patch

import pytest
from openpyxl import Workbook

from app.services.transaction import parse_csv_statement, resolve_category
from app.services.statement_import import parse_statement
from app.services.categorization.ml import suggest_categories


@pytest.mark.parametrize('description, expected', [
    ('DEP TFR UPI/CR/123456/FICTITIOUS ALICE/YESB/alice', None),
    ('NEFT incoming credit from fictitious person', None),
    ('UPI/CR/123456/self transfer from savings', 'Transfer'),
    ('NEFT employer Salary credit', 'Income'),
    ('Monthly payroll', 'Income'),
    ('Interest credited', 'Income'),
    ('UPI/CR/123456/refund salary reversal', None),
])
async def test_incoming_purpose_does_not_use_expense_model_or_llm(description, expected):
    with patch('app.services.transaction.categorize_with_model') as ml, patch(
        'app.services.transaction.categorize_merchant_with_llm', new=AsyncMock()
    ) as llm:
        assert await resolve_category(description, transaction_type='income') == expected
        ml.assert_not_called()
        llm.assert_not_called()


def test_csv_and_excel_preserve_direction_without_fabricating_income():
    rows = [
        ['Date', 'Details', 'Debit', 'Credit', 'Balance'],
        ['01/12/2026', 'DEP TFR UPI/CR/111222/FICTITIOUS ALICE', '', 500, 500],
        ['02/12/2026', 'WDL TFR UPI/DR/333444/FICTITIOUS BOB', 100, '', 400],
        ['03/12/2026', 'Payroll credit', '', 2000, 2400],
        ['04/12/2026', 'self transfer to savings', 50, '', 2350],
    ]
    book = Workbook()
    for row in rows: book.active.append(row)
    output = io.BytesIO(); book.save(output); book.close()
    excel = parse_statement(output.getvalue(), 'synthetic.xlsx').transactions
    csv = parse_csv_statement(('\n'.join(','.join(map(str, row)) for row in rows) + '\n').encode())
    for result in [excel, csv]:
        assert [r['type'] for r in result] == ['income', 'expense', 'income', 'expense']
        assert [r['category'] for r in result] == [None, None, 'Income', 'Transfer']


def test_unknown_receipts_do_not_offer_income_as_a_model_suggestion():
    assert suggest_categories('DEP TFR UPI/CR/123456/FICTITIOUS ALICE', 'income') == []
    assert suggest_categories('Payroll credit', 'income') == ['Income']


async def test_preview_receipt_warning_confirmation_and_private_user_correction(auth_client):
    content = b'Date,Details,Debit,Credit\n2026-12-01,DEP TFR UPI/CR/123456/FICTITIOUS ALICE,,500\n'
    files = {'file': ('synthetic.csv', content)}
    response = await auth_client.post('/api/transactions/import/preview', files=files)
    assert response.status_code == 200, response.text
    preview = response.json()
    assert preview['rows'][0]['type'] == 'income'
    assert preview['rows'][0]['category'] is None
    assert any('Money in does not necessarily mean Income' in w for w in preview['warnings'])
    assert (await auth_client.get('/api/transactions')).json()['total'] == 0
    imported = await auth_client.post('/api/transactions/import', files=files, data={
        'options': json.dumps(preview['options']), 'fingerprint': preview['fingerprint'],
    })
    assert imported.status_code == 201, imported.text
    row = (await auth_client.get('/api/transactions')).json()['items'][0]
    assert row['category'] is None and row['type'] == 'income'
    correction = await auth_client.put('/api/transactions/' + row['id'], json={
        'category': 'Transfer', 'remember_category': True, 'training_consent': False,
    })
    assert correction.status_code == 200
    assert correction.json()['category'] == 'Transfer'
    assert correction.json()['type'] == 'income'
    later = b'Date,Details,Debit,Credit\n2026-12-02,DEP TFR UPI/CR/999888/FICTITIOUS ALICE,,300\n'
    result = await auth_client.post('/api/transactions/import/preview', files={'file': ('synthetic.csv', later)})
    assert result.json()['rows'][0]['category'] == 'Transfer'
    assert (await auth_client.get('/api/transactions')).json()['total'] == 1
    assert (await auth_client.get('/api/transactions/category-feedback')).json()[0]['training_consent'] is False
