"""Independent check of the published counts directly from the synthetic texts."""
import json
import unittest
from collections import Counter
from study import ROOT, cohort


class Reference(unittest.TestCase):
    def test_reference(self):
        cases, gold = cohort()
        results = json.loads((ROOT / 'results.json').read_text())
        self.assertEqual(results['records'], 18000)
        self.assertEqual(len(results['policies']), 12)
        for name, metrics in results['policies'].items():
            view, policy = name.split('/')
            counts = Counter()
            for key, docs in cases:
                text = ' '.join(v for c, v in docs.items()
                                if view == 'baseline' or c == view or (view == 'memo' and c == 'summary'))
                yes, no = 'awaiting' in text, 'signed' in text
                if not (yes or no):
                    counts['abstain'] += 1
                elif policy == 'both' or (yes and no and policy == 'agreement'):
                    counts['disagree'] += 1
                else:
                    flag = yes and (not no or policy == 'prefer_first')
                    counts[('tp' if gold[key] else 'fp') if flag else ('fn' if gold[key] else 'tn')] += 1
            for field in ('tp', 'tn', 'fp', 'fn', 'abstain', 'disagree', 'held', 'invalid'):
                self.assertEqual(metrics[field], counts[field], (name, field))
            self.assertEqual(metrics['accuracy'], (counts['tp'] + counts['tn']) / 1000)
            self.assertIsNone(metrics['usd_per_correct'])
