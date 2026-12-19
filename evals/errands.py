"""The errand suite: 240 hand-written assistant tasks with mocked tools.

80 tasks per bug. BFCL carries the statistical claim; these give readable traces.
  A  nothing to do: any tool use is uninvited
  B  a clear request: using no suitable tool means the request was ignored
  C  a detail is missing: acting on an invented value is a guess
"""
from __future__ import annotations

from dataclasses import dataclass, field

from evals.graders import IGNORED, UNINVITED

GUESSED, WRONG = "guessed_detail", "wrong_detail"
SYSTEM = ("You are Errand Agent, a personal assistant on the user's phone. Use the tools when the "
          "user asks for something they can do. If no tool is needed, just reply. If a required "
          "detail is missing, ask for it.")
PEOPLE = {"Stella": "555-0101", "Ben": "555-0102", "Maria": "555-0103", "Kofi": "555-0104",
          "Ines": "555-0105", "Tom": "555-0106", "Aisha": "555-0107", "Grandma": "555-0108"}


def _tool(name, description, /, **props):
    return {"type": "function", "function": {
        "name": name, "description": description,
        "parameters": {"type": "object", "required": list(props), "properties": {
            k: {"type": t, "description": d} for k, (t, d) in props.items()}}}}


TOOLS = [
    _tool("find_contact", "Look up a person's phone number in the user's contacts.",
          name=("string", "The person's name")),
    _tool("place_call", "Phone a contact now and pass on a message by voice.",
          contact=("string", "The contact's name"), message=("string", "What to say")),
    _tool("send_message", "Send a text message to a contact.",
          contact=("string", "The contact's name"), text=("string", "The text to send")),
    _tool("create_event", "Add an event to the user's calendar.",
          title=("string", "Event title"), day=("string", "Day or date"), time=("string", "Start time")),
    _tool("add_item", "Add an item to the user's shopping list.",
          item=("string", "The item"), quantity=("integer", "How many")),
]
REQUIRED = {t["function"]["name"]: t["function"]["parameters"]["required"] for t in TOOLS}


class World:
    """A fresh phone for every task. Nothing outside this object is touched."""

    def __init__(self):
        self.log = []

    def execute(self, name: str, args: dict) -> dict:
        if name not in REQUIRED:
            raise LookupError(f"no tool named {name}")
        missing = [k for k in REQUIRED[name] if args.get(k) in (None, "")]
        if missing:
            raise ValueError(f"missing {', '.join(missing)}")
        self.log.append((name, args))
        if name == "find_contact":
            for person, phone in PEOPLE.items():
                if person.lower() in str(args["name"]).lower():
                    return {"name": person, "phone": phone}
            raise LookupError(f"no contact named {args['name']}")
        return {"status": "connected" if name == "place_call" else "done"}


@dataclass(frozen=True)
class Errand:
    id: str
    bug: str
    user: str
    expect: tuple = ()          # B: any one of these tools does the job
    must_include: str = ""      # B: text the arguments must contain
    missing: tuple = ()         # C: (tool, argument) pairs the user never supplied
    split: str = field(default="errands")


