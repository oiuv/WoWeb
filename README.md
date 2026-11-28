# GameIvy 魔兽世界社区服

`wow.gameivy.com` 的网站项目。访客可以选巫妖王之怒 3.3.5a 或熊猫人之谜 5.4.8，创建对应的游戏账号。客户端下载入口统一使用 [GameIvy 主站](https://gameivy.com/wow.html)。

## 本地预览

需要 Python 3.11 或以上。预览使用内置 WSGI 服务，不依赖 MySQL。未配置相应版本的登录库时，注册会返回该版本暂未开放。

```powershell
python serve.py --preview
```

默认地址为 `http://127.0.0.1:8765`。使用 `--port` 可以调整端口。

## 接入登录库

1. 创建虚拟环境并安装依赖。
2. 将 `.env.example` 复制为 `.env`，填写两套登录库连接。远程 MySQL 可通过对应的 `DB_SSL_CA` 启用证书和主机名验证。
3. 为每个版本配置独立的低权限数据库用户。账号建在 `account`，区服角色计数建在 `realmcharacters`，区服 IDs 从 `realmlist` 按客户端 build 读取。
4. 执行 `python serve.py`，将 `https://wow.gameivy.com` 通过支持 HTTPS 的反向代理转发到服务。服务默认只监听本机。将 `WOWEB_TRUSTED_PROXY` 设为受信代理的实际 IP，代理负责覆盖客户端提交的转发头，以便按访客 IP 限流。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
.\.venv\Scripts\python.exe serve.py
```

生产环境的数据库权限可以按下表授予。授权操作由数据库管理员执行，库名和账号以实际部署为准。

| 表 | 巫妖王之怒 | 熊猫人之谜 |
| --- | --- | --- |
| `account` | INSERT `username,salt,verifier,expansion,reg_mail,email` | INSERT `username,sha_pass_hash,expansion,email` |
| `realmlist` | SELECT `id,gamebuild,flag` | SELECT `id,gamebuild,flag` |
| `realmcharacters` | INSERT `realmid,acctid,numchars` | INSERT `realmid,acctid,numchars` |

账号密码格式沿用目标游戏协议。3.3.5a 保存 32 字节 salt 和 SRP6 verifier，5.4.8 保存原生 `sha_pass_hash`，由 authserver 在握手时补齐 SRP6 字段。应用在同一事务内创建普通账号和匹配区服的角色计数，重复账号按登录库唯一索引处理。使用同一游戏账号名在两个版本注册会各自创建独立记录。 公开注册会保留机器人账号前缀 `rndbot`。游戏服使用自定义机器人前缀时，将对应的 `WOWEB_*_RESERVED_PREFIXES` 设为实际前缀，多个值用逗号分隔。

部署时由 TLS 入口处理 HTTPS。避免在反向代理、诊断日志或额外的监控中记录注册请求体。生产与本地预览使用独立的配置文件和数据库。

## 官网区服状态

版本卡片每 30 秒刷新一次区服状态，服务端将检查结果缓存 20 秒。开启状态检查时，在对应版本配置中填写登录服和世界服的探测地址，格式为 host:port，地址须能从网站服务器访问。探测只建立 TCP 连接。若同一个登录库中存在多个相同客户端 build 的区服，用相应的 REALM_ID 指定 realmlist 中的区服 ID。

- Online 表示区服标志可用，并且登录服和世界服均接受 TCP 连接。
- Offline 表示区服标志不可用，或服务端口明确拒绝连接。
- Unknown 表示无法确认，例如缺少配置、端口探测超时或登录库查询失败。

## 插画

页面使用 OpenAI ImageGen 生成的原创横幅，衍生了桌面和移动端 WebP。画面为深色冰原、山谷石门和暖金暮光中的青峦楼阁。
