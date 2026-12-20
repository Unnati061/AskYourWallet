import * as React from 'react';
import axios from 'axios';
import { ErrorState } from '@/components/states';
import { Money } from '@/components/Money';
import { Button } from '@/components/ui/button';
import { Dialog } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select } from '@/components/ui/select';
import { importTransactions, previewStatement } from '@/features/transactions/api';
import { errorMessage } from '@/lib/api';
import { useAuth } from '@/features/auth/auth-context';
import type { StatementField, StatementImportOptions, StatementPreview } from '@/lib/types';

const DEFAULT_OPTIONS: StatementImportOptions = {
  sheet: null, header_row: null, date_order: 'day_first', amount_mode: 'auto', columns: null,
};
const FIELDS: Array<[StatementField, string]> = [
  ['date', 'Transaction date'], ['description', 'Description'], ['debit', 'Debit / money out'],
  ['credit', 'Credit / money in'], ['amount', 'Single amount'], ['direction', 'Debit / credit marker'],
];

export function ImportDialog({open, onClose, onImported}: {
  open: boolean; onClose: () => void; onImported: (message: string) => void;
}) {
  const {user} = useAuth();
  const [file, setFile] = React.useState<File | null>(null);
  const [password, setPassword] = React.useState('');
  const [options, setOptions] = React.useState<StatementImportOptions>(DEFAULT_OPTIONS);
  const [preview, setPreview] = React.useState<StatementPreview | null>(null);
  const [columns, setColumns] = React.useState<string[]>([]);
  const [sheets, setSheets] = React.useState<string[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState<'preview' | 'import' | null>(null);
  const [allowSkipped, setAllowSkipped] = React.useState(false);
  const reset = React.useCallback(() => {
    setFile(null); setPassword(''); setOptions(DEFAULT_OPTIONS); setPreview(null);
    setColumns([]); setSheets([]); setError(null); setAllowSkipped(false);
  }, []);
  React.useEffect(() => {if (!open) reset();}, [open, reset]);
  const close = () => {if (!busy) {reset(); onClose();}};
  const changeOptions = (next: StatementImportOptions) => {
    setOptions(next); setPreview(null); setError(null); setAllowSkipped(false);
  };
  const showError = (failure: unknown) => {
    if (axios.isAxiosError(failure)) {
      const detail = failure.response?.data?.detail;
      if (detail && typeof detail === 'object' && typeof detail.message === 'string') {
        setError(detail.message);
        if (Array.isArray(detail.sheets)) setSheets(detail.sheets);
        if (Array.isArray(detail.columns)) setColumns(detail.columns);
        if (detail.options) setOptions(detail.options);
        return;
      }
    }
    setError(errorMessage(failure, 'Could not read the statement. Please try again.'));
  };
  const inspect = async () => {
    if (!file) return;
    setBusy('preview'); setError(null); setPreview(null); setAllowSkipped(false);
    try {
      const result = await previewStatement(file, password, options);
      setPreview(result); setOptions(result.options); setColumns(result.columns); setSheets(result.sheets);
    } catch (failure) {showError(failure);} finally {setBusy(null);}
  };
  const confirm = async () => {
    if (!file || !preview) return;
    setBusy('import'); setError(null);
    try {
      const result = await importTransactions(file, {password, options, fingerprint: preview.fingerprint, allowSkipped});
      reset(); onImported(result.message); onClose();
    } catch (failure) {showError(failure);} finally {setBusy(null);}
  };
  const excel = file && /\.xlsx?$/i.test(file.name);
  return <Dialog open={open} onClose={close} title="Import a bank statement"
    description="Upload your bank's Excel or CSV file, check the preview, then confirm."
    className="sm:max-w-3xl"
    footer={<>
      <Button variant="ghost" size="sm" onClick={close} disabled={Boolean(busy)}>Cancel</Button>
      <Button variant={preview ? 'outline' : 'default'} size="sm" onClick={() => void inspect()} disabled={!file || Boolean(busy)}>
        {busy === 'preview' ? 'Reading statement…' : preview ? 'Refresh preview' : 'Preview statement'}
      </Button>
      {preview ? <Button size="sm" onClick={() => void confirm()} disabled={Boolean(busy) || (preview.skipped_count > 0 && !allowSkipped)}>
        {busy === 'import' ? 'Importing…' : `Import ${preview.transaction_count} transactions`}
      </Button> : null}
    </>}
  >
    <div className="space-y-4">
      {error ? <ErrorState message={error} /> : null}
      {user?.email === 'demo@askyourwallet.app' ? <p className="rounded-md border border-warning/40 p-2 text-xs">
        This is a shared demo account. Use your own account for a real bank statement.
      </p> : null}
      <div className="space-y-1.5">
        <Label htmlFor="statement-file">Bank statement</Label>
        <input id="statement-file" type="file" accept=".csv,.xlsx,.xls" disabled={Boolean(busy)}
          className="block w-full rounded-md border border-input text-sm file:mr-3 file:border-0 file:border-r file:px-3 file:py-2"
          onChange={(event) => {
            reset(); const picked = event.target.files?.[0];
            if (!picked) return;
            if (picked.size > 5 * 1024 * 1024) {setError('Choose a statement smaller than 5 MB.'); return;}
            if (!/\.(csv|xlsx|xls)$/i.test(picked.name)) {setError('Choose the Excel or CSV export. PDF statements are not supported yet.'); return;}
            setFile(picked);
          }} />
        <p className="text-xs text-muted-foreground">Excel (.xlsx, .xls) or CSV · up to 5 MB · no conversion needed for Excel.</p>
      </div>
      {excel ? <div className="space-y-1.5">
        <Label htmlFor="statement-password">File password (if protected)</Label>
        <Input id="statement-password" type="password" autoComplete="off" maxLength={1024} value={password} disabled={Boolean(busy)}
          placeholder="Enter the password provided by your bank"
          onChange={(event) => {setPassword(event.target.value); setPreview(null); setError(null);}} />
        <p className="text-xs text-muted-foreground">Used only to open this upload. The app does not retain or log your password or keep a copy of the original file.</p>
      </div> : null}
      <details className="rounded-md border border-border p-3 text-xs">
        <summary className="cursor-pointer font-medium">Check or adjust table settings</summary>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {sheets.length > 0 ? <div><Label htmlFor="statement-sheet">Worksheet</Label>
            <Select id="statement-sheet" value={options.sheet ?? ''} disabled={Boolean(busy)} onChange={(event) => {
              changeOptions({...options, sheet: event.target.value || null, header_row: null, columns: null}); setColumns([]);
            }}><option value="">Detect automatically</option>{sheets.map(name => <option key={name}>{name}</option>)}</Select>
          </div> : null}
          <div><Label htmlFor="statement-header">Header row</Label>
            <Input id="statement-header" type="number" min={1} max={60} placeholder="Detect automatically" value={options.header_row ?? ''} disabled={Boolean(busy)}
              onChange={(event) => {changeOptions({...options, header_row: event.target.value ? Number(event.target.value) : null, columns: null}); setColumns([]);}} />
          </div>
          <div><Label htmlFor="statement-dates">Date order</Label>
            <Select id="statement-dates" value={options.date_order} disabled={Boolean(busy)} onChange={event => changeOptions({...options, date_order: event.target.value as StatementImportOptions['date_order']})}>
              <option value="day_first">Day / month / year (Indian statements)</option><option value="month_first">Month / day / year</option>
            </Select>
          </div>
          <div><Label htmlFor="statement-amounts">Amount direction</Label>
            <Select id="statement-amounts" value={options.amount_mode} disabled={Boolean(busy)} onChange={event => changeOptions({...options, amount_mode: event.target.value as StatementImportOptions['amount_mode']})}>
              <option value="auto">Detect debit / credit columns</option><option value="signed">Negative = money out; positive = money in</option>
              <option value="expense">Single amounts are all money out</option><option value="income">Single amounts are all money in</option>
            </Select>
          </div>
          {columns.length > 0 ? FIELDS.map(([field, label]) => <div key={field}>
            <Label htmlFor={`statement-column-${field}`}>{label}</Label>
            <Select id={`statement-column-${field}`} value={options.columns?.[field] ?? ''} disabled={Boolean(busy)}
              onChange={event => changeOptions({...options, columns: {...options.columns, [field]: event.target.value === '' ? null : Number(event.target.value)}})}>
              <option value="">Not used</option>{columns.map((name, index) => <option key={index} value={index}>{index + 1}. {name}</option>)}
            </Select>
          </div>) : null}
        </div>
      </details>
      {preview ? <section className="space-y-3" aria-label="Statement preview">
        <p className="text-sm font-medium">{preview.transaction_count} transactions ready · {preview.skipped_count} skipped · {preview.ignored_count} blank or summary rows ignored</p>
        <p className="text-xs text-muted-foreground">Worksheet: {options.sheet} · header row {options.header_row} · dates: {options.date_order === 'day_first' ? 'day/month/year' : 'month/day/year'}</p>
        <div className="flex flex-wrap gap-5 text-sm"><span>Money out: <Money value={preview.money_out} /></span><span>Money in: <Money value={preview.money_in} /></span></div>
        <ul className="space-y-1 text-xs text-muted-foreground">{preview.warnings.map(w => <li key={w}>{w}</li>)}</ul>
        <div className="max-h-64 overflow-auto rounded-md border border-border">
          <table className="w-full text-left text-xs"><thead className="bg-secondary"><tr><th className="p-2">Date</th><th className="p-2">Description</th><th className="p-2">Direction</th><th className="p-2 text-right">Amount</th><th className="p-2">Category</th></tr></thead>
            <tbody>{preview.rows.map((row, index) => <tr key={index} className="border-t border-border"><td className="whitespace-nowrap p-2">{row.date}</td><td className="max-w-xs p-2 break-words">{row.description}</td><td className="p-2">{row.type === 'expense' ? 'Money out' : 'Money in'}</td><td className="whitespace-nowrap p-2 text-right"><Money value={row.amount} /></td><td className="p-2">{row.category ?? '—'}</td></tr>)}</tbody>
          </table>
        </div>
        <p className="text-xs text-muted-foreground">Showing the first {preview.rows.length} of {preview.transaction_count} valid transactions. Confirming imports all {preview.transaction_count}.</p>
        {preview.skipped_count > 0 ? <div className="space-y-2 rounded-md border border-warning/40 p-3 text-xs">
          <ul>{preview.skipped_rows.map(row => <li key={row.row}>Row {row.row}: {row.reason}</li>)}</ul>
          {preview.skipped_count > preview.skipped_rows.length ? <p>Showing the first {preview.skipped_rows.length} skipped-row reasons.</p> : null}
          <label className="flex gap-2"><input type="checkbox" checked={allowSkipped} onChange={event => setAllowSkipped(event.target.checked)} disabled={Boolean(busy)} />I checked the skipped rows and want to import the valid transactions.</label>
        </div> : null}
      </section> : <p className="text-xs text-muted-foreground">SBI-style introductory rows and debit/credit columns are detected automatically when recognized. Nothing is saved until you confirm the preview.</p>}
    </div>
  </Dialog>;
}
