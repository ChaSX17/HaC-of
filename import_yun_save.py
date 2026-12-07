# -*- coding: utf-8 -*-
"""把 YunPC（Go 服务端）的 GM 导出存档导入 of-ps 的 SQLite 库。

用法（先停掉 of-ps 服务端）：
    python import_yun_save.py <yunpc_export.json> [uid]

YunPC 导出结构（见 /gm/save/export）：
    basic / item{itemBaseInfo,itemWeaponMap,itemArmorMap,itemPosterMap,
                 itemFashionMap,itemInscriptionMap} / character{characterMap}
    team / mail{mails} / ...

of-ps 库：
    players / users / characters(Character blob) / items(ItemDetail blob, 按 item_id)
    / items_s(ItemDetail blob, 按 instance_id) / mail(MailBriefData blob)
"""
import json
import pickle
import sys
import time

sys.path.insert(0, '.')

from config import Config                                    # noqa: E402
import utils.res_loader as res_loader                        # noqa: E402

res_loader.init()

Config.IN_MEMORY = False
Config.DB_PATH = './data/player.db'

import utils.db as db                                        # noqa: E402
from proto.net_pb2 import (                                  # noqa: E402
    Character, CharacterAppearance, CharacterSkill,
    EquipmentPreset, ArmorInfo, PosterInfo, OutfitPreset, OutfitHideInfo,
    ItemDetail, ItemInfo, BaseItem, WeaponInstance, ArmorInstance,
    PosterInstance, Outfit, OutfitDyeScheme, Inscription,
    MailBriefData, EBagItemTag,
)

EQUIP_TYPES = [0, 1, 2, 3]          # 护甲槽位 → EEquipType


def build_character(c):
    ch = Character()
    ch.character_id = int(c.get('characterId') or 0)
    ch.level = int(c.get('level') or 1)
    ch.max_level = int(c.get('maxLevel') or ch.level)
    ch.exp = int(c.get('exp') or 0)
    ch.star = int(c.get('star') or 1)
    ch.in_use_equipment_preset_index = int(c.get('inUseEquipmentPresetIndex') or 0)
    ch.in_use_outfit_preset_index = int(c.get('inUseOutfitPresetIndex') or 0)

    ap = c.get('characterAppearance') or {}
    if ap:
        ca = CharacterAppearance()
        ca.badge = int(ap.get('badge') or 0)
        ca.umbrella_id = int(ap.get('umbrellaId') or 0)
        ca.insect_net_instance_id = int(ap.get('insectNetInstanceId') or 0)
        ca.logging_axe_instance_id = int(ap.get('loggingAxeInstanceId') or 0)
        ca.water_bottle_instance_id = int(ap.get('waterBottleInstanceId') or 0)
        ca.mining_hammer_instance_id = int(ap.get('miningHammerInstanceId') or 0)
        ca.collection_gloves_instance_id = int(ap.get('collectionGlovesInstanceId') or 0)
        ca.fishing_rod_instance_id = int(ap.get('fishingRodInstanceId') or 0)
        ca.vehicle_instance_id = int(ap.get('vehicleInstanceId') or 0)
        ca.shovel_instance_id = int(ap.get('shovelInstanceId') or 0)
        ch.character_appearance.CopyFrom(ca)

    for sk in (c.get('characterSkillList') or {}).values():
        s = ch.character_skill_list.add()
        s.skill_id = int(sk.get('skillId') or 0)
        s.skill_level = int(sk.get('skillLevel') or 1)

    return ch


