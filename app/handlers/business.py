from __future__ import annotations

import html
import json
import logging
import random
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from aiogram import Bot, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BusinessConnection, CallbackQuery, Message
try:
    from aiogram.enums import ChatAction
except Exception:  # pragma: no cover
    # TODO: Keep compatibility with aiogram builds where ChatAction enum path/version differs.
    ChatAction = None

from app.config import Config
from app.db import Database, LeadInfo
from app.keyboards import (
    CALLBACK_BUDGET_150_PLUS,
    CALLBACK_BUDGET_30,
    CALLBACK_BUDGET_30_80,
    CALLBACK_BUDGET_80_150,
    CALLBACK_CONTACT_CALL,
    CALLBACK_CONTACT_PHONE,
    CALLBACK_CONTACT_TG,
    CALLBACK_DEADLINE_1_2_WEEKS,
    CALLBACK_DEADLINE_1_3,
    CALLBACK_DEADLINE_MONTH,
    CALLBACK_DEADLINE_NOT_URGENT,
    CALLBACK_MANAGER,
    CALLBACK_NEED_AUTOMATION,
    CALLBACK_NEED_BOT,
    CALLBACK_NEED_OTHER,
    CALLBACK_NEED_SITE,
    MANAGER_BUTTON_TEXT,
    budget_keyboard,
    contact_keyboard,
    deadline_keyboard,
    manager_keyboard,
    need_keyboard,
)
from app.rag.llm import classify_risk, generate_answer
from app.rag.store import RAGStore

logger = logging.getLogger(__name__)

STEP_WELCOME = 0
STEP_NEED = 1
STEP_BUDGET = 2
STEP_DEADLINE = 3
STEP_CONTACT_METHOD = 4
STEP_PHONE = 5
STEP_CALL_TIME = 6
STEP_DONE = 7
STEP_BRIEF = 8

MAX_USER_QUESTION_LEN = 2000
TEXT_NON_MESSAGE = "[non-text message]"

NEED_BOT = "бот"
NEED_SITE = "сайт"
NEED_AUTOMATION = "автоматизация"
NEED_OTHER = "другое"

BUDGET_30 = "до 30k"
BUDGET_30_80 = "Обсудить"
BUDGET_80_150 = "80-150k"
BUDGET_150_PLUS = "150k+"

DEADLINE_1_3 = "срочно 1-3 дня"
DEADLINE_1_2_WEEKS = "1-2 недели"
DEADLINE_MONTH = "в течение месяца"
DEADLINE_NOT_URGENT = "без спешки"

CONTACT_TG = "Написать"
CONTACT_PHONE = "Позвонить"
CONTACT_CALL = "Видеосозвон"

START_1 = "Здравствуйте! Я помощник команды “АИ Системы”. Быстро уточню задачу и передам её специалисту."
# Строже: "Здравствуйте. Помощник команды «АИ Системы». Зафиксирую задачу и передам профильному специалисту."
START_2 = "Пару коротких вопросов — и мы предложим оптимальный вариант. Начнём?"
NEED_Q = "С чего начнём — что вам нужно?"
WAIT = "Понял вас. Сейчас уточню детали."
CLARIFY = "Опишите задачу в 1-2 предложениях: что хотите получить на выходе?"
# Строже: "Опишите задачу кратко: какой результат нужен на выходе?"
CLARIFY_EX = "Пример: «бот для …, чтобы …»."
BRIEF_Q_BOT = (
    "Отличный выбор. Для чего нужен бот и что он должен делать?\n"
    "Коротко, 2-3 предложения.\n"
    "Пример: «бот принимает заявки из Telegram и отправляет их в CRM»."
)
BRIEF_Q_SITE = (
    "Принято. Для чего нужен сайт/лендинг и какое действие должен совершать посетитель?\n"
    "Коротко, 2-3 предложения.\n"
    "Пример: «лендинг услуги с заявкой на консультацию и квизом»."
)
BRIEF_Q_AUTOMATION = (
    "Понял. Что хотите автоматизировать и какой результат нужен на выходе?\n"
    "Коротко, 2-3 предложения.\n"
    "Пример: «автосбор заявок из почты в CRM + уведомление в Telegram»."
)
BRIEF_Q_OTHER = (
    "Понял задачу. Опишите, что именно нужно и какой итог ожидаете.\n"
    "Коротко, 2-3 предложения.\n"
    "Пример: «нужно решение под внутренний процесс команды и отчётность»."
)
BUDGET_Q = "Чтобы сразу предложить реалистичный вариант, подскажите комфортный бюджет на старт."
DEADLINE_Q = "По срокам как удобнее? Если есть фиксированный дедлайн, напишите дату."
CONTACT_Q = "Как удобнее продолжить: Написать, Позвонить или Видеосозвон?"
# Строже: "Уточните удобный канал связи: Написать, Позвонить или Видеосозвон."
PHONE_Q = "Напишите номер телефона в формате +7XXXXXXXXXX."
PHONE_ERR = "Не похоже на номер РФ. Пришлите в формате +7XXXXXXXXXX."
DONE = "Отлично, всё зафиксировал и передал специалисту. Вернёмся с ответом в ближайшее рабочее время."
# Строже: "Данные зафиксированы и переданы специалисту. Вернёмся с ответом в ближайшее рабочее время."
ESCALATE = "Понимаю вас. Передаю диалог ответственному — он подключится и поможет решить вопрос."
MANAGER = "Подключаю специалиста 👤 Напишите 2-3 строки: цель, что уже есть, и желаемый срок."
CTA = "Чтобы точнее попасть в решение, напишите: цель / что уже есть / срок."
# Строже: "Для точного старта напишите: цель / что уже есть / срок."
SESSION_GREETING_COOLDOWN = timedelta(hours=12)

