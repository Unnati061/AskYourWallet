import { zodResolver } from "@hookform/resolvers/zod";
import * as React from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { ErrorState } from "@/components/states";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Input, Textarea } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { createTransaction, updateTransaction, fetchCategorySuggestions } from "@/features/transactions/api";
import { useCategories } from "@/hooks/useCategories";
import { errorMessage } from "@/lib/api";
import { todayISO } from "@/lib/format";
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import type { Transaction, TransactionInput } from "@/lib/types";

/**
 * Mirrors backend/app/schemas/transaction.py: description 1-500, amount > 0 with
 * at most two decimal places, type one of income/expense. Amount stays a string
 * all the way to the API because the column is a Decimal — parsing it into a
 * float here would be the one place rounding could creep in.
 */
const schema = z.object({
  date: z.string().min(1, "Pick a date"),
  description: z
    .string()
    .trim()
    .min(1, "Describe the transaction")
    .max(500, "Keep it under 500 characters"),
  amount: z
    .string()
    .min(1, "Enter an amount")
    .regex(/^\d+(\.\d{1,2})?$/, "Use digits and up to two decimals, e.g. 24.50")
    .refine((value) => Number(value) > 0, "Amount must be greater than zero"),
  type: z.enum(["income", "expense"]),
  /** "" means "let the backend categorise this". */
  category: z.string(),
  merchant: z.string().trim().max(255, "Keep it under 255 characters"),
  notes: z.string(),
});

type FormValues = z.infer<typeof schema>;

function defaultsFor(transaction: Transaction | null): FormValues {
  return {
    date: transaction?.date ?? todayISO(),
    description: transaction?.description ?? "",
    amount: transaction?.amount ?? "",
    type: transaction?.type ?? "expense",
    category: transaction?.category ?? "",
    merchant: transaction?.merchant ?? "",
    notes: transaction?.notes ?? "",
  };
}

export interface TransactionDialogProps {
  open: boolean;
  /** null opens the form empty (add); a transaction opens it prefilled (edit). */
  transaction: Transaction | null;
  onClose: () => void;
  onSaved: (transaction: Transaction) => void;
}