def fill_presets(ch, c, armor_by_inst, poster_by_inst):
    """装备/时装预设（需要实例表反查配置 id）。"""
    eps = c.get('equipmentPresets') or {}
    for idx in sorted(eps, key=lambda x: int(x)):
        src = eps[idx] or {}
        ep = ch.equipment_presets.add()
        ep.preset_index = int(src.get('presetIndex') if src.get('presetIndex') is not None else idx)
        if src.get('weaponInstanceId'):
            ep.weapon = int(src['weaponInstanceId'])
        armors = src.get('armors') or {}
        for slot in sorted(armors, key=lambda x: int(x)):
            a = armors[slot] or {}
            inst = a.get('instanceId')
            if not inst:
                continue
            info = armor_by_inst.get(int(inst))
            if not info:
                continue
            ai = ep.armors.add()
            ai.equip_type = int(a.get('equipType') if a.get('equipType') is not None else slot)
            ai.armor_id = int(info.get('armorId') or 0)
        posters = src.get('posters') or {}
        for slot in sorted(posters, key=lambda x: int(x)):
            p = posters[slot] or {}
            inst = p.get('instanceId')
            pi = ep.posters.add()
            pi.poster_index = int(p.get('posterIndex') if p.get('posterIndex') is not None else slot)
            if inst:
                info = poster_by_inst.get(int(inst))
                if info:
                    pi.poster_id = int(info.get('posterId') or 0)

    ops = c.get('outfitPresets') or {}
    for idx in sorted(ops, key=lambda x: int(x)):
        src = ops[idx] or {}
        op = ch.outfit_presets.add()
        op.preset_index = int(src.get('presetIndex') if src.get('presetIndex') is not None else idx)
        for f in ('hat', 'hair', 'clothes', 'ornament', 'pendTop', 'pendChest', 'pendPelvis',
                  'pendUpFace', 'pendDownFace', 'pendLeftHand', 'pendRightHand',
                  'pendLeftFoot', 'pendRightFoot'):
            v = src.get(f)
            if v:
                setattr(op, _snake(f), int(v))
        hide = src.get('outfitHideInfo') or {}
        if hide:
            op.outfit_hide_info.CopyFrom(OutfitHideInfo(
                hide_orn=bool(hide.get('hideOrn')),
                hide_braid=bool(hide.get('hideBraid')),
            ))


def _snake(name):
    out = []
    for i, chx in enumerate(name):
        if chx.isupper() and i:
            out.append('_')
        out.append(chx.lower())
    return ''.join(out)


def base_detail(item_id, num, tag):
    d = ItemDetail()
    d.main_item.item_id = int(item_id)
    d.main_item.item_tag = int(tag)
    d.main_item.base_item.item_id = int(item_id)
    d.main_item.base_item.num = int(num)
    return d


def weapon_detail(src):
    d = ItemDetail()
    d.main_item.item_id = int(src.get('itemId') or src.get('weaponId') or 0)
    d.main_item.item_tag = EBagItemTag.EBagItemTag_Weapon
    w = d.main_item.weapon
    w.weapon_id = int(src.get('weaponId') or 0)
    w.instance_id = int(src.get('instanceId') or 0)
    w.attack = int(src.get('attack') or 0)
    w.damage_balance = int(src.get('damageBalance') or 0)
    w.critical_ratio = int(src.get('criticalRatio') or 0)
    w.wearer_id = int(src.get('wearerId') or 0)
    w.level = int(src.get('level') or 1)
    w.strength_level = int(src.get('strengthLevel') or 0)
    w.strength_exp = int(src.get('strengthExp') or 0)
    w.star = int(src.get('star') or 0)
    w.durability = int(src.get('durability') or 0)
    w.property_index = int(src.get('propertyIndex') or 0)
    w.is_lock = bool(src.get('isLock'))
    return d


def armor_detail(src):
    d = ItemDetail()
    d.main_item.item_id = int(src.get('itemId') or src.get('armorId') or 0)
    d.main_item.item_tag = EBagItemTag.EBagItemTag_Armor
    a = d.main_item.armor
    a.armor_id = int(src.get('armorId') or 0)
    a.instance_id = int(src.get('instanceId') or 0)
    a.main_property_val = int(src.get('mainPropertyVal') or 0)
    a.wearer_id = int(src.get('wearerId') or 0)
    a.level = int(src.get('level') or 1)
    a.strength_level = int(src.get('strengthLevel') or 0)
    a.strength_exp = int(src.get('strengthExp') or 0)
    a.property_index = int(src.get('propertyIndex') or 0)
    a.is_lock = bool(src.get('isLock'))
    return d


