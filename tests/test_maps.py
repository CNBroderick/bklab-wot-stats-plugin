# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import hashlib
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'src'))
from bklab_wot_stats.exporter import StatsExporter
from bklab_wot_stats.map_contribution import contribute


class MapTest(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.cfg = dict(cloudUpload=True, token='test')
        self.requests = []
        self.worker = StatsExporter(self, http_post=self.post)
        self.worker.map_owner = '7'

    def get_account_cfg(self, account):
        return self.cfg

    def tearDown(self):
        shutil.rmtree(self.root)

    def post(self, url, raw, headers, timeout):
        self.assertIn('X-Bkws-Signature', headers)
        self.requests.append(json.loads(raw))
        if url.endswith('/plan'):
            return 200, json.dumps(dict(missing=[hashlib.sha256(b'data').hexdigest()]))
        return 200, '{"stored":true}'

    def test_opt_in(self):
        for settings in [{}, dict(mapContribution=True, cloudUpload=False),
                         dict(mapContribution=True, cloudUpload=True, token='')]:
            self.cfg.update(settings)
            self.assertEqual(list(contribute(self.worker, '7', self.root, {})), [])
        self.assertEqual(self.requests, [])

    def test_pause_and_dedup(self):
        self.cfg.update(mapContribution=True)
        self.worker.pause()
        self.assertEqual(list(contribute(self.worker, '7', self.root, {})), [])
        self.worker.resume()
        folder = os.path.join(self.root, 'res', 'packages')
        os.makedirs(folder)
        with open(os.path.join(self.root, 'version.xml'), 'wb') as f:
            f.write(b'v.2.4.2.2 #1019')
        for name in ['one', 'two']:
            with zipfile.ZipFile(os.path.join(folder, name+'.pkg'), 'w') as z:
                z.writestr('spaces/'+name+'/mmap.dds', b'data')
        result = {}
        list(contribute(self.worker, '7', self.root, result))
        self.assertEqual((result['maps'], result['unique'], result['stored']), (2, 1, 1))
        self.assertEqual(len(self.requests), 2)
        self.assertNotIn('data', self.requests[0])
        steps = contribute(self.worker, '7', self.root, {})
        next(steps)
        self.cfg['mapContribution'] = False
        list(steps)
        self.assertEqual(len(self.requests), 2)