export function TransactionDialog({
  open,
  transaction,
  onClose,
  onSaved,
}: TransactionDialogProps) {
  const categories = useCategories();
  const [formError, setFormError] = React.useState<string | null>(null);
  const [rememberCategory, setRememberCategory] = React.useState(true);
  const [trainingConsent, setTrainingConsent] = React.useState(false);
  const [suggestions, setSuggestions] = React.useState<string[]>([]);
  const [explanations, setExplanations] = React.useState<Record<string,string>>({});
  const [suggestionsLoading, setSuggestionsLoading] = React.useState(false);
  const [suggestionsError, setSuggestionsError] = React.useState(false);

  const {
    register,
    handleSubmit,
    reset,
    watch,
    setValue,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({
    resolver: zodResolver(schema),
    defaultValues: defaultsFor(transaction),
  });
  const description = watch('description');
  const direction = watch('type');
  const selectedCategory = watch('category');
  const debouncedDescription = useDebouncedValue(description);

  React.useEffect(() => {
    let active = true;
    if (!open || selectedCategory || debouncedDescription.trim().length < 3 || debouncedDescription.length > 500) {
      setSuggestions([]);
      setSuggestionsLoading(false);
      return;
    }
    setSuggestionsLoading(true);
    setSuggestionsError(false);
    fetchCategorySuggestions(debouncedDescription, direction)
      .then((items) => { if (active) { setSuggestions(items.categories); setExplanations(items.explanations ?? {}); } })
      .catch(() => { if (active) { setSuggestions([]); setSuggestionsError(true); } })
      .finally(() => { if (active) setSuggestionsLoading(false); });
    return () => { active = false; };
  }, [open, selectedCategory, debouncedDescription, direction]);

  // Reopening the dialog for a different row has to refill the fields; the form
  // is mounted once and reused.
  React.useEffect(() => {
    if (open) {
      reset(defaultsFor(transaction));
      setFormError(null);
      setRememberCategory(true);
      setTrainingConsent(false);
    }
  }, [open, transaction, reset]);

  const onSubmit = async (values: FormValues) => {
    setFormError(null);

    const payload: TransactionInput = {
      date: values.date,
      description: values.description,
      amount: values.amount,
      type: values.type,
      merchant: values.merchant || null,
      notes: values.notes || null,
      remember_category: rememberCategory,
      training_consent: trainingConsent,
    };
    // Leaving the picker on "Auto" omits the field entirely, which is what makes
    // the backend run the rules engine and then the LLM fallback. On edit the
    // description is always sent, so an omitted category re-derives it too.
    if (values.category) payload.category = values.category;

    try {
      const saved = transaction
        ? await updateTransaction(transaction.id, payload)
        : await createTransaction(payload);
      onSaved(saved);
      onClose();
    } catch (error) {
      setFormError(errorMessage(error, "Could not save the transaction."));
    }
  };

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title={transaction?.category === null ? "Review transaction category" : transaction ? "Edit transaction" : "Add transaction"}
      description={
        transaction
          ? transaction.category === null
            ? "Choose the correct category, or Other if none applies. Saving Auto may leave it needing review."
            : "Changing the description re-runs categorisation unless you pick a category."
          : "Leave the category on Auto and it will be worked out from the description."
      }
      footer={
        <>
          <Button variant="ghost" size="sm" onClick={onClose} disabled={isSubmitting}>
            Cancel
          </Button>
          <Button
            type="submit"
            size="sm"
            form="transaction-form"
            disabled={isSubmitting}
          >
            {isSubmitting ? "Saving…" : transaction ? "Save changes" : "Add transaction"}
          </Button>
        </>
      }
    >
      <form
        id="transaction-form"
        onSubmit={handleSubmit(onSubmit)}
        className="space-y-4"
        noValidate
        onKeyDown={(event) => {
          if (event.ctrlKey && event.key === 'Enter' && !isSubmitting) { event.preventDefault(); event.currentTarget.requestSubmit(); }
          const index=Number(event.key)-1;
          if (event.altKey && index>=0 && index<3 && suggestions[index] && !selectedCategory && description===debouncedDescription && !suggestionsLoading) {
            event.preventDefault(); setValue('category',suggestions[index],{shouldDirty:true,shouldValidate:true});
          }
        }}
      >
        {formError ? <ErrorState message={formError} /> : null}
        {transaction?.category_warning ? <div className="rounded-md border border-warning/40 p-3 text-xs">
          <p>{transaction.category_warning}</p>
          {transaction.preferred_category ? <Button type="button" size="sm" variant="outline" className="mt-2"
            onClick={() => setValue('category',transaction.preferred_category!,{shouldDirty:true,shouldValidate:true})}>
            Use saved preference: {transaction.preferred_category}
          </Button> : null}
        </div> : null}

        <div className="space-y-2 rounded-md border border-border p-3 text-xs text-muted-foreground">
          <label className="flex items-start gap-2">
            <input type="checkbox" checked={rememberCategory} onChange={(event) => setRememberCategory(event.target.checked)} />
            Remember my chosen category for matching purchase contexts, only in my account.
          </label>
          <label className="flex items-start gap-2">
            <input type="checkbox" checked={trainingConsent} onChange={(event) => setTrainingConsent(event.target.checked)} />
            Allow this correction to be considered for future model training (optional).
          </label>
          <p>Broad stores need specific purchase context. Corrections stay private; training consent is off by default.</p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="tx-date">Date</Label>
            <Input id="tx-date" type="date" aria-invalid={Boolean(errors.date)} {...register("date")} />
            {errors.date ? <p className="text-xs text-critical">{errors.date.message}</p> : null}
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="tx-amount">Amount</Label>
            <Input
              id="tx-amount"
              type="text"
              inputMode="decimal"
              placeholder="0.00"
              className="figure"
              aria-invalid={Boolean(errors.amount)}
              {...register("amount")}
            />
            {errors.amount ? (
              <p className="text-xs text-critical">{errors.amount.message}</p>
            ) : null}
          </div>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="tx-description">Description</Label>
          <Input
            id="tx-description"
            placeholder="Whole Foods Market"
            aria-invalid={Boolean(errors.description)}
            {...register("description")}
          />
          {errors.description ? (
            <p className="text-xs text-critical">{errors.description.message}</p>
          ) : null}
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <Label htmlFor="tx-type">Direction</Label>
            <Select id="tx-type" {...register("type")}>
              <option value="expense">Money out</option>
              <option value="income">Money in</option>
            </Select>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="tx-category">Category</Label>
            <Select id="tx-category" autoFocus={Boolean(transaction && transaction.category === null)} {...register("category")}>
              <option value="">Auto — work it out for me</option>
              {categories.map((category) => (
                <option key={category.name} value={category.name}>
                  {category.name}
                </option>
              ))}
            </Select>
            <p className="text-xs text-muted-foreground">Money in/out shows direction, not purpose. Choose Transfer for a known personal transfer; use the actual purpose for rent, purchases or gifts. A person's name or UPI reference alone is insufficient.</p>
            {!selectedCategory && description === debouncedDescription ? (
              <div className="space-y-1.5" aria-live="polite">
                {suggestionsLoading ? <p className="text-xs text-muted-foreground">Checking category suggestions…</p> : null}
                {!suggestionsLoading && suggestions.length > 0 ? <>
                  <p className="text-xs text-muted-foreground">Suggestions — verify before saving</p>
                  <div className="flex flex-wrap gap-1">
                    {suggestions.map((category) => <Button key={category} type="button" variant="outline" size="sm" title={explanations[category]}
                      onClick={() => setValue('category', category, { shouldDirty: true, shouldValidate: true })}>
                      {category}
                    </Button>)}
                  </div>
                  <p className="text-[11px] text-muted-foreground">Alt+1–3 chooses a suggestion. Ctrl+Enter saves.</p>
                  {suggestions.map((category) => explanations[category] ? <p key={category} className="text-[11px] text-muted-foreground"><span className="font-medium">{category}:</span> {explanations[category]}</p> : null)}
                </> : null}
                {suggestionsError ? <p className="text-xs text-muted-foreground">Suggestions unavailable. You can still choose any category.</p> : null}
              </div>
            ) : null}
          </div>
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="tx-merchant">Merchant (optional)</Label>
          <Input
            id="tx-merchant"
            placeholder="Left blank, it is taken from the description"
            aria-invalid={Boolean(errors.merchant)}
            {...register("merchant")}
          />
          {errors.merchant ? (
            <p className="text-xs text-critical">{errors.merchant.message}</p>
          ) : null}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="tx-notes">Notes (optional)</Label>
          <Textarea id="tx-notes" rows={2} {...register("notes")} />
        </div>
      </form>
    </Dialog>
  );
}
