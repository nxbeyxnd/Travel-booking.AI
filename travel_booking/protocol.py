"""Сообщения FIPA Request между узлами графа."""
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, model_validator

Role = Literal["orchestrator", "flights", "hotels", "ranker"]


class Message(BaseModel):
    """Задание или коррелированный ответ исполнителя."""

    model_config = ConfigDict(populate_by_name=True)
    sender: Role
    receiver: Role
    performative: Literal["request", "inform", "refuse", "failure"]
    protocol: Literal["fipa-request"] = "fipa-request"
    language: Literal["travel-json"] = "travel-json"
    ontology: Literal["travel-booking-v1"] = "travel-booking-v1"
    conversation_id: str = Field(alias="conversation-id")
    reply_with: str | None = Field(None, alias="reply-with")
    in_reply_to: str | None = Field(None, alias="in-reply-to")
    content: dict

    @model_validator(mode="after")
    def validate_direction(self):
        """Для каждого направления допускается только свой ключ корреляции."""
        task = self.performative == "request"
        if (task != (self.sender == "orchestrator") or task == (self.receiver == "orchestrator")
                or bool(self.reply_with) != task or bool(self.in_reply_to) == task):
            raise ValueError("Неверное направление или идентификатор сообщения")
        return self


def task(thread, agent, content):
    """Создать уникальное задание в текущем диалоге."""
    return Message(sender="orchestrator", receiver=agent, performative="request",
                   conversation_id=thread, reply_with=uuid4().hex, content=content)


def reply(job, content, kind="inform"):
    """Привязать ответ к заданию и диалогу."""
    return Message(sender=job.receiver, receiver=job.sender, performative=kind,
                   conversation_id=job.conversation_id, in_reply_to=job.reply_with, content=content)
