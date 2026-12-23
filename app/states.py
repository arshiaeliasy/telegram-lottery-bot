"""وضعیت‌های گفتگوی چندمرحله‌ای (FSM)."""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class NewCampaign(StatesGroup):
    title = State()
    description = State()
    channel = State()
    prizes = State()
    confirm = State()


class AddPrizes(StatesGroup):
    prizes = State()