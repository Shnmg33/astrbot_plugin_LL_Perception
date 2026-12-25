"""连接 Life Mesh 生命中枢（优先）与旧版泠汐日程表（回退），统一仲裁读空气、群主动发言及戳一戳/贴表情作息。"""
import asyncio
from dataclasses import dataclass, field
import math
from typing import Any

NAME = "astrbot_plugin_LL_Perception"
LIFE_CORE = "astrbot_plugin_life_core"
CALENDAR = "astrbot_plugin_lingxi_schedule"
DEFAULTS = {"respect_availability": True}
SLEEP_PRESENCE_LEVELS = frozenset({"sleep", "blocked"})


@dataclass(frozen=True)
class _BridgeActionRequest:
    actor_id: str
    scope: str
    action_kind: str
    initiator: str = "system"
    sender_id: str = ""
    is_group: bool = False
    is_direct_mention: bool = False
    is_admin: bool = False
    meta: dict[str, Any] = field(default_factory=dict)
    payload: dict[str, Any] = field(default_factory=dict)


def settings(config):
    stored = config.get("calendar_integration", {})
    if not isinstance(stored, dict):
        stored = {}
    return {key: stored.get(key, default) is not False for key, default in DEFAULTS.items()}


def plugin_instance(context, name):
    getter = getattr(context, "get_all_stars", None)
    if not callable(getter):
        return None
    return next(
        (
            star.star_cls
            for star in (getter() or [])
            if getattr(star, "name", "") == name and getattr(star, "activated", True) and getattr(star, "star_cls", None)
        ),
        None,
    )


def enabled(context, option):
    plugin = plugin_instance(context, NAME)
    return settings(getattr(plugin, "config", {}))[option]


def _resolve_life_core(core_plugin):
    if core_plugin is None:
        return None
    return getattr(core_plugin, "runtime", None) or getattr(core_plugin, "core", None)


def _coerce_score(value: Any, default: float = 80.0) -> float:
    """将精力/社交电量转为有限浮点数；保留 0/0.0，仅在缺失、空值、布尔或非有限值时回退默认值。"""
    if value is None or isinstance(value, bool):
        return default
    if isinstance(value, str) and not value.strip():
        return default
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    return num if math.isfinite(num) else default


def _resolve_actor_id(core: Any, scope: str, account: str = "") -> str:
    if hasattr(core, "resolve_actor"):
        resolved = core.resolve_actor(str(account or ""), str(scope or ""))
        if resolved:
            return str(resolved)
    return str(getattr(core, "primary_actor", "") or "luoxi")


def _read_schedule_presence(core: Any, actor_id: str, scope: str, is_group: bool) -> dict[str, Any] | None:
    """读取 Life Mesh schedule/presence 槽位（带 include_inertia，区分活跃睡眠与已结束余韵）。"""
    board = getattr(core, "board", None)
    getter = getattr(board, "get_slots_fast", None)
    if not callable(getter):
        return None
    try:
        slots, _ = getter(
            actor_ids=[actor_id],
            namespaces=["schedule"],
            viewer_actor_id=actor_id,
            scope=str(scope or ""),
            is_group=is_group,
            include_inertia=True,
        )
    except TypeError:
        try:
            slots, _ = getter(
                actor_ids=[actor_id],
                namespaces=["schedule"],
                viewer_actor_id=actor_id,
                scope=str(scope or ""),
                is_group=is_group,
            )
        except Exception:
            return None
    except Exception:
        return None
    for slot in slots or []:
        if slot.get("namespace") == "schedule" and slot.get("key") == "presence":
            return slot
    return None


def _presence_level(slot: dict[str, Any] | None) -> str:
    """提取活跃 presence 槽位的 level；余韵（inertia）或缺失时视为 free。"""
    if not isinstance(slot, dict):
        return "free"
    if str(slot.get("state") or "").strip().lower() == "inertia":
        return "free"
    payload = slot.get("payload")
    if not isinstance(payload, dict):
        return "free"
    return str(payload.get("level") or "free").strip().lower()


def _presence_is_sleeping(slot: dict[str, Any] | None) -> bool:
    """仅当 presence 槽位处于非 inertia 状态且 level 为 sleep/blocked 时判定为睡眠/深睡中。"""
    return _presence_level(slot) in SLEEP_PRESENCE_LEVELS


def connection_status(context) -> tuple[bool, str]:
    """返回 (是否已接入作息/日程系统, 中文来源说明)。"""
    core_plugin = plugin_instance(context, LIFE_CORE)
    if _resolve_life_core(core_plugin) is not None:
        return True, "已接入 Life Mesh 生命中枢（自动读取作息睡眠、专注边界、精力与社交电量）。"
    cal_plugin = plugin_instance(context, CALENDAR)
    if cal_plugin is not None and callable(getattr(cal_plugin, "proactive_schedule", None)):
        return True, "已接入泠汐日程表。"
    return False, "当前实例未加载生命中枢或日程表，此开关暂时不会拦截发言或轻互动。"