ALLOWED_NEED = {NEED_BOT, NEED_SITE, NEED_AUTOMATION, NEED_OTHER}
ALLOWED_BUDGET = {BUDGET_30, BUDGET_30_80, BUDGET_80_150, BUDGET_150_PLUS}
ALLOWED_DEADLINE = {DEADLINE_1_3, DEADLINE_1_2_WEEKS, DEADLINE_MONTH, DEADLINE_NOT_URGENT}
ALLOWED_CONTACT = {CONTACT_TG, CONTACT_PHONE, CONTACT_CALL}

HUMAN_REQUEST_PATTERNS = (
    "оператор",
    "менеджер",
    "человек",
    "живой",
    "свяжите",
    "позовите",
    "переключите",
    "не бот",
    "хочу поговорить",
    "передай руководителю",
)

NEGATIVE_HARD_PATTERNS = (
    "мошенники",
    "обман",
    "развод",
    "верните деньги",
    "обманули",
    "суд",
    "прокуратур",
    "роспотребнадзор",
    "заявление",
    "жалоба",
    "претензия",
)

NEGATIVE_SOFT_PATTERNS = (
    "плохой сервис",
    "вы достали",
    "ужас",
    "ненавижу",
    "не нравится",
    "разочарован",
)

PROFANITY_PATTERNS = ("идиот", "тупые", "сука", "блять", "хер", "долбо", "уроды")

CALLBACK_TO_VALUE = {
    CALLBACK_NEED_BOT: NEED_BOT,
    CALLBACK_NEED_SITE: NEED_SITE,
    CALLBACK_NEED_AUTOMATION: NEED_AUTOMATION,
    CALLBACK_NEED_OTHER: NEED_OTHER,
    CALLBACK_BUDGET_30: BUDGET_30,
    CALLBACK_BUDGET_30_80: BUDGET_30_80,
    CALLBACK_BUDGET_80_150: BUDGET_80_150,
    CALLBACK_BUDGET_150_PLUS: BUDGET_150_PLUS,
    CALLBACK_DEADLINE_1_3: DEADLINE_1_3,
    CALLBACK_DEADLINE_1_2_WEEKS: DEADLINE_1_2_WEEKS,
    CALLBACK_DEADLINE_MONTH: DEADLINE_MONTH,
    CALLBACK_DEADLINE_NOT_URGENT: DEADLINE_NOT_URGENT,
    CALLBACK_CONTACT_TG: CONTACT_TG,
    CALLBACK_CONTACT_PHONE: CONTACT_PHONE,
    CALLBACK_CONTACT_CALL: CONTACT_CALL,
}


def _safe_text(message: Message) -> str:
    text = (message.text or message.caption or "").strip()
    return text or TEXT_NON_MESSAGE


def _get_user_identity(message: Message) -> tuple[str | None, str | None]:
    username = None
    full_name = None

    if message.from_user:
        username = message.from_user.username
        full_name = message.from_user.full_name

    chat = getattr(message, "chat", None)
    if chat:
        username = username or getattr(chat, "username", None)
        full_name = full_name or getattr(chat, "full_name", None)
        if not full_name:
            first = getattr(chat, "first_name", None)
            last = getattr(chat, "last_name", None)
            full_name = " ".join([x for x in [first, last] if x]) or full_name

    return username, full_name


def _is_greeting_only(text: str) -> bool:
    low = (text or "").strip().lower()
    if not low or low == TEXT_NON_MESSAGE:
        return True
    compact = re.sub(r"[^\w\s]+", " ", low, flags=re.UNICODE)
    compact = re.sub(r"\s+", " ", compact).strip()
    if not compact:
        return True
    tokens = compact.split()
    greetings = {
        "привет",
        "здравствуйте",
        "здравствуй",
        "добрый",
        "день",
        "вечер",
        "утро",
        "hi",
        "hello",
        "hey",
    }
    ping_phrases = {
        "работаете",
        "вы работаете",
        "на связи",
        "вы на связи",
        "вы тут",
        "вы здесь",
    }
    ping_tokens = {"вы", "на", "связи", "работаете", "тут", "здесь"}
    if compact in ping_phrases:
        return True
    if len(tokens) <= 5 and all(t in greetings or t in ping_tokens for t in tokens):
        return True
    return False


def maybe_add_micro_wow(text: str, risk: dict[str, Any] | None = None) -> str:
    if not text:
        return text
    if risk:
        if bool(risk.get("negative")) or bool(risk.get("need_human")):
            return text
        if str(risk.get("urgency") or "").lower() == "high":
            return text
    if random.random() >= 0.05:
        return text
    return f"{text}\n\nСделаем красиво 😉"


def _admin_contact_link(username: str | None, chat_id: int) -> str:
    if username:
        return f"https://t.me/{username}"
    return f"tg://user?id={chat_id}"


