# -*- coding: utf-8 -*-
from __future__ import unicode_literals

import os
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'scripts'))
from build_wotmod import build_wbp, sha256_file, WBP_ID


class TestWbp(unittest.TestCase):
    def test_package(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        name = 'bklab.wot.stats_1.2.3.wotmod'
        package = os.path.join(folder, name)
        with open(package, 'wb') as f:
            f.write(b'fixture')
        info = build_wbp(package, '1.2.3', '2.4.2.2')
        path = os.path.join(folder, info['fileName'])
        self.assertEqual(info['sha256'], sha256_file(path))
        self.assertEqual(info['size'], os.path.getsize(path))
        with zipfile.ZipFile(path) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(sorted(z.namelist()), ['Files/' + name, 'wbpimg.jpg', 'wbpinfo'])
            self.assertEqual(z.read('Files/' + name), b'fixture')
            self.assertTrue(z.read('wbpimg.jpg').startswith(b'\xff\xd8'))
            xml = z.read('wbpinfo').decode('gb2312').split('?>', 1)[1]
            root = ET.fromstring(xml.encode('utf-8'))
            self.assertEqual(root.findtext('ID'), WBP_ID)
            self.assertEqual(root.findtext('Version'), '2.4.2.2')
            self.assertEqual(root.findtext('Name'), '履迹战绩助手 v1.2.3')
            summary = root.findtext('Summary')
            self.assertIn('扫描我的战绩文件夹', summary)
            self.assertIn('净赚的银币最多', summary)
            for text in ('默认仅存本机', '场均净收益', '打开目录', 'https://wot.ly.run/import'):
                self.assertIn(text, summary)
            self.assertEqual(root.find('EscapePath/File').get('Name'), 'mods\\2.4.2.2\\' + name)
        self.assertRaises(ValueError, build_wbp, package, '1.2.3', '../bad')
