"""Meta comps of the OP.GG TFT website, plus MetaTFT and Tencent guide augment picks.

The page embeds the same data the site shows: the current patch (e.g. 19.1b), the comps ranked by OP score,
and per comp how it is played (fast level or reroll, the key level) and how hard it is. The MCP deck tool
lags behind it and lacks those labels, so this is the primary source and MCP the fallback.
Decks are converted to the MCP shape so the card builders in tft.py work with either source.

The details of one comp (emblems, core components, artifacts, item priority) come from the server action the
page calls when a comp is expanded. The augment recommendations are curated picks from MetaTFT and Tencent
guides, matched to the OP.GG comp by its units.
"""

from __future__ import annotations

import json
import re
from typing import Any

COMPS_URL = "https://op.gg/zh-cn/tft/meta-trends/comps"
# server action of the comps page that returns one comp's details ("getTftCompDetailAction"); the id changes when
# OP.GG redeploys, so it is looked up again in the page scripts when the stored one stops working
DETAIL_ACTION = "4000a47d2a68f1727a06abd84879992f1a2e801a83"
_ACTION_RE = re.compile(r'createServerReference\)\("([0-9a-f]{20,})",[^"]{0,120}"getTftCompDetailAction"')
_SCRIPT_RE = re.compile(r'<script[^>]+src="([^"]+\.js)"')
METATFT = "https://api-hc.metatft.com/tft-comps-api/"
METATFT_HEADERS = {"Origin": "https://www.metatft.com", "Referer": "https://www.metatft.com/"}
TENCENT_GUIDES = "https://game.gtimg.cn/images/lol/act/tftzlkauto/json/lineupJson/s{season}/6/lineup_detail_total.json"
TENCENT_AUGMENTS = "https://game.gtimg.cn/images/lol/act/img/tft/js/hex.js"
_CHUNK_RE = re.compile(r'self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)')
DIFFICULTY = {1: ("简单", "easy"), 2: ("标准", "mid"), 3: ("困难", "hard")}
# trait tiers: the site uses 2 for bronze, the MCP data 1 (silver and up match)
_STYLE = {2: 1}


def _payload(html: str) -> dict | None:
    flight = "".join(json.loads(f'"{c}"') for c in _CHUNK_RE.findall(html))
    i = flight.find('"payload":{"tables":')
    if i < 0:
        return None
    obj, _ = json.JSONDecoder().raw_decode(flight, i + len('"payload":'))
    return obj if isinstance(obj, dict) and isinstance(obj.get("value"), dict) else None


def tags(deck: dict) -> list[dict]:
    """Small labels of a comp as on the site: 快速升级 8 / 追三星 7, 简单 / 标准 / 困难, and 英雄强化 when the comp
    needs a hero augment."""
    out = []
    lv = deck.get("strategyLevel")
    if deck.get("isReroll") is not None and lv:
        out.append({"text": f"{'追三星' if deck['isReroll'] else '快速升级'} {lv}", "k": "rr" if deck["isReroll"] else "lv"})
    diff = DIFFICULTY.get(deck.get("difficulty"))
    if diff:
        out.append({"text": diff[0], "k": diff[1]})
    if deck.get("heroAugment"):
        out.append({"text": "英雄强化", "k": "hero"})
    return out


def parse_comps(html: str) -> tuple[list[dict], dict] | None:
    """(decks in the MCP shape, metadata with patch and gameStatCounts); None when the page has no comp data.
    Comps are ranked by OP score, comps that need a hero augment included (deck["heroAugment"])."""
    p = _payload(html)
    if not p:
        return None
    t, v = p.get("tables") or {}, p["value"]
    champs, traits, items = t.get("champions") or [], t.get("traits") or [], t.get("items") or []

    def key(table: list, i: Any) -> str | None:
        return table[i].get("key") if isinstance(i, int) and 0 <= i < len(table) else None

    decks = []
    for c in v.get("comps") or []:
        st = c.get("stats") or {}
        hero = next((b for b in c.get("requirementBadges") or [] if b.get("type") == "augment"), None)
        units = [{"key": key(champs, u.get("champion")), "items": [k for k in (key(items, x) for x in u.get("items") or []) if k],
                  "tier": u.get("star"), "isCore": bool(u.get("isCore"))} for u in c.get("units") or []]
        decks.append({
            "id": c.get("id"),
            "name": {"zh_CN": c.get("name") or "?"},
            "units": [u for u in units if u["key"]],
            "traits": [{"key": key(traits, x.get("trait")), "numUnits": x.get("count"),
                        "style": _STYLE.get(x.get("style"), x.get("style"))} for x in c.get("traits") or [] if key(traits, x.get("trait"))],
            "stat": {"opTier": st.get("tier"), "opScore": st.get("score"),
                     "deck": {k: st.get(k) for k in ("avgPlacement", "winRate", "top4Rate", "pickRate")} | {"compsCount": st.get("count")}},
            "isReroll": c.get("isReroll"), "strategyLevel": c.get("strategyLevel"), "difficulty": c.get("difficulty"),
            "heroAugment": {"key": hero.get("key"), "name": hero.get("name"), "icon": hero.get("imageUrl"),
                            "desc": hero.get("description")} if hero else None,
        })
    if not decks:
        return None
    decks.sort(key=lambda d: -float(d["stat"]["opScore"] or 0))
    meta = v.get("metadata") or {}
    return decks, {"gameStatCounts": meta.get("gameCount"), "patch": (v.get("generation") or {}).get("patch"),
                   "updatedAt": meta.get("updatedAt"), "source": "web",
                   "generation": v.get("generation"), "filters": v.get("filters")}


