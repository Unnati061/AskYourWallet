"""Bounded, in-memory statement preview; opening encrypted files requires their password.

The parser keeps buffers in memory and does not retain, log or send them to AI.
Parsing is separate from the existing owner-scoped transaction insertion service.
"""
import csv
import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from itertools import islice
from typing import Literal

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field

from app.services.transaction import _to_decimal
from app.services.categorization.indian import ambiguous_refund, indian_category, income_category
from app.services.categorization.rules import categorize_safely, extract_merchant
from app.services.categorization.ml import categorize_with_model

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_EXPANDED_BYTES = 30 * 1024 * 1024
MAX_ROWS = 10000
MAX_COLUMNS = 100
SCAN_ROWS = 60
MAX_SHEETS = 20
PREVIEW_ROWS = 20


class Columns(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date: int | None = Field(default=None, ge=0, lt=MAX_COLUMNS)
    description: int | None = Field(default=None, ge=0, lt=MAX_COLUMNS)
    debit: int | None = Field(default=None, ge=0, lt=MAX_COLUMNS)
    credit: int | None = Field(default=None, ge=0, lt=MAX_COLUMNS)
    amount: int | None = Field(default=None, ge=0, lt=MAX_COLUMNS)
    direction: int | None = Field(default=None, ge=0, lt=MAX_COLUMNS)


class ImportOptions(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sheet: str | None = Field(default=None, max_length=100)
    header_row: int | None = Field(default=None, ge=1, le=SCAN_ROWS)
    date_order: Literal["day_first", "month_first"] = "day_first"
    amount_mode: Literal["auto", "signed", "expense", "income"] = "auto"
    columns: Columns | None = None


class StatementError(ValueError):
    def __init__(self, code, message, **context):
        super().__init__(message)
        self.detail = dict(code=code, message=message, **context)


class LimitedBuffer(io.BytesIO):
    def write(self, value):
        if self.tell() + len(value) > MAX_EXPANDED_BYTES:
            raise StatementError("file_too_large", "The expanded workbook is too large to import.")
        return super().write(value)


def normal(value):
    return re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()


ALIASES = {
    "date": ["txn date", "transaction date", "date", "posting date", "post date", "booking date", "value date"],
    "description": ["description", "narration", "particulars", "transaction details", "transaction remarks", "remarks", "payee", "merchant", "details", "memo"],
    "debit": ["debit", "debit amount", "debit amt", "withdrawal", "withdrawal amt", "withdrawal amount", "withdrawals", "dr amount", "dr"],
    "credit": ["credit", "credit amount", "credit amt", "deposit", "deposit amt", "deposit amount", "deposits", "cr amount", "cr"],
    "amount": ["amount", "transaction amount", "txn amount", "value", "payment amount"],
    "direction": ["dr cr", "cr dr", "debit credit", "credit debit", "direction", "transaction direction"],
}


def detect_columns(row):
    names = [normal(v) for v in row]
    result = {}
    for field, aliases in ALIASES.items():
        for alias in aliases:
            # A currency suffix such as "Debit (INR)" is harmless. Balance is
            # intentionally absent from the amount aliases.
            matches = [i for i, name in enumerate(names) if name == alias or name in [alias + " inr", alias + " rs"]]
            if matches:
                result[field] = matches[0]
                break
    if "debit" in result or "credit" in result:
        result.pop("amount", None)
        result.pop("direction", None)
    return Columns(**result)


def usable(columns):
    return columns.date is not None and columns.description is not None and any(
        getattr(columns, key) is not None for key in ["debit", "credit", "amount"]
    )


def check_zip(content):
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > 2000 or sum(x.file_size for x in entries) > MAX_EXPANDED_BYTES:
                raise StatementError("file_too_large", "The expanded workbook is too large to import.")
            if any(x.flag_bits & 1 for x in entries):
                raise StatementError("unsupported_file", "ZIP-password protection is not an Excel statement format.")
            if "xl/workbook.xml" not in archive.namelist():
                raise StatementError("invalid_workbook", "The file is not an Excel workbook.")
    except zipfile.BadZipFile:
        raise StatementError("invalid_workbook", "The Excel workbook is damaged or has an unsupported format.") from None


def open_excel(content, password):
    encrypted = False
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        import msoffcrypto
        from msoffcrypto.exceptions import InvalidKeyError, DecryptionError, FileFormatError
        try:
            office = msoffcrypto.OfficeFile(io.BytesIO(content))
            encrypted = office.is_encrypted()
            if encrypted:
                if not password:
                    raise StatementError("password_required", "This statement is protected. Enter its file-opening password.")
                output = LimitedBuffer()
                info = getattr(office, "info", {})
                if isinstance(info, dict) and info.get("spinValue", 0) > 1_000_000:
                    raise StatementError("unsupported_protection", "This workbook's protection exceeds the supported processing limit.")
                office.load_key(password=password)
                if getattr(office, "type", None) == "agile":
                    office.decrypt(output, verify_integrity=True)
                else:
                    office.decrypt(output)
                content = output.getvalue()
        except StatementError:
            raise
        except (InvalidKeyError, DecryptionError):
            raise StatementError("incorrect_password", "The password did not open this statement. Check it and try again.") from None
        except FileFormatError:
            raise StatementError("unsupported_file", "This file is not a supported Excel statement.") from None
        except Exception:
            raise StatementError("invalid_workbook", "The protected workbook could not be read. Its protection format may be unsupported.") from None
    if content.startswith(b"PK"):
        check_zip(content)
        from openpyxl import load_workbook
        try:
            book = load_workbook(io.BytesIO(content), read_only=True, data_only=True, keep_links=False)
        except Exception:
            raise StatementError("invalid_workbook", "The Excel workbook could not be read.") from None
        if len(book.worksheets) > MAX_SHEETS:
            book.close()
            raise StatementError("too_many_sheets", "The workbook has too many worksheets (maximum 20).")
        sheets = [sheet.title for sheet in book.worksheets]
        def rows(name, maximum):
            sheet = book[name]
            if sheet.max_column and sheet.max_column > MAX_COLUMNS:
                raise StatementError("too_many_columns", "The transaction worksheet has more than 100 columns.")
            return list(sheet.iter_rows(max_row=min(sheet.max_row or maximum, maximum), max_col=min(sheet.max_column or MAX_COLUMNS, MAX_COLUMNS), values_only=True))
        return sheets, rows, book.close, encrypted
    if content.startswith(b"\xd0\xcf\x11\xe0"):
        import xlrd
        try:
            book = xlrd.open_workbook(file_contents=content, on_demand=True)
        except Exception:
            raise StatementError("invalid_workbook", "The legacy Excel workbook could not be read.") from None
        if book.nsheets > MAX_SHEETS:
            book.release_resources()
            raise StatementError("too_many_sheets", "The workbook has too many worksheets (maximum 20).")
        def rows(name, maximum):
            sheet = book.sheet_by_name(name)
            if sheet.ncols > MAX_COLUMNS:
                raise StatementError("too_many_columns", "The transaction worksheet has more than 100 columns.")
            result = []
            for i in range(min(sheet.nrows, maximum)):
                row = []
                for cell in sheet.row(i):
                    row.append(xlrd.xldate_as_datetime(cell.value, book.datemode) if cell.ctype == xlrd.XL_CELL_DATE else cell.value)
                result.append(row)
            return result
        return book.sheet_names(), rows, book.release_resources, encrypted
    raise StatementError("unsupported_file", "This is not a supported .xlsx or .xls workbook. Renaming a PDF or HTML file does not convert it to Excel.")


def parsed_date(value, day_first):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        text = value.strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}(?:$|[ T])", text):
            return date.fromisoformat(text[:10])
        parsed = pd.to_datetime(text, dayfirst=day_first)
        return None if pd.isna(parsed) else parsed.date()
    except (ValueError, TypeError, OverflowError):
        return None


@dataclass
class ParsedStatement:
    transactions: list
    sheets: list
    columns: list
    options: ImportOptions
    encrypted: bool
    skipped: list
    ignored: int
    fingerprint: str


def parse_statement(content, filename, password="", options=None):
    options = options or ImportOptions()
    if not content:
        raise StatementError("empty_file", "The statement file is empty.")
    if len(content) > MAX_FILE_BYTES:
        raise StatementError("file_too_large", "The statement is larger than the 5 MB limit.")
    if len(password) > 1024:
        raise StatementError("invalid_password", "The file password is too long.")
    extension = Path(filename or "").suffix.lower()
    close = lambda: None
    encrypted = False
    if extension == ".csv":
        if b"\x00" in content or content.startswith((b"PK", b"\xd0\xcf")):
            raise StatementError("unsupported_file", "Choose the original Excel file rather than renaming it to CSV.")
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = content.decode("cp1252")
        try:
            dialect = csv.Sniffer().sniff(text[:16384], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        reader = csv.reader(io.StringIO(text), dialect)
        data = list(islice(reader, MAX_ROWS + SCAN_ROWS + 2))
        if next(reader, None) is not None:
            raise StatementError("too_many_rows", "Import at most 10,000 statement rows at a time.")
        if any(len(row) > MAX_COLUMNS for row in data):
            raise StatementError("too_many_columns", "The statement has more than 100 columns.")
        sheets = ["CSV"]
        def read_rows(name, maximum):
            return data[:maximum]
    elif extension in {".xlsx", ".xls"}:
        sheets, read_rows, close, encrypted = open_excel(content, password)
    else:
        raise StatementError("unsupported_file", "Choose a CSV, XLSX or XLS statement. PDF import is not supported yet.")
    try:
        if options.sheet and options.sheet not in sheets:
            raise StatementError("sheet_required", "Choose a worksheet from this file.", sheets=sheets)
        candidates = [options.sheet] if options.sheet else sheets
        chosen = None
        for name in candidates:
            sample = read_rows(name, SCAN_ROWS)
            indices = [options.header_row - 1] if options.header_row else range(len(sample))
            for index in indices:
                row = sample[index] if index < len(sample) else []
                mapping = options.columns or detect_columns(row)
                if usable(mapping) or (options.header_row and row):
                    chosen = name, index, row, mapping
                    break
            if chosen:
                break
        if chosen is None:
            raise StatementError("layout_required", "Could not locate the transaction table. Select the worksheet and header row, then preview again.", sheets=sheets)
        sheet, index, header, mapping = chosen
        applied = options.model_copy(update={"sheet": sheet, "header_row": index + 1, "columns": mapping})
        column_labels = [str(v).strip() if v is not None else f"Column {i+1}" for i, v in enumerate(header)]
        if not usable(mapping):
            raise StatementError("columns_required", "Choose the date, description and amount columns, then preview again.",
                                 sheets=sheets, columns=column_labels, options=applied.model_dump())
        if mapping.amount is not None and (mapping.debit is not None or mapping.credit is not None):
            raise StatementError("invalid_columns", "Choose either separate debit/credit columns or a single amount column, not both.")
        positions = [v for v in mapping.model_dump().values() if v is not None]
        if len(positions) != len(set(positions)) or any(v >= len(header) for v in positions):
            raise StatementError("invalid_columns", "Choose a different, existing column for each transaction field.")
        all_rows = read_rows(sheet, MAX_ROWS + SCAN_ROWS + 2)
        body = all_rows[index + 1:]
        if len(body) > MAX_ROWS:
            raise StatementError("too_many_rows", "Import at most 10,000 statement rows at a time.")
        def get(row, field):
            position = getattr(mapping, field)
            return row[position] if position is not None and position < len(row) else None
        # A positive amount alone cannot distinguish debit from credit. Do not
        # silently turn an entire bank statement into income.
        if mapping.debit is None and mapping.credit is None and mapping.direction is None and options.amount_mode == "auto":
            amounts = [_to_decimal(get(row, "amount")) for row in body]
            if any(v and v > 0 for v in amounts) and not any(v and v < 0 for v in amounts):
                raise StatementError("amount_direction_required", "This file has positive amounts without debit/credit labels. Choose how amounts indicate payments and receipts, then preview again.", sheets=sheets, columns=column_labels, options=applied.model_dump())
        transactions, skipped, ignored, cache = [], [], 0, {}
        for number, row in enumerate(body, index + 2):
            raw_desc = get(row, "description")
            desc = str(raw_desc).strip() if raw_desc is not None else ""
            when = parsed_date(get(row, "date"), options.date_order == "day_first")
            if not any(v is not None and str(v).strip() for v in row) or normal(desc) in {"opening balance", "closing balance", "balance brought forward", "balance carried forward", "total", "totals"}:
                ignored += 1
                continue
            if normal(get(row, "date")) == normal(header[mapping.date]):
                ignored += 1
                continue
            reason = None
            value = None
            direction = None
            if mapping.debit is not None or mapping.credit is not None:
                debit, credit = _to_decimal(get(row, "debit")), _to_decimal(get(row, "credit"))
                if debit and credit:
                    reason = "Both debit and credit are filled; verify this row."
                elif debit:
                    value, direction = abs(debit), "expense"
                elif credit:
                    value, direction = abs(credit), "income"
                else:
                    reason = "No valid nonzero debit or credit amount."
            else:
                amount = _to_decimal(get(row, "amount"))
                marker = normal(get(row, "direction"))
                if not amount:
                    reason = "No valid nonzero amount."
                elif mapping.direction is not None:
                    if marker in {"dr", "d", "debit", "expense", "withdrawal", "money out"}:
                        value, direction = abs(amount), "expense"
                    elif marker in {"cr", "c", "credit", "income", "deposit", "money in"}:
                        if amount < 0:
                            reason = "Negative amount conflicts with a credit direction."
                        else:
                            value, direction = amount, "income"
                    else:
                        reason = "Unrecognized debit/credit direction."
                elif options.amount_mode in {"expense", "income"}:
                    value, direction = abs(amount), options.amount_mode
                else:
                    value, direction = abs(amount), "expense" if amount < 0 else "income"
            if not when or not 1900 <= when.year <= 2100:
                reason = "Invalid or missing transaction date."
            elif not desc or desc.lower() in {"nan", "none"}:
                reason = "Missing transaction description."
            elif len(desc) > 500:
                reason = "Description exceeds the 500-character limit."
            if reason:
                skipped.append({"row": number, "reason": reason})
                continue
            amount = value.quantize(Decimal("0.01"))
            if amount <= 0:
                skipped.append({"row": number, "reason": "Amount rounds to zero."})
                continue
            key = desc, direction
            if key not in cache:
                category = None if ambiguous_refund(desc) else indian_category(desc) or categorize_safely(desc)
                if not category and not ambiguous_refund(desc):
                    category = income_category(desc) if direction == "income" else categorize_with_model(desc)
                cache[key] = category, extract_merchant(desc)
            category, merchant = cache[key]
            transactions.append(dict(date=when, description=desc, amount=amount, type=direction,
                                     category=category, merchant=merchant,
                                     notes=f"Imported from {extension[1:].upper()} statement on {date.today().isoformat()}"))
        if not transactions:
            raise StatementError("no_transactions", "No valid transactions were found. Check the selected columns, header row and date order.", sheets=sheets, columns=column_labels, options=applied.model_dump(), skipped_rows=skipped[:20])
        fingerprint = hashlib.sha256(content + json.dumps(applied.model_dump(), sort_keys=True).encode()).hexdigest()
        return ParsedStatement(transactions, sheets, column_labels, applied, encrypted, skipped, ignored, fingerprint)
    finally:
        close()
