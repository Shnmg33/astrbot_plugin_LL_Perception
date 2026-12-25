"""感知中枢互动频度 4 档快捷预设（供 Web 设置页与 /感知 频度 指令共用）。"""
from __future__ import annotations

import math
from typing import Any, Mapping

FREQUENCY_PRESETS: tuple[dict[str, Any], ...] = (
    {
        "id": "silent",
        "label": "潜水静默",
        "short": "潜水",
        "aliases": ("潜水", "潜水静默", "静默", "低", "1", "silent"),
        "summary": "通过设置开关关闭群冷场主动、注意力/质量/拟人加权、戳一戳与贴表情，插话与接话归零，只在被明确 @ 或叫到唤醒词时回应。",
        "stats": "插话 0% · 接话 0% · 关主动/戳/贴表情",
        "values": {
            "enable_proactive_chat": False,
            "initial_probability": 0.0,
            "after_reply_probability": 0.0,
            "attention_increased_probability": 0.0,
            "enable_attention_mechanism": False,
            "enable_message_quality_scoring": False,
            "enable_humanize_mode": False,
            "at_all_message_mode": "normal",
            "proactive_probability": 0.0,
            "proactive_cooldown_duration": 3600,
            "reply_density_max_replies": 2,
            "poke_gameplay_enabled": False,
            "poke_message_mode": "ignore",
            "poke_follow_probability": 0.0,
            "enable_poke_after_reply": False,
            "poke_after_reply_probability": 0.0,
            "emoji_like_enabled": False,
            "emoji_like_follow_prob": 0.0,
            "emoji_like_like_prob": 0.0,
        },
    },
    {
        "id": "quiet",
        "label": "安静克制",
        "short": "安静",
        "aliases": ("安静", "安静克制", "克制", "偏低", "2", "quiet"),
        "summary": "偶尔自然插话、不抢话，冷场很少主动冒泡，开启轻量戳一戳与贴表情（日常推荐基准）。",
        "stats": "插话 2% · 接话 30% · 主动 2% · 轻贴表情",
        "values": {
            "enable_proactive_chat": True,
            "initial_probability": 0.02,
            "after_reply_probability": 0.30,
            "attention_increased_probability": 0.45,
            "enable_attention_mechanism": True,
            "enable_message_quality_scoring": False,
            "enable_humanize_mode": False,
            "at_all_message_mode": "skip_probability",
            "proactive_probability": 0.02,
            "proactive_cooldown_duration": 1800,
            "reply_density_max_replies": 3,
            "poke_gameplay_enabled": True,
            "poke_message_mode": "bot_only",
            "poke_follow_probability": 0.10,
            "enable_poke_after_reply": True,
            "poke_after_reply_probability": 0.15,
            "emoji_like_enabled": True,
            "emoji_like_follow_prob": 0.08,
            "emoji_like_like_prob": 0.02,
        },
    },
    {
        "id": "active",
        "label": "自然活跃",
        "short": "活跃",
        "aliases": ("活跃", "自然活跃", "自然", "偏高", "3", "active"),
        "summary": "聊起来接梗顺畅，冷场适度暖场，开启注意力/消息质量/拟人与贴表情，保持舒服的群聊活人感。",
        "stats": "插话 6% · 接话 55% · 主动 8% · 贴表情开",
        "values": {
            "enable_proactive_chat": True,
            "initial_probability": 0.06,
            "after_reply_probability": 0.55,
            "attention_increased_probability": 0.60,
            "enable_attention_mechanism": True,
            "enable_message_quality_scoring": True,
            "enable_humanize_mode": True,
            "at_all_message_mode": "skip_probability",
            "proactive_probability": 0.08,
            "proactive_cooldown_duration": 1200,
            "reply_density_max_replies": 5,
            "poke_gameplay_enabled": True,
            "poke_message_mode": "bot_only",
            "poke_follow_probability": 0.15,
            "enable_poke_after_reply": True,
            "poke_after_reply_probability": 0.25,
            "emoji_like_enabled": True,
            "emoji_like_follow_prob": 0.12,
            "emoji_like_like_prob": 0.04,
        },
    },
    {
        "id": "lively",
        "label": "话痨热场",
        "short": "话痨",
        "aliases": ("话痨", "话痨热场", "热场", "高", "4", "lively"),
        "summary": "群聊氛围组高频互动与贴表情（仍受双机防接龙上限与表达中枢分段护栏约束）。",
        "stats": "插话 15% · 接话 80% · 主动 20% · 高频贴表情",
        "values": {
            "enable_proactive_chat": True,
            "initial_probability": 0.15,
            "after_reply_probability": 0.80,
            "attention_increased_probability": 0.75,
            "enable_attention_mechanism": True,
            "enable_message_quality_scoring": True,
            "enable_humanize_mode": True,
            "at_all_message_mode": "skip_probability",
            "proactive_probability": 0.20,
            "proactive_cooldown_duration": 600,
            "reply_density_max_replies": 8,
            "poke_gameplay_enabled": True,
            "poke_message_mode": "bot_only",
            "poke_follow_probability": 0.25,
            "enable_poke_after_reply": True,
            "poke_after_reply_probability": 0.35,
            "emoji_like_enabled": True,
            "emoji_like_follow_prob": 0.20,
            "emoji_like_like_prob": 0.08,
        },
    },
)