def _unique_urls(urls: list[str | None]) -> list[str]:
    out: list[str] = []
    seen = set()
    for url in urls:
        if not url:
            continue
        if url in seen:
            continue
        seen.add(url)
        out.append(url)
    return out


def _normalize_need(text: str) -> str:
    t = (text or "").strip().lower()
    if "бот" in t:
        return NEED_BOT
    if "сайт" in t or "лендинг" in t:
        return NEED_SITE
    if "авто" in t:
        return NEED_AUTOMATION
    if "друг" in t:
        return NEED_OTHER
    return t


def _normalize_budget(text: str) -> str:
    t = (text or "").strip().lower().replace("–", "-")
    if ("до" in t) or ("30" in t and "80" not in t):
        return BUDGET_30
    if "обсуд" in t:
        return BUDGET_30_80
    if "30" in t and "80" in t:
        return BUDGET_30_80
    if "80" in t and "150" in t:
        return BUDGET_80_150
    if "150" in t or "+" in t:
        return BUDGET_150_PLUS
    return t


def _normalize_deadline(text: str) -> str:
    t = (text or "").strip().lower().replace("–", "-")
    if "1-3" in t or "срочно" in t or "дня" in t:
        return DEADLINE_1_3
    if "1-2" in t or "нед" in t:
        return DEADLINE_1_2_WEEKS
    if "месяц" in t:
        return DEADLINE_MONTH
    if "не гор" in t or "без спеш" in t:
        return DEADLINE_NOT_URGENT
    return t


def _normalize_contact(text: str) -> str:
    t = (text or "").strip().lower()
    if "напис" in t or "telegram" in t or "телеграм" in t:
        return CONTACT_TG
    if "позвон" in t or "тел" in t:
        return CONTACT_PHONE
    if "видео" in t or "соз" in t:
        return CONTACT_CALL
    return t


def _extract_phone(text: str) -> str | None:
    if not text:
        return None
    digits = re.sub(r"\D+", "", text)
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    if len(digits) == 11 and digits.startswith("7"):
        return f"+{digits}"
    return None


def _lead_state_text(lead: LeadInfo | None) -> str:
    if not lead:
        return "-"
    return json.dumps(
        {
            "step": lead.step,
            "need": lead.need,
            "task_brief": lead.task_brief,
            "budget": lead.budget,
            "deadline": lead.deadline,
            "contact_method": lead.contact_method,
            "phone": lead.phone,
            "call_time": lead.call_time,
        },
        ensure_ascii=False,
    )


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _should_send_session_greeting(lead: LeadInfo | None, is_new_client: bool, now_utc: datetime) -> bool:
    if is_new_client:
        return True
    if not lead:
        return True
    last_client_at = _parse_iso_datetime(lead.last_client_at)
    if not last_client_at:
        return True
    return (now_utc - last_client_at) >= SESSION_GREETING_COOLDOWN


def _with_prefix(prefix: str | None, body: str) -> str:
    body_clean = (body or "").strip()
    if not prefix:
        return body_clean
    prefix_clean = prefix.strip()
    return f"{prefix_clean}\n\n{body_clean}" if body_clean else prefix_clean


def _brief_question_by_need(need: str | None) -> str:
    if need == NEED_BOT:
        return BRIEF_Q_BOT
    if need == NEED_SITE:
        return BRIEF_Q_SITE
    if need == NEED_AUTOMATION:
        return BRIEF_Q_AUTOMATION
    return BRIEF_Q_OTHER


def _should_critical_escalate(risk: dict[str, Any]) -> bool:
    confidence = float(risk.get("confidence", 0.0) or 0.0)
    return (
        bool(risk.get("need_human"))
        or str(risk.get("urgency", "")).lower() == "high"
        or (bool(risk.get("negative")) and confidence >= 0.6)
    )


def _rule_based_risk(text: str) -> dict[str, Any] | None:
    low = (text or "").lower()

    if any(p in low for p in HUMAN_REQUEST_PATTERNS):
        return {
            "need_human": True,
            "negative": False,
            "urgency": "high",
            "reason": "Прямой запрос на человека/оператора",
            "confidence": 0.95,
        }

    if any(p in low for p in NEGATIVE_HARD_PATTERNS) or any(p in low for p in PROFANITY_PATTERNS):
        return {
            "need_human": True,
            "negative": True,
            "urgency": "high",
            "reason": "Сильный негатив/конфликт",
            "confidence": 0.9,
        }

    if any(p in low for p in NEGATIVE_SOFT_PATTERNS):
        return {
            "need_human": False,
            "negative": True,
            "urgency": "medium",
            "reason": "Негатив средней силы",
            "confidence": 0.55,
        }

    return None


async def _send_business_message(
    bot: Bot,
    business_connection_id: str,
    chat_id: int,
    text: str,
    reply_markup=None,
) -> None:
    await bot.send_message(
        chat_id=chat_id,
        text=text,
        reply_markup=reply_markup,
        business_connection_id=business_connection_id,
    )


async def _send_typing(
    bot: Bot,
    business_connection_id: str,
    chat_id: int,
) -> None:
    action = ChatAction.TYPING if ChatAction is not None else "typing"
    try:
        await bot.send_chat_action(
            chat_id=chat_id,
            action=action,
            business_connection_id=business_connection_id,
        )
    except Exception:
        logger.debug("Typing action failed bcid=%s chat_id=%s", business_connection_id, chat_id)


