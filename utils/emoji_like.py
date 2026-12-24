"""感知中枢 · 智能贴表情引擎（整合入站轻互动，兼容扁平与嵌套配置，修复多项边界 bug）。"""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import dataclass, field
import json
import math
import random
import re
from typing import Any
import uuid

from astrbot.api import logger

DEFAULT_EMOTIONS_MAPPING: list[str] = [
    "开心：2 74 109 272 295 305 318 319 324 339",
    "得意：4 16 28 29 99 101 178 269 270 277 283 299 307 336 426",
    "害羞：6 20 21",
    "难过：5 34 35 36 37 173 264 265 267 425",
    "纠结：106 176 262 263 270",
    "生气：11 26 31 105",
    "惊讶：3 325",
    "疑惑：32 268",
    "恳求：111 353",
    "可怕：1 286",
    "尴尬：100 306 342 344 347",
    "无语：46 97 181 271 281 284 287 312 352 357 427",
    "恶心：19 59 323",
    "无聊：8 25 285 293",
]

SAFE_FALLBACK_IDS: tuple[int, ...] = (2, 4, 20, 21, 74, 99, 109, 178, 272, 277, 295, 305, 318, 324, 325)


def _clamp_float(raw: Any, default: float, low: float, high: float) -> float:
    try:
        if isinstance(raw, bool):
            return default
        val = float(raw)
        if not math.isfinite(val):
            return default
    except (TypeError, ValueError):
        return default
    return max(low, min(high, val))


def parse_emotion_mapping(items: Any) -> dict[str, list[int]]:
    """同时兼容中文冒号 `：` 与英文冒号 `:`，过滤非法 ID 并去重。"""
    result: dict[str, list[int]] = {}
    if not isinstance(items, (list, tuple)):
        return result
    for raw in items:
        line = str(raw or "").strip()
        if not line:
            continue
        sep = "：" if "：" in line else (":" if ":" in line else "")
        if not sep:
            logger.warning("[感知中枢:贴表情] 无法解析情感映射项（缺少冒号）: %s", line)
            continue
        label, values = line.split(sep, 1)
        label = label.strip()
        ids: list[int] = []
        for tok in re.split(r"[\s,，;；]+", values.strip()):
            if not tok:
                continue
            try:
                eid = int(tok)
                if 1 <= eid <= 999999 and eid not in ids:
                    ids.append(eid)
            except ValueError:
                pass
        if label and ids:
            result[label] = ids
    return result


@dataclass(frozen=True)
class EmojiLikeSettings:
    enabled: bool = False
    emoji_follow_prob: float = 0.1
    emoji_like_prob: float = 0.03
    emoji_interval: float = 0.4
    max_emoji_count: int = 10
    judge_provider_id: str = ""
    emotions_mapping_list: tuple[str, ...] = field(default_factory=lambda: tuple(DEFAULT_EMOTIONS_MAPPING))
    excluded_sessions: frozenset[str] = field(default_factory=frozenset)

    @classmethod
    def from_config(cls, cfg: Mapping[str, Any] | None) -> "EmojiLikeSettings":
        """兼容感知中枢扁平键（emoji_like_*）与嵌套字典两种写法。"""
        raw = cfg if isinstance(cfg, Mapping) else {}
        if isinstance(raw.get("emoji_like"), Mapping):
            sub = raw["emoji_like"]
        else:
            sub = raw

        def _pick(flat_key: str, short_key: str, default: Any) -> Any:
            if flat_key in raw:
                return raw[flat_key]
            if short_key in sub:
                return sub[short_key]
            return default

        mapping_raw = _pick("emoji_like_emotions_mapping_list", "emotions_mapping_list", None)
        if not isinstance(mapping_raw, list) or not mapping_raw:
            mapping_tuple = tuple(DEFAULT_EMOTIONS_MAPPING)
        else:
            mapping_tuple = tuple(str(x).strip() for x in mapping_raw if str(x).strip())

        excl = _pick("emoji_like_excluded_sessions", "excluded_sessions", []) or []
        excl_set = (
            frozenset(str(x).strip() for x in excl if str(x).strip())
            if isinstance(excl, (list, tuple, set))
            else frozenset()
        )
        try:
            max_cnt = max(1, min(20, int(_pick("emoji_like_max_emoji_count", "max_emoji_count", 10))))
        except (TypeError, ValueError):
            max_cnt = 10

        return cls(
            enabled=bool(_pick("emoji_like_enabled", "enabled", False)),
            emoji_follow_prob=_clamp_float(_pick("emoji_like_follow_prob", "emoji_follow_prob", 0.1), 0.1, 0.0, 1.0),
            emoji_like_prob=_clamp_float(_pick("emoji_like_like_prob", "emoji_like_prob", 0.03), 0.03, 0.0, 1.0),
            emoji_interval=_clamp_float(_pick("emoji_like_interval", "emoji_interval", 0.4), 0.4, 0.05, 5.0),
            max_emoji_count=max_cnt,
            judge_provider_id=str(_pick("emoji_like_judge_provider_id", "judge_provider_id", "") or "").strip(),
            emotions_mapping_list=mapping_tuple,
            excluded_sessions=excl_set,
        )


