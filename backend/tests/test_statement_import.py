"""Synthetic spreadsheets only. No real bank statement, account or password."""
import io
import json
import zipfile
from datetime import date, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import msoffcrypto
import pytest
from openpyxl import Workbook, load_workbook

from app.services.statement_import import (
    parse_statement, StatementError, ImportOptions, Columns, MAX_EXPANDED_BYTES,
)

PASSWORD = "SyntheticOnly123!"


def xlsx(rows=None, *, extra_sheet=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "Transactions"
    if extra_sheet:
        intro = book.create_sheet("Account info", 0)
        intro.append(["Synthetic information sheet"])
    for row in rows or [
        ["STATE BANK OF INDIA - synthetic test fixture"],
        ["Account holder: Fictitious User"],
        [],
        ["Txn Date", "Value Date", "Description", "Ref No./Cheque No.", "Debit", "Credit", "Balance"],
        ["01/12/2026", "01/12/2026", "Opening Balance", "", "", "", 1000],
        ["01/12/2026", "01/12/2026", "UPI/SWIGGY INSTAMART", "SYNTH-1", 100.25, "", 899.75],
        [datetime(2026, 12, 2), datetime(2026, 12, 2), "NEFT Salary", "SYNTH-2", "", 5000, 5899.75],
        ["03/12/2026", "03/12/2026", "Apollo Pharmacy medicine", "SYNTH-3", 250, "", 5649.75],
        [None, None, "Total", "", 350.25, 5000, None],
    ]:
        sheet.append(row)
    out = io.BytesIO()
    book.save(out)
    book.close()
    return out.getvalue()


@pytest.fixture(scope="module")
def encrypted():
    out = io.BytesIO()
    msoffcrypto.OfficeFile(io.BytesIO(xlsx())).encrypt(PASSWORD, out)
    return out.getvalue()


def test_sbi_header_detection_dates_amounts_and_balances():
    result = parse_statement(xlsx(extra_sheet=True), "sbi.xlsx")
    assert result.options.header_row == 4
    assert result.options.sheet == "Transactions"
    assert len(result.transactions) == 3
    assert result.ignored == 2
    assert not result.skipped
    assert result.transactions[0]["date"] == date(2026, 12, 1)
    assert result.transactions[0]["amount"] == Decimal("100.25")
    assert result.transactions[0]["type"] == "expense"
    assert result.transactions[0]["category"] == "Groceries"
    assert result.transactions[1]["amount"] == Decimal("5000")
    assert result.transactions[1]["type"] == "income"
    assert result.transactions[2]["category"] == "Healthcare"
    assert all(row["amount"] != Decimal("5649.75") for row in result.transactions)


def test_legacy_xls_is_read_without_conversion():
    import xlwt
    book = xlwt.Workbook()
    sheet = book.add_sheet("Statement")
    rows = [["Date", "Narration", "Withdrawal Amt.", "Deposit Amt."],
            ["31/12/2026", "Metro travel", 70, ""],
            ["30/12/2026", "Salary", "", 8000]]
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            sheet.write(i, j, value)
    out = io.BytesIO(); book.save(out)
    result = parse_statement(out.getvalue(), "statement.xls")
    assert [t["type"] for t in result.transactions] == ["expense", "income"]


@pytest.mark.parametrize("password,code", [("", "password_required"), ("IncorrectOnly!", "incorrect_password")])
def test_protected_workbook_requires_the_correct_password(encrypted, password, code):
    with pytest.raises(StatementError) as caught:
        parse_statement(encrypted, "sbi.xlsx", password)
    assert caught.value.detail["code"] == code
    assert PASSWORD not in str(caught.value.detail)
    assert password == "" or password not in str(caught.value.detail)


def test_protected_workbook_opens_with_supplied_password(encrypted):
    parsed = parse_statement(encrypted, "sbi.xlsx", PASSWORD)
    assert parsed.encrypted and len(parsed.transactions) == 3


def test_positive_amount_without_direction_is_not_assumed_income():
    data = b"Date,Description,Amount\n2026-12-01,Groceries,120\n"
    with pytest.raises(StatementError) as caught:
        parse_statement(data, "statement.csv")
    assert caught.value.detail["code"] == "amount_direction_required"
    result = parse_statement(data, "statement.csv", options=ImportOptions(amount_mode="expense"))
    assert result.transactions[0]["type"] == "expense"


def test_debit_credit_markers_and_invalid_rows_are_reported():
    data = b"Date,Narration,Amount,Dr/Cr\n01/12/2026,Cafe,125,DR\n02/12/2026,Salary,5000,CR\nwrong,Unknown,30,DR\n03/12/2026,Unknown,40,NEFT\n"
    result = parse_statement(data, "statement.csv")
    assert len(result.transactions) == 2
    assert [r["row"] for r in result.skipped] == [4, 5]


def test_both_debit_and_credit_are_not_silently_interpreted():
    data = b"Date,Narration,Debit,Credit\n2026-12-01,Cafe,20,0\n2026-12-02,Bad row,20,30\n"
    result = parse_statement(data, "statement.csv")
    assert len(result.transactions) == 1 and len(result.skipped) == 1


def test_manual_mapping_and_explicit_date_order():
    data = b"Bank report\nWhen,What,Paid,Received\n01/02/2026,Cafe,20,\n"
    with pytest.raises(StatementError) as caught:
        parse_statement(data, "statement.csv", options=ImportOptions(header_row=2))
    assert caught.value.detail["columns"] == ["When", "What", "Paid", "Received"]
    opts = ImportOptions(header_row=2, columns=Columns(date=0, description=1, debit=2, credit=3))
    assert parse_statement(data, "statement.csv", options=opts).transactions[0]["date"] == date(2026, 2, 1)
    opts.date_order = "month_first"
    assert parse_statement(data, "statement.csv", options=opts).transactions[0]["date"] == date(2026, 1, 2)


@pytest.mark.parametrize("filename,data", [("statement.pdf", b"%PDF"), ("statement.xlsx", b"broken"), ("statement.csv", b"PKfake")])
def test_invalid_formats_fail_safely(filename, data):
    with pytest.raises(StatementError):
        parse_statement(data, filename)


def test_xlsx_expansion_limit():
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("xl/workbook.xml", b" " * (MAX_EXPANDED_BYTES + 1))
    with pytest.raises(StatementError) as caught:
        parse_statement(out.getvalue(), "statement.xlsx")
    assert caught.value.detail["code"] == "file_too_large"


def test_csv_row_limit_is_checked_before_unbounded_loading(monkeypatch):
    monkeypatch.setattr("app.services.statement_import.MAX_ROWS", 2)
    content = b"Date,Description,Debit,Credit\n" + b"2026-12-01,Cafe,20,\n" * 100
    with pytest.raises(StatementError) as caught:
        parse_statement(content, "statement.csv")
    assert caught.value.detail["code"] == "too_many_rows"


async def preview(client, content, *, password="", options=None, filename="sbi.xlsx"):
    return await client.post("/api/transactions/import/preview",
        files={"file": (filename, content)},
        data={"password": password, "options": json.dumps(options or {})})


async def test_authenticated_preview_has_no_writes_and_confirms_all_rows(auth_client, encrypted, caplog):
    with patch("app.services.transaction.categorize_merchant_with_llm", new=AsyncMock()) as llm:
        r = await preview(auth_client, encrypted, password=PASSWORD)
        assert r.status_code == 200, r.text
        p = r.json()
        assert p["transaction_count"] == 3 and Decimal(p["money_in"]) == Decimal("5000")
        assert Decimal(p["money_out"]) == Decimal("350.25")
        assert p["password_protected"]
        assert (await auth_client.get("/api/transactions")).json()["total"] == 0
        assert (await auth_client.get("/api/transactions/category-feedback")).json() == []
        r = await auth_client.post("/api/transactions/import", files={"file": ("sbi.xlsx", encrypted)},
            data={"password": PASSWORD, "options": json.dumps(p["options"]), "fingerprint": p["fingerprint"]})
        assert r.status_code == 201, r.text
        assert r.json()["imported_count"] == 3
        assert (await auth_client.get("/api/transactions")).json()["total"] == 3
        assert (await auth_client.get("/api/transactions/category-feedback")).json() == []
        llm.assert_not_awaited()
    assert PASSWORD not in r.text and PASSWORD not in caplog.text


async def test_preview_requires_authentication(client):
    assert (await preview(client, xlsx())).status_code == 401


async def test_failed_password_and_stale_preview_save_nothing(auth_client, encrypted):
    failed = await preview(auth_client, encrypted, password="NotThePassword")
    assert failed.status_code == 400 and failed.json()["detail"]["code"] == "incorrect_password"
    p = (await preview(auth_client, encrypted, password=PASSWORD)).json()
    workbook = load_workbook(io.BytesIO(xlsx()))
    workbook["Transactions"]["E6"] = 900
    changed_buffer = io.BytesIO()
    workbook.save(changed_buffer)
    workbook.close()
    changed = changed_buffer.getvalue()
    r = await auth_client.post("/api/transactions/import", files={"file": ("changed.xlsx", changed)},
                              data={"options": json.dumps(p["options"]), "fingerprint": p["fingerprint"]})
    assert r.status_code == 409
    assert (await auth_client.get("/api/transactions")).json()["total"] == 0


async def test_preview_list_is_a_sample_import_includes_full_file(auth_client):
    rows = [["Date", "Description", "Debit", "Credit"]] + [["2026-12-01", f"Synthetic cafe {i}", 10, ""] for i in range(35)]
    content = xlsx(rows)
    p = (await preview(auth_client, content)).json()
    assert len(p["rows"]) == 20 and p["transaction_count"] == 35
    r = await auth_client.post("/api/transactions/import", files={"file": ("sbi.xlsx", content)},
        data={"options": json.dumps(p["options"]), "fingerprint": p["fingerprint"]})
    assert r.status_code == 201 and r.json()["imported_count"] == 35


async def test_skipped_rows_need_explicit_confirmation(auth_client):
    content = b"Date,Description,Debit,Credit\n2026-12-01,Cafe,20,\nnot-a-date,Bad row,40,\n"
    p = (await preview(auth_client, content, filename="statement.csv")).json()
    assert p["skipped_count"] == 1
    data = {"options": json.dumps(p["options"]), "fingerprint": p["fingerprint"]}
    r = await auth_client.post("/api/transactions/import", files={"file": ("statement.csv", content)}, data=data)
    assert r.status_code == 409
    assert (await auth_client.get("/api/transactions")).json()["total"] == 0
    r = await auth_client.post("/api/transactions/import", files={"file": ("statement.csv", content)}, data={**data, "allow_skipped": "true"})
    assert r.status_code == 201 and r.json()["imported_count"] == 1


async def test_preview_uses_only_the_authenticated_owners_memory(auth_client):
    created = await auth_client.post("/api/transactions", json={
        "date": "2026-12-01", "description": "AMAZON GROCERIES", "amount": "10", "category": "Groceries",
    })
    assert created.status_code == 201
    content = xlsx([["Date", "Description", "Debit", "Credit"],
                    ["2026-12-02", "UPI/111222/AMAZON GROCERIES", 30, ""]])
    a = (await preview(auth_client, content)).json()
    assert a["rows"][0]["category"] == "Groceries"
    other = await auth_client.post("/api/auth/signup", json={
        "email": "statement-owner-b@example.com", "full_name": "Synthetic B", "password": "SyntheticOnly456!",
    })
    headers = {"Authorization": "Bearer " + other.json()["access_token"]}
    b = await auth_client.post("/api/transactions/import/preview", headers=headers,
                               files={"file": ("sbi.xlsx", content)})
    assert b.status_code == 200
    assert b.json()["rows"][0]["category"] != "Groceries"
    assert (await auth_client.get("/api/transactions", headers=headers)).json()["total"] == 0
    assert (await auth_client.get("/api/transactions/category-feedback", headers=headers)).json() == []


async def test_changing_settings_requires_a_new_preview(auth_client):
    content = xlsx()
    p = (await preview(auth_client, content)).json()
    options = {**p["options"], "date_order": "month_first"}
    r = await auth_client.post("/api/transactions/import", files={"file": ("sbi.xlsx", content)},
                              data={"options": json.dumps(options), "fingerprint": p["fingerprint"]})
    assert r.status_code == 409
    assert (await auth_client.get("/api/transactions")).json()["total"] == 0
