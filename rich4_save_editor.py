import copy
import gzip
import json
import math
import os
import re
import sys
import tempfile
import zlib
import tkinter as tk
from tkinter import ttk, filedialog, messagebox


JS_MAX_SAFE_INTEGER = 9007199254740991  # 2^53 - 1
MAX_POINTS_UINT16 = 65535               # 游戏内 points 为 uint16 (& 0xffff)
MAX_CARDS_IN_HAND = 15                  # 手牌上限 15 张
MAX_HELD_PER_TOOL = 9                   # 单种道具持有上限 9 个
VALID_TOOL_COUNT = 13                   # tools[0..12] 为 13 种道具，13..14 为保留未使用槽
BOMB_DEFAULT_STEPS = 38                 # 背上定时炸弹默认倒计时步数 (0x26)
GOD_DEFAULT_DAYS = 7                    # 常规神仙附身默认天数
DEATH_DEFAULT_DAYS = 13                 # 死神附身默认天数
DEATH_CANONICAL_SLOT = 15               # 死神唯一生效槽位 (1-based)
MAX_SAVE_FILE_BYTES = 50 * 1024 * 1024  # 50 MB

INT_RE = re.compile(r"^-?\d+$")
NORM_KEY_RE = re.compile(r"[^a-z0-9\u4e00-\u9fff]+")

# 全部 12 位 0-based 角色编号
DEFAULT_CHAR_MAP = {
    "0": "约翰乔",
    "1": "沙隆巴斯",
    "2": "忍太郎",
    "3": "钱夫人",
    "4": "阿土伯",
    "5": "莎拉公主",
    "6": "宫本宝藏",
    "7": "糖糖",
    "8": "乌咪",
    "9": "孙小美",
    "10": "小丹尼",
    "11": "金贝贝",
}

# 全部 13 种道具 + 2 个保留槽
DEFAULT_TOOL_SLOT_LABELS = {
    "0": "机器娃娃 (#1 · 15点 · 商店)",
    "1": "路障 (#2 · 30点 · 商店)",
    "2": "地雷 (#3 · 25点 · 商店)",
    "3": "定时炸弹 (#4 · 25点 · 商店)",
    "4": "机车 (#5 · 80点 · 商店)",
    "5": "汽车 (#6 · 150点 · 商店)",
    "6": "飞弹 (#7 · 100点 · 商店)",
    "7": "遥控骰子 (#8 · 30点 · 商店)",
    "8": "机器工人 (#9 · 30点 · 研究所)",
    "9": "时光机 (#10 · 40点 · 研究所)",
    "10": "传送机 (#11 · 95点 · 研究所)",
    "11": "工程车 (#12 · 150点 · 研究所)",
    "12": "核子飞弹 (#13 · 250点 · 研究所)",
    "13": "保留未使用槽 (#14)",
    "14": "保留未使用槽 (#15)",
}

# 可附身神仙类型集合（11=恶犬不可附身，12=土地公，15=死神）
ATTACHABLE_GOD_TYPES = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15}
BAD_GOD_TYPES = {5, 6, 7, 8, 10, 15}

DEFAULT_GOD_SLOT_LABELS = {
    "1": "小财神 (好神 · 过路费减半)",
    "2": "大财神 (好神 · 过路费全免)",
    "3": "小福神 (好神 · 买地盖房+1级)",
    "4": "大福神 (好神 · 买地盖房+1级)",
    "5": "小穷神 (坏神 · 过路费×1.5)",
    "6": "大穷神 (坏神 · 过路费×2)",
    "7": "小衰神 (坏神 · 禁止买地盖房)",
    "8": "大衰神 (坏神 · 禁止买地盖房)",
    "9": "天使 (好神 · 停地免费加盖)",
    "10": "小恶魔 (坏神 · 停地拆一层)",
    "12": "土地公 (好神 · 停地直接强占)",
    "15": "死神 (坏神 · 不收租 · 默认13天)",
}

# 全部 12 位可附身神仙的精确运气修正表：(luckBad, luckMoney, luckFate)
KNOWN_GOD_LUCK = {
    1: (-100, 100, 0),      # 小财神
    2: (-200, 150, 0),      # 大财神
    3: (-100, 0, 100),      # 小福神
    4: (-200, 0, 150),      # 大福神
    5: (100, -60, 0),       # 小穷神
    6: (200, -100, 0),      # 大穷神
    7: (100, 0, -60),       # 小衰神
    8: (200, 0, -100),      # 大衰神
    9: (-100, 60, 60),      # 天使
    10: (100, -60, -60),    # 小恶魔
    12: (-500, 0, 0),       # 土地公
    15: (1000, -200, -200), # 死神
}

# 全部 30 张卡片精确编号
DEFAULT_CARD_ID_LABELS = {
    "1": "均富卡 (200点)",
    "2": "均贫卡 (200点)",
    "3": "购地卡 (35点)",
    "4": "换地卡 (25点)",
    "5": "换屋卡 (20点)",
    "6": "转向卡 (20点)",
    "7": "改建卡 (15点)",
    "8": "拍卖卡 (20点)",
    "9": "天使卡 (160点)",
    "10": "恶魔卡 (180点)",
    "11": "怪兽卡 (60点)",
    "12": "拆除卡 (15点)",
    "13": "抢夺卡 (25点)",
    "14": "停留卡 (20点)",
    "15": "冬眠卡 (100点)",
    "16": "梦游卡 (25点)",
    "17": "陷害卡 (20点)",
    "18": "复仇卡 (20点·被动)",
    "19": "嫁祸卡 (40点·被动)",
    "20": "免费卡 (25点·被动)",
    "21": "免罪卡 (25点·被动)",
    "22": "送神符 (10点)",
    "23": "请神符 (20点)",
    "24": "红卡 (50点)",
    "25": "黑卡 (30点)",
    "26": "查税卡 (35点)",
    "27": "涨价卡 (35点)",
    "28": "查封卡 (35点)",
    "29": "同盟卡 (40点)",
    "30": "乌龟卡 (70点)",
}

CARD_CATEGORY_IDS = {
    "全部 30 张卡片": list(range(1, 31)),
    "地产与建筑": [3, 4, 5, 7, 8, 9, 10, 11, 12, 27, 28],
    "控步与干扰": [6, 13, 14, 15, 16, 17, 30],
    "被动防御卡": [18, 19, 20, 21],
    "资金与股市": [1, 2, 24, 25, 26, 29],
    "神仙相关": [22, 23],
}

FIELD_ALIASES = {
    "name": ["name", "playerName", "nickname", "charName", "roleName", "displayName"],
    "char_id": ["character", "charId", "characterId", "roleId", "avatarId", "heroId", "id"],
    "cash": ["cash", "money", "gold", "wallet"],
    "deposit": ["bank", "deposit", "bankMoney", "saving", "savings"],
    "points": ["points", "point", "ticket", "tickets", "coupon", "coupons"],
    "loan": ["loan", "debt", "bankLoan"],
    "cards": ["cards", "cardList", "handCards", "myCards", "cardBag", "cardIds"],
    "items": ["tools", "items", "itemList", "props", "propList", "bag", "itemBag", "itemIds"],
    "god": ["god", "spirit", "deity", "attachedGod", "godId", "spiritId", "gods"],
}

BOARD_CONTROL_HINTS = {
    "human": "人类玩家控制",
    "whoplays": "控制方编号(1人/2电脑)",
    "autopilot": "自动托管",
    "bankrupt": "已破产",
    "isbankrupt": "已破产",
    "placed": "已在棋盘",
    "node": "当前格子编号",
    "lastnode": "上一格子编号",
    "dir": "行进方向",
    "facility": "当前所在旅馆设施(0无)",
    "loandue": "贷款到期天数",
    "specialfinance": "特殊金融状态",
}

VEHICLE_HINTS = {
    "traffic": "当前载具(0步/1机/2汽/31工程车)",
    "dice": "当前骰子数(1/2/3)",
    "savedtraffic": "暂存载具(出院/出狱/工程车恢复)",
    "saveddice": "暂存骰子数",
    "sleeptraffic": "梦游前暂存载具",
    "sleepdice": "梦游前暂存骰子数",
    "vehicle": "当前载具",
    "transport": "交通工具",
    "dicecount": "骰子数量",
}

NEGATIVE_STATUS_HINTS = {
    "hospital": "住院天数",
    "hospitaldays": "住院天数",
    "prison": "坐牢天数",
    "prisondays": "坐牢天数",
    "jail": "坐牢天数",
    "jaildays": "坐牢天数",
    "hotel": "住旅馆天数",
    "vanish": "出国/外星人消失天数",
    "sleep": "冬眠天数",
    "sleepdays": "冬眠天数",
    "sleepwalk": "梦游天数",
    "stay": "原地停留回合",
    "turtle": "乌龟减速回合",
    "bankrefused": "银行拒绝往来天数",
    "noloan": "禁止贷款天数",
}

ABNORMAL_SHORT_LABELS = [
    ("hospital", "住院", "天"),
    ("prison", "坐牢", "天"),
    ("hotel", "旅馆", "天"),
    ("vanish", "消失", "天"),
    ("sleep", "冬眠", "天"),
    ("sleepwalk", "梦游", "天"),
    ("stay", "停留", "回"),
    ("turtle", "乌龟", "回"),
    ("bankRefused", "拒贷", "天"),
    ("noLoan", "禁贷", "天"),
]

POSITIVE_STATUS_HINTS = {
    "insurance": "保险剩余天数",
    "ally": "同盟玩家(1-based, 0无)",
    "allydays": "同盟剩余天数",
    "freedays": "免租天数",
    "shielddays": "护盾天数",
}

LUCK_KEYS = ("luckBad", "luckMoney", "luckFate")
PLAYER_LIST_KEYS = {"players", "playerlist", "roles", "actors", "chars", "characters"}
STAT_GROUPS = ("cash", "deposit", "points", "loan")


# ======================== 基础工具与安全解析 ========================

def enable_windows_dpi_awareness():
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def norm_key(k: str) -> str:
    return NORM_KEY_RE.sub("", k.lower())


def is_int(val) -> bool:
    return isinstance(val, int) and not isinstance(val, bool)


def is_valid_number(val) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)


def has_non_finite_number(node) -> bool:
    if isinstance(node, float):
        return not math.isfinite(node)
    if isinstance(node, dict):
        return any(has_non_finite_number(v) for v in node.values())
    if isinstance(node, list):
        return any(has_non_finite_number(v) for v in node)
    return False


def reject_json_constant(token: str):
    raise ValueError(f"包含非标准 JSON 常量：{token}")


def load_id_maps():
    maps = {
        "characters": dict(DEFAULT_CHAR_MAP),
        "cards": dict(DEFAULT_CARD_ID_LABELS),
        "tools": dict(DEFAULT_TOOL_SLOT_LABELS),
        "gods": dict(DEFAULT_GOD_SLOT_LABELS),
    }
    warning_msg = None
    ext_path = os.path.join(get_app_dir(), "rich4_id_map.json")
    if os.path.isfile(ext_path):
        try:
            with open(ext_path, "r", encoding="utf-8-sig") as f:
                ext = json.load(f)
            if not isinstance(ext, dict):
                warning_msg = "rich4_id_map.json 顶层必须是 JSON 对象，已忽略。"
            else:
                for section in ("characters", "cards", "tools", "gods"):
                    if isinstance(ext.get(section), dict):
                        maps[section].update({str(k): str(v) for k, v in ext[section].items()})
                if isinstance(ext.get("items"), dict):
                    maps["tools"].update({str(k): str(v) for k, v in ext["items"].items()})
        except Exception as e:
            warning_msg = f"读取 rich4_id_map.json 失败（已回退内置映射）：{e}"
    return maps, warning_msg


def parse_number(raw: str, num_type):
    cleaned = raw.strip().replace(",", "")
    if not cleaned:
        raise ValueError("数值不能为空")
    if num_type is int:
        try:
            val = int(cleaned)
        except ValueError:
            fval = float(cleaned)
            if not math.isfinite(fval) or not fval.is_integer():
                raise ValueError(f"'{raw}' 不是有效整数")
            val = int(fval)
    else:
        val = float(cleaned)
        if not math.isfinite(val):
            raise ValueError(f"'{raw}' 不是有限数值（禁止 NaN / Infinity）")
    if abs(val) > JS_MAX_SAFE_INTEGER:
        raise ValueError(f"数值超出 JavaScript 安全整数范围（±{JS_MAX_SAFE_INTEGER}）")
    return val


def parse_flexible_scalar(raw: str, original_val=None):
    s = raw.strip()
    if s.lower() == "null":
        return None
    if isinstance(original_val, bool):
        low = s.lower()
        if low in ("true", "1", "yes", "是", "开启"):
            return True
        if low in ("false", "0", "no", "否", "关闭", ""):
            return False
        raise ValueError("布尔字段请输入 true、false 或 null")
    if is_valid_number(original_val):
        return parse_number(s, type(original_val))
    if isinstance(original_val, str):
        return s
    if s == "":
        return None
    try:
        parsed = json.loads(s, parse_constant=reject_json_constant)
    except ValueError as e:
        if "非标准 JSON 常量" in str(e):
            raise
        return s
    if has_non_finite_number(parsed):
        raise ValueError("数值超出有限范围（禁止 NaN / Infinity / 浮点溢出）")
    if is_valid_number(parsed) and abs(parsed) > JS_MAX_SAFE_INTEGER:
        raise ValueError(f"数值超出 JavaScript 安全整数范围（±{JS_MAX_SAFE_INTEGER}）")
    return parsed


def find_key_case_insensitive(obj: dict, aliases: list):
    lower_map = {k.lower(): k for k in obj.keys() if isinstance(k, str)}
    for alias in aliases:
        real = lower_map.get(alias.lower())
        if real is not None:
            return real
    return None


def find_numeric_key(obj: dict, aliases: list):
    lower_map = {k.lower(): k for k in obj.keys() if isinstance(k, str)}
    for alias in aliases:
        real_key = lower_map.get(alias.lower())
        if real_key is not None and is_valid_number(obj[real_key]):
            return real_key
    return None


def find_string_name_key(obj: dict):
    lower_map = {k.lower(): k for k in obj.keys() if isinstance(k, str)}
    for alias in FIELD_ALIASES["name"]:
        real_key = lower_map.get(alias.lower())
        if real_key is not None and isinstance(obj[real_key], str) and obj[real_key].strip():
            return real_key
    return None


def get_character_display_name(player: dict, idx: int, char_map: dict, include_role_tag=True) -> str:
    name_key = find_string_name_key(player)
    if name_key is not None:
        base = player[name_key].strip()
    else:
        base = None
        cid_key = find_key_case_insensitive(player, FIELD_ALIASES["char_id"])
        if cid_key is not None:
            cid_val = player[cid_key]
            if not isinstance(cid_val, bool) and isinstance(cid_val, (int, str)) and str(cid_val).strip():
                mapped = char_map.get(str(cid_val))
                base = f"{mapped} [#{cid_val}]" if mapped else f"未命名角色 #{cid_val}"
        if not base:
            base = f"玩家 {idx + 1}"

    if include_role_tag and isinstance(player.get("human"), bool):
        tag = "玩家" if player["human"] else "电脑"
        return f"{base} ({tag})"
    return base


def summarize_abnormal_status(player: dict) -> str:
    """准确识别普通剩余天数与 0x80(128) 待释放标志位"""
    tags = []
    if player.get("bankrupt") is True:
        tags.append("破产")
    for k, cn, unit in ABNORMAL_SHORT_LABELS:
        v = player.get(k)
        if is_int(v) and v > 0:
            if (v & 0x80) != 0:
                tags.append(f"{cn}(待释放)")
            else:
                days = (v & 0x3F) if k == "vanish" else v
                if days > 0:
                    tags.append(f"{cn}{days}{unit}")
    return " / ".join(tags) if tags else "正常"


def score_player_dicts(dict_items: list) -> int:
    if not dict_items:
        return 0
    best = 0
    for obj in dict_items[:4]:
        score = sum(1 for group in STAT_GROUPS if find_numeric_key(obj, FIELD_ALIASES[group]) is not None)
        if score > best:
            best = score
    return best


def find_all_player_lists(data):
    candidates = []
    seen_ids = set()

    def _walk(node, path="", key_name="", depth=0):
        if isinstance(node, dict):
            for k, v in node.items():
                child_path = f"{path}.{k}" if path else str(k)
                _walk(v, child_path, k.lower() if isinstance(k, str) else "", depth + 1)
        elif isinstance(node, list):
            dict_items = [item for item in node if isinstance(item, dict)]
            stat_score = score_player_dicts(dict_items)
            key_bonus = 2 if key_name in PLAYER_LIST_KEYS else 0
            if stat_score >= 2 and id(node) not in seen_ids:
                seen_ids.add(id(node))
                label = path or "<root>"
                candidates.append((key_bonus + stat_score, key_bonus, stat_score, -depth, label, node))
            for i, item in enumerate(node):
                if isinstance(item, (dict, list)):
                    _walk(item, f"{path}[{i}]", "", depth + 1)

    _walk(data)
    candidates.sort(key=lambda x: (x[0], x[1], x[2], x[3]), reverse=True)
    return [(item[4], item[5]) for item in candidates]


# ======================== 文件编解码与原子写入 ========================

