# -*- coding: utf-8 -*-
"""只补"生活"数据（不重导整个存档）。

数据来源：抓包 responses['1370'] = GetLifeInfoRsp
    life_base_info  → life_info(player_id, life_type, LifeBaseInfo blob)
    life_skill      → life_skills(player_id, life_type, skill_id, level, start_time)
    life_achieve    → achieve(player_id, achieve_id, Achieve blob)
                      + claimed_rewards(system='life_achieve', key=achieve_id)

用法（先停服）：
    python import_life.py <private-server-import.json> [uid]
"""
import base64
import json
import sqlite3
import sys
import time

sys.path.insert(0, '.')

from config import Config                                     # noqa: E402
import utils.res_loader as res_loader                         # noqa: E402

res_loader.init()

Config.IN_MEMORY = False
Config.DB_PATH = './data/player.db'

from proto.net_pb2 import GetLifeInfoRsp, Achieve, LifeBaseInfo  # noqa: E402


def main():
    cap_path = sys.argv[1]
    uid = int(sys.argv[2]) if len(sys.argv) > 2 else 1011011
    cap = json.load(open(cap_path, encoding='utf8'))
    lst = cap.get('responses', {}).get('1370') or []
    if not lst:
        raise SystemExit('抓包里没有 1370 GetLifeInfoRsp')

    conn = sqlite3.connect(Config.DB_PATH)
    now = int(time.time())
    n_info = n_skill = n_ach = n_claim = 0

    for entry in lst:
        raw = entry.get('decoded')
        if not raw:
            continue
        rsp = GetLifeInfoRsp()
        rsp.ParseFromString(base64.b64decode(raw))

        # ---------- 熟练度/等级 ----------
        b = rsp.life_base_info
        lt = int(b.life_type or 0)
        if lt:
            info = LifeBaseInfo()
            info.life_type = lt
            info.proficiency_value = int(b.proficiency_value or 0)
            info.level = int(b.level or 0)
            conn.execute(
                "INSERT OR REPLACE INTO life_info (player_id, life_type, life_blob) VALUES (?,?,?)",
                (uid, lt, info.SerializeToString()))
            n_info += 1

        # ---------- 生活技能 ----------
        sk = rsp.life_skill
        slt = int(sk.life_type or lt or 0)
        for s in sk.life_skill_info:
            conn.execute(
                "INSERT OR REPLACE INTO life_skills "
                "(player_id, life_type, skill_id, level, start_time) VALUES (?,?,?,?,?)",
                (uid, slt, int(s.skill_id), int(s.lv), int(s.start_study_time)))
            n_skill += 1

        # ---------- 生活成就进度 ----------
        for a in rsp.life_achieve.life_achieve_:
            ach = Achieve()
            ach.achieve_id = int(a.achieve_id)
            ach.count = int(a.count)
            conn.execute(
                "INSERT OR REPLACE INTO achieve (player_id, achieve_id, achieve_blob) VALUES (?,?,?)",
                (uid, int(a.achieve_id), ach.SerializeToString()))
            n_ach += 1

        # ---------- 已领取的生活成就 ----------
        for aid in rsp.life_achieve.rewarded_life_achieve_id_lst:
            conn.execute(
                "INSERT OR IGNORE INTO claimed_rewards (player_id, system, key, claim_time) "
                "VALUES (?,?,?,?)",
                (uid, 'life_achieve', str(int(aid)), now))
            n_claim += 1

    conn.commit()
    conn.close()
    print('生活数据导入完成 uid=%s' % uid)
    print('  life_info %d 条（熟练度/等级）' % n_info)
    print('  life_skills %d 条' % n_skill)
    print('  achieve %d 条（生活成就进度）' % n_ach)
    print('  claimed_rewards %d 条（已领取）' % n_claim)


if __name__ == '__main__':
    main()
