import sys, os
from pathlib import Path
sys.path.insert(0, r'D:\WOW\WoWeb')
for line in Path(r'D:\WOW\WoWeb\.env').read_text(encoding='utf-8-sig').splitlines():
    if line.strip() and not line.lstrip().startswith('#'):
        k, v = line.split('=', 1)
        os.environ.setdefault(k.strip(), v)
from woweb import server_stats
opts = server_stats.configuration()
print('DB 配置存在:', bool(opts))
data = server_stats.collect(opts)
guilds = data.get('top_guilds') or []
print('公会数:', len(guilds))
for g in guilds:
    print(f"{g['name']}: 总 {g['members']}（机器人 {g['bots']}）")