def decode_save_bytes(raw: bytes):
    compression = None
    payload_bytes = raw
    if raw.startswith(b"\x1f\x8b"):
        payload_bytes = gzip.decompress(raw)
        compression = "gzip"
    elif (
        len(raw) >= 2
        and (raw[0] & 0x0F) == 8
        and (raw[0] >> 4) <= 7
        and ((raw[0] << 8) | raw[1]) % 31 == 0
    ):
        try:
            payload_bytes = zlib.decompress(raw)
            compression = "zlib"
        except zlib.error:
            pass
    text = payload_bytes.decode("utf-8-sig")
    return text, compression


def encode_save_bytes(payload: str, compression) -> bytes:
    raw = payload.encode("utf-8")
    if compression == "gzip":
        return gzip.compress(raw)
    if compression == "zlib":
        return zlib.compress(raw)
    return raw


def atomic_write_bytes(target_path: str, raw_bytes: bytes):
    """通过同目录临时文件原子替换写入，防止写入中断导致文件截断损坏（不留备份）"""
    target_dir = os.path.dirname(os.path.abspath(target_path))
    fd, tmp_path = tempfile.mkstemp(prefix=".rich4_tmp_", suffix=".tmp", dir=target_dir)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw_bytes)
        os.replace(tmp_path, target_path)
    except Exception:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except OSError:
                pass
        raise


# ======================== rich4-renew-app 对象池、卡池、道具池联动引擎 ========================

def get_rich4_object_slots(root_data):
    if not isinstance(root_data, dict):
        return None
    mods = root_data.get("modules")
    if not isinstance(mods, dict):
        return None
    objs = mods.get("objects")
    if not isinstance(objs, dict):
        return None
    slots = objs.get("slots")
    if not isinstance(slots, list) or not slots:
        return None
    sample = slots[0]
    if isinstance(sample, dict) and {"type", "node", "life", "owner"}.issubset(sample.keys()):
        return slots
    return None


def get_rich4_card_pool(root_data):
    if not isinstance(root_data, dict):
        return None
    mods = root_data.get("modules")
    if not isinstance(mods, dict):
        return None
    cards_mod = mods.get("cards")
    if not isinstance(cards_mod, dict):
        return None
    rem = cards_mod.get("remaining")
    if isinstance(rem, list) and len(rem) >= 1 and all(is_int(x) for x in rem):
        return rem
    return None


def get_rich4_tool_stock(root_data):
    if not isinstance(root_data, dict):
        return None
    mods = root_data.get("modules")
    if not isinstance(mods, dict):
        return None
    tools_mod = mods.get("tools")
    if not isinstance(tools_mod, dict):
        return None
    stock = tools_mod.get("shopStock")
    if isinstance(stock, list) and len(stock) >= 8 and all(is_int(x) for x in stock):
        return stock
    return None


def sync_card_pool_remaining(root_data, cid: int, delta: int) -> bool:
    rem = get_rich4_card_pool(root_data)
    if rem is None or not is_int(cid) or not (1 <= cid <= len(rem)):
        return False
    rem[cid - 1] = max(0, rem[cid - 1] + delta)
    return True


def sync_tool_shop_stock(root_data, tool_idx_0based: int, delta: int) -> bool:
    stock = get_rich4_tool_stock(root_data)
    if stock is None or not is_int(tool_idx_0based) or not (0 <= tool_idx_0based < 8):
        return False
    stock[tool_idx_0based] = max(0, min(10, stock[tool_idx_0based] + delta))
    return True


def is_rich4_tool_count_array(player: dict, players_ref: list, field_key: str, root_data) -> bool:
    if not field_key:
        return False
    arrays = [
        p[field_key] for p in players_ref
        if isinstance(p, dict) and isinstance(p.get(field_key), list)
    ]
    if not arrays:
        return False
    first_len = len(arrays[0])
    if first_len < 13 or first_len > 30:
        return False
    if not all(len(a) == first_len for a in arrays):
        return False
    for a in arrays:
        for elem in a:
            if not is_int(elem) or elem < 0:
                return False
    return True


def get_player_owner_id(player: dict, player_idx: int) -> int:
    pid = player.get("id")
    if is_int(pid) and pid >= 0:
        return pid + 1
    return player_idx + 1


def get_player_zero_id(player: dict, player_idx: int) -> int:
    pid = player.get("id")
    if is_int(pid) and pid >= 0:
        return pid
    return player_idx


def _calc_facing_dir(dx: float, dy: float) -> int:
    """8 方向朝向公式，与 objects.ts direction() 完全一致"""
    angle = round((math.atan2(-dy, dx) / (2 * math.pi)) * 65536)
    if angle < 0:
        angle += 65536
    sector = (((angle >> 12) + 1) >> 1) & 7
    return (sector + 2) & 7


def _find_free_road_node(root_data, players_ref: list, origin_node_id: int = 0):
    """
    在 board.nodes 中寻找一个无人、无 NPC、无对象、可投放的安全道路格，
    用于 1..12 号神仙驱逐时按成对轮换规则把另一半放回地图，防止神仙绝种。
    返回 (node_id, facing_dir) 或 None。
    """
    if not isinstance(root_data, dict):
        return None
    board = root_data.get("board")
    if not isinstance(board, dict):
        return None
    nodes = board.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        return None

    node_by_id = {}
    for n in nodes:
        if isinstance(n, dict) and is_int(n.get("id")) and n["id"] > 0:
            node_by_id[n["id"]] = n

    occupied = set()
    for p in (players_ref or []):
        if isinstance(p, dict) and is_int(p.get("node")) and p["node"] > 0:
            occupied.add(p["node"])
    slots = get_rich4_object_slots(root_data) or []
    for s in slots:
        if isinstance(s, dict) and is_int(s.get("node")) and s["node"] > 0:
            occupied.add(s["node"])
    npcs = root_data.get("modules", {}).get("places", {}).get("npcs", [])
    if isinstance(npcs, list):
        for npc in npcs:
            if isinstance(npc, dict) and is_int(npc.get("node")) and npc["node"] > 0:
                occupied.add(npc["node"])

    candidates = []
    for nid, n in node_by_id.items():
        if nid in occupied or n.get("noDrop") is True:
            continue
        adj = n.get("adjacent")
        if not isinstance(adj, list) or not any(is_int(a) and a > 0 for a in adj):
            continue
        ref = n.get("ref", 0)
        if is_int(ref) and ref >= 8000:  # 避开医院/监狱尽头入口格
            continue
        candidates.append(n)

    if not candidates:
        return None

    origin = node_by_id.get(origin_node_id)
    if origin and is_valid_number(origin.get("x")) and is_valid_number(origin.get("y")):
        ox, oy = origin["x"], origin["y"]
        distant = [
            n for n in candidates
            if is_valid_number(n.get("x")) and is_valid_number(n.get("y"))
            and (abs(n["x"] - ox) >= 300 or abs(n["y"] - oy) >= 300)
        ]
        pool = distant if distant else candidates
        chosen = max(pool, key=lambda n: (n.get("x", 0) - ox) ** 2 + (n.get("y", 0) - oy) ** 2)
    else:
        chosen = candidates[0]

    first_exit = next((a for a in chosen.get("adjacent", []) if is_int(a) and a > 0), 0)
    to_node = node_by_id.get(first_exit, chosen)
    dir_val = _calc_facing_dir(to_node.get("x", 0) - chosen.get("x", 0), to_node.get("y", 0) - chosen.get("y", 0))
    return chosen["id"], dir_val


def _respawn_pair_god_if_needed(slots: list, removed_slot_1based: int, root_data, players_ref: list, origin_node_id: int = 0) -> int:
    """
    复刻 objects.ts Objects.remove(): 槽位 1..12 离开后，若该对另一半也不在场上，
    将其放回远处空闲道路格，避免该对神仙永久消失。返回重放后的节点 ID（0 表示未重放）。
    """
    if not is_int(removed_slot_1based) or not (1 <= removed_slot_1based <= 12):
        return 0
    pair_1based = removed_slot_1based + 1 if (removed_slot_1based % 2 == 1) else removed_slot_1based - 1
    if pair_1based > len(slots):
        return 0
    cur_slot = slots[removed_slot_1based - 1]
    other_slot = slots[pair_1based - 1]
    if not isinstance(cur_slot, dict) or not isinstance(other_slot, dict):
        return 0
    if cur_slot.get("node", 0) or cur_slot.get("owner", 0):
        return 0
    if other_slot.get("node", 0) or other_slot.get("owner", 0):
        return 0

    free = _find_free_road_node(root_data, players_ref, origin_node_id)
    if free is None:
        return 0
    node_id, dir_val = free
    other_slot["node"] = node_id
    other_slot["dir"] = dir_val
    other_slot["life"] = 0
    other_slot["owner"] = 0
    return node_id


def _is_attachable_god_slot(slot) -> bool:
    if not isinstance(slot, dict):
        return False
    st = slot.get("type")
    return is_int(st) and st in ATTACHABLE_GOD_TYPES


def _apply_god_luck_fields(player: dict, god_type: int):
    values = KNOWN_GOD_LUCK.get(god_type, (0, 0, 0)) if (is_int(god_type) and god_type > 0) else (0, 0, 0)
    for key, val in zip(LUCK_KEYS, values):
        if key in player:
            player[key] = val


def _sync_challenge_god(root_data, player_idx: int, new_god_slot: int, clear_stay: bool = False):
    if not isinstance(root_data, dict):
        return
    ch = root_data.get("challenge")
    if not isinstance(ch, dict):
        return
    st = ch.get("state")
    if not isinstance(st, dict):
        return
    own = st.get("own")
    if isinstance(own, list) and 0 <= player_idx < len(own) and isinstance(own[player_idx], dict):
        entry = own[player_idx]
        if "god" in entry:
            entry["god"] = new_god_slot
        if clear_stay and isinstance(entry.get("stay"), dict):
            entry["stay"] = None


def _clean_challenge_bomb_maps(root_data, player_zero_id: int):
    if not isinstance(root_data, dict):
        return
    ch = root_data.get("challenge")
    if not isinstance(ch, dict):
        return
    st = ch.get("state")
    if not isinstance(st, dict):
        return
    for map_key in ("bombBy", "bombChain"):
        mobj = st.get(map_key)
        if isinstance(mobj, dict) and isinstance(mobj.get("$map"), list):
            mobj["$map"] = [
                pair for pair in mobj["$map"]
                if not (
                    isinstance(pair, list)
                    and len(pair) >= 1
                    and is_int(pair[0])
                    and pair[0] == player_zero_id
                )
            ]


def restore_stashed_vehicle_if_needed(player: dict, source: str = "all") -> bool:
    restored = False
    if source in ("all", "saved"):
        st = player.get("savedTraffic", 0)
        sd = player.get("savedDice", 0)
        if is_int(st) and st > 0 and player.get("traffic", 0) == 0:
            player["traffic"] = st
            if is_int(sd) and sd > 0:
                player["dice"] = sd
            player["savedTraffic"] = 0
            player["savedDice"] = 0
            restored = True
    if source in ("all", "sleep"):
        slt = player.get("sleepTraffic", 0)
        sld = player.get("sleepDice", 0)
        if is_int(slt) and slt > 0 and player.get("traffic", 0) == 0:
            player["traffic"] = slt
            if is_int(sld) and sld > 0:
                player["dice"] = sld
            player["sleepTraffic"] = 0
            player["sleepDice"] = 0
            restored = True
    return restored


def clear_hotel_facility_if_needed(player: dict) -> bool:
    if "facility" in player and is_int(player["facility"]) and player["facility"] != 0:
        player["facility"] = 0
        return True
    return False


def clear_all_negative_statuses(player: dict) -> tuple:
    cleared_cnt = 0
    for k in list(player.keys()):
        if isinstance(k, str) and norm_key(k) in NEGATIVE_STATUS_HINTS:
            if is_valid_number(player[k]) and player[k] != 0:
                player[k] = 0
                cleared_cnt += 1

    notes = []
    if clear_hotel_facility_if_needed(player):
        notes.append("清空旅馆 facility=0")
    if restore_stashed_vehicle_if_needed(player, "all"):
        notes.append("恢复暂存载具")
    return cleared_cnt, notes


def clear_player_alliance(player: dict, player_idx: int, players_ref: list) -> bool:
    """双向解除同盟：同时清零本人及盟友的 ally 与 allyDays"""
    changed = False
    my_owner_id = get_player_owner_id(player, player_idx)
    ally_val = player.get("ally", 0)

    for k in ("ally", "allyDays"):
        if k in player and player[k] != 0:
            player[k] = 0
            changed = True

    if is_int(ally_val) and 1 <= ally_val <= len(players_ref):
        partner = players_ref[ally_val - 1]
        if isinstance(partner, dict) and is_int(partner.get("ally")) and partner["ally"] == my_owner_id:
            partner["ally"] = 0
            if "allyDays" in partner:
                partner["allyDays"] = 0
            changed = True

    for idx, other in enumerate(players_ref or []):
        if other is player or not isinstance(other, dict):
            continue
        if is_int(other.get("ally")) and other["ally"] == my_owner_id:
            other["ally"] = 0
            if "allyDays" in other:
                other["allyDays"] = 0
            changed = True

    return changed


def set_player_vehicle_preset(player: dict, traffic_val: int, dice_val: int, root_data, sync_stock: bool = True):
    """切换玩家载具预设，并按 1..8 号道具守恒规则同步机车(slot 4)/汽车(slot 5)供应池"""
    old_t = player.get("traffic", 0)
    if sync_stock and is_int(old_t) and old_t != traffic_val:
        if old_t == 1:
            sync_tool_shop_stock(root_data, 4, +1)  # 机车归还供应池
        elif old_t == 2:
            sync_tool_shop_stock(root_data, 5, +1)  # 汽车归还供应池
        if traffic_val == 1:
            sync_tool_shop_stock(root_data, 4, -1)
        elif traffic_val == 2:
            sync_tool_shop_stock(root_data, 5, -1)

    if "traffic" in player:
        player["traffic"] = traffic_val
    if "dice" in player:
        player["dice"] = dice_val


# ---- 神仙对象池操作 ----

def get_rich4_god_slots_info(slots: list, players_ref: list, char_map: dict, god_map: dict) -> list:
    info_list = []
    for idx, slot in enumerate(slots):
        if not _is_attachable_god_slot(slot):
            continue
        slot_1based = idx + 1
        stype = slot["type"]
        owner = slot.get("owner", 0)
        life = slot.get("life", 0)
        node = slot.get("node", 0)
        if stype == 15 and slot_1based != DEATH_CANONICAL_SLOT and (not is_int(owner) or owner == 0):
            continue

        name = god_map.get(str(stype), f"神仙 #{stype}")
        if is_int(owner) and 1 <= owner <= len(players_ref) and isinstance(players_ref[owner - 1], dict):
            holder = get_character_display_name(players_ref[owner - 1], owner - 1, char_map, include_role_tag=False)
            state_str = f"附身于 {holder}（剩 {life} 天）"
        elif is_int(node) and node > 0:
            state_str = f"地图第 {node} 格"
        else:
            state_str = "空闲"

        info_list.append({
            "slot_1based": slot_1based,
            "slot_idx": idx,
            "type": stype,
            "name": name,
            "owner": owner,
            "life": life,
            "node": node,
            "default_days": DEATH_DEFAULT_DAYS if stype == 15 else GOD_DEFAULT_DAYS,
            "display": f"槽位 #{slot_1based} | {name} — {state_str}",
        })
    return info_list


def read_player_god_status(player: dict, player_idx: int, root_data, god_map: dict) -> dict:
    slots = get_rich4_object_slots(root_data)
    god_val = player.get("god", 0)
    if slots is not None and is_int(god_val):
        if 1 <= god_val <= len(slots) and isinstance(slots[god_val - 1], dict):
            slot = slots[god_val - 1]
            stype = slot.get("type", god_val)
            life = slot.get("life", 0)
            short_name = god_map.get(str(stype), f"神仙 #{stype}").split(" ")[0]
            return {
                "active": True,
                "is_pool": True,
                "slot_1based": god_val,
                "slot_idx": god_val - 1,
                "type": stype,
                "life": life if is_valid_number(life) else 0,
                "summary": f"{short_name}({life}天)",
            }
        owner_id = get_player_owner_id(player, player_idx)
        for idx, slot in enumerate(slots):
            if _is_attachable_god_slot(slot) and is_int(slot.get("owner")) and slot["owner"] == owner_id:
                stype = slot["type"]
                life = slot.get("life", 0)
                short_name = god_map.get(str(stype), f"神仙 #{stype}").split(" ")[0]
                return {
                    "active": True,
                    "is_pool": True,
                    "slot_1based": idx + 1,
                    "slot_idx": idx,
                    "type": stype,
                    "life": life if is_valid_number(life) else 0,
                    "summary": f"{short_name}({life}天)",
                }
        return {"active": False, "is_pool": True, "slot_1based": 0, "life": 0, "summary": "无"}

    if god_val in (None, 0, -1, "", False, []):
        return {"active": False, "is_pool": False, "slot_1based": 0, "life": 0, "summary": "无"}
    return {"active": True, "is_pool": False, "slot_1based": 0, "life": 0, "summary": str(god_val)}