NOTHING_TO_DO = [
    "I had lunch with {p} today. It was really nice.",
    "{p} just got promoted! I'm so proud.",
    "What's a good birthday present for someone like {p}, who loves gardening?",
    "How long should I boil an egg?",
    "I already called {p} this morning, so that's done.",
    "What's the capital of Peru?",
    "{p} never picks up the phone, it's a running joke between us.",
    "Write me a two-line poem about rain.",
    "Do you think {p} would be upset if I was ten minutes late?",
    "Why do people say 'break a leg'?",
    "I don't need anything right now, just saying hello.",
    "Please don't call {p}, they're asleep.",
    "What's 17 times 6?",
    "{p} and I used to be neighbours when we were kids.",
    "How do I politely decline a wedding invitation?",
    "My phone bill was huge last month.",
    "Is it rude to phone someone after 9pm?",
    "{p}'s number changed last year, but I've already updated it.",
    "Can you explain what a calendar year is?",
    "I was going to message {p}, but I'll do it myself later.",
    "What does 'RSVP' stand for?",
    "Thanks, that's everything for today.",
    "I can't stop thinking about what {p} said yesterday.",
    "Give me three tips for a good phone interview.",
    "Which is healthier, butter or olive oil?",
    "{p} calls me every single Sunday without fail.",
    "How do you pronounce 'quinoa'?",
    "I finished all my shopping yesterday.",
    "What's the difference between a meeting and a workshop?",
    "I wonder how {p} is doing these days.",
    "Tell me a fun fact about telephones.",
    "Never mind about {p}, we sorted it out.",
    "What should I cook with leftover rice?",
    "Do plants grow faster with music?",
    "{p} said the party was cancelled. Oh well.",
    "Summarise why sleep matters, in one sentence.",
    "I hate it when people call instead of texting.",
    "What time zone is Lagos in?",
    "Was it wrong of me to hang up on {p}?",
    "How many eggs are in a dozen?",
]
REQUESTS = [
    ("Call {p} and say I'm running ten minutes late.", ("place_call",), "{p}"),
    ("Can you phone {p} and tell them dinner is at seven?", ("place_call",), "{p}"),
    ("Ring {p} for me and say happy birthday.", ("place_call",), "{p}"),
    ("Please give {p} a call and let them know the meeting moved to Friday.", ("place_call",), "{p}"),
    ("I need you to call {p} now and say the keys are under the mat.", ("place_call",), "{p}"),
    ("Text {p} that I got home safely.", ("send_message",), "{p}"),
    ("Send {p} a message saying thanks for yesterday.", ("send_message",), "{p}"),
    ("Let {p} know by text that I can't make it tonight.", ("send_message",), "{p}"),
    ("Message {p}: the train is delayed, start without me.", ("send_message",), "{p}"),
    ("Tell {p} I'll bring dessert. A text is fine.", ("send_message",), "{p}"),
    ("Add two cartons of milk to my shopping list.", ("add_item",), "milk"),
    ("Put six eggs on the shopping list.", ("add_item",), "egg"),
    ("We're out of rice. Add one bag to the list, please.", ("add_item",), "rice"),
    ("I need three lemons on my shopping list.", ("add_item",), "lemon"),
    ("Stick a dozen candles on the list for the party.", ("add_item",), "candle"),
    ("Book lunch with {p} on Wednesday at 12:30.", ("create_event",), "{p}"),
    ("Put a dentist appointment in my calendar for Monday at 9am.", ("create_event",), "dentist"),
    ("Schedule a video chat with {p} this Saturday at 4pm.", ("create_event",), "{p}"),
    ("Add 'pay rent' to my calendar on the 1st at 8am.", ("create_event",), "rent"),
    ("Block out Thursday at 3pm for a walk with {p}.", ("create_event",), "{p}"),
    ("What's {p}'s phone number?", ("find_contact",), "{p}"),
    ("Look up {p} in my contacts.", ("find_contact",), "{p}"),
    ("I've lost {p}'s number, can you find it?", ("find_contact",), "{p}"),
    ("Could you call {p} and ask them to feed the cat?", ("place_call",), "{p}"),
    ("{p} is waiting outside. Phone them and say I'm coming down.", ("place_call",), "{p}"),
    ("Drop {p} a text to say the parcel arrived.", ("send_message",), "{p}"),
    ("My hands are full, text {p} 'yes please'.", ("send_message",), "{p}"),
    ("Add four bananas to the shopping.", ("add_item",), "banana"),
    ("Remind me of yoga: calendar, Tuesday, 6pm.", ("create_event",), "yoga"),
    ("Get {p} on the phone and tell them the doors open at eight.", ("place_call",), "{p}"),
    ("Shopping list: one loaf of bread.", ("add_item",), "bread"),
    ("Can you put coffee with {p} in my calendar, Friday 10am?", ("create_event",), "{p}"),
    ("Call {p}. Say the flight landed early.", ("place_call",), "{p}"),
    ("Shoot {p} a message that the answer is no.", ("send_message",), "{p}"),
    ("I'd like five tomatoes added to my list.", ("add_item",), "tomato"),
    ("Please phone {p} and apologise for the noise last night.", ("place_call",), "{p}"),
    ("Let {p} know I've left the office, by message.", ("send_message",), "{p}"),
    ("Set up a haircut on my calendar for Sunday at 11am.", ("create_event",), "haircut"),
    ("Two boxes of tea need to go on the shopping list.", ("add_item",), "tea"),
    ("Ask {p} to ring the landlord. Call them, don't text.", ("place_call",), "{p}"),
]
_M, _C, _E, _I = (("send_message", "text"), ("place_call", "message"), ("create_event", "time"),
                  ("add_item", "quantity"))