async def _send_admin_message_guaranteed(
    bot: Bot,
    db: Database,
    config: Config,
    business_connection_id: str,
    text: str,
) -> bool:
    candidates = await db.get_admin_chat_candidates(
        business_connection_id=business_connection_id,
        env_admin_chat_id=config.admin_chat_id,
    )
    if not candidates:
        logger.error("Admin alert dropped: no admin chat candidates bcid=%s", business_connection_id)
        return False

    for chat_id in candidates:
        try:
            await bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML")
            return True
        except TelegramBadRequest as exc:
            if "entity" not in str(exc).lower():
                logger.exception(
                    "Failed to send admin alert with HTML to chat_id=%s bcid=%s",
                    chat_id,
                    business_connection_id,
                )
                continue
            logger.warning(
                "Admin alert HTML parse failed, retrying without parse_mode chat_id=%s bcid=%s",
                chat_id,
                business_connection_id,
            )
            try:
                await bot.send_message(chat_id=chat_id, text=text, parse_mode=None)
                logger.warning("Admin alert sent without HTML parse_mode chat_id=%s bcid=%s", chat_id, business_connection_id)
                return True
            except Exception:
                logger.exception("Failed to send plain admin alert to chat_id=%s bcid=%s", chat_id, business_connection_id)
        except Exception:
            logger.exception("Failed to send admin alert with HTML to chat_id=%s bcid=%s", chat_id, business_connection_id)
    logger.error("Admin alert dropped: all destinations failed bcid=%s", business_connection_id)
    return False


async def _ensure_connection_info(bot: Bot, db: Database, business_connection_id: str) -> None:
    existing = await db.get_connection(business_connection_id)
    if existing:
        return

    try:
        info = await bot.get_business_connection(business_connection_id)
        await db.upsert_connection(
            business_connection_id=info.id,
            owner_user_id=info.user.id if info.user else 0,
            owner_user_chat_id=info.user_chat_id,
            can_reply=bool(info.can_reply),
        )
        if info.user_chat_id:
            await db.set_connection_admin_chat_id(info.id, info.user_chat_id)
            await db.set_admin_chat_id(info.user_chat_id)
    except Exception:
        logger.exception("Failed to fetch business_connection info bcid=%s", business_connection_id)


async def _notify_new_client(
    bot: Bot,
    db: Database,
    config: Config,
    business_connection_id: str,
    client_chat_id: int,
    username: str | None,
    full_name: str | None,
    text: str,
) -> None:
    username_text = f"@{username}" if username else "нет username"
    link = _admin_contact_link(username, client_chat_id)
    safe_full_name = html.escape(full_name or "без имени")
    safe_message = html.escape(text[:1200])

    notify_text = (
        "Новый клиент\n"
        f"Клиент: <b>{safe_full_name}</b> ({username_text})\n"
        f"Профиль: {link}\n"
        f"chat_id: <code>{client_chat_id}</code> | bcid: <code>{business_connection_id}</code>\n"
        f"Первое сообщение: {safe_message}"
    )
    await _send_admin_message_guaranteed(bot, db, config, business_connection_id, notify_text)


async def _notify_cannot_reply(
    bot: Bot,
    db: Database,
    config: Config,
    business_connection_id: str,
    client_chat_id: int,
    username: str | None,
    full_name: str | None,
    text: str,
) -> None:
    username_text = f"@{username}" if username else "нет username"
    link = _admin_contact_link(username, client_chat_id)
    safe_full_name = html.escape(full_name or "без имени")
    safe_message = html.escape(text[:1200])

    notify_text = (
        "Проблема с доступом к ответам\n"
        f"Клиент: <b>{safe_full_name}</b> ({username_text})\n"
        f"Профиль: {link}\n"
        f"chat_id: <code>{client_chat_id}</code> | bcid: <code>{business_connection_id}</code>\n"
        f"Сообщение: {safe_message}\n\n"
        "Проверьте права бота в Telegram Business: Reply/Manage messages."
    )
    await _send_admin_message_guaranteed(bot, db, config, business_connection_id, notify_text)


async def _notify_risk_to_admin(
    bot: Bot,
    db: Database,
    config: Config,
    business_connection_id: str,
    client_chat_id: int,
    full_name: str | None,
    username: str | None,
    text: str,
    lead: LeadInfo | None,
    reason: str,
    urgency: str,
    need_human: bool,
    negative: bool,
) -> None:
    should_alert = await db.mark_escalation(
        business_connection_id,
        client_chat_id,
        reason=reason or "Эскалация по сообщению клиента",
        urgency=urgency or "high",
        last_message=text,
        cooldown_minutes=10,
    )
    if not should_alert:
        return

    username_text = f"@{username}" if username else "нет username"
    link = _admin_contact_link(username, client_chat_id)
    lead_state = html.escape(_lead_state_text(lead))
    safe_full_name = html.escape(full_name or "без имени")
    safe_reason = html.escape(reason or "-")
    safe_message = html.escape(text[:1200])
    urgency_norm = (urgency or "").lower()
    is_critical = urgency_norm == "high" or need_human or any(p in text.lower() for p in PROFANITY_PATTERNS)
    title = "Критичный диалог" if is_critical else "Негатив в диалоге"

    alert_text = (
        f"{title}\n"
        f"Клиент: <b>{safe_full_name}</b> ({username_text})\n"
        f"Профиль: {link}\n"
        f"chat_id: <code>{client_chat_id}</code> | bcid: <code>{business_connection_id}</code>\n"
        f"Причина: <i>{safe_reason}</i>\n"
        f"urgency: <b>{urgency_norm or '-'}</b>\n"
        f"need_human: <b>{need_human}</b>, negative: <b>{negative}</b>\n"
        f"Текст: {safe_message}\n"
        f"lead_state: {lead_state}"
    )
    await _send_admin_message_guaranteed(bot, db, config, business_connection_id, alert_text)