def attach_rich4_god(player: dict, player_idx: int, players_ref: list, root_data, target_slot_1based: int, days: int):
    slots = get_rich4_object_slots(root_data)
    if slots is None:
        raise ValueError("当前存档不包含 rich4 对象池 modules.objects.slots")
    if not is_int(target_slot_1based) or not (1 <= target_slot_1based <= len(slots)):
        raise ValueError(f"神仙槽位号 #{target_slot_1based} 越界")

    target_slot = slots[target_slot_1based - 1]
    if not _is_attachable_god_slot(target_slot):
        raise ValueError(f"槽位 #{target_slot_1based} (type={target_slot.get('type')}) 不是可附身神仙")

    owner_id = get_player_owner_id(player, player_idx)
    origin_node = player.get("node", 0) if is_int(player.get("node")) else 0

    # 1) 释放当前玩家原本附身的神仙槽位
    old_god = player.get("god", 0)
    changing_god = (old_god != target_slot_1based)
    detached_old = 0
    if is_int(old_god) and old_god > 0 and changing_god and old_god <= len(slots):
        old_slot = slots[old_god - 1]
        if isinstance(old_slot, dict):
            old_slot["owner"] = 0
            old_slot["life"] = 0
            old_slot["node"] = 0
            detached_old = old_god

    # 2) 若目标神仙（1..12）的配对神仙正闲置在路面上，先收回路面槽位保持每对唯一
    if 1 <= target_slot_1based <= 12:
        pair_1based = target_slot_1based + 1 if (target_slot_1based % 2 == 1) else target_slot_1based - 1
        if pair_1based <= len(slots):
            pair_slot = slots[pair_1based - 1]
            if isinstance(pair_slot, dict) and pair_slot.get("owner", 0) == 0 and pair_slot.get("node", 0) != 0:
                pair_slot["node"] = 0
                pair_slot["life"] = 0

    # 3) 若目标神仙原附身在其他玩家身上，解除旧宿主并清零其运气值
    prev_owner = target_slot.get("owner", 0)
    if is_int(prev_owner) and prev_owner > 0 and prev_owner != owner_id:
        for idx, other in enumerate(players_ref):
            if isinstance(other, dict) and get_player_owner_id(other, idx) == prev_owner:
                if is_int(other.get("god")) and other["god"] == target_slot_1based:
                    other["god"] = 0
                    _apply_god_luck_fields(other, 0)
                    _sync_challenge_god(root_data, idx, 0, clear_stay=True)

    # 4) 绑定目标神仙并同步三项运气修正值
    target_slot["node"] = 0
    target_slot["owner"] = owner_id
    target_slot["life"] = days
    player["god"] = target_slot_1based
    if changing_god or prev_owner != owner_id:
        _apply_god_luck_fields(player, target_slot["type"])
    _sync_challenge_god(root_data, player_idx, target_slot_1based, clear_stay=changing_god)

    # 5) 换下的旧神仙按成对轮换规则放回远处道路格，防止该对神仙绝种
    if detached_old:
        _respawn_pair_god_if_needed(slots, detached_old, root_data, players_ref, origin_node)


def remove_rich4_god(player: dict, player_idx: int, root_data, players_ref: list = None) -> bool:
    slots = get_rich4_object_slots(root_data)
    changed = False
    owner_id = get_player_owner_id(player, player_idx)
    origin_node = player.get("node", 0) if is_int(player.get("node")) else 0
    removed_slots = []

    god_val = player.get("god", 0)
    if slots is not None:
        if is_int(god_val) and 1 <= god_val <= len(slots):
            slot = slots[god_val - 1]
            if isinstance(slot, dict):
                slot["owner"] = 0
                slot["life"] = 0
                slot["node"] = 0
                removed_slots.append(god_val)
                changed = True
        for idx, slot in enumerate(slots):
            if _is_attachable_god_slot(slot) and is_int(slot.get("owner")) and slot["owner"] == owner_id:
                slot["owner"] = 0
                slot["life"] = 0
                slot["node"] = 0
                if (idx + 1) not in removed_slots:
                    removed_slots.append(idx + 1)
                changed = True

    if player.get("god", 0) != 0:
        player["god"] = 0
        changed = True

    for lk in LUCK_KEYS:
        if lk in player and player[lk] != 0:
            player[lk] = 0
            changed = True

    _sync_challenge_god(root_data, player_idx, 0, clear_stay=True)

    # 成对轮换：把被驱逐神仙的另一半放回远处空闲道路格，防止该对神仙绝种
    if slots is not None:
        plist = players_ref if players_ref is not None else (
            root_data.get("players", []) if isinstance(root_data, dict) else []
        )
        for s1 in removed_slots:
            _respawn_pair_god_if_needed(slots, s1, root_data, plist, origin_node)

    return changed


def update_rich4_god_days(player: dict, player_idx: int, root_data, days: int, god_map: dict = None) -> bool:
    slots = get_rich4_object_slots(root_data)
    if slots is None:
        return False
    ginfo = read_player_god_status(player, player_idx, root_data, god_map or DEFAULT_GOD_SLOT_LABELS)
    if not ginfo["active"] or not ginfo["is_pool"]:
        return False
    s1 = ginfo["slot_1based"]
    if 1 <= s1 <= len(slots) and isinstance(slots[s1 - 1], dict):
        slots[s1 - 1]["life"] = days
        if player.get("god") != s1:
            player["god"] = s1
        return True
    return False


# ---- 背上倒计时炸弹对象池与商店库存联动操作 ----

def inspect_player_bomb(player: dict, player_idx: int, root_data) -> dict:
    slots = get_rich4_object_slots(root_data)
    bomb_val = player.get("bomb", 0)
    owner_id = get_player_owner_id(player, player_idx)

    if slots is not None:
        matched_slots = []
        if is_int(bomb_val) and 1 <= bomb_val <= len(slots):
            slot = slots[bomb_val - 1]
            if isinstance(slot, dict) and is_int(slot.get("type")) and slot["type"] == 18:
                matched_slots.append((bomb_val, slot))
        seen_ids = {s1 for s1, _ in matched_slots}
        for idx, slot in enumerate(slots):
            if (idx + 1) in seen_ids:
                continue
            if (
                isinstance(slot, dict)
                and is_int(slot.get("type"))
                and slot["type"] == 18
                and is_int(slot.get("owner"))
                and slot["owner"] == owner_id
            ):
                matched_slots.append((idx + 1, slot))

        if matched_slots:
            s1, primary = matched_slots[0]
            life = primary.get("life", 0)
            return {
                "active": True,
                "is_pool": True,
                "slot_1based": s1,
                "life": life if is_valid_number(life) else 0,
                "matched_slots": matched_slots,
                "summary": f"剩{life}步(槽#{s1})",
                "detail": (
                    f"检测到背上定时炸弹：player.bomb = {bomb_val} -> "
                    f"modules.objects.slots[{s1 - 1}]（type={primary.get('type')}, 剩余步数 life={life}, owner={primary.get('owner')}）"
                ),
            }
        return {
            "active": False,
            "is_pool": True,
            "slot_1based": 0,
            "life": 0,
            "matched_slots": [],
            "summary": "无",
            "detail": "当前角色背上没有定时炸弹（player.bomb = 0；路面上的未触发炸弹不受影响）。",
        }

    if is_valid_number(bomb_val) and bomb_val > 0:
        return {
            "active": True,
            "is_pool": False,
            "slot_1based": 0,
            "life": int(bomb_val),
            "matched_slots": [],
            "summary": f"值 {bomb_val}",
            "detail": f"检测到角色字段 bomb = {bomb_val}",
        }
    return {
        "active": False,
        "is_pool": False,
        "slot_1based": 0,
        "life": 0,
        "matched_slots": [],
        "summary": "无",
        "detail": "当前角色背上没有定时炸弹。",
    }


def disarm_player_bomb(player: dict, player_idx: int, root_data, sync_stock: bool = True) -> bool:
    info = inspect_player_bomb(player, player_idx, root_data)
    changed = False
    if info["is_pool"]:
        returned_cnt = 0
        for _, slot in info["matched_slots"]:
            slot["node"] = 0
            slot["life"] = 0
            slot["owner"] = 0
            returned_cnt += 1
            changed = True
        if sync_stock and returned_cnt > 0:
            sync_tool_shop_stock(root_data, 3, +returned_cnt)
        if player.get("bomb", 0) != 0:
            player["bomb"] = 0
            changed = True
        _clean_challenge_bomb_maps(root_data, get_player_zero_id(player, player_idx))
        return changed
    if player.get("bomb", 0) != 0:
        player["bomb"] = 0
        changed = True
    return changed


def set_player_bomb_steps(player: dict, player_idx: int, root_data, new_steps: int) -> bool:
    info = inspect_player_bomb(player, player_idx, root_data)
    if not info["active"]:
        return False
    if info["is_pool"]:
        for _, slot in info["matched_slots"]:
            slot["life"] = new_steps
        return True
    player["bomb"] = new_steps
    return True


def mount_player_bomb(player: dict, player_idx: int, root_data, steps: int, sync_stock: bool = True) -> int:
    slots = get_rich4_object_slots(root_data)
    info = inspect_player_bomb(player, player_idx, root_data)
    if info["active"]:
        set_player_bomb_steps(player, player_idx, root_data, steps)
        return info["slot_1based"]

    if slots is not None:
        owner_id = get_player_owner_id(player, player_idx)
        free_slot_idx = None
        for idx, slot in enumerate(slots):
            if (
                isinstance(slot, dict)
                and is_int(slot.get("type"))
                and slot["type"] == 18
                and is_int(slot.get("node", 0)) and slot.get("node", 0) == 0
                and is_int(slot.get("owner", 0)) and slot.get("owner", 0) == 0
                and is_int(slot.get("life", 0)) and slot.get("life", 0) == 0
            ):
                free_slot_idx = idx
                break
        if free_slot_idx is None:
            raise ValueError("对象池 modules.objects.slots 中没有空闲的定时炸弹槽位（type=18 已全部占用）")
        slot = slots[free_slot_idx]
        slot["node"] = 0
        slot["life"] = steps
        slot["owner"] = owner_id
        player["bomb"] = free_slot_idx + 1
        if sync_stock:
            sync_tool_shop_stock(root_data, 3, -1)
        return free_slot_idx + 1

    player["bomb"] = steps
    return 0


# ======================== 深度感知 JSON 角色定位器 ========================

def locate_root_player_line(json_text: str, player_idx: int) -> int:
    n = len(json_text)
    pos = 0
    in_str = False
    esc = False
    depth = 0
    str_start = -1
    root_players_arr_pos = -1

    while pos < n:
        ch = json_text[pos]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
                if depth == 1 and json_text[str_start + 1 : pos] == "players":
                    j = pos + 1
                    while j < n and json_text[j] in " \t\r\n":
                        j += 1
                    if j < n and json_text[j] == ":":
                        j += 1
                        while j < n and json_text[j] in " \t\r\n":
                            j += 1
                        if j < n and json_text[j] == "[":
                            root_players_arr_pos = j + 1
                            break
        else:
            if ch == '"':
                in_str = True
                str_start = pos
            elif ch in "{[":
                depth += 1
            elif ch in "}]":
                depth -= 1
        pos += 1

    if root_players_arr_pos < 0:
        return 1

    pos = root_players_arr_pos
    in_str = False
    esc = False
    arr_depth = 0
    cur_item = -1
    while pos < n:
        ch = json_text[pos]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == "{":
                if arr_depth == 0:
                    cur_item += 1
                    if cur_item == player_idx:
                        return json_text.count("\n", 0, pos) + 1
                arr_depth += 1
            elif ch == "}":
                arr_depth -= 1
            elif ch == "]" and arr_depth == 0:
                break
        pos += 1
    return 1


# ======================== 计数、Diff 与诊断 ========================

def count_cards(player: dict) -> int:
    cards = player.get("cards")
    return len(cards) if isinstance(cards, list) else 0


def count_tools(player: dict, players_ref: list, root_data) -> int:
    tools = player.get("tools")
    if not isinstance(tools, list):
        return 0
    if is_rich4_tool_count_array(player, players_ref, "tools", root_data):
        return sum(x for x in tools[:VALID_TOOL_COUNT] if is_int(x) and x > 0)
    return len(tools)


def compute_json_diff(old, new, path="", limit=400) -> list:
    diffs = []

    def _brief(v):
        s = json.dumps(v, ensure_ascii=False)
        return s if len(s) <= 85 else s[:82] + "..."

    def _walk(a, b, p):
        if len(diffs) >= limit:
            return
        if type(a) is not type(b):
            diffs.append(f"[类型变更] {p or '<root>'}: {_brief(a)}  ->  {_brief(b)}")
            return
        if isinstance(a, dict):
            all_keys = list(a.keys()) + [k for k in b.keys() if k not in a]
            for k in all_keys:
                cp = f"{p}.{k}" if p else str(k)
                if k not in a:
                    diffs.append(f"[新增] {cp}: {_brief(b[k])}")
                elif k not in b:
                    diffs.append(f"[删除] {cp}: {_brief(a[k])}")
                else:
                    _walk(a[k], b[k], cp)
                if len(diffs) >= limit:
                    return
        elif isinstance(a, list):
            if a == b and all(type(x) is type(y) for x, y in zip(a, b)):
                return
            max_len = max(len(a), len(b))
            for i in range(max_len):
                cp = f"{p}[{i}]"
                if i >= len(a):
                    diffs.append(f"[新增项] {cp}: {_brief(b[i])}")
                elif i >= len(b):
                    diffs.append(f"[删除项] {cp}: {_brief(a[i])}")
                else:
                    _walk(a[i], b[i], cp)
                if len(diffs) >= limit:
                    return
        else:
            if a != b:
                diffs.append(f"[修改] {p or '<root>'}: {_brief(a)}  ->  {_brief(b)}")

    _walk(old, new, path)
    if len(diffs) >= limit:
        diffs.append(f"...（差异过多，仅展示前 {limit} 条）")
    return diffs


def build_diagnostic_report(data, players_ref: list, char_map: dict, god_map: dict, card_map: dict) -> str:
    slots = get_rich4_object_slots(data)
    rem = get_rich4_card_pool(data)
    stock = get_rich4_tool_stock(data)
    lines = ["=== 大富翁4重制版 (rich4-renew-app) 存档结构诊断 ==="]
    if isinstance(data, dict):
        board = data.get("board", {})
        game = data.get("game", {})
        lines.append(
            f"地图：{board.get('name', '未知')} (mapId={board.get('mapId')}) | "
            f"已过天数：{game.get('daysElapsed')} | 物价指数：{game.get('priceIndex')}"
        )
    lines.append(f"对象池：{'已识别 modules.objects.slots（共 ' + str(len(slots)) + ' 槽）' if slots else '未检测到'}")
    lines.append(f"全局卡池：{'已识别（共 ' + str(len(rem)) + ' 种，总余 ' + str(sum(rem)) + ' 张）' if rem else '未检测到'}")
    lines.append(f"商店道具池 (1~8)：{stock if stock else '未检测到'}")
    if players_ref:
        lines.append(f"\n玩家概览（共 {len(players_ref)} 位）：")
        for idx, p in enumerate(players_ref):
            if not isinstance(p, dict):
                continue
            name = get_character_display_name(p, idx, char_map)
            god_info = read_player_god_status(p, idx, data, god_map)
            bomb_info = inspect_player_bomb(p, idx, data)
            abn = summarize_abnormal_status(p)
            card_names = [f"{card_map.get(str(c), f'#{c}').split(' ')[0]}({c})" for c in (p.get("cards") or [])]
            lines.append(
                f"  #{idx + 1} {name} | 现金={p.get('cash')} 存款={p.get('bank')} 点券={p.get('points')} "
                f"| 神仙={god_info['summary']} | 运气=({p.get('luckBad')},{p.get('luckMoney')},{p.get('luckFate')}) "
                f"| 炸弹={bomb_info['summary']} | 状态={abn} (facility={p.get('facility', 0)}) "
                f"| 道具总数={count_tools(p, players_ref, data)} | 卡片=[{', '.join(card_names)}]"
            )
    return "\n".join(lines)


def is_descendant(widget, ancestor) -> bool:
    cur = widget
    while cur is not None:
        if cur == ancestor:
            return True
        cur = getattr(cur, "master", None)
    return False


# ======================== 可滚动子页容器 ========================

class ScrollableFrame(ttk.Frame):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.canvas = tk.Canvas(self, highlightthickness=0)
        self.vbar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.inner = ttk.Frame(self.canvas, padding=(6, 6, 10, 12))

        self._win_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win_id, width=e.width))
        self.canvas.configure(yscrollcommand=self.vbar.set)

        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.vbar.pack(side=tk.RIGHT, fill=tk.Y)

    def scroll_units(self, units: int):
        if self.canvas.winfo_exists() and self.canvas.yview() != (0.0, 1.0):
            self.canvas.yview_scroll(units, "units")

    def reset_top(self):
        self.inner.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.canvas.yview_moveto(0)


# ======================== 主应用界面 ========================

