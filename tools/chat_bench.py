"""Score how well the chat reads requests. Usage: python tools/chat_bench.py [model]  (uses Ollama on this computer)"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "backend" / "engines")]
from backend.core import localai  # noqa: E402
from backend.modules import design, planchat  # noqa: E402

# None of these sentences is in the AI's instructions.
UNUSUAL = [
    ("sofa rakhne ki jagah nahi hai hall mein", ("larger", "Living room")), ("the bed barely fits in the second bedroom", ("larger", "Bedroom 2")), ("our cook complains there is no space to work", ("larger", "Kitchen")),
    ("my brother is moving in with us and must have privacy", ("bhk", "+")), ("subah bathroom ke liye line lagti hai", ("baths", "+")), ("we never use the second washroom, waste of space", ("baths", "-")),
    ("I like to talk to guests while I cook", ("kitchen", "open")), ("masala smell comes to the hall", ("kitchen", "separate")), ("mummy should not cross the passage at night to reach the toilet from bedroom 1", ("attach", "Bedroom 1")),
    ("we want to dry clothes outside and enjoy the rain", ("balcony", None)), ("bedroom 2 gets no sunlight", ("window_size", "Bedroom 2")), ("bedroom 1 is much more than what we need", ("larger-", "Bedroom 1")),
    ("we need somewhere to pray inside the living room", ("divide", "Living room")), ("kitchen should be where bedroom 2 is and bedroom 2 where the kitchen is", ("swap", None)),
    ("tell me a joke", None), ("is this safe in an earthquake", None), ("make it look like a palace", None), ("who are you", None)]
PLAIN = ["make hall bigger", "bedroom 2 ko bada karo", "make bedroom 1 12 x 12 ft", "add a balcony to the living room", "remove the balcony", "add a window in bedroom 1", "make the kitchen window wider", "remove the window in bathroom 1", "add a door between living room and kitchen",
         "move the kitchen window left by 300 mm", "attach bathroom 1 to bedroom 1", "divide the living room to make a pooja room", "join kitchen and living room", "swap kitchen and bedroom 2", "rename bedroom 2 to kids room", "mirror the plan", "rotate the plan",
         "make the ceiling height 3 m", "add a sofa in the hall", "remove the bed from bedroom 2", "make it 3 bhk", "open kitchen", "make the flat 35 x 40 ft", "add one more bathroom", "make bedroom 1 bigger and add a balcony", "make hall bigger, add a study room in bedroom 1 and mirror the plan",
         "bedroom 1 feels too small", "add pooja room", "बेडरूम 1 को बड़ा करो", "make the passage wider by 200 mm", "increase width of bedroom 2 by 1 ft", "bedroom 1 width 14 ft"]


def key(a):
    if a["do"] == "larger":
        return ("larger" if a["larger"] else "larger-", a["room"])
    return {"bhk": ("bhk", a.get("n")), "baths": ("baths", a.get("n")), "kitchen": ("kitchen", a.get("n")), "attach": ("attach", a.get("room2")), "balcony": ("balcony", None), "swap": ("swap", None)}.get(a["do"], (a["do"], a.get("room")))


def main(model=None):
    localai.MODEL = model or localai.MODEL
    plan = design.candidates(1, design.Brief(bhk=2, width_mm=9144, depth_mm=12192, baths=2))[1]["plan"]
    if model is None:
        for t in PLAIN:
            try:
                print("rules:", t, "->", planchat.read(plan, design.plain(t), design.footprint_mm))
            except planchat.Ask as exc:
                print("rules:", t, "-> ASKS:", str(exc)[:90])
    good = wrong = 0
    for t, want in UNUSUAL:
        start = time.time()
        got = planchat.by_ai(plan, t, design.plain(t))
        right = [key(a) for a in got] == ([want] if want else [])
        good += right
        wrong += not right and bool(got)
        if not right:
            print("  missed:", t, "->", [key(a) for a in got], f"{time.time() - start:.1f}s")
    print(f"{localai.MODEL}: {good} of {len(UNUSUAL)} right, {wrong} would have made a different change")


if __name__ == "__main__":
    main(*sys.argv[1:2])
