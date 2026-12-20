import { api } from "@/lib/api";
import type {
  ImportResult,
  Transaction,
  TransactionFilters,
  TransactionInput,
  TransactionPage,
  StatementImportOptions,
  StatementPreview,
} from "@/lib/types";

/**
 * Blank filter fields are dropped rather than sent as empty strings: FastAPI
 * validates `type` against a pattern and `start_date` as a date, so `type=""`
 * would come back as a 422 instead of "no filter".
 */
function toParams(filters: TransactionFilters): Record<string, string | number | boolean> {
  const params: Record<string, string | number | boolean> = {};
  for (const [key, value] of Object.entries(filters)) {
    if (value === undefined || value === null || value === "") continue;
    params[key] = value as string | number | boolean;
  }
  return params;
}

export async function fetchTransactions(filters: TransactionFilters): Promise<TransactionPage> {
  const { data } = await api.get<TransactionPage>("/transactions", { params: toParams(filters) });
  return data;
}

export async function createTransaction(input: TransactionInput): Promise<Transaction> {
  const { data } = await api.post<Transaction>("/transactions", input);
  return data;
}

/** Partial update: omitted keys are left untouched by the backend. */
export async function updateTransaction(
  id: string,
  input: Partial<TransactionInput>,
): Promise<Transaction> {
  const { data } = await api.put<Transaction>(`/transactions/${id}`, input);
  return data;
}

export async function deleteTransaction(id: string): Promise<void> {
  await api.delete(`/transactions/${id}`);
}

export async function forgetCategoryMemory(): Promise<void> {
  await api.delete('/transactions/category-memory');
}

export async function fetchCategorySuggestions(description: string, type: 'income' | 'expense'): Promise<{categories: string[]; explanations: Record<string,string>}> {
  const { data } = await api.post<{ categories: string[]; explanations: Record<string,string> }>('/transactions/category-suggestions', { description, type });
  return data;
}

export async function bulkReviewTransactions(ids: string[], category: string, remember: boolean): Promise<void> {
  await api.post('/transactions/bulk-review', { items: ids.map((id) => ({ id, category })), remember_category: remember, training_consent: false });
}

/**
 * Statement import. No Content-Type is set here on purpose: the browser has to write
 * `multipart/form-data; boundary=…` itself, and the shared axios instance
 * deliberately carries no default Content-Type for the same reason.
 */
export async function importTransactions(file: File, confirmation?: {
  password: string; options: StatementImportOptions; fingerprint: string; allowSkipped: boolean;
}): Promise<ImportResult> {
  const form = new FormData();
  form.append("file", file);
  if (confirmation) {
    form.append('password', confirmation.password);
    form.append('options', JSON.stringify(confirmation.options));
    form.append('fingerprint', confirmation.fingerprint);
    form.append('allow_skipped', String(confirmation.allowSkipped));
  }
  const { data } = await api.post<ImportResult>("/transactions/import", form, {timeout: 90000});
  return data;
}

export async function previewStatement(file: File, password: string, options: StatementImportOptions): Promise<StatementPreview> {
  const form = new FormData();
  form.append('file', file);
  form.append('password', password);
  form.append('options', JSON.stringify(options));
  const {data} = await api.post<StatementPreview>('/transactions/import/preview', form, {timeout: 90000});
  return data;
}
