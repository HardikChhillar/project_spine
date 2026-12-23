"""The optional local model: it may only fill in a form, and a person must accept what it read."""

import uuid

import pytest

from spine_agents.assistant import read_topic
from spine_agents.design import DesignRequest, RuleDesignAgent
from spine_agents.ollama import MODEL_CONFIDENCE, OllamaClient, RulesThenModel

NS = uuid.UUID(int=4)
PLAN = RuleDesignAgent().propose(DesignRequest(instruction="two-bedroom flat, 9 by 8.6 m", namespace=NS)).plan
assert PLAN is not None
BED2 = next(r.stable_id for r in PLAN.rooms() if r.props.name == "Bedroom 2")


class Canned(OllamaClient):
    def __init__(self, answer) -> None:
        super().__init__("test-model")
        self.answer, self.asked = answer, 0

    def fill(self, system, user, form):
        self.asked += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def ask(client, text, plan=PLAN):
    return RulesThenModel(client).propose(
        DesignRequest(instruction=text, plan=plan, selection=[BED2] if plan else [], namespace=NS))


BIGGER = {"room": "Bedroom 2", "change": "bigger"}


@pytest.mark.parametrize("text", ["Make Bedroom 2 larger", "widen bedroom 2 by 300 mm", "Bedroom 2 is too small",
                                  "the bedroom 2 feels a bit cramped"])
def test_known_wording_never_reaches_the_model(text):
    c = Canned(BIGGER)
    res = ask(c, text)
    assert res.kind == "plan" and res.confidence == 1.0 and c.asked == 0


def test_other_wording_is_only_offered_back_and_changes_nothing():
    c = Canned(BIGGER)
    res = ask(c, "could the second bedroom get 40 cm extra")
    assert c.asked == 1 and res.kind == "question" and res.plan is None
    assert res.suggestion == "Make Bedroom 2 larger by 40 cm"  # the size came from the person's words
    assert res.confidence == MODEL_CONFIDENCE < 0.8 and res.model_name == "ollama/test-model"
    accepted = ask(c, res.suggestion)
    assert accepted.kind == "plan" and "400 mm" in accepted.summary and c.asked == 1


def test_a_brief_in_free_words_becomes_a_suggestion_with_the_persons_own_size():
    c = Canned({"bedroom_words": "x", "bedrooms": "3", "kitchen": "separate"})
    res = ask(c, "parents and two kids who each want a room, 40 x 30 ft", plan=None)
    assert res.suggestion == "A three-bedroom flat with a separate kitchen, 12.192 by 9.144 m"
    assert ask(c, res.suggestion, plan=None).kind == "plan"
    assert ask(c, "a home for three", plan=None).question.startswith("What is the footprint?")


@pytest.mark.parametrize("answer", [
    TimeoutError("down"), {}, {"room": "none", "change": "other"}, {"room": "Garage", "change": "bigger"},
    {"room": "Study", "change": "bigger"}])  # the Study is real but was not selected
def test_a_bad_or_missing_answer_becomes_a_plain_question(answer):
    res = ask(Canned(answer), "hmm, more space please")
    assert res.kind == "question" and res.plan is None and res.suggestion is None


def test_only_this_computer_is_allowed():
    for url in ("http://example.com:11434", "https://127.0.0.1", "http://127.0.0.1.evil.test"):
        with pytest.raises(ValueError):
            OllamaClient("m", url)
    assert OllamaClient("m", "http://127.0.0.1:9").ready() is False


@pytest.mark.parametrize("text,topic", [
    ("How many bags of cement will I need?", "materials"), ("what now?", "next"), ("When will it be finished?", "time"),
    ("what will this cost", "cost"), ("is anything wrong with my plan?", "rules"), ("how big is the study", "rooms"),
    ("Make Bedroom 2 larger", "design"), ("A 3 BHK flat, 12 by 9 m", "design"), ("pay the supplier", "other"),
    ("approve the order now", "other"), ("could bedroom 2 get more space", "design")])
def test_topics_from_fixed_wording(text, topic):
    assert read_topic(text).topic == topic


def test_a_model_can_only_pick_a_listed_topic():
    odd = "can you tell me about the bags"
    assert read_topic(odd, Canned({"topic": "materials"})).topic == "materials"
    assert read_topic(odd, Canned({"topic": "release_payment"})).topic == "design"
    assert read_topic(odd, Canned(TimeoutError())).topic == "design"
