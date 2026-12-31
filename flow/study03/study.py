"""Case study 03. Synthetic signatures, no network unless explicitly requested."""
import argparse
from collections import Counter
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent
FLOW = ROOT.parent / 'target/release/flashpoint-flow'
PROMPT = ('A form signature was due by 31 March 2030 inclusive. Decide open if still '
          'missing at that cutoff, closed if signed by then. Prefer the register over '
          'a memo. A draft is not a signature. Cite the decisive source using the requested response format.')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def cohort():
    # Freeze latent signature events first. Render lossy observations separately.
    events = [(i, None if i % 2 else 15 + (i // 2 % 17)) for i in range(1000)]
    events.sort(key=lambda x: digest(f'study03:{x[0]}'.encode()))
    cases, gold = [], {}
    for j, (i, day) in enumerate(events):
        key = f'c{j:04}'
        gold[key] = day is None
        scenario = i // 2 % 10
        docs = {}
        if scenario not in (7, 8, 9):
            if scenario == 6:
                text = 'No signature on file' if day is None else 'Signature received'
            elif scenario == 5:
                text = 'Not signed; awaiting signature' if day is None else 'Previously awaiting; now signed'
            else:
                text = 'Still awaiting signature' if day is None else f'Form signed on {day} March'
            docs['primary'] = f'Register, 31 March 2030, form {key}: {text}.'
        if scenario not in (4, 9):
            claim = (day is not None) != (scenario in (2, 3, 8))
            text = 'signed' if claim else 'awaiting signature'
            docs['summary'] = f'Memo, 31 March 2030, form {key}: {text}.'
        cases.append((key, docs))
    return cases, gold


def plan(cases, mode, variants):
    items, objects = [], {}
    for key, docs in cases:
        ids = []
        for cls, text in docs.items():
            oid = cls[0] + key
            objects[oid] = {'class': cls, 'text': text}
            ids.append(oid)
        items.append(dict(id=key, evidence=ids, value=0))
    exclusions = {'primary': ['summary'], 'memo': ['primary']} if variants else {}
    if any(not set(x) <= {o['class'] for o in objects.values()} for x in exclusions.values()):
        raise ValueError('Increase subset to include both evidence classes')
    if mode == 'offline':
        stages = [dict(id=k, kind='match', needle=n) for k, n in
                  [('first', 'awaiting'), ('second', 'signed')]]
        ceiling = 0
    else:
        names = ['first', 'second'] if mode == 'dual' else ['first']
        stages = [dict(id=k, kind='inference', independent=True, profile=k,
                       choices=['open', 'closed'], prompt=PROMPT) for k in names]
        ceiling = len(items) * len(names) * (1 + len(exclusions))
    if len(stages) == 2:
        for name, policy, options in [
            ('agreement', 'unanimous', {}), ('both', 'quorum', {'quorum': 2}),
            ('prefer_first', 'weighted', {'weights': {'first': 2, 'second': 1}}),
            ('prefer_second', 'weighted', {'weights': {'first': 1, 'second': 2}})]:
            stages.append(dict(id=name, kind='consensus', depends=['first', 'second'],
                               policy=policy, **options))
    return dict(version=1, items=items, objects=objects, variants=exclusions,
                stages=stages, max_calls=ceiling)


def score(labels, rows, calls):
    if len(rows) != len(labels) or not rows:
        raise ValueError('incomplete result')
    out = dict.fromkeys('tp tn fp fn abstain disagree invalid held'.split(), 0)
    for expected, r in zip(labels, rows):
        if r['status'] == 'ok':
            positive = {'awaiting': True, 'signed': False, 'open': True, 'closed': False}[r['decision']]
            out[('t' if positive == expected else 'f') + ('p' if positive else 'n')] += 1
        elif r['status'] in ('abstain', 'disagree', 'invalid', 'held'):
            out[r['status']] += 1
        else:
            raise ValueError(r['status'])
    n = len(rows)
    correct = out['tp'] + out['tn']
    decided = correct + out['fp'] + out['fn']
    costs = [r['cost_usd'] for r in calls]
    usd = math.fsum(costs) if costs and None not in costs else None
    return dict(out, n=n, correct=correct, coverage=decided/n, accuracy=correct/n,
                accuracy_decided=correct/decided if decided else None,
                calls=len(calls), tokens=sum(r['tokens'] for r in calls), usd=usd,
                usd_per_correct=usd/correct if correct and usd is not None else None)


def analyse(p, gold, records):
    ids = [x['id'] for x in p['items']]
    labels = [gold[k] for k in ids]
    groups = {}
    for r in records:
        groups.setdefault((r['variant'], r['stage']), []).append(r)
    metrics = {}
    for v, exclude in dict(p['variants'], baseline=[]).items():
        for s in p['stages']:
            rows = groups[v, s['id']]
            if [r['item'] for r in rows] != ids:
                raise ValueError('unexpected item order or membership')
            deps = s.get('depends', [])
            for row, item in zip(rows, p['items']):
                allowed = {k for k in item['evidence'] if p['objects'][k]['class'] not in exclude}
                parents = [f"{v}/{k}/{item['id']}" for k in deps]
                if (set(row['objects']) != allowed or not set(row['citations']) <= allowed
                        or row['kind'] != s['kind'] or row['parents'] != parents):
                    raise ValueError('incorrect packet or dependencies')
            if s['kind'] == 'match':
                continue
            calls = [r for k in deps or [s['id']] for r in groups[v, k] if r['model']]
            metrics[v + '/' + s['id']] = score(labels, rows, calls)
    if len(records) != len(ids) * len(p['stages']) * (1 + len(p['variants'])):
        raise ValueError('unexpected record count')
    return dict(n=len(ids), positives=sum(labels), records=len(records),
                models=Counter(r['model'] for r in records if r['model']), policies=metrics)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live', choices=['single', 'dual'])
    parser.add_argument('--limit', type=int)
    parser.add_argument('--variants', action='store_true', help='also ablate evidence in live mode')
    parser.add_argument('--plan-only', action='store_true')
    a = parser.parse_args()
    if a.limit is None:
        a.limit = 4 if a.live else 1000
    if not 1 <= a.limit <= 1000:
        parser.error('limit must be 1..1000')
    os.umask(0o077)
    cases, gold = cohort()
    mode = a.live or 'offline'
    p = plan(cases[:a.limit], mode, not a.live or a.variants)
    (ROOT / 'runs').mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=mode+'-', dir=ROOT / 'runs'))
    print(folder, flush=True)
    manifest = folder / 'plan.json'
    manifest.write_text(json.dumps(p, sort_keys=True))
    if a.plan_only:
        print('call ceiling:', p['max_calls'])
        return
    ledger = folder / 'ledger'
    raw = subprocess.check_output([FLOW, 'run', manifest, ledger])
    if raw != subprocess.check_output([FLOW, 'verify', ledger]):
        raise ValueError('verified output differs')
    inputs = json.loads((ledger / 'header.json').read_text())['inputs']
    if inputs['manifest'] != digest(manifest.read_bytes()) or inputs['binary'] != digest(FLOW.read_bytes()):
        raise ValueError('binary or manifest mismatch')
    result = analyse(p, gold, json.loads(raw)['records'])
    result.update(mode=mode, binary=inputs['binary'], manifest=inputs['manifest'],
                  truth=digest(json.dumps(gold, sort_keys=True).encode()))
    (folder / 'results.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
    for name, m in result['policies'].items():
        print(name, m['correct'], '/', m['n'], 'USD/correct:', m['usd_per_correct'])


if __name__ == '__main__':
    main()
