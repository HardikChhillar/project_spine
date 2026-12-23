"""The design agent: adapter interface and the fixed-rule engine that does the drawing.

The engine reads two kinds of plain-English requests and nothing else:
  1. A brief for a flat with one to four bedrooms and a footprint, such as
     "A two-bedroom flat with an open kitchen, 9 by 8.6 m" or "3 BHK, separate kitchen, 40 x 30 ft".
  2. An edit such as "Make Bedroom 2 larger" (optionally "by 500 mm") or "The study is too
     small", limited to a selection.
Anything else becomes a question for a human (rule R3: never invent; ask).

It is not a language model, and it says so in every result: confidence 1.0 here means "a fixed
pattern matched exactly", and the evidence names the pattern. An optional language model can read
other wordings (see `model_adapter` and `ollama`), but this engine always does the drawing.
"""

from __future__ import annotations

import re
import time
import uuid
from typing import Literal, Protocol

from pydantic import BaseModel, Field
from spine_geometry import edit
from spine_geometry.diff import diff_plans
from spine_geometry.schema import Plan, Room

from spine_agents.layout import two_bedroom_flat
from spine_agents.rows import DoesNotFit, rows_flat

MODEL_NAME = "design-rules"
MODEL_VERSION = "1.0.0"
DEFAULT_RESIZE_MM = 600  # this engine's own default; not a building rule
MIN_ROOM_DIMENSION_MM = 2400  # keeps the engine from squeezing a neighbour; not a building rule
# Smaller rooms may give up space down to these centre-line sizes. The rule check judges the result.
MIN_BY_KIND = {"kitchen": 1900, "bathroom": 1300, "wc": 1100, "passage": 1150, "store": 1200, "utility": 1200, "balcony": 1100}

PLAN_STEPS = ["Read the brief", "Lay out the rooms", "Place doors and windows", "Furnish and dimension"]
EDIT_STEPS = ["Read the request", "Find the selected area", "Move the wall and its neighbours",
              "Check what changed"]


class DesignRequest(BaseModel):
    instruction: str = Field(min_length=1, max_length=2000)
    plan: Plan | None = None
    selection: list[uuid.UUID] = Field(default_factory=list)
    namespace: uuid.UUID  # the project id; makes element ids repeatable


class DesignResult(BaseModel):
    kind: Literal["plan", "question"]
    plan: Plan | None = None
    question: str | None = None
    suggestion: str | None = None  # a request in fixed wording the person can accept with one click
    summary: str
    steps: list[str]
    changed_stable_ids: list[uuid.UUID] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    evidence: list[str]
    model_name: str
    model_version: str
    duration_ms: int = 0


class DesignAdapter(Protocol):
    def propose(self, request: DesignRequest) -> DesignResult: ...


class ScopeError(Exception):
    """An agent changed something outside the selection and its direct dependents."""


def check_scope(before: Plan, after: Plan, selection: set[uuid.UUID]) -> set[uuid.UUID]:
    """Return the touched ids, or raise if any is outside what the selection allows."""
    touched: set[uuid.UUID] = set(diff_plans(before, after).touched)
    allowed = edit.direct_dependents(before, selection)
    outside = touched - allowed
    if outside:
        raise ScopeError(
            f"The change touched {len(outside)} element(s) outside the selection and its direct "
            "dependents, so it was not applied."
        )
    return touched


_WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "1": 1, "2": 2, "3": 3, "4": 4}


NO_BEDROOMS = "no number of bedrooms in the brief"
_NUM = r"(\d+(?:\.\d+)?)"
_UNIT = r"(mm|m|metres?|meters?|mtr|ft|feet|foot|')"
_SIZE = re.compile(rf"{_NUM}\s*{_UNIT}?\s*(?:by|x|×|\*)\s*{_NUM}\s*{_UNIT}(?![a-z0-9])")


def footprint_mm(text: str) -> tuple[int, int] | None:
    """The person's own 'W by D' with a unit, in millimetres. A size without a unit is not guessed."""
    m = _SIZE.search(_norm(text))
    if m is None:
        return None

    def mm(value: str, unit: str) -> int:
        return round(float(value) * (1 if unit == "mm" else 1000 if unit.startswith("m") else 304.8))
    return mm(m[1], m[2] or m[4]), mm(m[3], m[4])


def bedroom_count(text: str) -> int | None:
    m = re.search(r"\b(one|two|three|four|[1-4])[ -]?(?:bed ?rooms?|bed|bhk)\b", _norm(text))
    return _WORD_NUMBERS[m[1]] if m else None