def poster_detail(src):
    d = ItemDetail()
    d.main_item.item_id = int(src.get('itemId') or src.get('posterId') or 0)
    d.main_item.item_tag = EBagItemTag.EBagItemTag_Poster
    p = d.main_item.poster
    p.poster_id = int(src.get('posterId') or 0)
    p.instance_id = int(src.get('instanceId') or 0)
    p.wearer_id = int(src.get('wearerId') or 0)
    p.star = int(src.get('star') or 1)
    return d


def outfit_detail(src):
    d = ItemDetail()
    d.main_item.item_id = int(src.get('itemId') or src.get('outfitId') or 0)
    d.main_item.item_tag = EBagItemTag.EBagItemTag_Fashion
    o = d.main_item.outfit
    o.outfit_id = int(src.get('outfitId') or 0)
    for idx, sch in sorted((src.get('dyeSchemes') or {}).items(), key=lambda x: int(x[0])):
        s = o.dye_schemes.add()
        s.scheme_index = int(idx)
        s.is_un_lock = bool((sch or {}).get('isUnLock', True))
    if not o.dye_schemes:
        s = o.dye_schemes.add()
        s.scheme_index = 0
        s.is_un_lock = True
    return d


def inscription_detail(src):
    d = ItemDetail()
    d.main_item.item_id = int(src.get('itemId') or src.get('inscriptionId') or 0)
    d.main_item.item_tag = EBagItemTag.EBagItemTag_Inscription
    i = d.main_item.inscription
    i.inscription_id = int(src.get('inscriptionId') or 0)
    i.level = int(src.get('level') or 1)
    i.weapon_instance_id = int(src.get('weaponInstanceId') or 0)
    return d


