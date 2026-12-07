# -*- coding: utf-8 -*-
"""用官服抓包的**原始 protobuf 字节**直接写 of-ps 库（不做任何字段转换）。

    python import_capture_direct.py <private-server-import.json> [uid]

数据来源（抓包 responses[msgId][0].decoded = 解压后的原始 body）：
    1006 PlayerMainDataRsp  → players 行 + characters(Character blob) + quests
    1400 PackNotice         → items / items_s(ItemDetail blob)
    1122 GetMailsRsp        → mail(MailBriefData blob)

角色、物品、邮件、任务全部按原始字节落库（protobuf 保留未知字段），
所以客户端看到的就是官服原样的数据。
"""
import base64
import json
import pickle
import sys
import time

sys.path.insert(0, '.')

from config import Config                                     # noqa: E402
import utils.res_loader as res_loader                         # noqa: E402

res_loader.init()

Config.IN_MEMORY = False
Config.DB_PATH = './data/player.db'

import utils.db as db                                         # noqa: E402
from proto.net_pb2 import (                                   # noqa: E402
    PlayerMainDataRsp, PackNotice, GetMailsRsp, ItemDetail,
)


def raw_body(cap, mid):
    lst = cap.get('responses', {}).get(str(mid)) or []
    if not lst or not lst[0].get('decoded'):
        return None
    return base64.b64decode(lst[0]['decoded'])


def is_instance(detail):
    """和 utils/item_mgr._is_instance 保持一致：有 instance_id 的进 items_s。"""
    which = detail.main_item.WhichOneof('item')
    if not which:
        return False
    sub = getattr(detail.main_item, which)
    return hasattr(sub, 'instance_id') and bool(sub.instance_id)


def main():
    cap_path = sys.argv[1]
    uid = int(sys.argv[2]) if len(sys.argv) > 2 else 1011011
    cap = json.load(open(cap_path, encoding='utf8'))

    b1006 = raw_body(cap, 1006)
    if not b1006:
        raise SystemExit('抓包里没有 1006 PlayerMainDataRsp')
    pmd = PlayerMainDataRsp()
    pmd.ParseFromString(b1006)

    db.init()
    conn = db.conn
    now = int(time.time())

    # ---------- players / users ----------
    team = (int(pmd.team.char1), int(pmd.team.char2), int(pmd.team.char3))
    unlock = list(pmd.unlock_functions) or list(Config.INITIAL_UNLOCK_FUNCTIONS)
    conn.execute(
        """INSERT OR REPLACE INTO players
        (player_id, player_name, register_time, create_time, unlock_functions, team,
         level, exp, last_login_time, head, sign, sex, world_level, phone_background,
         character_id)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (uid, pmd.player_name or str(uid), now, now,
         pickle.dumps(unlock), pickle.dumps(team),
         int(pmd.level or 1), int(pmd.exp or 0), now * 1000,
         int(pmd.head or 41101), pmd.sign or '', int(pmd.sex or 0),
         int(pmd.world_level or 0), int(pmd.phone_background or 8000),
         int(pmd.characters[0].character_id) if pmd.characters else 101001),
    )
    conn.execute(
        "INSERT OR IGNORE INTO users (id, username, password, user_token) VALUES (?,?,'','')",
        (uid, pmd.player_name or str(uid)))
    conn.execute("INSERT OR IGNORE INTO garden_info (player_id) VALUES (?)", (uid,))
    conn.execute(
        "INSERT OR IGNORE INTO month_card (player_id, over_due_time, reward_days) VALUES (?,?,?)",
        (uid, 1744664399, 3))

    # ---------- 角色（原始 Character blob）----------
    n_char = 0
    for c in pmd.characters:
        conn.execute(
            "INSERT OR REPLACE INTO characters (player_id, character_id, character_blob) VALUES (?,?,?)",
            (uid, int(c.character_id), c.SerializeToString()))
        n_char += 1

    # ---------- 物品（原始 ItemDetail blob）----------
    n_base = n_inst = 0
    b1400 = raw_body(cap, 1400)
    if b1400:
        pk = PackNotice()
        pk.ParseFromString(b1400)
        for it in pk.items:
            blob = it.SerializeToString()
            if is_instance(it):
                which = it.main_item.WhichOneof('item')
                sub = getattr(it.main_item, which)
                conn.execute(
                    "INSERT OR REPLACE INTO items_s (player_id, instance_id, item_detail_blob) VALUES (?,?,?)",
                    (uid, int(sub.instance_id), blob))
                n_inst += 1
            else:
                conn.execute(
                    "INSERT OR REPLACE INTO items (player_id, item_id, item_detail_blob) VALUES (?,?,?)",
                    (uid, int(it.main_item.item_id), blob))
                n_base += 1

    # ---------- 邮件（原始 MailBriefData blob）----------
    n_mail = 0
    b1122 = raw_body(cap, 1122)
    if b1122:
        gm = GetMailsRsp()
        gm.ParseFromString(b1122)
        for m in gm.mails:
            conn.execute(
                "INSERT OR REPLACE INTO mail (player_id, mail_id, mail_blob) VALUES (?,?,?)",
                (uid, int(m.mail_id), m.SerializeToString()))
            n_mail += 1

    # ---------- 任务（原始 Quest blob）----------
    n_quest = 0
    for q in pmd.quest_detail.quests:
        conn.execute(
            "INSERT OR REPLACE INTO quests (player_id, quest_id, quest_blob) VALUES (?,?,?)",
            (uid, int(q.quest_id), q.SerializeToString()))
        n_quest += 1
    for ch in pmd.quest_detail.chapters:
        try:
            conn.execute(
                "INSERT OR REPLACE INTO chapters (player_id, chapter_id, chapter_blob) VALUES (?,?,?)",
                (uid, int(ch.chapter_id), ch.SerializeToString()))
        except Exception:
            pass

    conn.commit()
    print('导入完成 uid=%s' % uid)
    print('  玩家: %s  Lv.%s  世界等级=%s  队伍=%s' % (pmd.player_name, pmd.level, pmd.world_level, team))
    print('  角色 %d 个' % n_char)
    print('  物品: items=%d  items_s=%d' % (n_base, n_inst))
    print('  邮件 %d 封   任务 %d 个' % (n_mail, n_quest))


if __name__ == '__main__':
    main()
