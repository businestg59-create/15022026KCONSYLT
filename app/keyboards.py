from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

MANAGER_BUTTON_TEXT = "Подключить специалиста"
CALLBACK_MANAGER = "lead:manager"

CALLBACK_NEED_BOT = "lead:need:bot"
CALLBACK_NEED_SITE = "lead:need:site"
CALLBACK_NEED_AUTOMATION = "lead:need:automation"
CALLBACK_NEED_OTHER = "lead:need:other"

CALLBACK_BUDGET_30 = "lead:budget:up_to_30k"
CALLBACK_BUDGET_30_80 = "lead:budget:30_80k"
CALLBACK_BUDGET_80_150 = "lead:budget:80_150k"
CALLBACK_BUDGET_150_PLUS = "lead:budget:150_plus"

CALLBACK_DEADLINE_1_3 = "lead:deadline:1_3_days"
CALLBACK_DEADLINE_1_2_WEEKS = "lead:deadline:1_2_weeks"
CALLBACK_DEADLINE_MONTH = "lead:deadline:month"
CALLBACK_DEADLINE_NOT_URGENT = "lead:deadline:not_urgent"

CALLBACK_CONTACT_TG = "lead:contact:telegram"
CALLBACK_CONTACT_PHONE = "lead:contact:phone"
CALLBACK_CONTACT_CALL = "lead:contact:call"


def _with_manager(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            *rows,
            [InlineKeyboardButton(text=MANAGER_BUTTON_TEXT, callback_data=CALLBACK_MANAGER)],
        ]
    )


def need_keyboard() -> InlineKeyboardMarkup:
    return _with_manager(
        [
            [
                InlineKeyboardButton(text="Бот", callback_data=CALLBACK_NEED_BOT),
                InlineKeyboardButton(text="Сайт/лендинг", callback_data=CALLBACK_NEED_SITE),
            ],
            [
                InlineKeyboardButton(text="Автоматизация", callback_data=CALLBACK_NEED_AUTOMATION),
                InlineKeyboardButton(text="Другое", callback_data=CALLBACK_NEED_OTHER),
            ],
        ]
    )


def budget_keyboard() -> InlineKeyboardMarkup:
    return _with_manager(
        [
            [
                InlineKeyboardButton(text="до 30k", callback_data=CALLBACK_BUDGET_30),
                InlineKeyboardButton(text="Обсудить", callback_data=CALLBACK_BUDGET_30_80),
            ],
            [
                InlineKeyboardButton(text="80-150k", callback_data=CALLBACK_BUDGET_80_150),
                InlineKeyboardButton(text="150k+", callback_data=CALLBACK_BUDGET_150_PLUS),
            ],
        ]
    )


def deadline_keyboard() -> InlineKeyboardMarkup:
    return _with_manager(
        [
            [InlineKeyboardButton(text="срочно 1-3 дня", callback_data=CALLBACK_DEADLINE_1_3)],
            [InlineKeyboardButton(text="1-2 недели", callback_data=CALLBACK_DEADLINE_1_2_WEEKS)],
            [InlineKeyboardButton(text="в течение месяца", callback_data=CALLBACK_DEADLINE_MONTH)],
            [InlineKeyboardButton(text="Без спешки", callback_data=CALLBACK_DEADLINE_NOT_URGENT)],
        ]
    )


def contact_keyboard() -> InlineKeyboardMarkup:
    return _with_manager(
        [
            [
                InlineKeyboardButton(text="Написать", callback_data=CALLBACK_CONTACT_TG),
                InlineKeyboardButton(text="Позвонить", callback_data=CALLBACK_CONTACT_PHONE),
            ],
            [InlineKeyboardButton(text="Видеосозвон", callback_data=CALLBACK_CONTACT_CALL)],
        ]
    )


def manager_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=MANAGER_BUTTON_TEXT, callback_data=CALLBACK_MANAGER)],
        ]
    )