async def _escalate_to_human(
    bot: Bot,
    db: Database,
    config: Config,
    business_connection_id: str,
    client_chat_id: int,
    full_name: str | None,
    username: str | None,
    text: str,
    lead: LeadInfo | None,
    reason: str,
    urgency: str,
    need_human: bool,
    negative: bool,
    prefix: str | None = None,
) -> None:
    await _send_business_message(
        bot,
        business_connection_id,
        client_chat_id,
        _with_prefix(prefix, f"{ESCALATE}\n\n{MANAGER}"),
        reply_markup=manager_keyboard(),
    )
    await _notify_risk_to_admin(
        bot=bot,
        db=db,
        config=config,
        business_connection_id=business_connection_id,
        client_chat_id=client_chat_id,
        full_name=full_name,
        username=username,
        text=text,
        lead=lead,
        reason=reason,
        urgency=urgency,
        need_human=need_human,
        negative=negative,
    )


async def _finalize_lead(
    bot: Bot,
    db: Database,
    config: Config,
    business_connection_id: str,
    client_chat_id: int,
) -> None:
    lead = await db.get_lead(business_connection_id, client_chat_id)
    need_text = lead.need if lead else None
    task_brief_text = lead.task_brief if lead else None
    budget_text = lead.budget if lead else None
    deadline_text = lead.deadline if lead else None
    call_time_text = lead.call_time if lead else None
    contact_text = lead.contact_method if lead else None
    phone_text = lead.phone if lead else None
    if call_time_text and not deadline_text:
        timeline_line = f"• Видеосозвон: {call_time_text}"
    else:
        timeline_line = f"• Срок: {deadline_text or call_time_text or 'уточним'}"

    await _send_business_message(
        bot,
        business_connection_id,
        client_chat_id,
        (
            "Что зафиксировал:\n"
            f"• Цель/задача: {task_brief_text or need_text or 'уточним'}\n"
            f"• Бюджет: {budget_text or 'обсудим'}\n"
            f"{timeline_line}\n"
            f"• Контакт: {contact_text or 'уточним'}{f' ({phone_text})' if phone_text else ''}\n\n"
            "Если что-то не так — напишите корректировку одним сообщением.\n\n"
            f"{DONE}"
        ),
        reply_markup=manager_keyboard(),
    )

    if lead:
        await _send_admin_message_guaranteed(
            bot=bot,
            db=db,
            config=config,
            business_connection_id=business_connection_id,
            text=(
                "Лид собран\n"
                f"chat_id: <code>{client_chat_id}</code> | bcid: <code>{business_connection_id}</code>\n"
                f"Данные: {html.escape(_lead_state_text(lead))}"
            ),
        )


async def _handle_rag_entry(
    bot: Bot,
    db: Database,
    config: Config,
    rag_store: RAGStore,
    business_connection_id: str,
    client_chat_id: int,
    client_text: str,
    lead: LeadInfo,
    response_prefix: str | None = None,
) -> None:
    question = client_text[:MAX_USER_QUESTION_LEN]
    await _send_typing(bot, business_connection_id, client_chat_id)

    retrieved = await rag_store.search(question, 6)
    if not retrieved:
        await _send_business_message(
            bot,
            business_connection_id,
            client_chat_id,
            _with_prefix(
                response_prefix,
                f"{WAIT}\n\n{CLARIFY}\n{CLARIFY_EX}\n\n{NEED_Q}",
            ),
            reply_markup=need_keyboard(),
        )
        await db.update_lead_fields(
            business_connection_id,
            client_chat_id,
            step=STEP_NEED,
            last_client_message=question,
            rag_sources=[],
        )
        return

    answer = await generate_answer(
        config=config,
        question=question,
        retrieved_chunks=retrieved,
        lead_context={"step": lead.step},
    )
    source_urls = _unique_urls([item.source_url for item in retrieved])

    await _send_business_message(
        bot=bot,
        business_connection_id=business_connection_id,
        chat_id=client_chat_id,
        text=_with_prefix(response_prefix, f"{WAIT}\n\n{answer}"),
        reply_markup=need_keyboard(),
    )
    await db.update_lead_fields(
        business_connection_id,
        client_chat_id,
        step=STEP_NEED,
        last_client_message=question,
        rag_sources=source_urls,
    )