def _life_core_state(context, scope: str, account: str = ""):
    core_plugin = plugin_instance(context, LIFE_CORE)
    core = _resolve_life_core(core_plugin)
    if core is None:
        return None
    try:
        actor_id = _resolve_actor_id(core, scope, account)
        is_group = ":GroupMessage:" in str(scope or "")
        req = _BridgeActionRequest(
            actor_id=actor_id,
            scope=str(scope or ""),
            action_kind="proactive_send:group_chat_plus",
            is_group=is_group,
        )
        decision = core.can_act(req)
        allow = bool(getattr(decision, "allow", True))
        reason = str(getattr(decision, "reason", "") or "")

        ctx: dict[str, Any] = {}
        try:
            slots, _ = core.board.get_slots_fast(
                actor_ids=[actor_id],
                namespaces=["schedule", "mood", "world"],
                viewer_actor_id=actor_id,
                scope=str(scope or ""),
                is_group=is_group,
            )
            for s in slots or []:
                ns, k, pl = s.get("namespace"), s.get("key"), s.get("payload") or {}
                if ns == "schedule" and k == "presence":
                    ctx["schedule"] = pl
                elif ns == "mood" and k == "current":
                    ctx["mood"] = pl
                    if allow and is_group:
                        energy = _coerce_score(pl.get("energy"), 80.0)
                        soc = _coerce_score(pl.get("social_battery"), 80.0)
                        if energy < 16.0 or soc < 18.0:
                            allow = False
                            reason = "low_energy_or_social_battery"
                elif ns == "world" and k == "location":
                    ctx["location"] = pl
        except Exception:
            pass
        return {"allow": allow, "reason": reason, "context": ctx}
    except Exception:
        return None


def allows_light_interaction_sync(
    context,
    scope: str,
    account: str = "",
    *,
    kind: str = "poke",
    sender_id: str = "",
) -> bool:
    """同步检查戳一戳 / 贴表情等轻互动是否符合 Life Mesh 作息（睡眠/深睡/冻结/静音一律拦截）。"""
    if not enabled(context, "respect_availability"):
        return True
    core_plugin = plugin_instance(context, LIFE_CORE)
    core = _resolve_life_core(core_plugin)
    if core is None:
        return True
    try:
        actor_id = _resolve_actor_id(core, scope, account)
        is_group = ":GroupMessage:" in str(scope or "")
        # 双保险 1：优先直查 schedule/presence 睡眠状态（排除已结束余韵 inertia），零副作用拦截浅睡/深睡
        presence_slot = _read_schedule_presence(core, actor_id, scope, is_group)
        level = _presence_level(presence_slot)
        if level in SLEEP_PRESENCE_LEVELS:
            return False

        # 双保险 2：权威策略仲裁（遵守冻结/静音/边界，以及可能未同步到 presence 的睡眠裁决）
        can_act = getattr(core, "can_act", None)
        if callable(can_act):
            if level in {"wake", "busy"}:
                # 在忙碌/清醒微阶段使用 proactive_send 探针只校验硬拦截（冻结/静音/睡眠/自设边界），
                # 避免消耗 life_schedule._last_busy_adv 的 15 分钟对话提示配额。
                req = _BridgeActionRequest(
                    actor_id=actor_id,
                    scope=str(scope or ""),
                    action_kind="proactive_send:light_interaction_probe",
                    initiator="system",
                    sender_id=str(sender_id or ""),
                    is_group=is_group,
                )
                decision = can_act(req)
                if not bool(getattr(decision, "allow", True)):
                    effect = str(getattr(decision, "effect", "") or "").upper()
                    reason = str(getattr(decision, "reason", "") or "").lower()
                    if effect == "DENY" or reason in {
                        "schedule_sleep",
                        "schedule_blocked",
                        "actor_self_quiet",
                        "guard_frozen",
                        "guard_muted",
                    }:
                        return False
            else:
                req = _BridgeActionRequest(
                    actor_id=actor_id,
                    scope=str(scope or ""),
                    action_kind=f"light_interaction:{str(kind or 'poke').strip() or 'poke'}",
                    initiator="system",
                    sender_id=str(sender_id or ""),
                    is_group=is_group,
                )
                decision = can_act(req)
                if not bool(getattr(decision, "allow", True)):
                    return False
        return True
    except Exception:
        return True


async def allows_light_interaction(
    context,
    scope: str,
    account: str = "",
    *,
    kind: str = "poke",
    sender_id: str = "",
) -> bool:
    """异步检查戳一戳 / 贴表情等轻互动是否符合作息（Life Mesh 优先，无 Life Mesh 时回退旧日程表）。"""
    if not enabled(context, "respect_availability"):
        return True
    core_plugin = plugin_instance(context, LIFE_CORE)
    if _resolve_life_core(core_plugin) is not None:
        return allows_light_interaction_sync(
            context, scope, account, kind=kind, sender_id=sender_id
        )
    plugin = plugin_instance(context, CALENDAR)
    method = getattr(plugin, "proactive_schedule", None)
    if method:
        try:
            state = await asyncio.wait_for(method(scope, account), 3)
            return state is None or bool(state.get("allow", True))
        except Exception:
            return False
    return True


async def calendar_state(context, scope, account=""):
    life_state = _life_core_state(context, scope, account)
    if life_state is not None:
        return life_state
    plugin = plugin_instance(context, CALENDAR)
    method = getattr(plugin, "proactive_schedule", None)
    if method:
        try:
            return await asyncio.wait_for(method(scope, account), 3)
        except Exception:
            return {"allow": False, "context": {}}
    return None


async def calendar_allows(context, scope):
    if not enabled(context, "respect_availability"):
        return True
    state = await calendar_state(context, scope)
    return state is None or bool(state.get("allow", True))
