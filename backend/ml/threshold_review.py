"""Final threshold check on validation only. Does not read any test/final file."""
import hashlib
import json
import math
import asyncio
import csv
import io
import sys
from pathlib import Path
import numpy as np
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import classification_report
from unittest.mock import AsyncMock, patch
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parent)]
from refine_pipeline import prepare
from experiment import group, metrics
from app.services.categorization.rules import categorize_safely
from app.services.categorization.ml import load_bank_model, predict_bank_probabilities

def scale(p, temperature):
    z = np.log(np.clip(p, 1e-300, 1))/temperature
    q = np.exp(z-z.max(axis=1, keepdims=True))
    return q/q.sum(axis=1, keepdims=True)

def lower_bound(correct, count):
    if not count:
        return 0
    p = correct/count
    return (p+1.96**2/(2*count)-1.96*math.sqrt(p*(1-p)/count+1.96**2/(4*count**2)))/(1+1.96**2/count)

def main():
    path = Path(sys.argv[1])
    df = prepare(path)
    tv, _ = next(GroupShuffleSplit(n_splits=1, test_size=.2, random_state=42).split(df, groups=df.description.map(group)))
    _, va = next(GroupShuffleSplit(n_splits=1, test_size=.25, random_state=43).split(df.iloc[tv], groups=df.iloc[tv].description.map(group)))
    val = df.iloc[tv[va]].reset_index(drop=True)
    tune, confirmation = next(GroupShuffleSplit(n_splits=1, test_size=.5, random_state=97).split(val, groups=val.description.map(group)))
    bank = load_bank_model()
    classes = np.asarray(bank['classes'])
    raw = [predict_bank_probabilities(t, bank) for t in val.description]
    known = np.asarray([p is not None for p in raw])
    probabilities = np.asarray([p if p is not None else np.ones(len(classes))/len(classes) for p in raw])
    truth = val.label.to_numpy()
    rules = np.asarray([categorize_safely(t) for t in val.description])
    grid = [.5, .6, .7, .8, .9, .95, .98, .99, .995, .999]
    temperatures = []
    ids = [i for i in tune if known[i]]
    for t in [.5, .75, 1, 1.5, 2, 3, 4, 6]:
        p = scale(probabilities, t)
        nll = -np.mean([math.log(max(p[i, list(classes).index(truth[i])],1e-300)) for i in ids])
        temperatures.append(dict(temperature=t, tuning_nll=float(nll)))
    temperature = min(temperatures, key=lambda x:x['tuning_nll'])['temperature']

    def evaluate(config, indices):
        p = scale(probabilities, config['temperature'])
        labels = classes[p.argmax(axis=1)]
        pred = [rules[i] or (labels[i] if known[i] and p[i].max() >= config['thresholds'].get(labels[i], config['default_threshold']) else 'Other') for i in indices]
        return dict(**metrics(truth[indices],pred), incorrect=int(sum(a!='Other' and a!=b for a,b in zip(pred,truth[indices]))))

    candidates = [dict(name='baseline', temperature=1, thresholds={}, default_threshold=.99)]
    for t, name in [(1,'raw'),(temperature,'temperature_scaled')]:
        options = [dict(name=name+'_global',temperature=t,thresholds={},default_threshold=g) for g in grid]
        eligible = [(c,evaluate(c,tune)) for c in options if evaluate(c,tune)['accepted_accuracy'] is not None and evaluate(c,tune)['accepted_accuracy'] >= .95]
        if eligible:
            candidates.append(max(eligible,key=lambda x:x[1]['coverage'])[0])
        p = scale(probabilities,t)
        pred = classes[p.argmax(axis=1)]
        thresholds = {}
        for cat in classes:
            eligible = []
            for g in grid:
                accepted = [i for i in tune if rules[i] is None and known[i] and pred[i]==cat and p[i].max()>=g]
                correct = sum(truth[i]==cat for i in accepted)
                if len(accepted)>=25 and correct/len(accepted)>=.95 and lower_bound(correct,len(accepted))>=.9:
                    eligible.append((g,len(accepted)))
            thresholds[str(cat)] = max(eligible,key=lambda x:x[1])[0] if eligible else 1.01
        candidates.append(dict(name=name+'_per_category',temperature=t,thresholds=thresholds,default_threshold=1.01))
    evaluated = [dict(policy=c,tuning=evaluate(c,tune),confirmation=evaluate(c,confirmation),all_validation=evaluate(c,np.arange(len(val)))) for c in candidates]
    baseline = evaluated[0]
    eligible = [c for c in evaluated if c['confirmation']['accepted_accuracy'] is not None and c['confirmation']['accepted_accuracy']>=.95 and c['confirmation']['coverage']>baseline['confirmation']['coverage']]
    selected = max(eligible,key=lambda x:x['confirmation']['coverage']) if eligible else baseline
    config = selected['policy']
    p = scale(probabilities, config['temperature'])
    labels = classes[p.argmax(axis=1)]
    predicted = [rules[i] or (labels[i] if known[i] and p[i].max()>=config['thresholds'].get(labels[i],config['default_threshold']) else 'Other') for i in range(len(val))]
    # Verify the actual application, using validation only, without DB/network.
    from app.services.transaction import parse_csv_statement, resolve_category
    content = io.StringIO()
    writer = csv.writer(content)
    writer.writerow(['Date','Description','Amount'])
    writer.writerows(['2026-01-01',t,'-100'] for t in val.description)
    csv_rows = parse_csv_statement(content.getvalue().encode())
    async def replay_manual():
        with patch('app.services.transaction.categorize_merchant_with_llm',new=AsyncMock(return_value='Other')):
            return [await resolve_category(t) for t in val.description]
    actual = asyncio.run(replay_manual())
    assert [r['category'] for r in csv_rows] == actual
    assert [c or 'Other' for c in actual] == predicted
    diagnostics = {}
    for cat in ['Groceries','Shopping','Transport']:
        mask = truth==cat
        top = classes[probabilities.argmax(axis=1)]
        diagnostics[cat] = dict(validation_rows=int(mask.sum()), oov=int((mask & ~known).sum()), raw_top1_correct=int((mask & known & (top==truth)).sum()), above_99=int((mask & known & (top==truth) & (probabilities.max(axis=1)>=.99)).sum()), max_confidence_when_correct=float(probabilities[mask & known & (top==truth)].max(axis=1).max()) if (mask & known & (top==truth)).any() else None)
    output = dict(dataset_sha256=hashlib.sha256(path.read_bytes()).hexdigest(), tuning_rows=len(tune), confirmation_rows=len(confirmation), temperatures=temperatures, candidates=evaluated, selected=selected, category_diagnostics=diagnostics,
                  runtime_validation=dict(rows=len(actual),needs_review_count=actual.count(None),needs_review_rate=actual.count(None)/len(actual),genuine_other_count=actual.count('Other'),csv_manual_parity=True),
                  per_category=classification_report(truth,predicted,labels=sorted(set(truth)),output_dict=True,zero_division=0),
                  limitations=['All decisions use previously reused validation data, not a fresh test.', 'Confirmation split is group-separated from tuning but is part of previously inspected validation.', 'Do not report these results as independent real-world or final-test performance.'])
    dest = Path(__file__).resolve().parent/'refinement'/'threshold_review.json'
    dest.write_text(json.dumps(output,indent=2),encoding='utf-8')
    print(json.dumps(output,indent=2))

if __name__=='__main__':
    main()