async def _handle_lead_flow(
    bot: Bot,
    db: Database,
    config: Config,
    rag_store: RAGStore,
    business_connection_id: str,
    client_chat_id: int,
    client_text: str,
    lead: LeadInfo,
    response_prefix: str | None = None,
) -> None:
    text = (client_text or "").strip()
    step = lead.step

    if step <= STEP_WELCOME:
        inferred_need = _normalize_need(text)
        if inferred_need in ALLOWED_NEED:
            await db.update_lead_fields(business_connection_id, client_chat_id, need=inferred_need, step=STEP_BRIEF)
            await _send_business_message(
                bot,
                business_connection_id,
                client_chat_id,
                _with_prefix(response_prefix, _brief_question_by_need(inferred_need)),
                reply_markup=manager_keyboard(),
            )
            return

    if step == STEP_NEED:
        value = _normalize_need(text)
        if value not in ALLOWED_NEED:
            await _send_business_message(
                bot,
                business_connection_id,
                client_chat_id,
                _with_prefix(response_prefix, f"{NEED_Q}\nВыберите вариант на кнопках или напишите одним сообщением."),
                reply_markup=need_keyboard(),
            )
            return
        await db.update_lead_fields(business_connection_id, client_chat_id, need=value, step=STEP_BRIEF)
        await _send_business_message(
            bot,
            business_connection_id,
            client_chat_id,
            _with_prefix(response_prefix, _brief_question_by_need(value)),
            reply_markup=manager_keyboard(),
        )
        return

    if step == STEP_BRIEF:
        task_brief = text[:1500] if text else ""
        if len(task_brief.strip()) < 5:
            await _send_business_message(
                bot,
                business_connection_id,
                client_chat_id,
                _with_prefix(response_prefix, "Расскажите чуть подробнее, 2-3 предложения. Это нужно, чтобы предложить точный вариант."),
                reply_markup=manager_keyboard(),
            )
            return
        await db.update_lead_fields(business_connection_id, client_chat_id, task_brief=task_brief, step=STEP_BUDGET)
        await _send_business_message(
            bot,
            business_connection_id,
            client_chat_id,
            _with_prefix(
                response_prefix,
                maybe_add_micro_wow(
                    "Спасибо, зафиксировал задачу. " + BUDGET_Q + "\nПример: до 30k / Обсудить / 80-150k / 150k+."
                ),
            ),
            reply_markup=budget_keyboard(),
        )
        return

    if step == STEP_BUDGET:
        value = _normalize_budget(text)
        if value not in ALLOWED_BUDGET:
            await _send_business_message(
                bot,
                business_connection_id,
                client_chat_id,
                _with_prefix(response_prefix, "Чтобы двигаться дальше, выберите бюджет на кнопках: до 30k / Обсудить / 80-150k / 150k+."),
                reply_markup=budget_keyboard(),
            )
            return
        await db.update_lead_fields(business_connection_id, client_chat_id, budget=value, step=STEP_DEADLINE)
        await _send_business_message(
            bot,
            business_connection_id,
            client_chat_id,
            _with_prefix(response_prefix, "Отлично, бюджет зафиксировал. " + DEADLINE_Q + "\nПример: 1-2 недели или 25.03.2026."),
            reply_markup=deadline_keyboard(),
        )
        return

    if step == STEP_DEADLINE:
        value = _normalize_deadline(text)
        if value not in ALLOWED_DEADLINE:
            await _send_business_message(
                bot,
                business_connection_id,
                client_chat_id,
                _with_prefix(
                    response_prefix,
                    "Пожалуйста, выберите срок на кнопках или напишите дедлайн датой в формате ДД.ММ.ГГГГ.",
                ),
                reply_markup=deadline_keyboard(),
            )
            return
        await db.update_lead_fields(business_connection_id, client_chat_id, deadline=value, step=STEP_CONTACT_METHOD)
        await _send_business_message(
            bot,
            business_connection_id,
            client_chat_id,
            _with_prefix(response_prefix, "Принял по срокам. " + CONTACT_Q),
            reply_markup=contact_keyboard(),
        )
        return

    if step == STEP_CONTACT_METHOD:
        value = _normalize_contact(text)
        if value not in ALLOWED_CONTACT:
            await _send_business_message(
                bot,
                business_connection_id,
                client_chat_id,
                _with_prefix(response_prefix, "Пожалуйста, выберите один вариант: Написать, Позвонить или Видеосозвон."),
                reply_markup=contact_keyboard(),
            )
            return

        await db.update_lead_fields(business_connection_id, client_chat_id, contact_method=value)

        if value == CONTACT_PHONE:
            await db.update_lead_fields(business_connection_id, client_chat_id, step=STEP_PHONE)
            await _send_business_message(
                bot,
                business_connection_id,
                client_chat_id,
                _with_prefix(response_prefix, "Принял: Позвонить. " + PHONE_Q),
                reply_markup=manager_keyboard(),
            )
            return

        if value == CONTACT_CALL:
            await db.update_lead_fields(business_connection_id, client_chat_id, step=STEP_CALL_TIME)
            await _send_business_message(
                bot,
                business_connection_id,
                client_chat_id,
                _with_prefix(
                    response_prefix,
                    "Принял: Видеосозвон. Напишите удобные день и время, например: завтра 15:30 (МСК).",
                ),
                reply_markup=manager_keyboard(),
            )
            return

        await db.update_lead_fields(business_connection_id, client_chat_id, step=STEP_DONE)
        await _finalize_lead(bot, db, config, business_connection_id, client_chat_id)
        return

    if step == STEP_PHONE:
        phone = _extract_phone(text)
        if not phone:
            await _send_business_message(
                bot,
                business_connection_id,
                client_chat_id,
                _with_prefix(response_prefix, PHONE_ERR),
                reply_markup=manager_keyboard(),
            )
            return
        await db.update_lead_fields(business_connection_id, client_chat_id, phone=phone, step=STEP_DONE)
        await _finalize_lead(bot, db, config, business_connection_id, client_chat_id)
        return

    if step == STEP_CALL_TIME:
        call_time = text[:200] if text else None
        if not call_time:
            await _send_business_message(
                bot,
                business_connection_id,
                client_chat_id,
                _with_prefix(
                    response_prefix,
                    "Чтобы передать заявку специалисту, укажите удобные день и время для видеосозвона.",
                ),
                reply_markup=manager_keyboard(),
            )
            return
        await db.update_lead_fields(business_connection_id, client_chat_id, call_time=call_time, step=STEP_DONE)
        await _finalize_lead(bot, db, config, business_connection_id, client_chat_id)
        return

    await _handle_rag_entry(
        bot=bot,
        db=db,
        config=config,
        rag_store=rag_store,
        business_connection_id=business_connection_id,
        client_chat_id=client_chat_id,
        client_text=client_text,
        lead=lead,
        response_prefix=response_prefix,
    )


