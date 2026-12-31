import unittest
import json
from study import cohort, plan, score


class Study(unittest.TestCase):
    def test_blind(self):
        cases, gold = cohort()
        self.assertEqual(len(gold), 1000)
        self.assertEqual(sum(gold.values()), 500)
        p = plan(cases[:4], 'dual', False)
        self.assertEqual(p['max_calls'], 8)
        self.assertEqual({i['value'] for i in p['items']}, {0})
        self.assertNotIn('truth', json.dumps(p))
        self.assertEqual(cohort(), (cases, gold))

    def test_scoring(self):
        labels = [True, False, True, False, True, False, False, True]
        rows = [{'decision': x if x in ('open','closed') else '',
                 'status': 'ok' if x in ('open','closed') else x}
                for x in ['open','closed','closed','open','abstain','disagree','invalid','held']]
        calls = [{'cost_usd': 0.25, 'tokens': 20, 'model': 'test'}] * 8
        m = score(labels, rows, calls)
        for k in ('tp','tn','fp','fn','abstain','disagree','held','invalid'):
            self.assertEqual(m[k], 1)
        self.assertEqual(m['accuracy'], .25)
        self.assertEqual(m['accuracy_decided'], .5)
        self.assertEqual(m['usd_per_correct'], 1)
        self.assertIsNone(score(labels, rows, calls + [dict(calls[0], cost_usd=None)])['usd_per_correct'])
        self.assertIsNone(score(labels[4:], rows[4:], calls)['usd_per_correct'])
        with self.assertRaises(ValueError):
            score(labels, rows[:-1], calls)
