import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import torch
import dual_resume as r


class Resume(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(1)
        cls.data = r.d.dataset()

    def test_split(self):
        first = r.run(self.data, 37, 2)
        self.assertEqual(r.run(self.data, 37, 4),
                         r.run(self.data, 37, 4, first, r.digest(first)))

    def test_reject(self):
        raw = r.run(self.data, 37, 1)
        for bad, pin in [(raw, '0'*64), (raw[:-1], r.digest(raw[:-1])),
                         (raw+b'x', r.digest(raw+b'x'))]:
            with self.assertRaises(ValueError):
                r.run(self.data, 37, 2, bad, pin)
        with self.assertRaises(ValueError):
            r.run(self.data, 83, 2, raw, r.digest(raw))
        with self.assertRaises(ValueError):
            r.run(self.data, 37, 1, raw, r.digest(raw))

    def test_interrupted(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'state'
            with patch.object(r.os, 'link', side_effect=OSError):
                with self.assertRaises(OSError):
                    r.publish(path, b'first')
            self.assertFalse(list(path.parent.iterdir()))
            r.publish(path, b'first')
            with self.assertRaises(FileExistsError):
                r.publish(path, b'second')
            self.assertEqual(path.read_bytes(), b'first')

    def test_rehashed_invalid_contents(self):
        raw = r.run(self.data, 37, 1)
        meta, payload = raw.split(b'\n', 1)
        for key, value in [('rng', 7), ('out.bias', float('inf')),
                           ('out.bias/step', 2), ('out.bias/exp_avg_sq', -1),
                           ('out.bias/exp_avg', None)]:
            with self.subTest(key=key):
                values = r.load(payload[4:])
                if value is None:
                    values[key] = values[key].double()
                else:
                    values[key].fill_(value)
                bad = meta + b'\n' + payload[:4] + r.save(values)
                with self.assertRaises(ValueError):
                    r.run(self.data, 37, 2, bad, r.digest(bad))
        changed = (self.data[0][::-1], *self.data[1:])
        with self.assertRaises(ValueError):
            r.run(changed, 37, 2, raw, r.digest(raw))