# ---------------------------------------------------------------- one comp's details
def detail_request(comp_id: str, meta: dict) -> str:
    """Body of the detail server action call, as the page builds it."""
    gen = meta.get("generation") or {}
    arg = {"deckId": comp_id, "generation": {k: gen.get(k) for k in ("artifactVersion", "runId", "set", "patch")},
           **(meta.get("filters") or {}), "locale": "zh-cn", "source": "live"}
    return json.dumps([arg], ensure_ascii=False, separators=(",", ":"))


def find_action(page: str, scripts: dict[str, str]) -> str | None:
    """The detail server action id in the page scripts ({url: source})."""
    for js in scripts.values():
        m = _ACTION_RE.search(js)
        if m:
            return m.group(1)
    return None


def script_urls(page: str) -> list[str]:
    return [u if u.startswith("http") else "https://op.gg" + u for u in dict.fromkeys(_SCRIPT_RE.findall(page))]


def _resolve(root: Any) -> Any:
    """Inline the "$1:data:..." back references of a React flight row."""
    def get(path: str) -> Any:
        cur = root
        for p in path.split(":")[1:]:
            cur = cur[int(p)] if isinstance(cur, list) else cur[p]
        return cur

    def walk(x: Any, depth: int = 0) -> Any:
        if isinstance(x, str) and x.startswith("$1:"):
            try:
                return walk(get(x), depth + 1) if depth < 12 else None
            except (KeyError, IndexError, ValueError, TypeError):
                return None
        if isinstance(x, dict):
            return {k: walk(v, depth) for k, v in x.items()}
        if isinstance(x, list):
            return [walk(v, depth) for v in x]
        return x
    return walk(root)


def _signed(v: Any) -> str:
    return f"{float(v):+.2f}" if isinstance(v, (int, float)) else ""


def parse_detail(text: str) -> dict | None:
    """Guide of one comp from the server action response: comp emblems, core components, comp artifacts and the
    item priority per unit, with icons. None when the response is not a usable detail."""
    row = next((ln[2:] for ln in text.split("\n") if ln.startswith("1:")), None)
    if not row:
        return None
    try:
        root = json.loads(row)
    except ValueError:
        return None
    if not isinstance(root, dict) or not root.get("ok"):
        return None
    guide = (_resolve(root).get("data") or {}).get("guide") or {}

    def item(it: dict | None) -> dict | None:
        return {"key": it.get("key"), "name": it.get("name"), "icon": it.get("imageUrl")} if isinstance(it, dict) and it.get("key") else None

    def unit(u: dict | None) -> dict:
        return {"key": (u or {}).get("key"), "name": (u or {}).get("name"), "icon": (u or {}).get("imageUrl")}

    # comp emblems as the site counts them: the comp's emblem condition, else emblems held in the item priority
    emblems: dict[str, dict] = {}

    def add_emblem(it: dict | None, rate: Any) -> None:
        e = item(it)
        if e and isinstance(rate, (int, float)):
            old = emblems.get(e["key"])
            emblems[e["key"]] = {**e, "rate": max(rate, old["rate"]) if old else rate}

    cond = (guide.get("conditions") or {}).get("emblem") or {}
    add_emblem(cond.get("item"), cond.get("observedRate"))
    prio = []
    for p in guide.get("itemPriority") or []:
        for tier in ("core", "important", "optional"):
            for x in p.get(tier) or []:
                if x.get("itemCategory") == "emblem":
                    add_emblem(x.get("item"), x.get("holdRate"))

        def entries(tier: str) -> list[dict]:
            out = []
            for x in p.get(tier) or []:
                it = item(x.get("item"))
                if not it:
                    continue
                if tier == "radiant":
                    v = x.get("avgPlacement")  # the site shows the average placement with the radiant item
                    text = f"{float(v):.2f}" if isinstance(v, (int, float)) else ""
                else:
                    text = x.get("deltaText") or _signed(x.get("delta"))
                out.append({**it, "v": text})
            return out

        prio.append({"unit": unit(p.get("unit")), "priority": p.get("priorityText") or p.get("priority"),
                     **{t: entries(t) for t in ("core", "important", "optional", "artifact", "radiant")}})
    return {
        "emblems": sorted(emblems.values(), key=lambda e: -e["rate"]),
        "components": [{**item(c.get("item")), "copies": c.get("copies")} for c in guide.get("coreComponents") or [] if item(c.get("item"))],
        "artifacts": [{"unit": p["unit"], "items": p["artifact"]} for p in prio if p["artifact"]],
        "priority": prio,
        "positioning": _positioning(guide.get("positioning") or {}),
    }


