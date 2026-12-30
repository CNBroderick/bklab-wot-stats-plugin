from pathlib import Path
import json
root=Path(__file__).resolve().parents[1]
web=root.parent/'bklab-wot-stats-web'/'src'
page=(web/'pages/tactical-player.html').read_text('utf8')
maps=json.loads((web/'data/tactical-maps.json').read_text('utf8'))
assert page.count('__MAPS__')==1
page=page.replace('__MAPS__',json.dumps(maps,ensure_ascii=False,separators=(',',':')))
assert "'''" not in page
(root/'src/bklab_wot_stats/replay_template.py').write_text(
    "# -*- coding: utf-8 -*-\n# Generated from web/src/pages/tactical-player.html by scripts/sync_replay.py\nfrom __future__ import unicode_literals\nPAGE = r'''"+page+"'''\n",encoding='utf8')
