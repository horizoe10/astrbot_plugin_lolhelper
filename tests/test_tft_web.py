"""OP.GG TFT comps page parsing (lolhelper.tft_web)."""

import json

from lolhelper.tft_web import augment_picks, detail_request, match_cluster, parse_comps, parse_detail, tags


def _page(value: dict, tables: dict) -> str:
    payload = json.dumps({"payload": {"tables": tables, "value": value}}, ensure_ascii=False, separators=(",", ":"))
    chunk = json.dumps("x:" + payload, ensure_ascii=False)[1:-1]  # escaped like a Next.js flight chunk
    return f'<script>self.__next_f.push([1,"{chunk}"])</script>'


def _comp(name, score, **kw):
    return {"id": name, "name": name, "stats": {"tier": "S", "score": score, "avgPlacement": 4.0, "count": 10},
            "units": [{"champion": 0, "items": [0], "star": 3, "isCore": True}], "traits": [{"trait": 0, "count": 2, "style": 2}],
            "requirementBadges": [], **kw}


def test_comps_follow_the_site():
    tables = {"champions": [{"key": "DA_Ahri19"}], "traits": [{"key": "DA_KDA19"}], "items": [{"key": "DA_InfinityEdge"}]}
    value = {"generation": {"patch": "19.1b"}, "metadata": {"gameCount": 3003100}, "comps": [
        _comp("low", 3.1, isReroll=True, strategyLevel=7, difficulty=1),
        _comp("hero augment", 9.9, requirementBadges=[{"type": "augment", "key": "A", "name": "救生员值班中"}]),
        _comp("top", 4.0, isReroll=False, strategyLevel=8, difficulty=3),
    ]}
    decks, meta = parse_comps(_page(value, tables))
    assert [d["name"]["zh_CN"] for d in decks] == ["hero augment", "top", "low"]  # by OP score
    assert meta["patch"] == "19.1b" and meta["gameStatCounts"] == 3003100
    assert decks[0]["heroAugment"]["name"] == "救生员值班中" and tags(decks[0])[-1] == {"text": "英雄强化", "k": "hero"}
    top = decks[1]
    assert top["units"][0] == {"key": "DA_Ahri19", "items": ["DA_InfinityEdge"], "tier": 3, "isCore": True}
    assert top["traits"][0]["style"] == 1  # site bronze (2) -> MCP bronze (1)
    assert [t["text"] for t in tags(top)] == ["快速升级 8", "困难"]
    assert [t["text"] for t in tags(decks[2])] == ["追三星 7", "简单"]
    assert json.loads(detail_request("top", meta))[0]["locale"] == "zh-cn"


def test_page_without_comps():
    assert parse_comps("<html></html>") is None


def _item(key, name):
    return {"key": key, "name": name, "imageUrl": f"https://x/{key}.png"}


def test_comp_detail():
    rod, emblem = _item("Rod", "无用大棒"), _item("ManagerEmblem", "经纪人纹章")
    guide = {
        "conditions": {"emblem": {"item": emblem, "observedRate": 0.135}},
        "coreComponents": [{"item": "$1:data:guide:extra:0", "copies": 4}],
        "extra": [rod],
        "itemPriority": [{
            "unit": {"key": "DA_19_Ahri", "name": "阿狸"}, "priority": 100,
            "core": [{"item": _item("JG", "珠光护手"), "delta": 0.36, "deltaText": "+0.4"}],
            "optional": [{"item": _item("GeniusEmblem", "天才纹章"), "itemCategory": "emblem", "delta": -0.1, "holdRate": 0.0497}],
            "artifact": [{"item": _item("Wither", "枯萎珠宝"), "delta": 0.3141}],
            "radiant": [{"item": _item("RadSpear", "光明版朔极之矛"), "avgPlacement": 3.7168, "scoreValue": 0.55}],
        }],
    }
    text = '0:{}\n1:' + json.dumps({"ok": True, "data": {"guide": guide}}, ensure_ascii=False) + "\n"
    d = parse_detail(text)
    assert [(e["name"], e["rate"]) for e in d["emblems"]] == [("经纪人纹章", 0.135), ("天才纹章", 0.0497)]
    assert d["components"] == [{"key": "Rod", "name": "无用大棒", "icon": "https://x/Rod.png", "copies": 4}]
    p = d["priority"][0]
    assert p["priority"] == 100 and p["core"][0]["v"] == "+0.4" and p["optional"][0]["v"] == "-0.10"
    assert d["artifacts"][0]["items"][0]["v"] == "+0.31" and p["radiant"][0]["v"] == "3.72"
    assert parse_detail('1:{"ok":false,"reason":"invalid"}') is None


def test_positioning_board():
    from lolhelper.tft_web import _positioning

    pos = {"available": True, "columns": 7, "rows": 4, "displayRowOrder": "front_to_back", "units": [
        {"unit": {"key": "A"}, "cell": 3, "displayOrder": 0},
        {"unit": {"key": "B"}, "cell": 3, "displayOrder": 1},  # same cell: left out
        {"unit": {"key": "C"}, "cell": 27, "displayOrder": 2},
    ]}
    board = _positioning(pos)
    assert [(u["key"], u["row"], u["col"]) for u in board["units"]] == [("A", 0, 3), ("C", 3, 6)]
    assert _positioning({"available": False, "reason": "source_unavailable"}) is None


def test_augment_picks_follow_the_closest_metatft_comp():
    clusters = {"1": {"units_string": "A, B, C, D, E"}, "2": {"units_string": "A, B, X, Y, Z"}}
    assert match_cluster(["A", "B", "C", "D"], clusters) == "1"
    assert match_cluster(["A", "Q", "R", "S"], clusters) is None  # too different
    tiers = {"1": {"augments": [{"id": "Late", "tier": "A"}, {"id": "Best", "tier": "S"}]}}
    assert augment_picks("1", tiers) == [{"key": "Best", "tier": "S"}, {"key": "Late", "tier": "A"}]
    assert augment_picks(None, tiers) == []
