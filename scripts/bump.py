from __future__ import print_function
import io
import os
import xml.etree.ElementTree as ET

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
meta = os.path.join(root, 'meta.xml')
version = ET.parse(meta).findtext('version').strip()
prefix, patch = version.rsplit('.', 1)
updated = prefix + '.' + str(int(patch) + 1)
for name, pattern in [(meta, '<version>{}</version>'), (os.path.join(root, 'src', 'bklab_wot_stats', '__init__.py'), "__version__ = '{}'")]:
    with io.open(name, encoding='utf-8') as f:
        data = f.read()
    if data.count(pattern.format(version)) != 1:
        raise ValueError('Inconsistent version in ' + name)
    with io.open(name, 'w', encoding='utf-8', newline='\n') as f:
        f.write(data.replace(pattern.format(version), pattern.format(updated)))
print(updated)