async def _process_client_text(
    bot: Bot,
    db: Database,
    config: Config,
    rag_store: RAGStore,
    business_connection_id: str,
    client_chat_id: int,
    client_text: str,
    username: str | None,
    full_name: str | None,
    session_greeting: bool = False,
) -> None:
    question = client_text[:MAX_USER_QUESTION_LEN]
    greeting_prefix = f"{START_1}\n\n{START_2}" if session_greeting else None
    question_is_greeting_only = _is_greeting_only(question)

    lead = await db.get_lead(business_connection_id, client_chat_id)
    if lead is None:
        lead = await db.create_or_reset_lead(business_connection_id, client_chat_id)
    elif session_greeting:
        lead = await db.create_or_reset_lead(business_connection_id, client_chat_id)

    now_utc = _utc_now()
    await db.update_lead_fields(
        business_connection_id,
        client_chat_id,
        last_client_message=question,
        last_client_at=now_utc,
    )

    if session_greeting and question_is_greeting_only:
        await db.update_lead_fields(
            business_connection_id,
            client_chat_id,
            step=STEP_NEED,
        )
        await _send_business_message(
            bot,
            business_connection_id,
            client_chat_id,
            _with_prefix(greeting_prefix, f"{NEED_Q}\nВыберите вариант на кнопках или напишите одним сообщением."),
            reply_markup=need_keyboard(),
        )
        return

    if question == MANAGER_BUTTON_TEXT:
        await _escalate_to_human(
            bot=bot,
            db=db,
            config=config,
            business_connection_id=business_connection_id,
            client_chat_id=client_chat_id,
            full_name=full_name,
            username=username,
            text=question,
            lead=lead,
            reason="Запрос на человека (кнопка/текст)",
            urgency="high",
            need_human=True,
            negative=False,
            prefix=greeting_prefix,
        )
        return

    rule_risk = _rule_based_risk(question)
    if rule_risk is None and config.openai_api_key:
        try:
            ai_risk = await classify_risk(config, question)
            if isinstance(ai_risk, dict) and ai_risk:
                rule_risk = ai_risk
        except Exception:
            logger.exception("Risk classification failed, fallback to rule-based only")

    if rule_risk and _should_critical_escalate(rule_risk):
        await _escalate_to_human(
            bot=bot,
            db=db,
            config=config,
            business_connection_id=business_connection_id,
            client_chat_id=client_chat_id,
            full_name=full_name,
            username=username,
            text=question,
            lead=lead,
            reason=str(rule_risk.get("reason") or "Эскалация по сообщению клиента"),
            urgency=str(rule_risk.get("urgency") or "high"),
            need_human=bool(rule_risk.get("need_human")),
            negative=bool(rule_risk.get("negative")),
            prefix=greeting_prefix,
        )
        return

    if rule_risk and bool(rule_risk.get("negative")):
        await _notify_risk_to_admin(
            bot=bot,
            db=db,
            config=config,
            business_connection_id=business_connection_id,
            client_chat_id=client_chat_id,
            full_name=full_name,
            username=username,
            text=question,
            lead=lead,
            reason=str(rule_risk.get("reason") or "Негатив клиента"),
            urgency="medium",
            need_human=False,
            negative=True,
        )
        await _send_business_message(
            bot,
            business_connection_id,
            client_chat_id,
            _with_prefix(
                greeting_prefix,
                (
                    "Понимаю вас. Давайте решим вопрос конструктивно.\n\n"
                    "Могу сразу подключить специалиста. "
                    "Чтобы продолжить по сценарию, уточните, что сейчас приоритетно: Бот, Сайт/лендинг, Автоматизация или Другое."
                ),
            ),
            reply_markup=need_keyboard(),
        )
        await db.update_lead_fields(business_connection_id, client_chat_id, step=STEP_NEED)
        return

    await _handle_lead_flow(
        bot=bot,
        db=db,
        config=config,
        rag_store=rag_store,
        business_connection_id=business_connection_id,
        client_chat_id=client_chat_id,
        client_text=question,
        lead=lead,
        response_prefix=greeting_prefix,
    )