class EmojiLikeEngine:
    """负责情感判断、有效表情 ID 抽取与 QQ 消息贴表情（全平台安全守卫）。"""

    def __init__(self, context: Any, cfg: Mapping[str, Any] | None = None):
        self.context = context
        self.settings = EmojiLikeSettings.from_config(cfg)
        self.mapping: dict[str, list[int]] = parse_emotion_mapping(self.settings.emotions_mapping_list)
        self.labels: list[str] = list(self.mapping.keys())
        self.valid_pool: list[int] = (
            list(dict.fromkeys(eid for ids in self.mapping.values() for eid in ids)) or list(SAFE_FALLBACK_IDS)
        )
        self._tasks: set[asyncio.Task[Any]] = set()

    def configure(self, cfg: Mapping[str, Any] | None) -> None:
        self.settings = EmojiLikeSettings.from_config(cfg)
        self.mapping = parse_emotion_mapping(self.settings.emotions_mapping_list)
        self.labels = list(self.mapping.keys())
        self.valid_pool = (
            list(dict.fromkeys(eid for ids in self.mapping.values() for eid in ids)) or list(SAFE_FALLBACK_IDS)
        )
        if not self.settings.enabled:
            # 关闭开关时立即取消尚未发出的后台贴表情任务，防止关闭后仍冒出迟到贴表情
            for t in list(self._tasks):
                if not t.done():
                    t.cancel()

    def is_still_enabled_for(self, event: Any) -> bool:
        """发送前复检开关与排除会话（不检查 event.is_stopped()，避免误伤读空气拦截后的正常静默贴表情）。"""
        if not self.settings.enabled:
            return False
        if event.get_platform_name() != "aiocqhttp":
            return False
        umo = str(event.unified_msg_origin)
        gid = event.get_group_id()
        scope = f"{event.get_platform_id()}:GroupMessage:{gid}" if gid else umo
        if umo in self.settings.excluded_sessions or scope in self.settings.excluded_sessions:
            return False
        return True

    def is_allowed(self, event: Any) -> bool:
        if not self.is_still_enabled_for(event) or event.is_stopped():
            return False
        sender = str(event.get_sender_id() or "").strip()
        self_id = str(event.get_self_id() or "").strip()
        if sender and self_id and sender == self_id:
            return False
        return True

    def pick_emoji_ids(self, emotion: str | None, need_count: int = 1) -> list[int]:
        count = max(1, min(int(need_count or 1), self.settings.max_emoji_count))
        if emotion:
            for label in self.labels:
                if label in emotion:
                    pool = self.mapping.get(label) or []
                    if pool:
                        chosen = random.sample(pool, k=min(count, len(pool)))
                        if len(chosen) < count:
                            extras = [x for x in self.valid_pool if x not in chosen]
                            if extras:
                                chosen.extend(random.sample(extras, k=min(count - len(chosen), len(extras))))
                        return chosen
        return random.sample(self.valid_pool, k=min(count, len(self.valid_pool)))

    def _get_judge_provider(self, umo: str | None = None):
        provider = None
        if self.settings.judge_provider_id and hasattr(self.context, "get_provider_by_id"):
            provider = self.context.get_provider_by_id(self.settings.judge_provider_id)
        if provider is None and hasattr(self.context, "get_using_provider"):
            provider = self.context.get_using_provider(umo)
        return provider

    @staticmethod
    def _parse_llm_emotion(text: str) -> str | None:
        cleaned = str(text or "").strip()
        if not cleaned:
            return None
        match = re.match(r"^```(?:\w*)\r?\n?(.*?)\r?\n?```$", cleaned, re.DOTALL)
        if match:
            cleaned = match.group(1).strip()
        try:
            data = json.loads(cleaned)
        except json.JSONDecodeError:
            m_obj = re.search(r"\{[^{}]*\"emotion\"[^{}]*\}", cleaned, re.DOTALL)
            if not m_obj:
                return None
            try:
                data = json.loads(m_obj.group(0))
            except json.JSONDecodeError:
                return None
        if isinstance(data, dict):
            val = data.get("emotion")
            if isinstance(val, str) and val.strip():
                return val.strip()
        return None

    async def judge_emotion(
        self,
        event: Any,
        *,
        text: str = "",
        image_urls: list[str] | None = None,
    ) -> str | None:
        cached = event.get_extra("emotion")
        if cached and (not self.labels or cached in self.labels):
            return cached
        try:
            provider = self._get_judge_provider(event.unified_msg_origin)
            if provider is None:
                return None
            label_hint = (
                f"只能从以下情感标签中选择一个：{self.labels}\n"
                if self.labels
                else "请判断文本的主要情感，输出简短中文情感词。\n"
            )
            system_prompt = (
                "你是一个情感分析专家。\n"
                f"{label_hint}"
                "请严格按照 JSON 格式输出，不要包含任何多余内容。\n"
                '输出示例：{"emotion": "开心"}'
            )
            kwargs: dict[str, Any] = {
                "system_prompt": system_prompt,
                "prompt": f"文本内容：{text}",
                "image_urls": image_urls,
                "session_id": f"perc_emoji_{uuid.uuid4().hex[:12]}",
                "persist": False,
            }
            try:
                resp = await provider.text_chat(**kwargs)
            except TypeError:
                kwargs.pop("persist", None)
                kwargs.pop("session_id", None)
                resp = await provider.text_chat(**kwargs)
            emotion = self._parse_llm_emotion(getattr(resp, "completion_text", ""))
            if emotion:
                event.set_extra("emotion", emotion)
            return emotion
        except Exception as exc:
            logger.warning("[感知中枢:贴表情] 情感分析失败: %s", exc)
            return None

    async def apply_emoji_like(
        self,
        event: Any,
        emoji_ids: list[int],
        message_id: int | str | None = None,
        *,
        respect_excluded: bool = False,
        should_continue: Any = None,
    ) -> int:
        if not self.settings.enabled:
            return 0
        if respect_excluded and not self.is_still_enabled_for(event):
            return 0
        if callable(should_continue) and not should_continue():
            return 0
        bot = getattr(event, "bot", None)
        if bot is None or not hasattr(bot, "set_msg_emoji_like"):
            return 0
        mid = message_id or getattr(getattr(event, "message_obj", None), "message_id", None)
        if not mid:
            return 0
        deduped = list(dict.fromkeys(int(x) for x in emoji_ids if str(x).isdigit()))[: self.settings.max_emoji_count]
        if not deduped:
            return 0
        logger.info("[感知中枢:贴表情] 贴表情: %s", deduped)
        ok_count = 0
        for idx, eid in enumerate(deduped):
            if idx > 0:
                await asyncio.sleep(self.settings.emoji_interval)
                if not self.settings.enabled:
                    break
                if respect_excluded and not self.is_still_enabled_for(event):
                    break
                if callable(should_continue) and not should_continue():
                    break
            try:
                await bot.set_msg_emoji_like(message_id=mid, emoji_id=eid, set=True)
                ok_count += 1
            except Exception as exc:
                logger.warning("[感知中枢:贴表情] 贴表情 %s 失败: %s", eid, exc)
        return ok_count

    def spawn_active_like(self, event: Any, text: str, *, should_continue: Any = None) -> None:
        async def _worker():
            try:
                emotion = await self.judge_emotion(event, text=text)
                if not emotion:
                    return
                # 模型返回后再复检开关、排除群及会话休眠状态，堵住中途关闭的竞态窗口
                if not self.is_still_enabled_for(event):
                    return
                if callable(should_continue) and not should_continue():
                    return
                ids = self.pick_emoji_ids(emotion, need_count=1)
                await self.apply_emoji_like(
                    event,
                    ids,
                    respect_excluded=True,
                    should_continue=should_continue,
                )
            except Exception as exc:
                logger.warning("[感知中枢:贴表情] 后台贴表情异常: %s", exc)

        task = asyncio.create_task(_worker())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        tasks = list(self._tasks)
        self._tasks.clear()
        for t in tasks:
            if not t.done():
                t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
