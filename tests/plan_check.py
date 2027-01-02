"""For test_image.sh: a question from start to end with a real model server and a very small model.

The small model has room for 2,048 tokens only, so the instructions are short here. It writes nonsense: only the form counts.
"""
import asyncio

from assistant import agent
from assistant.model import LlamaServer
from assistant.quests import Quests

agent.SYSTEM = agent.PLAN = agent.MORE = "Once upon a time"


class NoTools:
    pages: dict[str, str] = {}
    read: list[str] = []
    quests = Quests({}, None)

    @staticmethod
    def label(call):
        return call["tool"]

    def meant(self, question):
        return {}

    def complete(self, calls, text):
        return calls

    async def run(self, call):
        return "nothing"


async def main() -> None:
    model = LlamaServer("http://127.0.0.1:8080")
    for name, form in (("first", agent.FORM), ("later", agent.MORE_FORM)):
        text = await model.plan([{"role": "user", "content": "Once upon a time"}], form)
        print(name, "plan starts well" if text.lstrip().startswith("{") else "plan is bad", repr(text[:60]))
    events = [event async for event in agent.ask(model, NoTools(), None, "hello", [])]
    print("texts while it writes:", sum("text" in e for e in events) > 1, "- answer at the end:", bool(events[-1].get("answer")))


asyncio.run(main())
