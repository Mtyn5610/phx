import unittest

from budget_study import TASKS, decision


def point(step, loss, gain=0, complete=24):
    dev = {task: dict(exact=gain if i < 2 else 0) for i, task in enumerate(TASKS)}
    dev.update(all=dict(exact=gain*2), short=dict(complete=24), long=dict(complete=complete))
    return dict(step=step, val_loss=loss, dev=dev, validation=dict(exact=3, complete=118))


class BudgetTests(unittest.TestCase):
    def test_validation_precedes_dev_and_ties_prefer_earlier(self):
        self.assertEqual(decision([point(200, 4), point(400, 3), point(600, 3, 4),
                                   point(800, 5, 6)]), (400, False))

    def test_no_trade_for_completion_or_worse_validation(self):
        base = point(200, 4)
        self.assertEqual(decision([base, point(400, 3, 2)]), (400, True))
        self.assertFalse(decision([base, point(400, 3, 2, 23)])[1])
        self.assertFalse(decision([base, point(400, 5, 2)])[1])
