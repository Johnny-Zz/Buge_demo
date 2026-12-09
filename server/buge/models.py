from datetime import date, datetime, time
from typing import Literal
from zoneinfo import ZoneInfo
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

TZ = ZoneInfo('Asia/Shanghai')
Status = Literal['todo', 'doing', 'done', 'cancelled']


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid')


class TaskInput(Input):
    title: str = Field(min_length=1, max_length=200)
    deadline_date: date | None = None
    deadline_at: AwareDatetime | None = None
    remaining_min: int | None = Field(default=None, gt=0, le=525600)
    notes: str = Field(default='', max_length=10000)

    @field_validator('title')
    @classmethod
    def clean_title(cls, value):
        if not value.strip():
            raise ValueError('请填写任务标题')
        return value.strip()

    @model_validator(mode='after')
    def deadline_precision(self):
        if self.deadline_at:
            local_date = self.deadline_at.astimezone(TZ).date()
            if self.deadline_date and self.deadline_date != local_date:
                raise ValueError('截止日期和时间不一致')
            self.deadline_date = local_date
        return self


class TaskPatch(Input):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    deadline_date: date | None = None
    deadline_at: AwareDatetime | None = None
    remaining_min: int | None = Field(default=None, gt=0, le=525600)
    notes: str | None = Field(default=None, max_length=10000)
    status: Status | None = None
    revision: int | None = None


class BlockInput(Input):
    kind: Literal['fixed', 'task']
    title: str = Field(default='', max_length=200)
    notes: str = Field(default='', max_length=10000)
    task_id: str | None = None
    start_at: AwareDatetime
    end_at: AwareDatetime
    repeat_weekly: bool = False

    @model_validator(mode='after')
    def interval(self):
        if self.start_at >= self.end_at:
            raise ValueError('结束时间须晚于开始时间')
        if self.repeat_weekly and (self.end_at-self.start_at).total_seconds() >= 7*86400:
            raise ValueError('每周安排须短于一周')
        if self.kind == 'task' and (not self.task_id or self.repeat_weekly):
            raise ValueError('执行块须关联任务，重复事项请登记为固定安排')
        if self.kind == 'fixed' and not self.title.strip():
            raise ValueError('请填写固定安排名称')
        if self.kind == 'fixed' and self.task_id:
            raise ValueError('固定安排无需关联任务')
        self.title = self.title.strip()
        return self


class BlockPatch(Input):
    title: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=10000)
    start_at: AwareDatetime | None = None
    end_at: AwareDatetime | None = None
    repeat_weekly: bool | None = None
    revision: int | None = None


class ImportItem(TaskInput):
    destination: Literal['inbox', 'task_schedule', 'fixed']
    start_at: AwareDatetime | None = None
    end_at: AwareDatetime | None = None
    repeat_weekly: bool = False

    @model_validator(mode='after')
    def import_destination(self):
        if self.destination == 'inbox':
            if self.start_at or self.end_at or self.repeat_weekly:
                raise ValueError('保存到收集箱时请移除执行时段与重复规则')
        elif not self.start_at or not self.end_at or self.start_at >= self.end_at:
            raise ValueError('加入日历需要明确的开始和结束时间，且结束须晚于开始')
        if self.repeat_weekly and self.destination != 'fixed':
            raise ValueError('每周重复请保存为固定日程')
        if self.repeat_weekly and (self.end_at-self.start_at).total_seconds() >= 7*86400:
            raise ValueError('每周安排须短于一周')
        return self


class ImportBatch(Input):
    request_id: UUID
    items: list[ImportItem] = Field(min_length=1, max_length=30)


class Availability(Input):
    id: str | None = None
    weekday: int = Field(ge=1, le=7)
    start: str
    end: str

    @model_validator(mode='after')
    def hours(self):
        try:
            start, end = time.fromisoformat(self.start), time.fromisoformat(self.end)
        except ValueError as error:
            raise ValueError('可用时间须为 HH:mm') from error
        if start.tzinfo or end.tzinfo or start >= end:
            raise ValueError('可用时段结束须晚于开始，跨日请分两天录入')
        self.start = start.strftime('%H:%M')
        self.end = end.strftime('%H:%M')
        return self


class AvailabilityInput(Input):
    windows: list[Availability] = Field(max_length=100)


class RiskPreference(Input):
    task_id: str
    reason: Literal['capacity', 'shared_capacity', 'near_deadline', 'check_completion', 'overdue', 'incomplete', 'conflict']
    snooze_until: AwareDatetime | None = None
    disabled: bool = False


class ReminderInput(Input):
    task_id: str
    block_id: str | None = None
    target: Literal['deadline', 'block']
    lead_min: int = Field(ge=0, le=525600)
    send_now: bool = False


class SettingsPatch(Input):
    email_enabled: bool


class EmailInput(Input):
    email: str = Field(max_length=254)

    @field_validator('email')
    @classmethod
    def email_address(cls, value):
        from email.utils import parseaddr
        value = value.strip()
        parsed = parseaddr(value)[1]
        if parsed != value or '@' not in value or '\n' in value or '\r' in value:
            raise ValueError('请输入有效的邮箱地址')
        return value


class VerifyInput(Input):
    code: str = Field(pattern=r'^\d{6}$')