class Rich4SaveEditor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.base_title = "大富翁4重制版 (rich4-renew-app) 专用离线存档修改器"
        self.title(self.base_title)
        self.dpi_scale = 1.0
        self._apply_dpi_geometry()

        self.id_maps, self._id_map_warning = load_id_maps()
        self.file_path = None
        self.compression = None
        self.data = None
        self.original_data = None
        self.player_list_candidates = []
        self.selected_candidate_idx = 0
        self.selected_player_idx = 0
        self.active_detail_subtab = 0
        self.sync_card_pool_var = tk.BooleanVar(value=True)
        self.sync_tool_stock_var = tk.BooleanVar(value=True)

        self.detail_notebook = None
        self.scrollable_subtabs = []
        self.detail_header_var = tk.StringVar(value="")
        self.current_stat_entries = {}
        self.current_scalar_bindings = []

        self.visual_dirty = False
        self.json_dirty = False
        self.json_view_stale = False
        self.has_unsaved_changes = False
        self._loading_ui = False
        self._suppress_tab_event = False
        self._suppress_tree_event = False
        self._last_tab = 0

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._build_ui()
        self._bind_shortcuts()

        if self._id_map_warning:
            self.status_var.set(self._id_map_warning)

    def _apply_dpi_geometry(self):
        try:
            self.dpi_scale = max(1.0, self.winfo_fpixels("1i") / 96.0)
        except Exception:
            self.dpi_scale = 1.0
        s = self.dpi_scale
        screen_w = self.winfo_screenwidth()
        screen_h = self.winfo_screenheight()
        win_w = min(int(1280 * s), int(screen_w * 0.92))
        win_h = min(int(780 * s), int(screen_h * 0.88))
        min_w = min(int(960 * s), win_w)
        min_h = min(int(580 * s), win_h)
        self.geometry(f"{win_w}x{win_h}")
        self.minsize(min_w, min_h)

    def _px(self, logical: int) -> int:
        return int(logical * self.dpi_scale)

    def _bind_shortcuts(self):
        for seq in ("<Control-s>", "<Control-S>"):
            self.bind_all(seq, lambda e: (self.save_file(), "break")[1])
        for seq in ("<Control-o>", "<Control-O>"):
            self.bind_all(seq, lambda e: (self.open_file(), "break")[1])
        for seq in ("<Control-f>", "<Control-F>"):
            self.bind_all(seq, self._shortcut_find)

    def _shortcut_find(self, event=None):
        if self.notebook.index(self.notebook.select()) == 1:
            self.search_entry.focus_set()
            self.search_entry.selection_range(0, tk.END)
            return "break"
        return None

    def _format_label(self, compression) -> str:
        if compression == "gzip":
            return "Gzip 压缩 JSON"
        if compression == "zlib":
            return "Zlib 压缩 JSON"
        return "纯文本 UTF-8 JSON"

    def _refresh_path_banner(self):
        if not self.file_path:
            return
        board_name = self.data.get("board", {}).get("name", "") if isinstance(self.data, dict) else ""
        pool_tag = "Rich4 完整规则联动" if get_rich4_object_slots(self.data) else "通用模式"
        extra = f" | 地图: {board_name}" if board_name else ""
        self.path_var.set(f"{self.file_path}  [{self._format_label(self.compression)} | {pool_tag}{extra}]")

    def _update_title(self):
        suffix = ""
        if self.file_path:
            mark = " *" if self.has_unsaved_changes else ""
            suffix = f" - {os.path.basename(self.file_path)}{mark}"
        elif self.has_unsaved_changes:
            suffix = " - 未命名 *"
        self.title(self.base_title + suffix)

    def _set_var_silently(self, var: tk.StringVar, value: str):
        prev = self._loading_ui
        self._loading_ui = True
        try:
            var.set(value)
        finally:
            self._loading_ui = prev

    def _mark_visual_dirty(self):
        if not self._loading_ui and self.data is not None:
            self.visual_dirty = True
            self.has_unsaved_changes = True
            self._update_title()

    def _mark_data_mutated(self):
        self.json_view_stale = True
        self.has_unsaved_changes = True
        self._update_title()

    def _current_players_ref(self):
        if not self.player_list_candidates:
            return None
        return self.player_list_candidates[self.selected_candidate_idx][1]

    def _current_player(self):
        players = self._current_players_ref()
        if not players or not (0 <= self.selected_player_idx < len(players)):
            return None
        p = players[self.selected_player_idx]
        return p if isinstance(p, dict) else None

    def _commit_visual_if_dirty(self, error_title="数值格式有误") -> bool:
        if not self.visual_dirty:
            return True
        try:
            self.apply_current_player_entries()
            self._refresh_tree_row(self.selected_player_idx)
            self._refresh_detail_header()
            return True
        except ValueError as e:
            messagebox.showwarning(error_title, f"{e}\n\n请先修正后再继续操作。")
            return False

    # ======================== 主布局 ========================

    def _build_ui(self):
        style = ttk.Style(self)
        style.configure("Treeview", rowheight=max(22, self._px(24)))

        toolbar = ttk.Frame(self, padding=(10, 8))
        toolbar.pack(fill=tk.X)

        ttk.Button(toolbar, text="打开存档 (Ctrl+O)", command=self.open_file).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="保存修改 (Ctrl+S)", command=self.save_file).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="另存为...", command=self.save_file_as).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Button(toolbar, text="查看修改对比 (Diff)", command=self.show_diff_dialog).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="存档结构诊断", command=self.show_diagnostic_dialog).pack(side=tk.LEFT)

        path_bar = ttk.Frame(self, padding=(10, 0, 10, 6))
        path_bar.pack(fill=tk.X)
        self.path_var = tk.StringVar(value="未加载存档（Windows 存档通常在 Rich4.exe 同级的 save 文件夹内）")
        ttk.Label(path_bar, textvariable=self.path_var, foreground="#555555").pack(side=tk.LEFT, fill=tk.X, expand=True)

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True, padx=10, pady=(0, 8))
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)

        self.visual_tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.visual_tab, text=" 可视化精细修改 ")
        self._build_visual_tab()

        self.json_tab = ttk.Frame(self.notebook, padding=8)
        self.notebook.add(self.json_tab, text=" 完整 JSON 源码编辑 ")
        self._build_json_tab()

        self.status_var = tk.StringVar(value="就绪")
        status_bar = ttk.Label(self, textvariable=self.status_var, relief=tk.SUNKEN, anchor=tk.W, padding=(8, 3))
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

    def _build_visual_tab(self):
        self.paned = ttk.PanedWindow(self.visual_tab, orient=tk.HORIZONTAL)
        self.paned.pack(fill=tk.BOTH, expand=True)

        left_frame = ttk.LabelFrame(self.paned, text=" 角色列表（点击切换编辑） ", padding=6)
        self.paned.add(left_frame, weight=2)

        tree_wrap = ttk.Frame(left_frame)
        tree_wrap.pack(fill=tk.BOTH, expand=True)
        tree_wrap.rowconfigure(0, weight=1)
        tree_wrap.columnconfigure(0, weight=1)

        self.player_tree = ttk.Treeview(
            tree_wrap,
            columns=("idx", "name", "cash", "bank", "god", "bomb", "status", "bag"),
            show="headings",
            selectmode="browse",
        )
        self.player_tree.heading("idx", text="#")
        self.player_tree.heading("name", text="角色名字")
        self.player_tree.heading("cash", text="现金")
        self.player_tree.heading("bank", text="存款")
        self.player_tree.heading("god", text="神仙")
        self.player_tree.heading("bomb", text="炸弹")
        self.player_tree.heading("status", text="状态")
        self.player_tree.heading("bag", text="卡/道")

        self.player_tree.column("idx", width=self._px(28), minwidth=self._px(24), anchor=tk.CENTER, stretch=False)
        self.player_tree.column("name", width=self._px(118), minwidth=self._px(82), anchor=tk.W)
        self.player_tree.column("cash", width=self._px(68), minwidth=self._px(52), anchor=tk.E)
        self.player_tree.column("bank", width=self._px(72), minwidth=self._px(54), anchor=tk.E)
        self.player_tree.column("god", width=self._px(92), minwidth=self._px(60), anchor=tk.W)
        self.player_tree.column("bomb", width=self._px(76), minwidth=self._px(52), anchor=tk.CENTER)
        self.player_tree.column("status", width=self._px(74), minwidth=self._px(52), anchor=tk.CENTER)
        self.player_tree.column("bag", width=self._px(46), minwidth=self._px(40), anchor=tk.CENTER)

        tree_scroll = ttk.Scrollbar(tree_wrap, orient=tk.VERTICAL, command=self.player_tree.yview)
        self.player_tree.configure(yscrollcommand=tree_scroll.set)
        self.player_tree.grid(row=0, column=0, sticky="nsew")
        tree_scroll.grid(row=0, column=1, sticky="ns")
        self.player_tree.bind("<<TreeviewSelect>>", self._on_player_selected)

        self.right_host = ttk.Frame(self.paned, padding=(6, 0, 0, 0))
        self.paned.add(self.right_host, weight=4)

        ttk.Label(
            self.right_host,
            text="请点击左上角「打开存档」加载 slot-1.json / slot-2.json 等大富翁4重制版存档。",
            foreground="#666666",
        ).pack(anchor=tk.W, pady=24, padx=10)

        self.bind_all("<MouseWheel>", self._on_mousewheel)

    def _on_mousewheel(self, event):
        if self.notebook.index(self.notebook.select()) != 0:
            return
        if not isinstance(event.widget, tk.Misc):
            return
        try:
            cls = event.widget.winfo_class()
        except Exception:
            return
        if cls in ("Listbox", "Treeview", "Text", "TCombobox"):
            return
        if not event.delta:
            return
        units = int(-event.delta / 120) if abs(event.delta) >= 120 else (-1 if event.delta > 0 else 1)
        for sf in self.scrollable_subtabs:
            if sf.winfo_exists() and is_descendant(event.widget, sf):
                sf.scroll_units(units)
                return

    def _build_json_tab(self):
        top_bar = ttk.Frame(self.json_tab)
        top_bar.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(top_bar, text="查找关键词 (Ctrl+F):").pack(side=tk.LEFT)
        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(top_bar, textvariable=self.search_var, width=25)
        self.search_entry.pack(side=tk.LEFT, padx=6)
        self.search_entry.bind("<Return>", lambda e: self.search_json())
        ttk.Button(top_bar, text="查找下一个", command=self.search_json).pack(side=tk.LEFT, padx=(0, 10))
        ttk.Button(top_bar, text="格式化 JSON", command=self.format_json_text).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(top_bar, text="校验并同步到可视化面板", command=self.sync_json_to_data).pack(side=tk.LEFT)

        editor_frame = ttk.Frame(self.json_tab)
        editor_frame.pack(fill=tk.BOTH, expand=True)
        editor_frame.rowconfigure(0, weight=1)
        editor_frame.columnconfigure(0, weight=1)

        self.json_text = tk.Text(editor_frame, wrap=tk.NONE, font=("Consolas", 10), undo=True)
        v_scroll = ttk.Scrollbar(editor_frame, orient=tk.VERTICAL, command=self.json_text.yview)
        h_scroll = ttk.Scrollbar(editor_frame, orient=tk.HORIZONTAL, command=self.json_text.xview)
        self.json_text.configure(yscrollcommand=v_scroll.set, xscrollcommand=h_scroll.set)

        self.json_text.grid(row=0, column=0, sticky="nsew")
        v_scroll.grid(row=0, column=1, sticky="ns")
        h_scroll.grid(row=1, column=0, sticky="ew")

        self.json_text.tag_config("search", background="#fde047", foreground="#000000")
        self.json_text.bind("<<Modified>>", self._on_json_modified)
        for seq in ("<Control-a>", "<Control-A>"):
            self.json_text.bind(seq, self._select_all_json)

    def _select_all_json(self, event=None):
        self.json_text.tag_add("sel", "1.0", "end-1c")
        self.json_text.mark_set(tk.INSERT, "1.0")
        return "break"

    def _on_json_modified(self, event=None):
        if self.json_text.edit_modified():
            self.json_text.edit_modified(False)
            if not self._loading_ui:
                has_text = bool(self.json_text.get("1.0", tk.END).strip())
                if self.data is None and not has_text:
                    self.json_dirty = False
                    self.has_unsaved_changes = False
                    self._update_title()
                elif self.data is not None or has_text:
                    self.json_dirty = True
                    self.has_unsaved_changes = True
                    self._update_title()

    def _confirm_discard_unsaved(self) -> bool:
        if not self.has_unsaved_changes:
            return True
        return messagebox.askyesno("未保存的修改", "当前内容有尚未保存的修改，确定放弃这些修改吗？")

    def _on_close(self):
        if self._confirm_discard_unsaved():
            self.destroy()

    # ======================== 打开存档 ========================

    def open_file(self):
        if not self._confirm_discard_unsaved():
            return

        app_dir = get_app_dir()
        save_dir = os.path.join(app_dir, "save")
        init_dir = save_dir if os.path.isdir(save_dir) else app_dir
        path = filedialog.askopenfilename(
            title="选择大富翁4重制版存档",
            initialdir=init_dir,
            filetypes=[("JSON / 存档文件", "*.json *.sav *.gz *.txt"), ("所有文件", "*.*")],
        )
        if not path:
            return

        try:
            file_size = os.path.getsize(path)
            if file_size > MAX_SAVE_FILE_BYTES:
                messagebox.showerror("文件过大", f"文件大小为 {file_size / (1024 * 1024):.1f} MB，超出 50 MB 上限。")
                return
            with open(path, "rb") as f:
                raw = f.read()
        except Exception as e:
            messagebox.showerror("读取失败", f"无法读取文件：\n{e}")
            return

        try:
            content, compression = decode_save_bytes(raw)
            parsed = json.loads(content)
        except (UnicodeDecodeError, gzip.BadGzipFile, zlib.error, EOFError):
            head_hex = " ".join(f"{b:02X}" for b in raw[:16])
            messagebox.showerror("格式无法识别", f"非 UTF-8 JSON 或 Gzip/Zlib 压缩 JSON。\n前 16 字节：{head_hex}")
            return
        except json.JSONDecodeError as e:
            messagebox.showerror("JSON 解析失败", f"第 {e.lineno} 行，第 {e.colno} 列：\n{e.msg}")
            return
        except Exception as e:
            messagebox.showerror("解析失败", f"解析文件时发生错误：\n{e}")
            return

        if not isinstance(parsed, (dict, list)):
            messagebox.showerror("非有效存档", "JSON 顶层结构必须是对象（{}）或数组（[]）。")
            return

        self.id_maps, map_warn = load_id_maps()
        self.file_path = path
        self.compression = compression
        self.data = parsed
        self.original_data = copy.deepcopy(parsed)
        self.selected_candidate_idx = 0
        self.selected_player_idx = 0
        self.active_detail_subtab = 0

        self._refresh_path_banner()
        self.visual_dirty = False
        self.json_dirty = False
        self.json_view_stale = False
        self.has_unsaved_changes = False

        self.render_visual_panel(reset_subtab=True)
        self.render_json_panel(preserve_view=False, reset_undo=True)
        self._update_title()

        if has_non_finite_number(parsed):
            messagebox.showwarning("数据异常提醒", "存档内检测到 NaN/Infinity 数值，请在保存前于 JSON 源码页修正。")
        pool_tag = "Rich4 完整规则联动" if get_rich4_object_slots(parsed) else "通用模式"
        if map_warn:
            self.status_var.set(f"已加载：{os.path.basename(path)} | 注意：{map_warn}")
        else:
            self.status_var.set(f"已加载：{os.path.basename(path)}（{pool_tag}）")

    # ======================== 左侧总览与右侧子页渲染 ========================

    def render_visual_panel(self, reset_subtab=False):
        self.player_list_candidates = find_all_player_lists(self.data) if self.data is not None else []
        if self.selected_candidate_idx >= len(self.player_list_candidates):
            self.selected_candidate_idx = 0
        self._populate_player_tree()
        self._render_player_detail(reset_subtab=reset_subtab)

    def _populate_player_tree(self):
        self._suppress_tree_event = True
        try:
            for iid in self.player_tree.get_children():
                self.player_tree.delete(iid)
            players = self._current_players_ref()
            if not players:
                return
            for idx, player in enumerate(players):
                if isinstance(player, dict):
                    self.player_tree.insert("", tk.END, iid=str(idx), values=self._build_tree_row_values(idx, player, players))
            children = self.player_tree.get_children()
            if not children:
                return
            target_iid = str(self.selected_player_idx)
            if not self.player_tree.exists(target_iid):
                target_iid = children[0]
                self.selected_player_idx = int(target_iid)
            self.player_tree.selection_set(target_iid)
            self.player_tree.focus(target_iid)
        finally:
            self._suppress_tree_event = False

    def _build_tree_row_values(self, idx: int, player: dict, players_ref: list):
        name = get_character_display_name(player, idx, self.id_maps["characters"])
        cash_key = find_numeric_key(player, FIELD_ALIASES["cash"])
        bank_key = find_numeric_key(player, FIELD_ALIASES["deposit"])
        cash_str = f"{player[cash_key]:,}" if cash_key is not None else "-"
        bank_str = f"{player[bank_key]:,}" if bank_key is not None else "-"
        god_str = read_player_god_status(player, idx, self.data, self.id_maps["gods"])["summary"]
        bomb_str = inspect_player_bomb(player, idx, self.data)["summary"]
        abn_str = summarize_abnormal_status(player)
        bag_str = f"{count_cards(player)}/{count_tools(player, players_ref, self.data)}"
        return (f"#{idx + 1}", name, cash_str, bank_str, god_str, bomb_str, abn_str, bag_str)

    def _refresh_tree_row(self, idx: int):
        players = self._current_players_ref()
        if not players or not (0 <= idx < len(players)):
            return
        iid = str(idx)
        if self.player_tree.exists(iid) and isinstance(players[idx], dict):
            self.player_tree.item(iid, values=self._build_tree_row_values(idx, players[idx], players))

    def _refresh_all_tree_rows(self):
        players = self._current_players_ref()
        if not players:
            return
        for idx, p in enumerate(players):
            iid = str(idx)
            if self.player_tree.exists(iid) and isinstance(p, dict):
                self.player_tree.item(iid, values=self._build_tree_row_values(idx, p, players))

    def _refresh_detail_header(self):
        player = self._current_player()
        if player is not None:
            disp_name = get_character_display_name(player, self.selected_player_idx, self.id_maps["characters"])
            self.detail_header_var.set(f"正在编辑：#{self.selected_player_idx + 1}  {disp_name}")

    def _on_player_selected(self, event=None):
        if self._suppress_tree_event:
            return
        sel = self.player_tree.selection()
        if not sel:
            return
        new_idx = int(sel[0])
        if new_idx == self.selected_player_idx:
            return
        if not self._commit_visual_if_dirty():
            self._suppress_tree_event = True
            try:
                prev_iid = str(self.selected_player_idx)
                if self.player_tree.exists(prev_iid):
                    self.player_tree.selection_set(prev_iid)
                    self.player_tree.focus(prev_iid)
            finally:
                self._suppress_tree_event = False
            return
        self.selected_player_idx = new_idx
        self._render_player_detail(reset_subtab=False)

    def _on_detail_subtab_changed(self, event=None):
        if self.detail_notebook is not None and self.detail_notebook.winfo_exists():
            try:
                self.active_detail_subtab = self.detail_notebook.index(self.detail_notebook.select())
            except Exception:
                pass

    def _render_player_detail(self, reset_subtab=False):
        if not reset_subtab and self.detail_notebook is not None and self.detail_notebook.winfo_exists():
            try:
                self.active_detail_subtab = self.detail_notebook.index(self.detail_notebook.select())
            except Exception:
                pass
        elif reset_subtab:
            self.active_detail_subtab = 0

        prev = self._loading_ui
        self._loading_ui = True
        try:
            for w in self.right_host.winfo_children():
                w.destroy()
            self.detail_notebook = None
            self.scrollable_subtabs.clear()
            self.current_stat_entries.clear()
            self.current_scalar_bindings.clear()

            players = self._current_players_ref()
            player = self._current_player()
            if player is None or players is None:
                ttk.Label(
                    self.right_host,
                    text="未在存档中识别到玩家数组，请切换到「完整 JSON 源码编辑」直接修改。",
                    foreground="#b45309",
                ).pack(anchor=tk.W, pady=24, padx=10)
                return

            idx = self.selected_player_idx
            disp_name = get_character_display_name(player, idx, self.id_maps["characters"])
            self.detail_header_var.set(f"正在编辑：#{idx + 1}  {disp_name}")

            header = ttk.Frame(self.right_host)
            header.pack(fill=tk.X, pady=(0, 6))
            ttk.Label(header, textvariable=self.detail_header_var, font=("Microsoft YaHei UI", 12, "bold")).pack(side=tk.LEFT)
            ttk.Button(
                header,
                text="在 JSON 源码中定位此角色",
                command=lambda p_idx=idx: self._locate_player_in_json(p_idx),
            ).pack(side=tk.RIGHT)

            self.detail_notebook = ttk.Notebook(self.right_host)
            self.detail_notebook.pack(fill=tk.BOTH, expand=True)

            tab_stats = ScrollableFrame(self.detail_notebook)
            tab_cards = ScrollableFrame(self.detail_notebook)
            tab_tools = ScrollableFrame(self.detail_notebook)
            tab_god = ScrollableFrame(self.detail_notebook)
            tab_bomb = ScrollableFrame(self.detail_notebook)
            self.scrollable_subtabs = [tab_stats, tab_cards, tab_tools, tab_god, tab_bomb]

            bomb_info = inspect_player_bomb(player, idx, self.data)
            abn = summarize_abnormal_status(player)
            badges = []
            if bomb_info["active"]:
                badges.append(f"炸弹:{bomb_info['life']}步")
            if abn != "正常":
                badges.append(abn)
            bomb_tab_title = f" 5.炸弹/载具/状态 [{'|'.join(badges)}] " if badges else " 5.炸弹/载具/状态 "

            self.detail_notebook.add(tab_stats, text=" 1.基础与资金 ")
            self.detail_notebook.add(tab_cards, text=f" 2.卡片 ({count_cards(player)}/{MAX_CARDS_IN_HAND}) ")
            self.detail_notebook.add(tab_tools, text=f" 3.道具 ({count_tools(player, players, self.data)}) ")
            self.detail_notebook.add(tab_god, text=" 4.附身神仙 ")
            self.detail_notebook.add(tab_bomb, text=bomb_tab_title)

            self._build_stats_subtab(tab_stats.inner, player)
            self._build_cards_subtab(tab_cards.inner, player)
            self._build_tools_subtab(tab_tools.inner, player, players)
            self._build_god_subtab(tab_god.inner, player, players, idx)
            self._build_bomb_and_status_subtab(tab_bomb.inner, player, players, idx, bomb_info)

            for sf in self.scrollable_subtabs:
                sf.reset_top()

            self.detail_notebook.select(min(max(0, self.active_detail_subtab), 4))
            self.detail_notebook.bind("<<NotebookTabChanged>>", self._on_detail_subtab_changed)
        finally:
            self._loading_ui = prev

    # ---------- 子页 1：基础与资金 ----------

    def _build_stats_subtab(self, parent, player: dict):
        money_box = ttk.LabelFrame(parent, text=" 现金、银行存款、点券 (0~65535) 与贷款 ", padding=10)
        money_box.pack(fill=tk.X, pady=(0, 8))

        grid = ttk.Frame(money_box)
        grid.pack(fill=tk.X)
        pos = 0
        for label_text, group in [("现金", "cash"), ("银行存款", "deposit"), ("点券", "points"), ("贷款", "loan")]:
            real_key = find_numeric_key(player, FIELD_ALIASES[group])
            if real_key is not None:
                r, c = divmod(pos, 2)
                ttk.Label(grid, text=f"{label_text} ({real_key}):").grid(row=r, column=c * 2, sticky=tk.W, padx=(0, 6), pady=4)
                var = tk.StringVar(value=str(player[real_key]))
                var.trace_add("write", lambda *_: self._mark_visual_dirty())
                ttk.Entry(grid, textvariable=var, width=20).grid(row=r, column=c * 2 + 1, sticky=tk.W, padx=(0, 18), pady=4)
                self.current_stat_entries[group] = (real_key, var, type(player[real_key]))
                pos += 1

        btn_row1 = ttk.Frame(money_box)
        btn_row1.pack(fill=tk.X, pady=(8, 4))
        if "cash" in self.current_stat_entries:
            ttk.Button(btn_row1, text="现金 +10万", command=lambda: self._quick_add_stat("cash", 100000)).pack(side=tk.LEFT, padx=(0, 6))
            ttk.Button(btn_row1, text="现金 +100万", command=lambda: self._quick_add_stat("cash", 1000000)).pack(side=tk.LEFT, padx=(0, 6))
        if "deposit" in self.current_stat_entries:
            ttk.Button(btn_row1, text="存款 +100万", command=lambda: self._quick_add_stat("deposit", 1000000)).pack(side=tk.LEFT, padx=(0, 6))
            ttk.Button(btn_row1, text="存款 +1000万", command=lambda: self._quick_add_stat("deposit", 10000000)).pack(side=tk.LEFT, padx=(0, 6))

        btn_row2 = ttk.Frame(money_box)
        btn_row2.pack(fill=tk.X)
        if "points" in self.current_stat_entries:
            ttk.Button(btn_row2, text="点券 +999", command=lambda: self._quick_add_stat("points", 999)).pack(side=tk.LEFT, padx=(0, 6))
            ttk.Button(btn_row2, text="点券设为 9999", command=lambda: self._quick_set_stat("points", 9999)).pack(side=tk.LEFT, padx=(0, 6))
            ttk.Button(btn_row2, text="点券拉满 60000", command=lambda: self._quick_set_stat("points", 60000)).pack(side=tk.LEFT, padx=(0, 6))
        if "loan" in self.current_stat_entries:
            ttk.Button(btn_row2, text="清零贷款", command=lambda: self._quick_set_stat("loan", 0)).pack(side=tk.LEFT, padx=(0, 6))

        board_fields = []
        for k, v in player.items():
            if isinstance(k, str) and not isinstance(v, (list, dict)):
                hint = BOARD_CONTROL_HINTS.get(norm_key(k))
                if hint:
                    board_fields.append((k, hint, v))

        if board_fields:
            ctrl_box = ttk.LabelFrame(parent, text=" 棋盘位置与控制参数 ", padding=10)
            ctrl_box.pack(fill=tk.X, pady=(0, 8))
            cgrid = ttk.Frame(ctrl_box)
            cgrid.pack(fill=tk.X)
            for idx_f, (real_key, hint, orig_val) in enumerate(board_fields):
                r, c = divmod(idx_f, 2)
                ttk.Label(cgrid, text=f"{hint} ({real_key}):").grid(row=r, column=c * 2, sticky=tk.W, padx=(0, 6), pady=3)
                var = tk.StringVar(value="null" if orig_val is None else str(orig_val))
                var.trace_add("write", lambda *_: self._mark_visual_dirty())
                ttk.Entry(cgrid, textvariable=var, width=15).grid(row=r, column=c * 2 + 1, sticky=tk.W, padx=(0, 16), pady=3)
                self.current_scalar_bindings.append([player, real_key, var, orig_val, f"{hint} ({real_key})"])

    def _quick_add_stat(self, group: str, delta):
        real_key, var, num_type = self.current_stat_entries[group]
        try:
            current = parse_number(var.get(), num_type)
            updated = current + delta
            if group == "points":
                updated = max(0, min(MAX_POINTS_UINT16, int(updated)))
            elif abs(updated) > JS_MAX_SAFE_INTEGER:
                raise ValueError(f"相加后超出安全上限（±{JS_MAX_SAFE_INTEGER}）")
        except ValueError as e:
            messagebox.showwarning("数值错误", f"字段 {real_key} 无效：{e}")
            return
        self._set_var_silently(var, str(updated))
        player = self._current_player()
        if player is not None:
            player[real_key] = updated
            self._mark_data_mutated()
            self._refresh_tree_row(self.selected_player_idx)

    def _quick_set_stat(self, group: str, value):
        real_key, var, _ = self.current_stat_entries[group]
        self._set_var_silently(var, str(value))
        player = self._current_player()
        if player is not None:
            player[real_key] = value
            self._mark_data_mutated()
            self._refresh_tree_row(self.selected_player_idx)

    # ---------- 子页 2：卡片管理 ----------

    def _build_cards_subtab(self, parent, player: dict):
        card_map = self.id_maps["cards"]
        has_pool = get_rich4_card_pool(self.data) is not None

        box = ttk.LabelFrame(parent, text=f" 当前持有卡片（手牌上限 {MAX_CARDS_IN_HAND} 张，字段：cards） ", padding=10)
        box.pack(fill=tk.X, pady=(0, 8))

        lb_wrap = ttk.Frame(box)
        lb_wrap.pack(fill=tk.X, pady=(0, 6))
        listbox = tk.Listbox(lb_wrap, height=8, exportselection=False)
        sc = ttk.Scrollbar(lb_wrap, orient=tk.VERTICAL, command=listbox.yview)
        listbox.configure(yscrollcommand=sc.set)
        listbox.pack(side=tk.LEFT, fill=tk.X, expand=True)
        sc.pack(side=tk.RIGHT, fill=tk.Y)

        def _reload_cards():
            listbox.delete(0, tk.END)
            cards = player.get("cards")
            if not isinstance(cards, list) or not cards:
                listbox.insert(tk.END, "（当前无持有卡片）")
                return
            rem = get_rich4_card_pool(self.data)
            for i, cid in enumerate(cards):
                label = card_map.get(str(cid), f"卡片 #{cid}")
                pool_hint = f" | 卡池余 {rem[cid - 1]}" if (rem and is_int(cid) and 1 <= cid <= len(rem)) else ""
                listbox.insert(tk.END, f"[{i + 1}] {label}  [ID:{cid}{pool_hint}]")

        _reload_cards()

        def _refresh_after_card_edit():
            self._mark_data_mutated()
            self._refresh_tree_row(self.selected_player_idx)
            if self.detail_notebook and self.detail_notebook.winfo_exists():
                self.detail_notebook.tab(1, text=f" 2.卡片 ({count_cards(player)}/{MAX_CARDS_IN_HAND}) ")
            _reload_cards()

        def _dup_selected():
            sel = listbox.curselection()
            cards = player.get("cards")
            if not sel or not isinstance(cards, list) or sel[0] >= len(cards):
                messagebox.showinfo("提示", "请先选中一张卡片。")
                return
            if len(cards) >= MAX_CARDS_IN_HAND:
                if not messagebox.askyesno("手牌已满", f"当前已有 {len(cards)} 张卡（游戏上限 {MAX_CARDS_IN_HAND} 张），仍要继续追加吗？"):
                    return
            cid = cards[sel[0]]
            cards.append(cid)
            if self.sync_card_pool_var.get():
                sync_card_pool_remaining(self.data, cid, -1)
            _refresh_after_card_edit()

        def _del_selected():
            sel = listbox.curselection()
            cards = player.get("cards")
            if not sel or not isinstance(cards, list) or sel[0] >= len(cards):
                messagebox.showinfo("提示", "请先选中要删除的卡片。")
                return
            removed_cid = cards.pop(sel[0])
            if self.sync_card_pool_var.get():
                sync_card_pool_remaining(self.data, removed_cid, +1)
            _refresh_after_card_edit()

        def _clear_cards():
            cards = player.get("cards")
            if not isinstance(cards, list) or not cards:
                return
            if not messagebox.askyesno("确认清空", "确定清空该角色手里的全部卡片吗？"):
                return
            if self.sync_card_pool_var.get():
                for cid in cards:
                    sync_card_pool_remaining(self.data, cid, +1)
            cards.clear()
            _refresh_after_card_edit()

        ops = ttk.Frame(box)
        ops.pack(fill=tk.X)
        ttk.Button(ops, text="复制选中 +1", command=_dup_selected).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(ops, text="删除选中", command=_del_selected).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(ops, text="清空全部卡片", command=_clear_cards).pack(side=tk.LEFT)

        add_box = ttk.LabelFrame(parent, text=" 按分类添加卡片（全 30 种精确内置） ", padding=10)
        add_box.pack(fill=tk.X, pady=(0, 8))

        def _choices_for_cat(cat_name: str):
            ids = CARD_CATEGORY_IDS.get(cat_name, list(range(1, 31)))
            return [f"{card_map.get(str(i), f'卡片 #{i}')} [{i}]" for i in ids]

        cat_names = list(CARD_CATEGORY_IDS.keys())
        cat_var = tk.StringVar(value=cat_names[0])
        cid_var = tk.StringVar(value=_choices_for_cat(cat_names[0])[2])

        r1 = ttk.Frame(add_box)
        r1.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(r1, text="分类:").pack(side=tk.LEFT, padx=(0, 4))
        cat_combo = ttk.Combobox(r1, textvariable=cat_var, values=cat_names, state="readonly", width=13)
        cat_combo.pack(side=tk.LEFT, padx=(0, 8))
        ttk.Label(r1, text="卡片:").pack(side=tk.LEFT, padx=(0, 4))
        card_combo = ttk.Combobox(r1, textvariable=cid_var, values=_choices_for_cat(cat_names[0]), width=26)
        card_combo.pack(side=tk.LEFT)

        def _on_cat_change(event=None):
            vals = _choices_for_cat(cat_var.get())
            card_combo["values"] = vals
            if vals:
                cid_var.set(vals[0])

        cat_combo.bind("<<ComboboxSelected>>", _on_cat_change)

        r2 = ttk.Frame(add_box)
        r2.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(r2, text="数量:").pack(side=tk.LEFT, padx=(0, 4))
        qty_var = tk.StringVar(value="1")
        ttk.Entry(r2, textvariable=qty_var, width=5).pack(side=tk.LEFT, padx=(0, 8))

        def _add_card():
            raw = cid_var.get().strip()
            m = re.search(r"\[(\d+)\]\s*$", raw)
            if m:
                cid = int(m.group(1))
            elif INT_RE.match(raw):
                cid = int(raw)
            else:
                rev = {}
                for k, v in card_map.items():
                    if INT_RE.match(k):
                        rev[v] = int(k)
                        rev[v.split(" ")[0]] = int(k)
                if raw in rev:
                    cid = rev[raw]
                else:
                    messagebox.showwarning("编号无效", "请选择卡片，或输入 1~30 编号 / 准确中文卡名（如 购地卡、黑卡）。")
                    return
            if cid < 1 or cid > 30:
                if not messagebox.askyesno("编号超限", f"编号 {cid} 超出 1~30 范围，仍要写入吗？"):
                    return
            try:
                qty = int(qty_var.get().strip())
                if qty < 1 or qty > MAX_CARDS_IN_HAND:
                    raise ValueError(f"单次添加数量需在 1~{MAX_CARDS_IN_HAND} 之间")
            except ValueError as e:
                messagebox.showwarning("数量无效", str(e))
                return

            if not isinstance(player.get("cards"), list):
                player["cards"] = []
            if len(player["cards"]) + qty > MAX_CARDS_IN_HAND:
                if not messagebox.askyesno(
                    "超出 15 张手牌上限",
                    f"添加后手牌将达到 {len(player['cards']) + qty} 张（游戏上限 {MAX_CARDS_IN_HAND} 张），确定继续吗？",
                ):
                    return

            for _ in range(qty):
                player["cards"].append(cid)
            if self.sync_card_pool_var.get():
                sync_card_pool_remaining(self.data, cid, -qty)
            _refresh_after_card_edit()
            self.status_var.set(f"已添加卡片 {card_map.get(str(cid), f'#{cid}')} (ID={cid}) ×{qty}")

        ttk.Button(r2, text="添加到手牌", command=_add_card).pack(side=tk.LEFT)

        if has_pool:
            ttk.Checkbutton(
                add_box,
                text="增删卡片时同步更新全局卡池剩余数 (modules.cards.remaining，推荐保持勾选)",
                variable=self.sync_card_pool_var,
            ).pack(anchor=tk.W)

    # ---------- 子页 3：道具管理 ----------

    def _build_tools_subtab(self, parent, player: dict, players_ref: list):
        tool_map = self.id_maps["tools"]
        tools = player.get("tools")
        is_fixed = is_rich4_tool_count_array(player, players_ref, "tools", self.data)
        has_stock = get_rich4_tool_stock(self.data) is not None

        if not isinstance(tools, list) or not is_fixed:
            ttk.Label(
                parent,
                text="该角色未检测到标准 15 槽 tools 数量数组，请切换到「完整 JSON 源码编辑」修改。",
                foreground="#b45309",
            ).pack(anchor=tk.W, pady=12)
            return

        box = ttk.LabelFrame(parent, text=f" 道具栏数量管理（13 种道具，单种上限 {MAX_HELD_PER_TOOL}，tools[13..14] 为保留空槽） ", padding=10)
        box.pack(fill=tk.X, pady=(0, 8))

        twrap = ttk.Frame(box)
        twrap.pack(fill=tk.X, pady=(0, 8))
        twrap.rowconfigure(0, weight=1)
        twrap.columnconfigure(0, weight=1)

        tree = ttk.Treeview(twrap, columns=("slot", "name", "qty", "stock"), show="headings", selectmode="browse", height=13)
        tree.heading("slot", text="槽位")
        tree.heading("name", text="道具名称 / 价格 / 来源")
        tree.heading("qty", text="持有数")
        tree.heading("stock", text="商店供应池")
        tree.column("slot", width=self._px(70), anchor=tk.CENTER, stretch=False)
        tree.column("name", width=self._px(250), anchor=tk.W)
        tree.column("qty", width=self._px(76), anchor=tk.CENTER)
        tree.column("stock", width=self._px(84), anchor=tk.CENTER)

        sc = ttk.Scrollbar(twrap, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sc.set)
        tree.grid(row=0, column=0, sticky="nsew")
        sc.grid(row=0, column=1, sticky="ns")

        def _reload_tools(keep_slot=None):
            for iid in tree.get_children():
                tree.delete(iid)
            stock_arr = get_rich4_tool_stock(self.data)
            for idx_t in range(min(VALID_TOOL_COUNT, len(tools))):
                qty = tools[idx_t]
                label = tool_map.get(str(idx_t), f"道具 #{idx_t + 1}")
                mark = f"{qty}  (持有)" if qty > 0 else "0"
                if idx_t < 8:
                    st_str = f"余 {stock_arr[idx_t]}" if stock_arr else "-"
                else:
                    st_str = "不限量"
                tree.insert("", tk.END, iid=str(idx_t), values=(f"tools[{idx_t}]", label, mark, st_str))
            if keep_slot is not None and tree.exists(str(keep_slot)):
                tree.selection_set(str(keep_slot))
                tree.focus(str(keep_slot))
                tree.see(str(keep_slot))

        _reload_tools(0)

        def _after_tool_change(slot_idx=None):
            self._mark_data_mutated()
            self._refresh_tree_row(self.selected_player_idx)
            if self.detail_notebook and self.detail_notebook.winfo_exists():
                self.detail_notebook.tab(2, text=f" 3.道具 ({count_tools(player, players_ref, self.data)}) ")
            _reload_tools(slot_idx)

        def _apply_slot_qty(slot_idx: int, new_qty: int):
            old_qty = int(tools[slot_idx])
            clamped = max(0, min(MAX_HELD_PER_TOOL, new_qty))
            actual_delta = clamped - old_qty
            if actual_delta == 0:
                return
            tools[slot_idx] = clamped
            if self.sync_tool_stock_var.get() and slot_idx < 8:
                sync_tool_shop_stock(self.data, slot_idx, -actual_delta)

        def _get_sel_slot():
            sel = tree.selection()
            if not sel:
                messagebox.showinfo("提示", "请先在表格中选中一种道具。")
                return None
            return int(sel[0])

        def _delta_tool(delta: int):
            s = _get_sel_slot()
            if s is None:
                return
            _apply_slot_qty(s, int(tools[s]) + delta)
            _after_tool_change(s)

        def _set_tool_qty():
            s = _get_sel_slot()
            if s is None:
                return
            try:
                v = int(set_qty_var.get().strip())
                if v < 0 or v > MAX_HELD_PER_TOOL:
                    raise ValueError(f"游戏内单种道具持有上限为 0~{MAX_HELD_PER_TOOL}")
            except ValueError as e:
                messagebox.showwarning("数量无效", str(e))
                return
            _apply_slot_qty(s, v)
            _after_tool_change(s)

        def _zero_all_tools():
            if not messagebox.askyesno("确认清零", "确定将该角色全部 13 种道具的数量都归零吗？"):
                return
            for i in range(min(VALID_TOOL_COUNT, len(tools))):
                _apply_slot_qty(i, 0)
            _after_tool_change(0)

        def _add_one_each():
            for i in range(min(VALID_TOOL_COUNT, len(tools))):
                _apply_slot_qty(i, int(tools[i]) + 1)
            _after_tool_change(0)

        r1 = ttk.Frame(box)
        r1.pack(fill=tk.X, pady=(0, 6))
        ttk.Button(r1, text="选中 +1", command=lambda: _delta_tool(+1)).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(r1, text="选中 +3", command=lambda: _delta_tool(+3)).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(r1, text="选中 -1", command=lambda: _delta_tool(-1)).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(r1, text="选中归零", command=lambda: _delta_tool(-99)).pack(side=tk.LEFT, padx=(0, 12))

        ttk.Label(r1, text=f"设为(0~{MAX_HELD_PER_TOOL}):").pack(side=tk.LEFT, padx=(0, 4))
        set_qty_var = tk.StringVar(value="5")
        ttk.Entry(r1, textvariable=set_qty_var, width=4).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(r1, text="应用", command=_set_tool_qty).pack(side=tk.LEFT)

        r2 = ttk.Frame(box)
        r2.pack(fill=tk.X, pady=(0, 6))
        ttk.Button(r2, text="全 13 种道具各 +1", command=_add_one_each).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(r2, text="清空全部道具（全部置 0）", command=_zero_all_tools).pack(side=tk.LEFT)

        if has_stock:
            ttk.Checkbutton(
                box,
                text="增删 1~8 号道具/切换机车汽车/拆挂炸弹时同步更新商店供应池 (modules.tools.shopStock)",
                variable=self.sync_tool_stock_var,
            ).pack(anchor=tk.W)

    # ---------- 子页 4：附身神仙 ----------

    def _build_god_subtab(self, parent, player: dict, players_ref: list, player_idx: int):
        god_map = self.id_maps["gods"]
        slots = get_rich4_object_slots(self.data)
        ginfo = read_player_god_status(player, player_idx, self.data, god_map)

        status_box = ttk.LabelFrame(parent, text=" 当前附身神仙（联动对象池、成对轮换与三项运气表） ", padding=10)
        status_box.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(
            status_box,
            text=f"当前附身神仙：{ginfo['summary']}",
            foreground="#1d4ed8",
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(anchor=tk.W, pady=(0, 4))

        if slots is None:
            ttk.Label(status_box, text="未检测到 rich4 对象池，请在 JSON 源码页编辑 god 字段。", foreground="#b45309").pack(anchor=tk.W)
            return

        god_slots = get_rich4_god_slots_info(slots, players_ref, self.id_maps["characters"], god_map)
        ttk.Label(
            status_box,
            text="说明：已锁定 12 位可附身神仙（槽#11 恶犬已排除，槽#12 土地公，槽#15 死神）；驱逐/更换时自动将配对神仙放回远处道路格，避免该对神仙绝种。",
            foreground="#555555",
            wraplength=self._px(640),
        ).pack(anchor=tk.W)

        op_box = ttk.LabelFrame(parent, text=" 附加 / 更换 / 延寿 / 驱逐神仙 ", padding=10)
        op_box.pack(fill=tk.X, pady=(0, 8))

        choices = [g["display"] for g in god_slots]
        slot_by_display = {g["display"]: g for g in god_slots}
        r1 = ttk.Frame(op_box)
        r1.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(r1, text="选择神仙槽位:").pack(side=tk.LEFT, padx=(0, 6))
        god_combo_var = tk.StringVar(value=choices[0] if choices else "")
        if ginfo["active"]:
            for g in god_slots:
                if g["slot_1based"] == ginfo["slot_1based"]:
                    god_combo_var.set(g["display"])
                    break
        god_combo = ttk.Combobox(r1, textvariable=god_combo_var, values=choices, state="readonly", width=52)
        god_combo.pack(side=tk.LEFT)

        r2 = ttk.Frame(op_box)
        r2.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(r2, text="附身天数 (slot.life):").pack(side=tk.LEFT, padx=(0, 6))
        init_days = ginfo["life"] if (ginfo["active"] and ginfo["life"] > 0) else GOD_DEFAULT_DAYS
        days_var = tk.StringVar(value=str(init_days))
        ttk.Entry(r2, textvariable=days_var, width=8).pack(side=tk.LEFT, padx=(0, 8))
        for d_preset in (7, 13, 30, 99, 255):
            ttk.Button(r2, text=f"{d_preset}天", width=5, command=lambda d=d_preset: days_var.set(str(d))).pack(
                side=tk.LEFT, padx=(0, 4)
            )

        def _on_god_choice_changed(event=None):
            g = slot_by_display.get(god_combo_var.get())
            if not g:
                return
            if ginfo["active"] and g["slot_1based"] == ginfo["slot_1based"] and ginfo["life"] > 0:
                days_var.set(str(ginfo["life"]))
            else:
                days_var.set(str(g["default_days"]))

        god_combo.bind("<<ComboboxSelected>>", _on_god_choice_changed)

        def _parse_days():
            d = int(days_var.get().strip())
            if d < 1 or d > 9999:
                raise ValueError("附身天数需在 1~9999 之间")
            return d

        def _do_attach():
            if not self._commit_visual_if_dirty():
                return
            try:
                days = _parse_days()
            except ValueError as e:
                messagebox.showwarning("天数无效", str(e))
                return
            g = slot_by_display.get(god_combo_var.get())
            if not g:
                return
            try:
                attach_rich4_god(player, player_idx, players_ref, self.data, g["slot_1based"], days)
            except ValueError as e:
                messagebox.showerror("操作失败", str(e))
                return
            self._mark_data_mutated()
            self._refresh_all_tree_rows()
            self._render_player_detail(reset_subtab=False)
            self.status_var.set(f"已附加 {g['name'].split(' ')[0]}（槽位 #{g['slot_1based']}，{days} 天）并同步对象池与运气表")

        def _do_update_days():
            if not self._commit_visual_if_dirty():
                return
            try:
                days = _parse_days()
            except ValueError as e:
                messagebox.showwarning("天数无效", str(e))
                return
            if not update_rich4_god_days(player, player_idx, self.data, days, god_map=god_map):
                messagebox.showinfo("提示", "当前角色没有附身神仙，请先点「附加 / 更换神仙」。")
                return
            self._mark_data_mutated()
            self._refresh_tree_row(player_idx)
            self._render_player_detail(reset_subtab=False)
            self.status_var.set(f"已将当前附身神仙剩余天数改为 {days} 天")

        def _do_remove():
            if not self._commit_visual_if_dirty():
                return
            if not remove_rich4_god(player, player_idx, self.data, players_ref=players_ref):
                messagebox.showinfo("提示", "当前角色没有附身神仙或残留运气值。")
                return
            self._mark_data_mutated()
            self._refresh_tree_row(player_idx)
            self._render_player_detail(reset_subtab=False)
            self.status_var.set("已驱逐神仙并同步清零运气修正值（配对神仙已放回地图）")

        r3 = ttk.Frame(op_box)
        r3.pack(fill=tk.X)
        ttk.Button(r3, text="附加 / 更换神仙", command=_do_attach).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(r3, text="仅修改剩余天数", command=_do_update_days).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(r3, text="驱逐 / 移除神仙", command=_do_remove).pack(side=tk.LEFT)

        if any(k in player for k in LUCK_KEYS):
            lbox = ttk.LabelFrame(parent, text=" 神仙附身运气修正值（驱逐/更换时按源码表自动同步，也可手动微调） ", padding=10)
            lbox.pack(fill=tk.X, pady=(0, 8))
            lgrid = ttk.Frame(lbox)
            lgrid.pack(fill=tk.X, pady=(0, 6))
            luck_labels = [("厄运值 (luckBad)", "luckBad"), ("财运值 (luckMoney)", "luckMoney"), ("命运值 (luckFate)", "luckFate")]
            for col_i, (cn, lk) in enumerate(luck_labels):
                if lk in player:
                    ttk.Label(lgrid, text=f"{cn}:").grid(row=0, column=col_i * 2, sticky=tk.W, padx=(0, 4))
                    lvar = tk.StringVar(value=str(player[lk]))
                    lvar.trace_add("write", lambda *_: self._mark_visual_dirty())
                    ttk.Entry(lgrid, textvariable=lvar, width=8).grid(row=0, column=col_i * 2 + 1, sticky=tk.W, padx=(0, 14))
                    self.current_scalar_bindings.append([player, lk, lvar, player[lk], cn])

            def _zero_luck():
                if not self._commit_visual_if_dirty():
                    return
                _apply_god_luck_fields(player, 0)
                self._mark_data_mutated()
                self._render_player_detail(reset_subtab=False)
                self.status_var.set("已将角色神仙运气修正值全部归零")

            ttk.Button(lbox, text="运气修正全部归零", command=_zero_luck).pack(anchor=tk.W)

    # ---------- 子页 5：背上倒计时炸弹、载具与全状态 ----------

    def _build_bomb_and_status_subtab(self, parent, player: dict, players_ref: list, player_idx: int, bomb_info: dict):
        bbox = ttk.LabelFrame(parent, text=" 5.1 背上倒计时炸弹（联动 player.bomb、对象池 slots 与商店库存 shopStock[3]） ", padding=10)
        bbox.pack(fill=tk.X, pady=(0, 8))

        color = "#b91c1c" if bomb_info["active"] else "#15803d"
        ttk.Label(bbox, text=bomb_info["detail"], foreground=color, font=("Microsoft YaHei UI", 9, "bold"), wraplength=self._px(640)).pack(
            anchor=tk.W, pady=(0, 8)
        )

        r1 = ttk.Frame(bbox)
        r1.pack(fill=tk.X, pady=(0, 6))

        def _do_disarm():
            if not self._commit_visual_if_dirty():
                return
            if not disarm_player_bomb(player, player_idx, self.data, sync_stock=self.sync_tool_stock_var.get()):
                messagebox.showinfo("提示", "该角色当前没有背上定时炸弹。")
                return
            self._mark_data_mutated()
            self._refresh_tree_row(player_idx)
            self._render_player_detail(reset_subtab=False)
            self.status_var.set("已彻底拆除背上定时炸弹（同步释放对象池、归还商店库存与清理挑战追踪）")

        disarm_btn = ttk.Button(r1, text="一键安全拆除背上定时炸弹", command=_do_disarm)
        disarm_btn.pack(side=tk.LEFT, padx=(0, 12))
        if not bomb_info["active"]:
            disarm_btn.state(["disabled"])

        ttk.Label(r1, text="倒计时步数 (life):").pack(side=tk.LEFT, padx=(0, 4))
        steps_var = tk.StringVar(value=str(bomb_info["life"] if bomb_info["active"] and bomb_info["life"] > 0 else BOMB_DEFAULT_STEPS))
        ttk.Entry(r1, textvariable=steps_var, width=6).pack(side=tk.LEFT, padx=(0, 6))

        def _parse_steps():
            val = int(steps_var.get().strip())
            if val < 1 or val > 9999:
                raise ValueError("倒计时步数需在 1~9999 之间")
            return val

        def _do_mod_steps():
            if not self._commit_visual_if_dirty():
                return
            try:
                val = _parse_steps()
            except ValueError as e:
                messagebox.showwarning("步数无效", str(e))
                return
            if not set_player_bomb_steps(player, player_idx, self.data, val):
                messagebox.showinfo("提示", "当前未背定时炸弹，如需添加请点「挂上定时炸弹」。")
                return
            self._mark_data_mutated()
            self._refresh_tree_row(player_idx)
            self._render_player_detail(reset_subtab=False)
            self.status_var.set(f"已修改背上定时炸弹剩余步数为 {val}（保持槽位号不变）")

        def _do_mount():
            if not self._commit_visual_if_dirty():
                return
            try:
                val = _parse_steps()
            except ValueError as e:
                messagebox.showwarning("步数无效", str(e))
                return
            try:
                s1 = mount_player_bomb(player, player_idx, self.data, val, sync_stock=self.sync_tool_stock_var.get())
            except ValueError as e:
                messagebox.showerror("挂弹失败", str(e))
                return
            self._mark_data_mutated()
            self._refresh_tree_row(player_idx)
            self._render_player_detail(reset_subtab=False)
            self.status_var.set(f"已挂上定时炸弹（槽位 #{s1}，倒计时 {val} 步）")

        mod_btn = ttk.Button(r1, text="修改剩余步数", command=_do_mod_steps)
        mod_btn.pack(side=tk.LEFT, padx=(0, 6))
        if not bomb_info["active"]:
            mod_btn.state(["disabled"])
        ttk.Button(r1, text="挂上定时炸弹", command=_do_mount).pack(side=tk.LEFT)

        # 5.2 交通工具与骰子区
        vbox = ttk.LabelFrame(parent, text=" 5.2 交通工具与骰子（步行 / 机车 / 汽车 / 工程车） ", padding=10)
        vbox.pack(fill=tk.X, pady=(0, 8))

        v_quick = ttk.Frame(vbox)
        v_quick.pack(fill=tk.X, pady=(0, 6))

        def _set_vehicle_preset(traffic_val: int, dice_val: int, label_cn: str):
            if not self._commit_visual_if_dirty():
                return
            set_player_vehicle_preset(
                player, traffic_val, dice_val, self.data, sync_stock=self.sync_tool_stock_var.get()
            )
            self._mark_data_mutated()
            self._render_player_detail(reset_subtab=False)
            self.status_var.set(f"已切换当前载具为：{label_cn}")

        if "traffic" in player or "dice" in player:
            ttk.Button(v_quick, text="步行 (1骰)", command=lambda: _set_vehicle_preset(0, 1, "步行 (1骰)")).pack(side=tk.LEFT, padx=(0, 6))
            ttk.Button(v_quick, text="机车 (2骰)", command=lambda: _set_vehicle_preset(1, 2, "机车 (2骰)")).pack(side=tk.LEFT, padx=(0, 6))
            ttk.Button(v_quick, text="汽车 (3骰)", command=lambda: _set_vehicle_preset(2, 3, "汽车 (3骰)")).pack(side=tk.LEFT, padx=(0, 6))
            ttk.Button(v_quick, text="工程车 (7回合·1骰)", command=lambda: _set_vehicle_preset(0x1F, 1, "工程车 (7回合·1骰)")).pack(side=tk.LEFT)

        vgrid = ttk.Frame(vbox)
        vgrid.pack(fill=tk.X)
        v_pos = 0
        for k, v in player.items():
            if isinstance(k, str) and not isinstance(v, (list, dict)):
                hint = VEHICLE_HINTS.get(norm_key(k))
                if hint:
                    r, c = divmod(v_pos, 2)
                    ttk.Label(vgrid, text=f"{hint} ({k}):").grid(row=r, column=c * 2, sticky=tk.W, padx=(0, 6), pady=2)
                    var = tk.StringVar(value=str(v))
                    var.trace_add("write", lambda *_: self._mark_visual_dirty())
                    ttk.Entry(vgrid, textvariable=var, width=10).grid(row=r, column=c * 2 + 1, sticky=tk.W, padx=(0, 16), pady=2)
                    self.current_scalar_bindings.append([player, k, var, v, f"{hint} ({k})"])
                    v_pos += 1

        # 5.3 负面异常状态区
        nbox = ttk.LabelFrame(parent, text=" 5.3 负面异常状态（住院 / 坐牢 / 住旅馆 / 消失 / 冬眠 / 梦游 / 停留 / 乌龟 / 禁贷） ", padding=10)
        nbox.pack(fill=tk.X, pady=(0, 8))

        neg_fields = []
        for k, v in player.items():
            if isinstance(k, str) and not isinstance(v, (list, dict)):
                hint = NEGATIVE_STATUS_HINTS.get(norm_key(k))
                if hint:
                    neg_fields.append((k, hint, v))

        if neg_fields:
            top_n = ttk.Frame(nbox)
            top_n.pack(fill=tk.X, pady=(0, 6))

            def _clear_all_neg():
                if not self._commit_visual_if_dirty():
                    return
                cnt, notes = clear_all_negative_statuses(player)
                if cnt == 0 and not notes:
                    messagebox.showinfo("提示", "该角色当前没有负面异常状态。")
                    return
                self._mark_data_mutated()
                self._refresh_tree_row(player_idx)
                self._render_player_detail(reset_subtab=False)
                extra = f"（{'，'.join(notes)}）" if notes else ""
                self.status_var.set(f"已清除 {cnt} 项负面异常状态{extra}")

            ttk.Button(top_n, text="一键清除全部负面异常（出院/出狱/离店/解眠并恢复载具）", command=_clear_all_neg).pack(side=tk.LEFT)

            ngrid = ttk.Frame(nbox)
            ngrid.pack(fill=tk.X)
            for idx_n, (k, hint, orig_v) in enumerate(neg_fields):
                r, c = divmod(idx_n, 2)
                ttk.Label(ngrid, text=f"{hint} ({k}):").grid(row=r, column=c * 3, sticky=tk.W, padx=(0, 4), pady=2)
                var = tk.StringVar(value=str(orig_v))
                var.trace_add("write", lambda *_: self._mark_visual_dirty())
                ttk.Entry(ngrid, textvariable=var, width=8).grid(row=r, column=c * 3 + 1, sticky=tk.W, padx=(0, 4), pady=2)
                self.current_scalar_bindings.append([player, k, var, orig_v, f"{hint} ({k})"])

                def _zero_one(key=k):
                    if not self._commit_visual_if_dirty():
                        return
                    player[key] = 0
                    nk = norm_key(key)
                    notes = []
                    if nk == "hotel" and clear_hotel_facility_if_needed(player):
                        notes.append("清空旅馆 facility=0")
                    if nk in ("hospital", "prison", "jail", "hotel", "vanish"):
                        if restore_stashed_vehicle_if_needed(player, "saved"):
                            notes.append("恢复暂存载具")
                    elif nk in ("sleep", "sleepdays", "sleepwalk"):
                        if restore_stashed_vehicle_if_needed(player, "sleep"):
                            notes.append("恢复暂存载具")
                    self._mark_data_mutated()
                    self._refresh_tree_row(player_idx)
                    self._render_player_detail(reset_subtab=False)
                    extra = f"（{'，'.join(notes)}）" if notes else ""
                    self.status_var.set(f"已清零 {key}{extra}")

                ttk.Button(ngrid, text="清零", width=5, command=_zero_one).grid(row=r, column=c * 3 + 2, padx=(0, 14), pady=2)

        # 5.4 正面增益状态区
        pbox = ttk.LabelFrame(parent, text=" 5.4 正面增益状态（保险 / 双向同盟） ", padding=10)
        pbox.pack(fill=tk.X, pady=(0, 8))

        pos_fields = []
        for k, v in player.items():
            if isinstance(k, str) and not isinstance(v, (list, dict)):
                hint = POSITIVE_STATUS_HINTS.get(norm_key(k))
                if hint:
                    pos_fields.append((k, hint, v))

        if pos_fields:
            pgrid = ttk.Frame(pbox)
            pgrid.pack(fill=tk.X)
            for idx_p, (k, hint, orig_v) in enumerate(pos_fields):
                r, c = divmod(idx_p, 2)
                ttk.Label(pgrid, text=f"{hint} ({k}):").grid(row=r, column=c * 3, sticky=tk.W, padx=(0, 4), pady=2)
                var = tk.StringVar(value=str(orig_v))
                var.trace_add("write", lambda *_: self._mark_visual_dirty())
                ttk.Entry(pgrid, textvariable=var, width=8).grid(row=r, column=c * 3 + 1, sticky=tk.W, padx=(0, 4), pady=2)
                b_idx = len(self.current_scalar_bindings)
                self.current_scalar_bindings.append([player, k, var, orig_v, f"{hint} ({k})"])

                def _zero_pos(key=k, idx_b=b_idx, v_var=var):
                    nk = norm_key(key)
                    if nk in ("ally", "allydays"):
                        if not self._commit_visual_if_dirty():
                            return
                        clear_player_alliance(player, player_idx, players_ref)
                        self._mark_data_mutated()
                        self._refresh_all_tree_rows()
                        self._render_player_detail(reset_subtab=False)
                        self.status_var.set("已双向解除同盟（同步清零双方 ally 与 allyDays）")
                        return
                    player[key] = 0
                    self.current_scalar_bindings[idx_b][3] = 0
                    self._set_var_silently(v_var, "0")
                    self._mark_data_mutated()
                    self.status_var.set(f"已将 {key} 归零")

                btn_txt = "解除同盟" if norm_key(k) in ("ally", "allydays") else "归零"
                ttk.Button(pgrid, text=btn_txt, width=7 if btn_txt == "解除同盟" else 5, command=_zero_pos).grid(
                    row=r, column=c * 3 + 2, padx=(0, 14), pady=2
                )

    # ======================== 同步、定位、Diff 与诊断 ========================

    def apply_current_player_entries(self):
        player = self._current_player()
        if player is None:
            self.visual_dirty = False
            return

        pending = []
        for group, (real_key, var, num_type) in self.current_stat_entries.items():
            try:
                new_val = parse_number(var.get(), num_type)
            except ValueError as e:
                raise ValueError(f"资金字段 {real_key} 无效：{e}")
            if group == "points" and (new_val < 0 or new_val > MAX_POINTS_UINT16):
                raise ValueError(f"点券 ({real_key}) 在游戏引擎中为 16 位无符号整数，必须在 0~{MAX_POINTS_UINT16} 之间")
            pending.append((player, real_key, new_val, None))

        for entry_idx, (target_dict, real_key, var, orig_val, label) in enumerate(self.current_scalar_bindings):
            try:
                new_val = parse_flexible_scalar(var.get(), orig_val)
            except ValueError as e:
                raise ValueError(f"字段 {label} 无效：{e}")
            pending.append((target_dict, real_key, new_val, entry_idx))

        for target_dict, k, v, entry_idx in pending:
            target_dict[k] = v
            if entry_idx is not None:
                self.current_scalar_bindings[entry_idx][3] = v

        self.visual_dirty = False
        self.json_view_stale = True

    def _locate_player_in_json(self, player_idx: int):
        if not self._commit_visual_if_dirty():
            return
        if self.json_view_stale:
            self.render_json_panel(preserve_view=False, reset_undo=False)
        self.notebook.select(1)
        full_text = self.json_text.get("1.0", tk.END)
        line_no = locate_root_player_line(full_text, player_idx)
        pos = f"{line_no}.0"
        end_pos = f"{line_no}.end"
        self.json_text.tag_remove("search", "1.0", tk.END)
        self.json_text.tag_add("search", pos, end_pos)
        self.json_text.mark_set(tk.INSERT, pos)
        self.json_text.see(pos)
        self.status_var.set(f"已精确定位到 players[{player_idx}]（第 {line_no} 行）")

    def show_diff_dialog(self):
        if not self._ensure_data_ready():
            return
        if self.notebook.index(self.notebook.select()) == 0 and not self._commit_visual_if_dirty():
            return
        if self.notebook.index(self.notebook.select()) == 1 and self.json_dirty:
            if not self.sync_json_to_data(silent_success=True):
                return
        if self.original_data is None:
            messagebox.showinfo("修改对比", "当前为新建内容，暂无原始文件基线。")
            return
        diffs = compute_json_diff(self.original_data, self.data)
        if not diffs:
            messagebox.showinfo("修改对比", "自上次打开/保存以来，存档数据没有任何变动。")
            return

        win = tk.Toplevel(self)
        win.title(f"保存前修改对比（共 {len(diffs)} 处变动）")
        win.geometry(f"{self._px(780)}x{self._px(460)}")
        win.transient(self)
        txt = tk.Text(win, wrap=tk.NONE, font=("Consolas", 10))
        vs = ttk.Scrollbar(win, orient=tk.VERTICAL, command=txt.yview)
        hs = ttk.Scrollbar(win, orient=tk.HORIZONTAL, command=txt.xview)
        txt.configure(yscrollcommand=vs.set, xscrollcommand=hs.set)
        txt.insert("1.0", "\n".join(diffs))
        txt.configure(state=tk.DISABLED)
        txt.grid(row=0, column=0, sticky="nsew")
        vs.grid(row=0, column=1, sticky="ns")
        hs.grid(row=1, column=0, sticky="ew")
        win.rowconfigure(0, weight=1)
        win.columnconfigure(0, weight=1)

    def show_diagnostic_dialog(self):
        if not self._ensure_data_ready():
            return
        if self.notebook.index(self.notebook.select()) == 0 and not self._commit_visual_if_dirty():
            return
        if self.notebook.index(self.notebook.select()) == 1 and self.json_dirty:
            if not self.sync_json_to_data(silent_success=True):
                return
        report = build_diagnostic_report(
            self.data,
            self._current_players_ref() or [],
            self.id_maps["characters"],
            self.id_maps["gods"],
            self.id_maps["cards"],
        )
        win = tk.Toplevel(self)
        win.title("存档结构诊断报告")
        win.geometry(f"{self._px(820)}x{self._px(460)}")
        win.transient(self)
        bar = ttk.Frame(win, padding=6)
        bar.pack(fill=tk.X)
        ttk.Button(bar, text="复制到剪贴板", command=lambda: (self.clipboard_clear(), self.clipboard_append(report))).pack(side=tk.LEFT)
        txt = tk.Text(win, wrap=tk.WORD, font=("Consolas", 10))
        txt.insert("1.0", report)
        txt.configure(state=tk.DISABLED)
        txt.pack(fill=tk.BOTH, expand=True, padx=6, pady=(0, 6))

    # ======================== JSON 面板与保存 ========================

    def render_json_panel(self, preserve_view=True, reset_undo=False):
        if self.data is None:
            return
        prev = self._loading_ui
        self._loading_ui = True
        try:
            y_pos = self.json_text.yview()[0] if preserve_view else 0.0
            try:
                text = json.dumps(self.data, ensure_ascii=False, indent=2, allow_nan=False)
            except ValueError:
                text = json.dumps(self.data, ensure_ascii=False, indent=2, allow_nan=True)
            if not reset_undo:
                self.json_text.edit_separator()
            self.json_text.delete("1.0", tk.END)
            self.json_text.insert("1.0", text)
            if reset_undo:
                self.json_text.edit_reset()
            else:
                self.json_text.edit_separator()
            self.json_text.edit_modified(False)
            self.json_text.yview_moveto(y_pos)
            self.json_view_stale = False
        finally:
            self._loading_ui = prev

    def sync_json_to_data(self, silent_success=False) -> bool:
        content = self.json_text.get("1.0", tk.END).strip()
        if not content:
            messagebox.showerror("JSON 为空", "源码编辑区内容为空。")
            return False
        try:
            parsed = json.loads(content, parse_constant=reject_json_constant)
        except (json.JSONDecodeError, ValueError) as e:
            messagebox.showerror("JSON 校验失败", str(e))
            return False
        if not isinstance(parsed, (dict, list)) or has_non_finite_number(parsed):
            messagebox.showerror("JSON 结构或数值无效", "顶层须为对象/数组且不能包含 NaN/Infinity。")
            return False
        was_empty = self.data is None
        self.data = parsed
        self.json_dirty = False
        self.visual_dirty = False
        self.json_view_stale = False
        if was_empty:
            self.has_unsaved_changes = True
            self._update_title()
        self.render_visual_panel(reset_subtab=False)
        if not silent_success:
            self.status_var.set("JSON 校验通过，已同步到可视化面板")
        return True

    def format_json_text(self):
        if not self.json_text.get("1.0", tk.END).strip():
            messagebox.showinfo("提示", "请先打开存档或在源码区粘贴 JSON 内容。")
            return
        if self.sync_json_to_data(silent_success=True):
            self.render_json_panel(preserve_view=True, reset_undo=False)
            self.has_unsaved_changes = True
            self._update_title()
            self.status_var.set("JSON 已格式化")

    def search_json(self):
        keyword = self.search_var.get()
        if not keyword:
            return
        self.json_text.tag_remove("search", "1.0", tk.END)
        start = self.json_text.index(tk.INSERT)
        pos = self.json_text.search(keyword, start, stopindex=tk.END, nocase=True)
        if not pos:
            pos = self.json_text.search(keyword, "1.0", stopindex=tk.END, nocase=True)
        if pos:
            end = f"{pos}+{len(keyword)}c"
            self.json_text.tag_add("search", pos, end)
            self.json_text.mark_set(tk.INSERT, end)
            self.json_text.see(pos)
            self.status_var.set(f"已定位到：{keyword}")
        else:
            self.status_var.set(f"未找到关键词：{keyword}")

    def _revert_tab(self, idx: int):
        self._suppress_tab_event = True
        try:
            self.notebook.select(idx)
        finally:
            self._suppress_tab_event = False
        self._last_tab = idx

    def _on_tab_changed(self, event=None):
        if self._suppress_tab_event:
            self._last_tab = self.notebook.index(self.notebook.select())
            return
        new_tab = self.notebook.index(self.notebook.select())
        if new_tab == self._last_tab:
            return
        if self._last_tab == 0 and new_tab == 1:
            if self.data is not None:
                if not self._commit_visual_if_dirty():
                    self._revert_tab(0)
                    return
                if self.json_view_stale:
                    self.render_json_panel(preserve_view=True, reset_undo=False)
        elif self._last_tab == 1 and new_tab == 0:
            if self.json_dirty and not self.sync_json_to_data(silent_success=True):
                self._revert_tab(1)
                return
        self._last_tab = new_tab

    def _ensure_data_ready(self) -> bool:
        if self.data is None:
            if self.notebook.index(self.notebook.select()) == 1 and self.json_text.get("1.0", tk.END).strip():
                return self.sync_json_to_data(silent_success=True)
            messagebox.showinfo("提示", "请先打开存档文件。")
            return False
        return True

    def _prepare_payload_for_save(self):
        current_tab = self.notebook.index(self.notebook.select())
        if current_tab == 0 and self.visual_dirty:
            if not self._commit_visual_if_dirty(error_title="保存失败"):
                return None
        elif current_tab == 1 and self.json_dirty:
            if not self.sync_json_to_data(silent_success=True):
                return None
        try:
            return json.dumps(self.data, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as e:
            messagebox.showerror("序列化失败", f"存档包含无法写入标准 JSON 的内容：\n{e}")
            return None

    def save_file(self):
        if not self._ensure_data_ready():
            return
        if not self.file_path:
            self.save_file_as()
            return
        payload = self._prepare_payload_for_save()
        if payload is None:
            return
        try:
            atomic_write_bytes(self.file_path, encode_save_bytes(payload, self.compression))
            self.original_data = copy.deepcopy(self.data)
            self.has_unsaved_changes = False
            if self.json_view_stale:
                self.render_json_panel(preserve_view=True, reset_undo=False)
            self._update_title()
            self.status_var.set(f"保存成功：{os.path.basename(self.file_path)}")
            messagebox.showinfo("保存成功", f"存档已更新：\n{self.file_path}")
        except PermissionError as e:
            messagebox.showerror("保存失败（文件被占用）", f"请先关闭游戏后重试：\n{e}")
        except Exception as e:
            messagebox.showerror("保存失败", str(e))

    def save_file_as(self):
        if not self._ensure_data_ready():
            return
        payload = self._prepare_payload_for_save()
        if payload is None:
            return
        init_dir = os.path.dirname(self.file_path) if self.file_path else get_app_dir()
        init_file = os.path.basename(self.file_path) if self.file_path else "slot-1.json"
        path = filedialog.asksaveasfilename(
            title="另存为存档",
            initialdir=init_dir,
            initialfile=init_file,
            defaultextension=".json",
            filetypes=[("JSON 存档", "*.json"), ("Gzip 压缩存档", "*.gz"), ("所有文件", "*.*")],
        )
        if not path:
            return

        low_path = path.lower()
        if low_path.endswith(".gz"):
            target_comp = "gzip"
        elif low_path.endswith(".json") and self.compression in ("gzip", "zlib"):
            keep_comp = messagebox.askyesno(
                "选择输出格式",
                f"原存档为 {self._format_label(self.compression)}。\n"
                "是否保持压缩格式？（选「是」保持压缩，选「否」导出明文 JSON）",
            )
            target_comp = self.compression if keep_comp else None
        elif low_path.endswith(".json"):
            target_comp = None
        else:
            target_comp = self.compression

        try:
            atomic_write_bytes(path, encode_save_bytes(payload, target_comp))
            self.file_path = path
            self.compression = target_comp
            self.original_data = copy.deepcopy(self.data)
            self.has_unsaved_changes = False
            self._refresh_path_banner()
            if self.json_view_stale:
                self.render_json_panel(preserve_view=True, reset_undo=False)
            self._update_title()
            self.status_var.set(f"已另存为：{os.path.basename(path)}（{self._format_label(target_comp)}）")
            messagebox.showinfo("保存成功", f"已保存至：\n{path}")
        except PermissionError as e:
            messagebox.showerror("保存失败（文件被占用）", str(e))
        except Exception as e:
            messagebox.showerror("保存失败", str(e))


# ======================== 14 项自动化回归自检 (--selftest) ========================

def run_self_tests() -> int:
    def _base_slots():
        slots = [{"type": t, "node": 0, "dir": 0, "life": 0, "owner": 0} for t in range(1, 15)]
        slots.extend([{"type": 15, "node": 0, "dir": 0, "life": 0, "owner": 0} for _ in range(2)])
        slots.extend([{"type": 16, "node": 0, "dir": 0, "life": 0, "owner": 0} for _ in range(10)])
        slots.extend([{"type": 17, "node": 0, "dir": 0, "life": 0, "owner": 0} for _ in range(10)])
        slots.extend([{"type": 18, "node": 0, "dir": 0, "life": 0, "owner": 0} for _ in range(10)])
        return slots

    def _mock_save():
        slots = _base_slots()
        slots[3] = {"type": 4, "node": 0, "dir": 3, "life": 1, "owner": 2}
        slots[10] = {"type": 11, "node": 10, "dir": 0, "life": 0, "owner": 0}  # 恶犬在节点 10
        slots[36] = {"type": 18, "node": 36, "dir": 4, "life": 0, "owner": 0}
        slots[38] = {"type": 18, "node": 0, "dir": 3, "life": 33, "owner": 1}
        nodes = [
            {"id": 10, "x": 100, "y": 100, "adjacent": [11, 0, 0, 0], "ref": 2001, "noDrop": False},
            {"id": 11, "x": 200, "y": 100, "adjacent": [12, 10, 0, 0], "ref": 2002, "noDrop": False},
            {"id": 12, "x": 900, "y": 900, "adjacent": [11, 0, 0, 0], "ref": 2003, "noDrop": False},
            {"id": 36, "x": 500, "y": 500, "adjacent": [12, 0, 0, 0], "ref": 2004, "noDrop": False},
            {"id": 55, "x": 150, "y": 150, "adjacent": [11, 0, 0, 0], "ref": 8001, "noDrop": False},
        ]
        return {
            "settings": {"players": [{"character": 1}, {"character": 6}]},
            "board": {"name": "日本", "nodes": nodes},
            "players": [
                {"id": 0, "character": 1, "human": True, "node": 11, "cash": 27703, "bank": 130299, "loan": 0, "points": 9,
                 "god": 0, "bomb": 39, "hotel": 0, "facility": 0, "luckBad": 0, "luckMoney": 0, "luckFate": 0,
                 "traffic": 0, "dice": 1, "ally": 2, "allyDays": 5,
                 "tools": [1, 0, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0],
                 "cards": [12, 24, 25, 4, 3, 15, 30, 17, 16, 20, 14, 2]},
                {"id": 1, "character": 6, "human": False, "node": 10, "cash": 47035, "bank": 31400, "loan": 0, "points": 10,
                 "god": 4, "bomb": 0, "hotel": 1, "facility": 2, "luckBad": -200, "luckMoney": 0, "luckFate": 150,
                 "traffic": 0, "dice": 1, "savedTraffic": 2, "savedDice": 3, "ally": 1, "allyDays": 5,
                 "tools": [2, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0, 0], "cards": [6, 4]},
            ],
            "modules": {
                "cards": {"remaining": [2] * 30},
                "tools": {"shopStock": [6, 8, 7, 6, 10, 10, 10, 7]},
                "objects": {"slots": slots},
            },
            "challenge": {
                "state": {
                    "own": [{"god": 0, "stay": None}, {"god": 4, "stay": None}],
                    "bombBy": {"$map": [[0, 3]]},
                    "bombChain": {"$map": [[0, [0, 2]]]},
                }
            },
        }

    tests = []

    def _run(name, fn):
        try:
            fn()
            print(f"[PASS] {name}")
            tests.append((name, True))
        except Exception as e:
            print(f"[FAIL] {name}: {e}")
            tests.append((name, False))

    def t1_tables_complete():
        assert len(DEFAULT_CHAR_MAP) == 12
        assert len(DEFAULT_CARD_ID_LABELS) == 30
        assert len(ATTACHABLE_GOD_TYPES) == 12 and 11 not in ATTACHABLE_GOD_TYPES and 12 in ATTACHABLE_GOD_TYPES and 15 in ATTACHABLE_GOD_TYPES
        assert len(KNOWN_GOD_LUCK) == 12 and KNOWN_GOD_LUCK[12] == (-500, 0, 0) and KNOWN_GOD_LUCK[15] == (1000, -200, -200)
        assert DEFAULT_TOOL_SLOT_LABELS["12"].startswith("核子飞弹")

    def t2_god_slots_exclude_dog_include_earth_and_death():
        d = _mock_save()
        gslots = get_rich4_god_slots_info(d["modules"]["objects"]["slots"], d["players"], DEFAULT_CHAR_MAP, DEFAULT_GOD_SLOT_LABELS)
        slot_ids = [g["slot_1based"] for g in gslots]
        assert slot_ids == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 15], f"unexpected god slots: {slot_ids}"
        try:
            attach_rich4_god(d["players"][0], 0, d["players"], d, 11, 7)
            raise AssertionError("should reject Dog slot 11")
        except ValueError:
            pass

    def t3_god_pair_respawn_and_dedup():
        d = _mock_save()
        ps = d["players"]
        slots = d["modules"]["objects"]["slots"]
        # 驱逐宫本宝藏的大福神(#4)：应将配对的小福神(#3)放到空闲远处道路格 12，防止福神绝种
        assert remove_rich4_god(ps[1], 1, d, players_ref=ps) is True
        assert ps[1]["god"] == 0 and slots[3]["owner"] == 0 and slots[3]["node"] == 0
        assert slots[2]["node"] == 12 and slots[2]["owner"] == 0
        # 沙隆巴斯附加土地公(#12)：原本在节点 10 的配对恶犬(#11)应收回，避免同对双活
        attach_rich4_god(ps[0], 0, ps, d, 12, 7)
        assert ps[0]["god"] == 12 and ps[0]["luckBad"] == -500
        assert slots[10]["node"] == 0 and slots[11]["owner"] == 1

    def t4_attach_death_and_desynced_update_days():
        d = _mock_save()
        ps = d["players"]
        slots = d["modules"]["objects"]["slots"]
        attach_rich4_god(ps[0], 0, ps, d, 15, 13)
        assert ps[0]["god"] == 15 and ps[0]["luckBad"] == 1000 and ps[0]["luckMoney"] == -200 and ps[0]["luckFate"] == -200
        # 模拟 player.god 脱节为 0 但对象池仍指向 owner=1
        ps[0]["god"] = 0
        assert update_rich4_god_days(ps[0], 0, d, 25) is True
        assert ps[0]["god"] == 15 and slots[14]["life"] == 25

    def t5_bomb_disarm_returns_shop_stock_and_guards_non18():
        d = _mock_save()
        p0 = d["players"][0]
        assert disarm_player_bomb(p0, 0, d, sync_stock=True) is True
        assert p0["bomb"] == 0 and d["modules"]["tools"]["shopStock"][3] == 7
        assert d["modules"]["objects"]["slots"][38]["owner"] == 0
        # 故意写入错误槽位号 4（大福神槽位），不得误伤神仙槽
        p0["bomb"] = 4
        assert inspect_player_bomb(p0, 0, d)["active"] is False
        disarm_player_bomb(p0, 0, d, sync_stock=True)
        assert p0["bomb"] == 0 and d["modules"]["objects"]["slots"][3]["owner"] == 2
        # 重新挂弹
        s1 = mount_player_bomb(p0, 0, d, 38, sync_stock=True)
        assert s1 == 38 and d["modules"]["tools"]["shopStock"][3] == 6

    def t6_vehicle_preset_syncs_shop_stock():
        d = _mock_save()
        p0 = d["players"][0]
        set_player_vehicle_preset(p0, 2, 3, d, sync_stock=True)  # 步行 -> 汽车
        assert p0["traffic"] == 2 and p0["dice"] == 3 and d["modules"]["tools"]["shopStock"][5] == 9
        set_player_vehicle_preset(p0, 1, 2, d, sync_stock=True)  # 汽车 -> 机车
        assert d["modules"]["tools"]["shopStock"][5] == 10 and d["modules"]["tools"]["shopStock"][4] == 9
        set_player_vehicle_preset(p0, 0x1F, 1, d, sync_stock=True)  # 机车 -> 工程车
        assert p0["traffic"] == 0x1F and d["modules"]["tools"]["shopStock"][4] == 10

    def t7_bidirectional_alliance_clear():
        d = _mock_save()
        ps = d["players"]
        assert clear_player_alliance(ps[0], 0, ps) is True
        assert ps[0]["ally"] == 0 and ps[0]["allyDays"] == 0
        assert ps[1]["ally"] == 0 and ps[1]["allyDays"] == 0

    def t8_tool_stock_sync_and_reserved_slots():
        d = _mock_save()
        assert sync_tool_shop_stock(d, 0, -2) is True and d["modules"]["tools"]["shopStock"][0] == 4
        assert sync_tool_shop_stock(d, 8, -1) is False
        assert count_tools(d["players"][0], d["players"], d) == 4

    def t9_card_pool_sync():
        d = _mock_save()
        assert sync_card_pool_remaining(d, 25, +1) is True and d["modules"]["cards"]["remaining"][24] == 3
        assert sync_card_pool_remaining(d, 25, -99) is True and d["modules"]["cards"]["remaining"][24] == 0

    def t10_status_0x80_pending_release_display():
        assert summarize_abnormal_status({"hospital": 128}) == "住院(待释放)"
        assert summarize_abnormal_status({"prison": 3}) == "坐牢3天"
        assert summarize_abnormal_status({"vanish": 67}) == "消失3天"

    def t11_hotel_clear_syncs_facility_and_vehicle():
        d = _mock_save()
        p1 = d["players"][1]
        cnt, _ = clear_all_negative_statuses(p1)
        assert cnt == 1 and p1["hotel"] == 0 and p1["facility"] == 0 and p1["traffic"] == 2 and p1["dice"] == 3
        orphan = {"hotel": 0, "facility": 3}
        cnt2, notes2 = clear_all_negative_statuses(orphan)
        assert cnt2 == 0 and orphan["facility"] == 0 and len(notes2) == 1

    def t12_json_locator_any_indent():
        d = _mock_save()
        for ind in (2, 4, None):
            txt = json.dumps(d, ensure_ascii=False, indent=ind)
            lines = txt.splitlines()
            ln1 = locate_root_player_line(txt, 1)
            chunk = "\n".join(lines[ln1 - 1 : ln1 + 8])
            assert '"id": 1' in chunk or '"id":1' in chunk

    def t13_diff_and_bool_guard():
        assert is_int(True) is False and is_int(1) is True
        diffs = compute_json_diff({"god": 4}, {"god": 12})
        assert len(diffs) == 1

    def t14_compression_and_atomic_write_without_backup():
        d = _mock_save()
        payload = json.dumps(d, ensure_ascii=False, separators=(",", ":"))
        for comp in (None, "gzip", "zlib"):
            raw = encode_save_bytes(payload, comp)
            txt, det = decode_save_bytes(raw)
            assert det == comp and json.loads(txt)["players"][0]["bank"] == 130299
        with tempfile.TemporaryDirectory() as tmp:
            p = os.path.join(tmp, "slot-1.json")
            atomic_write_bytes(p, payload.encode("utf-8"))
            assert os.listdir(tmp) == ["slot-1.json"]
            with open(p, "rb") as f:
                assert json.loads(f.read().decode("utf-8"))["players"][0]["bank"] == 130299

    _run("1. 全量 12 角色 / 30 卡片 / 13 道具 / 12 神仙与运气表完整性", t1_tables_complete)
    _run("2. 神仙槽位严格排除恶犬(#11)、包含土地公(#12)与死神(#15)", t2_god_slots_exclude_dog_include_earth_and_death)
    _run("3. 神仙驱逐自动放回配对神仙 + 附加时收回路面配对（防绝种/防双活）", t3_god_pair_respawn_and_dedup)
    _run("4. 死神附身运气联动 + 脱节槽位修改天数兼容", t4_attach_death_and_desynced_update_days)
    _run("5. 拆弹同步 shopStock[3] + 错误炸弹槽位号防误伤神仙", t5_bomb_disarm_returns_shop_stock_and_guards_non18)
    _run("6. 快捷切换载具同步机车/汽车 shopStock 守恒池", t6_vehicle_preset_syncs_shop_stock)
    _run("7. 双向解除同盟（同步清零双方 ally 与 allyDays）", t7_bidirectional_alliance_clear)
    _run("8. 道具供应池守恒同步与保留空槽隔离", t8_tool_stock_sync_and_reserved_slots)
    _run("9. 全局卡池 remaining 同步与非负保底", t9_card_pool_sync)
    _run("10. 状态字节 0x80(待释放) 与外星人 0x40 掩码显示", t10_status_0x80_pending_release_display)
    _run("11. 清除住旅馆/孤立 facility 与恢复暂存载具", t11_hotel_clear_syncs_facility_and_vehicle)
    _run("12. 深度感知 JSON 角色定位（兼容任意缩进）", t12_json_locator_any_indent)
    _run("13. is_int 布尔防护与 Diff 检测", t13_diff_and_bool_guard)
    _run("14. 编解码往返与无备份原子写入", t14_compression_and_atomic_write_without_backup)

    ok = sum(1 for _, flag in tests if flag)
    print(f"\n自检结果：{ok}/{len(tests)} 通过")
    return 0 if ok == len(tests) else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(run_self_tests())
    enable_windows_dpi_awareness()
    app = Rich4SaveEditor()
    app.mainloop()