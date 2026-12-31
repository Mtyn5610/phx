import json
import os
import subprocess
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import torch
from safetensors.torch import load
import book_resume as b


class Resume(unittest.TestCase):
    def test_no_posix_or_arithmetic_imports(self):
        subprocess.run([sys.executable, "-c", """
import sys
sys.modules["resource"] = None
import book_resume
unexpected = {"dual_resume", "dual_column", "column_net"}.intersection(sys.modules)
if unexpected:
    raise RuntimeError(sorted(unexpected))
"""], cwd=Path(__file__).resolve().parents[1], check=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = self.root/'train'
        self.data.write_text(json.dumps(dict(prose=['x'*128]*8,
            qa=[dict(language='en', turns=[str(i), str(i)]) for i in range(8)])))
        self.manifest = self.root/'manifest'
        self.record = dict(schema='closed-byte-1', split='train', rights=True,
                           independent_native=True, unresolved=0, formal=True,
                           reviewers=['fixture-a','fixture-b'], groups_checked=12,
                           source_sha256='a'*64, data_sha256=b.digest(self.data.read_bytes()))
        self.pin = self.write()

    def write(self):
        self.manifest.write_text(json.dumps(self.record))
        return b.digest(self.manifest.read_bytes())

    def test_gate(self):
        b.review(self.manifest,self.pin,self.data)
        for key,value in [('formal',False),('reviewers',['a','A']),('groups_checked',11),
                          ('split','dev'),('rights',False),('unresolved',1),('final',[])]:
            with patch.dict(self.record,{key:value}):
                pin = self.write()
                self.assertRaises(ValueError,b.review,self.manifest,pin,self.data)
        self.write()
        self.data.write_bytes(b'{}')
        self.assertRaises(ValueError,b.review,self.manifest,self.pin,self.data)
        self.assertRaises(ValueError,b.parent,self.root)

    def parity(self,device):
        torch.manual_seed(90)
        net = b.PhoenixTransformer(b.ModelConfig(width=16,layers=1,heads=2,
                                                 kv_heads=1,hidden=32,context=384))
        import copy
        def run(name,end,source=None,pin=None,seed=211):
            return b.run(copy.deepcopy(net),b.review(self.manifest,self.pin,self.data),
                         self.pin,seed,device,end,self.root/name,source,pin)
        with patch.object(b,'SWITCH',24):
            run('full',48)
            pin = run('half',24)
            src = self.root/'half'
            run('split',48,src,pin)
            a,c = [load((self.root/n).read_bytes()) for n in ('full','split')]
            self.assertEqual(a.keys(),c.keys())
            for k in a:
                self.assertTrue(torch.equal(a[k],c[k]), k)
            self.assertFalse(torch.equal(net.embedding.weight.cpu(),a['embedding.weight']))
            self.assertRaises(FileExistsError,run,'full',1)
            self.assertRaises(ValueError,run,'bad',48,src,pin,307)
            self.assertRaises(ValueError,run,'bad',48,src,'0'*64)
            src.write_bytes(src.read_bytes()[:-5])
            self.assertRaises(ValueError,run,'bad',48,src,pin)

    def test_cpu(self):
        previous = torch.get_num_threads()
        self.addCleanup(torch.set_num_threads,previous)
        torch.set_num_threads(1)
        self.parity('cpu')

    @unittest.skipUnless(torch.cuda.is_available() and 'T4' in torch.cuda.get_device_name()
                         and os.getenv('CUBLAS_WORKSPACE_CONFIG')==':4096:8','requires configured T4')
    def test_cuda(self):
        self.parity('cuda')

    def test_cli_fixture(self):
        from phoenix_model.train import save_run
        from contextlib import redirect_stdout
        import io
        path = self.root/'fixture'
        save_run(path,b.PhoenixTransformer(b.ModelConfig.mini()),{})
        out = self.root/'out'
        argv = ['book_resume.py','--parent',str(path),'--manifest',str(self.manifest),
                '--approval-sha256',self.pin,'--data',str(self.data),'--seed','211',
                '--out',str(out),'--stop','1']
        self.assertRaises(ValueError,b.parent,path)
        prev = torch.are_deterministic_algorithms_enabled()
        self.addCleanup(torch.use_deterministic_algorithms,prev)
        self.addCleanup(torch.set_num_threads,torch.get_num_threads())
        buf = io.StringIO()
        with patch('sys.argv',argv), redirect_stdout(buf), \
             patch.object(b,'META',b.digest((path/'run.json').read_bytes())), \
             patch.object(b,'WEIGHTS',b.digest((path/'model.safetensors').read_bytes())):
            b.main()
        self.assertEqual(buf.getvalue().strip(),b.digest(out.read_bytes()))
