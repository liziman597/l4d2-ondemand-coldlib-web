# -*- coding: utf-8 -*-
"""L4D2 冷库 Web 控制台（模块化版本）。

模块职责（一个功能一个文件，改功能不用读整个工程）::

    config.py       路径、config.json 读写、默认值
    auth.py         密码会话 / 游客 token
    events.py       SSE 事件总线
    oplog.py        操作审计日志
    phrases.py      翻译词条补全
    disk.py         磁盘容量
    coldlib.py      冷库扫描与删除
    vpkcheck.py     VPK 结构完整性校验
    archives.py     zip/tgz 解压取 VPK
    ingest.py       addons/ 自动收纳（静默窗口 + 句柄检测 + 隔离区）
    mapindex.py     地图 → 战役/关卡 索引
    serverquery.py  A2S 服务器状态查询
    workshop.py     工坊账号与订阅
    tasks.py        同步脚本子进程
    rpc.py          RPC 方法 + 权限表
    httpapp.py      HTTP 路由（薄层）

``__init__`` 故意不导入子模块：单元测试可以只 import 需要的那一个，
也不会因为缺少 vendor 模块（steam_auth / sync_workshop_maps）而整体失败。
"""

__version__ = "2.4.0"
