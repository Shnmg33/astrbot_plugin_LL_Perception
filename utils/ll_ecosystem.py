"""LL 系列轻量联邦状态探测（供感知中枢 / 表达中枢设置页与状态命令复用）。"""
from __future__ import annotations

from typing import Any

ECOSYSTEM_SPEC: tuple[tuple[str, str, str], ...] = (
    ("astrbot_plugin_life_core", "生命中枢", "作息·精力·记忆·世界"),
    ("astrbot_plugin_LL_Perception", "感知中枢", "入站读空气·戳·贴表情·协同"),
    ("astrbot_plugin_LL_Expression", "表达中枢", "话量·颜文字·分段·附件槽"),
    ("astrbot_plugin_LL_Memes", "表情图库", "独立图库·收发表情包"),
    ("astrbot_plugin_LL_Notes", "生活宝石匣", "独立日记·笔记·相册"),
)


def collect_ll_ecosystem(context: Any, self_name: str = "") -> list[dict[str, Any]]:
    getter = getattr(context, "get_all_stars", None)
    star_map: dict[str, Any] = {}
    if callable(getter):
        try:
            for star in getter() or ():
                name = str(getattr(star, "name", "") or "")
                if name:
                    star_map[name] = star
        except Exception:
            pass

    items: list[dict[str, Any]] = []
    for pid, label, role in ECOSYSTEM_SPEC:
        meta = star_map.get(pid)
        installed = meta is not None
        activated = bool(getattr(meta, "activated", True)) if installed else False
        ver = str(getattr(meta, "version", "") or "") if installed else ""
        if installed and activated:
            status = "active"
            status_text = f"运行中 {ver}".strip()
        elif installed:
            status = "disabled"
            status_text = "已停用"
        else:
            status = "missing"
            status_text = "未安装"
        items.append(
            {
                "id": pid,
                "name": label,
                "role": role,
                "installed": installed,
                "activated": activated,
                "version": ver,
                "current": pid == self_name,
                "status": status,
                "status_text": status_text,
            }
        )
    return items


def format_ecosystem_line(context: Any, self_name: str = "") -> str:
    items = collect_ll_ecosystem(context, self_name)
    bits = []
    for it in items:
        if it["current"]:
            continue
        mark = "✓" if it["activated"] else ("○" if it["installed"] else "×")
        bits.append(f"{it['name']}{mark}")
    return "｜".join(bits)