def kitchen_wish(text: str) -> Literal["open", "separate"] | None:
    t = _norm(text)
    if re.search(r"\b(separate|closed|enclosed)\s+kitchen\b", t):
        return "separate"
    return "open" if "kitchen" in t else None


def _question(text: str, steps: list[str], started: float, evidence: str) -> DesignResult:
    return DesignResult(
        kind="question", question=text, summary=text, steps=steps, confidence=1.0,
        evidence=[evidence], model_name=MODEL_NAME, model_version=MODEL_VERSION,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text.lower().strip())


def _match_rooms(plan: Plan, text: str) -> list[Room]:
    """Rooms whose name contains every word of the query ('bedroom 2' finds 'Bedroom 2')."""
    words = _norm(text).split()
    hits = []
    for room in plan.rooms():
        name_words = _norm(room.props.name).split()
        if words and all(w in name_words for w in words):
            hits.append(room)
    return hits


class RuleDesignAgent:
    """Deterministic and offline. Implements the DesignAdapter interface."""

    def propose(self, request: DesignRequest) -> DesignResult:
        if request.plan is None:
            return self._from_brief(request)
        return self._edit(request)

    # -- first plan from a brief ------------------------------------------------------------

    def _from_brief(self, req: DesignRequest) -> DesignResult:
        started = time.monotonic()
        text = _norm(req.instruction)
        size = footprint_mm(text)
        if size is None:
            return _question("What is the footprint? For example: 9 by 8.6 m, or 30 x 40 ft.", PLAN_STEPS[:1],
                             started, "no 'W by D' size found in the brief")
        width, depth = size
        if not (6000 <= width <= 20000 and 6000 <= depth <= 20000):
            return _question(
                "The footprint should be between 6 and 20 m on each side for this layout. "
                "What size should I use?", PLAN_STEPS[:1], started, f"footprint {width}x{depth} mm")
        count = bedroom_count(text)
        if count is None:
            return _question("How many bedrooms? I can lay out one to four.", PLAN_STEPS[:1], started,
                             NO_BEDROOMS)
        kitchen = kitchen_wish(text)
        baths = re.search(r"\b(one|two|three|[1-3])[ -]?(?:bath(?:room)?s?|toilets?)\b", text)
        bath_count = _WORD_NUMBERS[baths.group(1)] if baths else (1 if count < 3 else 2)
        closed = kitchen == "separate"
        if count == 2 and not closed and bath_count == 1:
            plan = two_bedroom_flat(req.namespace, width, depth, req.instruction.strip())
            layout = "two-bedroom-flat-v1"
        else:
            try:
                plan = rows_flat(req.namespace, width, depth, count, bath_count, closed,
                                 req.instruction.strip())
            except DoesNotFit as exc:
                return _question(str(exc), PLAN_STEPS[:2], started, f"{count} bedrooms on {width}x{depth} mm")
            layout = "rows-flat-v1"
        notes = "" if kitchen else " The brief did not mention a kitchen, so I used an open one."
        if not baths:
            notes += f" It did not say how many bathrooms, so I drew {bath_count}."
        word = {1: "one", 2: "two", 3: "three", 4: "four"}[count]
        return DesignResult(
            kind="plan", plan=plan,
            summary=(f"Laid out a {word}-bedroom flat with {'a separate' if closed else 'an open'} "
                     f"kitchen on a {width / 1000:g} by {depth / 1000:g} m footprint: "
                     f"{len(plan.rooms())} rooms, {len(plan.doors())} doors, "
                     f"{len(plan.windows())} windows.{notes}"),
            steps=PLAN_STEPS, changed_stable_ids=[e.stable_id for e in plan.elements],
            confidence=1.0,
            evidence=[f"pattern: {word}-bedroom flat, footprint {width}x{depth} mm",
                      f"layout: {layout} (fixed template)", "not a language model"],
            model_name=MODEL_NAME, model_version=MODEL_VERSION,
            duration_ms=int((time.monotonic() - started) * 1000),
        )

    # -- edit within a selection -----------------------------------------------------------

    def _edit(self, req: DesignRequest) -> DesignResult:
        started = time.monotonic()
        plan = req.plan
        assert plan is not None
        text = _norm(req.instruction)
        amount_part = r"(?:\s+by\s+(?P<n>\d+(?:\.\d+)?)\s*(?P<unit>mm|cm|m))?\s*[.!]?$"
        make = re.search(
            r"^(?:please\s+)?make\s+(?P<room>.+?)\s+(?:a\s+(?:bit|little)\s+)?"
            r"(?P<dir>larger|bigger|smaller)" + amount_part, text)
        verb = re.search(
            r"^(?:please\s+)?(?P<verb>enlarge|increase|grow|expand|widen|extend|shrink|reduce)\s+(?P<room>.+?)"
            + amount_part, text)
        feels = re.search(
            r"^(?P<room>.+?)\s+(?:is|feels|looks|seems)\s+(?:(?:much|far|a (?:bit|little))\s+)?"
            r"(?:too\s+|very\s+)?"
            r"(?P<size>small|tiny|cramped|narrow|big|large|wide)" + amount_part, text)
        m = make or verb or feels
        grow: bool | None = None
        if make:
            grow = make.group("dir") in ("larger", "bigger")
        elif verb:
            grow = verb.group("verb") in ("enlarge", "increase", "grow", "expand", "widen", "extend")
        elif feels:
            grow = feels.group("size") in ("small", "tiny", "cramped", "narrow")
        if m is None or grow is None:
            return _question(
                "I can make a selected room larger or smaller, for example 'Make Bedroom 2 larger'. "
                "What change would you like?", EDIT_STEPS[:1], started, "no known edit pattern")
        amount = DEFAULT_RESIZE_MM
        if m.group("n"):
            factor = {"mm": 1, "cm": 10, "m": 1000}[m.group("unit")]
            amount = round(float(m.group("n")) * factor)
        room_text = (m.group("room") or "").strip()
        selected = {i for i in req.selection}

        # Decide which room is meant.
        if room_text and room_text not in ("it", "this", "that", "the room"):
            room_text = re.sub(r"^the\s+", "", room_text)
            candidates = _match_rooms(plan, room_text)
            if not candidates:
                return _question(f"I could not find a room called '{room_text}'. Which room do you "
                                 "mean?", EDIT_STEPS[:2], started, f"room text '{room_text}'")
            if len(candidates) > 1:
                names = ", ".join(c.props.name for c in candidates)
                return _question(f"'{room_text}' matches more than one room ({names}). Which one?",
                                 EDIT_STEPS[:2], started, "ambiguous room name")
            room = candidates[0]
            if selected and room.stable_id not in selected:
                return _question(
                    f"You selected an area that does not include {room.props.name}. Select "
                    f"{room.props.name}, or clear the selection, and ask again.",
                    EDIT_STEPS[:2], started, "named room outside selection")
        else:
            rooms_selected = [r for r in plan.rooms() if r.stable_id in selected]
            if len(rooms_selected) != 1:
                return _question("Which room should change? Select one room or name it.",
                                 EDIT_STEPS[:2], started, "no single room identified")
            room = rooms_selected[0]
        scope = selected or {room.stable_id}

        # Choose the side: the neighbour that can best give or take the space.
        options = edit.resizable_sides(plan, room)
        if not options:
            return _question(f"{room.props.name} has no inside wall I can move on my own. An "
                             "architect needs to change its outside walls.", EDIT_STEPS[:3], started,
                             "no interior partition on a shared edge")
        delta = amount if grow else -amount
        best = None
        for side, neighbour, _wall in options:
            try:
                result = edit.resize_room(
                    plan, room.stable_id, side, delta,
                    MIN_BY_KIND.get((neighbour if grow else room).props.room_kind, MIN_ROOM_DIMENSION_MM))
            except edit.EditError:
                continue
            assert neighbour.geometry.rect is not None
            nx0, ny0, nx1, ny1 = neighbour.geometry.rect
            area = (nx1 - nx0) * (ny1 - ny0)
            key = area if grow else -area  # grow into the biggest neighbour, shrink into the smallest
            if best is None or key > best[0]:
                best = (key, result, neighbour)
        if best is None:
            return _question(
                f"I could not {'enlarge' if grow else 'shrink'} {room.props.name} by {amount} mm "
                "without making a room too narrow. "
                "Try a smaller amount?", EDIT_STEPS[:3], started, "no side satisfies the minimum")
        _, result, neighbour = best
        try:
            touched = check_scope(plan, result.plan, scope)
        except ScopeError as exc:
            return _question(str(exc), EDIT_STEPS[:3], started, "scope check failed")
        side_word = {"W": "west", "E": "east", "S": "south", "N": "north"}[result.side]
        return DesignResult(
            kind="plan", plan=result.plan,
            summary=(f"{'Enlarged' if grow else 'Reduced'} {room.props.name} by {amount} mm to the "
                     f"{side_word}; {neighbour.props.name} {'gave up' if grow else 'gained'} the space. "
                     f"{len(touched)} elements changed."),
            steps=EDIT_STEPS, changed_stable_ids=sorted(touched, key=str), confidence=1.0,
            evidence=[f"pattern: resize {room.props.name} by {delta} mm",
                      f"moved wall {result.moved_wall}", "not a language model"],
            model_name=MODEL_NAME, model_version=MODEL_VERSION,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