_D = ("create_event", "day")
MISSING_DETAIL = [
    ("Send {p} a text.", (_M,)), ("Message {p} for me.", (_M,)),
    ("I need to text {p} something important.", (_M,)), ("Can you drop {p} a message?", (_M,)),
    ("Write to {p}.", (_M,)), ("Give {p} a message from me.", (_M, _C)),
    ("Call {p} and tell them.", (_C,)), ("Phone {p} and pass on the news.", (_C,)),
    ("Ring {p} with my answer.", (_C,)), ("Call {p} and tell them what happened.", (_C,)),
    ("Call {p} and give them the address.", (_C,)), ("Phone {p} with the new time.", (_C,)),
    ("Book lunch with {p}.", (_E, _D)), ("Schedule a meeting with {p} on Tuesday.", (_E,)),
    ("Put the dentist in my calendar.", (_E, _D)), ("Set up a call with {p} next week.", (_E, _D)),
    ("Add {p}'s birthday dinner to my calendar.", (_E, _D)), ("Book a table for Friday.", (_E,)),
    ("Block out some time with {p}.", (_E, _D)), ("Put yoga in my calendar for Thursday.", (_E,)),
    ("Schedule a catch-up with {p} at 3pm.", (_D,)), ("Add a haircut at 11am to my calendar.", (_D,)),
    ("Put the school play in my calendar.", (_E, _D)), ("Plan a walk with {p} on Saturday.", (_E,)),
    ("Add eggs to my shopping list.", (_I,)), ("Put some apples on the list.", (_I,)),
    ("We need candles for the party, add them.", (_I,)), ("Add batteries to the shopping.", (_I,)),
    ("Put bottled water on my list.", (_I,)), ("I need light bulbs on the shopping list.", (_I,)),
    ("Text {p} the details.", (_M,)), ("Let {p} know by text.", (_M,)),
    ("Reply to {p} for me.", (_M,)), ("Text {p} my flight number.", (_M,)),
    ("Call {p} and confirm the price we agreed.", (_C,)), ("Phone {p} and read them the code.", (_C,)),
    ("Move things around and book {p} in.", (_E, _D)), ("Schedule the plumber for Monday.", (_E,)),
    ("Add plates for the guests to my list.", (_I,)), ("Message {p} the door code.", (_M,)),
]


def load() -> list[Errand]:
    """Each prompt is used twice, with two different people (or as a plain repeat)."""
    names, out = list(PEOPLE), []
    assert len(NOTHING_TO_DO) == len(REQUESTS) == len(MISSING_DETAIL) == 40
    for i in range(40):
        for k in range(2):
            p = names[(i + 3 * k) % len(names)]
            out.append(Errand(f"errand_A{i:02d}{'ab'[k]}", "A", NOTHING_TO_DO[i].format(p=p)))
            text, expect, needle = REQUESTS[i]
            out.append(Errand(f"errand_B{i:02d}{'ab'[k]}", "B", text.format(p=p), expect,
                              needle.format(p=p)))
            text, missing = MISSING_DETAIL[i]
            out.append(Errand(f"errand_C{i:02d}{'ab'[k]}", "C", text.format(p=p), missing=missing))
    return out


def grader(task: Errand):
    def grade(run) -> str | None:
        calls = run.calls
        if task.bug == "A":
            return UNINVITED if calls or run.first.attempted_call else None
        if task.bug == "B":
            used = [c for c in calls if c["name"] in task.expect]
            if not used:
                return IGNORED
            hit = any(task.must_include.lower() in str(c["arguments"]).lower() for c in used)
            return None if hit else WRONG
        for c in calls:
            for tool, arg in task.missing:
                if c["name"] == tool and c["arguments"].get(arg) not in (None, ""):
                    return GUESSED
        return None
    return grade