def _positioning(pos: dict) -> dict | None:
    """Board of the comp: {"rows", "cols", "units": [{key, name, icon, row, col}]}, row 0 = front row. OP.GG places
    each unit on its most common cell; a unit landing on a taken cell is left out. None when OP.GG has no board."""
    if not pos.get("available"):
        return None
    cols, rows = int(pos.get("columns") or 7), int(pos.get("rows") or 4)
    taken, units = set(), []
    for u in sorted(pos.get("units") or [], key=lambda x: x.get("displayOrder") or 0):
        cell, info = u.get("cell"), u.get("unit") or {}
        if not isinstance(cell, int) or not 0 <= cell < cols * rows or cell in taken or not info.get("key"):
            continue
        taken.add(cell)
        row = cell // cols if pos.get("displayRowOrder", "front_to_back") == "front_to_back" else rows - 1 - cell // cols
        units.append({"key": info["key"], "name": info.get("name"), "icon": info.get("imageUrl"), "row": row, "col": cell % cols})
    return {"rows": rows, "cols": cols, "units": units} if units else None


# ---------------------------------------------------------------- MetaTFT augment picks
def match_cluster(units: list[str], clusters: dict) -> str | None:
    """MetaTFT comp (cluster) with the most similar units (Jaccard >= 0.6), from comps_data cluster_details."""
    mine = set(units)
    best, score = None, 0.0
    for cid, c in (clusters or {}).items():
        theirs = {x.strip() for x in str(c.get("units_string") or "").split(",") if x.strip()}
        if theirs and mine:
            s = len(mine & theirs) / len(mine | theirs)
            if s > score:
                best, score = cid, s
    return best if score >= 0.6 else None


def augment_picks(cluster: str | None, tiers: dict) -> list[dict]:
    """[{"key", "tier"}] curated for a MetaTFT comp, best tier first."""
    rows = ((tiers or {}).get(str(cluster)) or {}).get("augments") or [] if cluster else []
    order = {"S": 0, "A": 1, "B": 2, "C": 3}
    return sorted(({"key": a.get("id"), "tier": a.get("tier")} for a in rows if a.get("id")), key=lambda a: order.get(a["tier"], 9))


def guide_augment_picks(deck: dict, lineups: list[dict]) -> list[tuple[str, str]]:
    """Use one closely matched Tencent guide, with the same carry and hero augment requirement."""
    units = {u["key"] for u in deck.get("units", []) if u.get("key")}
    carries = {u["key"] for u in deck.get("units", []) if u.get("key") and u.get("isCore")}
    hero = ((deck.get("heroAugment") or {}).get("key") or "").lower()
    best, best_score = [], 0.0
    for lineup in lineups:
        try:
            guide = json.loads(lineup.get("detail") or "", strict=False)
        except (ValueError, TypeError):
            continue
        if not isinstance(guide, dict):
            continue
        board = guide.get("hero_location") or []
        guide_units = {u["hero_id"] for u in board if u.get("hero_id")}
        guide_carries = {u.get("hero_id") for u in board if u.get("is_carry_hero")}
        if not carries & guide_carries:
            continue
        picks = guide.get("hexbuff") or {}
        ids = [(key.strip(), label) for field, label in (("recomm", "首选"), ("replace", "备选"))
               for key in (picks.get(field) or "").split(",") if key.strip()]
        required = {key.lower() for key, _ in ids if "heroaugment" in key.lower()}
        if required != ({hero} if hero else set()):
            continue
        score = len(units & guide_units) / len(units | guide_units)
        if score >= 0.6 and score > best_score and ids:
            best, best_score = ids, score
    return best