def _same_value(actual: Any, expected: Any) -> bool:
    if isinstance(expected, bool):
        return type(actual) is bool and actual is expected
    if isinstance(expected, (int, float)) and not isinstance(actual, bool):
        try:
            return math.isclose(float(actual), float(expected), rel_tol=0.0, abs_tol=1e-6)
        except (TypeError, ValueError):
            return False
    return actual == expected


def find_frequency_preset(query: str) -> dict[str, Any] | None:
    token = str(query or "").strip().lower()
    if not token:
        return None
    for preset in FREQUENCY_PRESETS:
        if token == preset["id"].lower() or token in (a.lower() for a in preset["aliases"]):
            return preset
    return None


def match_frequency_preset(config: Mapping[str, Any]) -> dict[str, Any] | None:
    for preset in FREQUENCY_PRESETS:
        if all(_same_value(config.get(k), v) for k, v in preset["values"].items()):
            return preset
    return None


def public_presets() -> list[dict[str, Any]]:
    return [
        {
            "id": p["id"],
            "label": p["label"],
            "short": p["short"],
            "summary": p["summary"],
            "stats": p["stats"],
            "values": dict(p["values"]),
        }
        for p in FREQUENCY_PRESETS
    ]


def format_frequency_summary(config: Mapping[str, Any]) -> str:
    matched = match_frequency_preset(config)
    name = matched["label"] if matched else "自定义"
    init_p = float(config.get("initial_probability", 0.0) or 0.0) * 100
    after_p = float(config.get("after_reply_probability", 0.0) or 0.0) * 100
    attn_p = float(config.get("attention_increased_probability", 0.0) or 0.0) * 100
    proactive_on = bool(config.get("enable_proactive_chat", False))
    proactive_p = float(config.get("proactive_probability", 0.0) or 0.0) * 100
    density = int(config.get("reply_density_max_replies", 3) or 0)
    pro_str = f"冷场主动 {proactive_p:.1f}%".replace(".0%", "%") if proactive_on else "冷场主动 关闭"
    init_str = f"{init_p:.1f}%".replace(".0%", "%")
    after_str = f"{after_p:.1f}%".replace(".0%", "%")
    attn_str = f"{attn_p:.1f}%".replace(".0%", "%")
    return f"{name}（插话 {init_str}｜接话 {after_str}｜注意力 {attn_str}｜{pro_str}｜5分钟密度上限 {density}）"
