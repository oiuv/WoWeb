# 世界地图资源目录

页面：`/maps`（前端 `public/maps.js`，样式 `public/maps.css`）

## 结构

```
assets/maps/
├── versions.json          版本登记表（页面只读这个文件来决定显示哪些版本）
├── mop/                   熊猫人之谜 5.4.8
│   ├── maps.json          该版本的地图清单
│   ├── full/<分类>/<id>.png     原图
│   └── thumbs/<分类>/<id>.jpg   420px 缩略图
└── wotlk/                 巫妖王之怒 3.3.5a
    ├── maps.json
    ├── full/…
    └── thumbs/…
```

## 新增一个版本（例如正式服 / 无限服）

1. 建目录 `assets/maps/<key>/`，把该版本的地图放成 `full/<分类>/<文件名>`。
2. 生成缩略图到 `thumbs/<分类>/<同名>.jpg`（宽 420px）。
3. 写 `maps.json`：

```json
{
  "categories": [
    {
      "slug": "kalimdor",
      "label": "卡利姆多",
      "items": [{ "title": "杜隆塔尔", "mapId": 4, "file": "4.png" }]
    }
  ]
}
```

可选字段：`subtitle`（英文名）、`floor`（楼层）、`slug`（图片实际所在子目录，默认同分类 slug）、
总览图可用 `onlineTotal: true`（全服合计）或 `onlineContinents: [0]`（按大陆汇总）。

4. 在 `versions.json` 的 `versions` 数组里加一项：

```json
{
  "key": "retail",
  "label": "正式服",
  "short": "11.x",
  "dir": "retail/",
  "manifest": "retail/maps.json",
  "live": false,
  "hint": "当前展示正式服地图；该版本服务器未开放，不显示在线人数。"
}
```

`live: true` 表示该版本会请求 `/api/maps/online` 显示在线角色数。

## 约定

- 文件名只用 ASCII（数字优先，如 `530.png`、`604-f3.png`），中文名写在 `maps.json` 的 `title` 里。
- 图片统一 1002×668（缩略图 420×280），页面按原比例显示。
- 改完数据后把 `maps.js` 顶部的 `ASSET_VERSION` 改一下，绕过静态缓存。
