from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


class Slot(BaseModel):
    day: date
    period: Literal["am", "pm"]


class SlotRange(Slot):
    through: Slot | None = None
    excluded: list[Slot] = Field(default_factory=list)

    def includes(self, slot: Slot) -> bool:
        last = self.through or self
        return (self.day, self.period) <= (slot.day, slot.period) <= (last.day, last.period) and slot not in self.excluded
