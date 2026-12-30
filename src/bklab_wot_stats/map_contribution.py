# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import base64
import hashlib
import json
import os
import re
import zipfile

from .signer import sign_plugin_headers


def read_map(path, name):
    with zipfile.ZipFile(path) as package:
        try:
            info = package.getinfo('spaces/' + name + '/mmap.dds')
        except KeyError:
            return
        if info.file_size <= 2359424:
            return package.read(info)


def contribute(exporter, aid, root, result, once=False):
    def allowed():
        config = exporter.config.get_account_cfg(aid)
        return (not exporter._stop.is_set() and not exporter.is_paused() and
                config.get('cloudUpload') and config.get('token') and
                (once or (exporter.map_owner == aid and config.get('mapContribution'))))

    def post(action, payload):
        if not allowed():
            raise RuntimeError('map upload paused')
        token = exporter.config.get_account_cfg(aid)['token']
        path = '/v1/maps/' + action
        raw = json.dumps(payload, separators=(',', ':')).encode('ascii')
        headers = sign_plugin_headers(aid, token, 'POST', path, raw)
        headers['Content-Type'] = 'application/json'
        status, text = exporter.http_post('https://wot-ingest.ly.run' + path, raw, headers, 20)
        if status != 200:
            raise RuntimeError('map HTTP %s' % status)
        return json.loads(text)

    if not allowed():
        return
    with open(os.path.join(root, 'version.xml'), 'rb') as stream:
        version = '-'.join(re.search(r'(\d+\.\d+\.\d+\.\d+)\s*#(\d+)', stream.read(8192).decode('utf8')).groups())
    directory = os.path.join(root, 'res', 'packages')
    rows, files = [], {}
    for filename in sorted(os.listdir(directory)):
        if not re.match(r'^[\w-]+\.pkg$', filename):
            continue
        yield
        if not allowed():
            return
        name = filename[:-4]
        path = os.path.join(directory, filename)
        data = read_map(path, name)
        if data:
            digest = hashlib.sha256(data).hexdigest()
            rows.append(dict(id=name, sha256=digest))
            files[digest] = (path, name)
    result.update(version=version, maps=len(rows), unique=len(files), stored=0)
    yield
    plan = post('plan', dict(version=version, maps=rows))
    result.update(missing=len(plan['missing']), rejected=plan.get('rejected'), unsupported=plan.get('unsupported', False))
    for digest in sorted(set(plan['missing']).intersection(files)):
        yield
        if not allowed():
            return
        path, name = files[digest]
        data = read_map(path, name)
        if hashlib.sha256(data).hexdigest() != digest:
            continue
        response = post('contribute', dict(version=version, id=name, sha256=digest,
                        data=base64.b64encode(data).decode('ascii')))
        result['stored'] += int(response['stored'])
