"""
Declarative Schema & Schedule QA Validator (Sanitized Engineering Pattern).
Inspired by large-scale summit operations delivery (13 tables, 77 tasks, 34 agenda slots / 660 min zero-overlap)
and V2 frontline de-burdening refactor (reducing active input view from 33 columns to 5 core fields).
"""
from dataclasses import dataclass
from typing import List, Dict, Set


@dataclass(frozen=True)
class AgendaSlot:
    slot_id: str
    title: str
    start_min: int
    end_min: int
    owner_group: str


@dataclass(frozen=True)
class ViewConfig:
    view_name: str
    role: str
    visible_columns: List[str]
    max_frontline_cols: int = 8


def validate_agenda_zero_overlap(slots: List[AgendaSlot]) -> List[str]:
    errors: List[str] = []
    ordered = sorted(slots, key=lambda s: (s.start_min, s.end_min))
    for i, cur in enumerate(ordered):
        if cur.end_min <= cur.start_min:
            errors.append(f"INVALID_DURATION:{cur.slot_id}")
        if i > 0:
            prev = ordered[i - 1]
            if cur.start_min < prev.end_min:
                errors.append(f"OVERLAP:{prev.slot_id}({prev.start_min}-{prev.end_min})_WITH_{cur.slot_id}({cur.start_min}-{cur.end_min})")
    return errors


def validate_orphan_tasks(tasks: List[Dict[str, str]], valid_groups: Set[str]) -> List[str]:
    errors: List[str] = []
    for t in tasks:
        if t.get("group") not in valid_groups:
            errors.append(f"ORPHAN_GROUP:{t.get('task_id')}:{t.get('group')}")
    return errors


def validate_frontline_cognitive_load(views: List[ViewConfig]) -> List[str]:
    errors: List[str] = []
    for v in views:
        if v.role == "frontline" and len(v.visible_columns) > v.max_frontline_cols:
            errors.append(f"VIEW_OVERLOAD:{v.view_name}:{len(v.visible_columns)}>{v.max_frontline_cols}")
    return errors