def main():
    src_path = sys.argv[1]
    uid = int(sys.argv[2]) if len(sys.argv) > 2 else 1000004
    d = json.load(open(src_path, encoding='utf8'))
    basic = d.get('basic') or {}
    item = d.get('item') or {}
    chars = (d.get('character') or {}).get('characterMap') or {}

    db.init()
    conn = db.conn
    now = int(time.time())

    # ---------- players / users ----------
    team = d.get('team', {}).get('TeamInfo') or {}
    team_tuple = (int(team.get('Char1') or 0), int(team.get('Char2') or 0), int(team.get('Char3') or 0))
    unlock = list(Config.INITIAL_UNLOCK_FUNCTIONS)
    name = basic.get('nickName') or str(uid)
    conn.execute(
        """INSERT OR REPLACE INTO players
        (player_id, player_name, register_time, create_time, unlock_functions, team,
         level, exp, last_login_time, head, sign, sex, phone_background)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (uid, name, now, now, pickle.dumps(unlock), pickle.dumps(team_tuple),
         int(basic.get('level') or 1), int(basic.get('exp') or 0), now * 1000,
         int(basic.get('head') or 41101), basic.get('sign') or '',
         int(basic.get('sex') or 0), int(basic.get('phoneBackground') or 8000)),
    )
    conn.execute("INSERT OR IGNORE INTO users (id, username, password, user_token) VALUES (?,?,'','')",
                 (uid, name))
    conn.execute("INSERT OR IGNORE INTO garden_info (player_id) VALUES (?)", (uid,))
    conn.execute("INSERT OR IGNORE INTO month_card (player_id, over_due_time, reward_days) VALUES (?,?,?)",
                 (uid, 1744664399, 3))

    # ---------- 物品 ----------
    n_base = n_inst = 0
    for k, v in (item.get('itemBaseInfo') or {}).items():
        iid = int(v.get('itemId') or k)
        conn.execute("INSERT OR REPLACE INTO items (player_id, item_id, item_detail_blob) VALUES (?,?,?)",
                     (uid, iid, base_detail(iid, v.get('num') or 0, v.get('itemType') or 0).SerializeToString()))
        n_base += 1

    armor_by_inst = {}
    for k, v in (item.get('itemArmorMap') or {}).items():
        inst = int(v.get('instanceId') or k)
        armor_by_inst[inst] = v
        conn.execute("INSERT OR REPLACE INTO items_s (player_id, instance_id, item_detail_blob) VALUES (?,?,?)",
                     (uid, inst, armor_detail(v).SerializeToString()))
        n_inst += 1

    poster_by_inst = {}
    for k, v in (item.get('itemPosterMap') or {}).items():
        inst = int(v.get('instanceId') or k)
        poster_by_inst[inst] = v
        conn.execute("INSERT OR REPLACE INTO items_s (player_id, instance_id, item_detail_blob) VALUES (?,?,?)",
                     (uid, inst, poster_detail(v).SerializeToString()))
        n_inst += 1

    for k, v in (item.get('itemWeaponMap') or {}).items():
        inst = int(v.get('instanceId') or k)
        conn.execute("INSERT OR REPLACE INTO items_s (player_id, instance_id, item_detail_blob) VALUES (?,?,?)",
                     (uid, inst, weapon_detail(v).SerializeToString()))
        n_inst += 1

    for k, v in (item.get('itemFashionMap') or {}).items():
        iid = int(v.get('itemId') or k)
        conn.execute("INSERT OR REPLACE INTO items (player_id, item_id, item_detail_blob) VALUES (?,?,?)",
                     (uid, iid, outfit_detail(v).SerializeToString()))
        n_base += 1

    for k, v in (item.get('itemInscriptionMap') or {}).items():
        iid = int(v.get('itemId') or k)
        conn.execute("INSERT OR REPLACE INTO items (player_id, item_id, item_detail_blob) VALUES (?,?,?)",
                     (uid, iid, inscription_detail(v).SerializeToString()))
        n_base += 1

    # ---------- 角色 ----------
    n_char = 0
    for cid, c in chars.items():
        ch = build_character(c)
        fill_presets(ch, c, armor_by_inst, poster_by_inst)
        conn.execute("INSERT OR REPLACE INTO characters (player_id, character_id, character_blob) VALUES (?,?,?)",
                     (uid, int(cid), ch.SerializeToString()))
        n_char += 1

    # ---------- 邮件 ----------
    n_mail = 0
    for m in ((d.get('mail') or {}).get('mails') or []):
        mb = MailBriefData()
        mb.mail_id = int(m.get('mail_id') or 0)
        mb.model_id = int(m.get('model_id') or 0)
        mb.mail_state = int(m.get('mail_state') or 0)
        mb.send_time = int(m.get('send_time') or 0)
        mb.content_type = int(m.get('content_type') or 0)
        for r in (m.get('reward') or []):
            mi = (r.get('mainItem') or {})
            it = mb.reward.add()
            it.main_item.item_id = int(mi.get('itemId') or 0)
            it.main_item.item_tag = int(mi.get('itemTag') or 0)
            if mi.get('baseItem'):
                it.main_item.base_item.item_id = int(mi['baseItem'].get('itemId') or 0)
                it.main_item.base_item.num = int(mi['baseItem'].get('num') or 0)
        conn.execute("INSERT OR REPLACE INTO mail (player_id, mail_id, mail_blob) VALUES (?,?,?)",
                     (uid, mb.mail_id, mb.SerializeToString()))
        n_mail += 1

    conn.commit()
    print('导入完成 uid=%s' % uid)
    print('  玩家: %s  Lv.%s  队伍=%s' % (name, basic.get('level'), team_tuple))
    print('  角色 %d 个' % n_char)
    print('  物品: items=%d  items_s=%d' % (n_base, n_inst))
    print('  邮件 %d 封' % n_mail)


if __name__ == '__main__':
    main()