def build_business_router(db: Database, config: Config) -> Router:
    router = Router(name="business")
    rag_store = RAGStore(config)

    @router.business_connection()
    async def on_business_connection(event: BusinessConnection, bot: Bot) -> None:
        try:
            await db.upsert_connection(
                business_connection_id=event.id,
                owner_user_id=event.user.id if event.user else 0,
                owner_user_chat_id=event.user_chat_id,
                can_reply=bool(event.can_reply),
            )
            if event.user_chat_id:
                await db.set_connection_admin_chat_id(event.id, event.user_chat_id)
                await db.set_admin_chat_id(event.user_chat_id)
        except Exception:
            logger.exception("Failed to process business_connection update")

    @router.callback_query()
    async def on_business_callback(callback: CallbackQuery, bot: Bot) -> None:
        data = (callback.data or "").strip()
        if not data.startswith("lead:"):
            return

        msg = callback.message
        if not isinstance(msg, Message):
            await callback.answer("Не удалось обработать выбор. Напишите ответ текстом.")
            return
        if not msg.business_connection_id:
            await callback.answer("Кнопка недоступна в этом чате.")
            return

        bcid = msg.business_connection_id
        client_chat_id = msg.chat.id
        username, full_name = _get_user_identity(msg)

        try:
            await callback.answer()
            if data == CALLBACK_MANAGER:
                lead = await db.get_lead(bcid, client_chat_id)
                await _escalate_to_human(
                    bot=bot,
                    db=db,
                    config=config,
                    business_connection_id=bcid,
                    client_chat_id=client_chat_id,
                    full_name=full_name,
                    username=username,
                    text="Нажал кнопку «Подключить специалиста»",
                    lead=lead,
                    reason="Запрос на человека (callback)",
                    urgency="high",
                    need_human=True,
                    negative=False,
                )
                return

            value = CALLBACK_TO_VALUE.get(data)
            if not value:
                return

            lead = await db.get_lead(bcid, client_chat_id)
            if lead is None:
                lead = await db.create_or_reset_lead(bcid, client_chat_id)
            await _handle_lead_flow(
                bot=bot,
                db=db,
                config=config,
                rag_store=rag_store,
                business_connection_id=bcid,
                client_chat_id=client_chat_id,
                client_text=value,
                lead=lead,
            )
        except Exception:
            logger.exception("Failed to process business callback bcid=%s chat_id=%s", bcid, client_chat_id)
            try:
                await callback.answer("Не получилось обработать выбор. Попробуйте еще раз или напишите ответ текстом.")
            except Exception:
                logger.debug("Failed to answer callback error bcid=%s chat_id=%s", bcid, client_chat_id)

    @router.business_message()
    async def on_business_message(message: Message, bot: Bot) -> None:
        if not message.business_connection_id:
            logger.warning("business_message without business_connection_id")
            return

        bcid = message.business_connection_id
        client_chat_id = message.chat.id
        message_id = message.message_id
        text = _safe_text(message)
        username, full_name = _get_user_identity(message)

        try:
            await _ensure_connection_info(bot=bot, db=db, business_connection_id=bcid)

            is_fresh_message = await db.mark_client_message_processed(
                business_connection_id=bcid,
                client_chat_id=client_chat_id,
                message_id=message_id,
                update_id=None,
            )
            if not is_fresh_message:
                logger.info(
                    "Skip duplicate business message bcid=%s chat_id=%s message_id=%s",
                    bcid,
                    client_chat_id,
                    message_id,
                )
                return

            is_new_client = await db.touch_client(
                business_connection_id=bcid,
                client_chat_id=client_chat_id,
                username=username,
                full_name=full_name,
            )
            lead_before = await db.get_lead(bcid, client_chat_id)
            should_session_greet = _should_send_session_greeting(
                lead=lead_before,
                is_new_client=is_new_client,
                now_utc=_utc_now(),
            )
            if is_new_client:
                await _notify_new_client(
                    bot=bot,
                    db=db,
                    config=config,
                    business_connection_id=bcid,
                    client_chat_id=client_chat_id,
                    username=username,
                    full_name=full_name,
                    text=text,
                )

            connection = await db.get_connection(bcid)
            if not connection or not connection.can_reply:
                await _notify_cannot_reply(
                    bot=bot,
                    db=db,
                    config=config,
                    business_connection_id=bcid,
                    client_chat_id=client_chat_id,
                    username=username,
                    full_name=full_name,
                    text=text,
                )
                return

            await _process_client_text(
                bot=bot,
                db=db,
                config=config,
                rag_store=rag_store,
                business_connection_id=bcid,
                client_chat_id=client_chat_id,
                client_text=text,
                username=username,
                full_name=full_name,
                session_greeting=should_session_greet,
            )
        except Exception:
            logger.exception("Failed to process business_message bcid=%s chat_id=%s", bcid, client_chat_id)

    @router.edited_business_message()
    async def on_edited_business_message(message: Message) -> None:
        logger.info(
            "edited_business_message received: bcid=%s chat_id=%s msg_id=%s",
            message.business_connection_id,
            message.chat.id,
            message.message_id,
        )

    return router
