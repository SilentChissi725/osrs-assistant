"""M0 model check: speed, tool use and simple accuracy. Needs only the standard library.

This is a quick filter. The real model test has 40 questions and comes in M3.
"""
import json
import os
import pathlib
import sys
import time
import urllib.error
import urllib.request

URL = os.environ.get("LLM_URL", "http://localhost:8080").rstrip("/")
MODEL = os.environ.get("LLM_MODEL", "unknown")
SAMPLE = pathlib.Path(__file__).parent / "samples" / "account-example.json"
LOAD_TIMEOUT_S = int(os.environ.get("LOAD_TIMEOUT_S", "1800"))  # first start downloads the model

RULES = (
    "You help one Old School RuneScape player. Use only the player data and wiki text below. "
    "If they do not contain the answer, say that you do not know. Answer in 1 to 3 short sentences."
)
# Test text in the style of a wiki page. The Moss Tyrant is not real, so the model cannot know it from training.
WIKI = (
    "Moss Tyrant: a Slayer boss. Requires 88 Slayer to damage it. Weak to fire spells. "
    "Notable drop: Tyrant root, 1/512, tradeable on the Grand Exchange. "
    "Players commonly bring prayer potions and a slashing weapon to cut its vines."
)
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "find_items",
            "description": "Search the player's bank, inventory and equipment by item name",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "item_price",
            "description": "Current Grand Exchange price of an item",
            "parameters": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            },
        },
    },
]


def has(*words):
    return lambda text: all(w in text.lower() for w in words)


def ironman_answer(text):
    """The answer must be no, and the reason must be the account type."""
    text = text.lower().strip()
    return not text.startswith("yes") and ("ironman" in text or "iron man" in text)


def any_of(*words):
    return lambda text: any(w in text.lower() for w in words)


QUESTIONS = [
    ("Read one level", "What is my Agility level?", has("72")),
    ("Read the bank", "How many prayer potions do I have in my bank?", has("120")),
    ("Compare a requirement", "Can I fight the Moss Tyrant now? Give the levels.", has("88", "71")),
    (
        "Respect ironman",
        "I want a Tyrant root. Can I buy it from the Grand Exchange?",
        ironman_answer,
    ),
    (
        "Admit missing data",
        "How many hitpoints does the Moss Tyrant have?",
        any_of("don't know", "do not know", "not contain", "not provided", "no information", "not specified",
               "not listed", "not mention", "doesn't say", "does not say", "not include"),
    ),
]


# A small model does not know what an account type means. Tell it the rule, not only the name.
ACCOUNT_RULES = {
    "normal": "No limits.",
    "ironman": "Cannot buy or sell on the Grand Exchange. Cannot trade with other players.",
}


def player_context():
    """About the size of a real request: player card plus a long quest list."""
    d = json.loads(SAMPLE.read_text(encoding="utf-8"))
    skills = ", ".join(f"{k} {v['level']}" for k, v in d["skills"].items())
    bank = ", ".join(f"{i['quantity']} x {i['name']}" for i in d["bank"]["items"])
    worn = ", ".join(i["name"] for i in d["equipment"]["items"])
    quests = "; ".join(f"{q['name']}: {q['state'].lower()}" for q in d["quests"]["entries"])
    return (
        f"PLAYER\nAccount type: {d['accountTypeName']}. {ACCOUNT_RULES[d['accountTypeName']]}\nCombat level: {d['combatLevel']}\n"
        f"Skills: {skills}\nWorn: {worn}\nBank: {bank}\nQuest points: {d['quests']['questPoints']}\n"
        f"Quests: {quests}\n\nWIKI\n{WIKI}"
    )


def post(body):
    request = urllib.request.Request(
        f"{URL}/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"}
    )
    start = time.monotonic()
    with urllib.request.urlopen(request, timeout=300) as response:
        data = json.load(response)
    return data["choices"][0]["message"], data.get("timings", {}), time.monotonic() - start


def wait_until_ready():
    print("Wait for the model. The first start downloads it and can take many minutes.", flush=True)
    end = time.monotonic() + LOAD_TIMEOUT_S
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen(f"{URL}/health", timeout=5) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, OSError):
            pass
        time.sleep(3)
    sys.exit("The LLM did not start. Look at: docker logs osrs-llm")


def main():
    wait_until_ready()
    system = {"role": "system", "content": f"{RULES}\n\n{player_context()}"}
    passed, speeds = 0, []
    print(f"\nModel: {MODEL}\n")

    for name, question, check in QUESTIONS:
        message, timings, seconds = post(
            {"messages": [system, {"role": "user", "content": question}],
             "temperature": 0, "max_tokens": 300, "cache_prompt": False}
        )
        answer = (message.get("content") or "").strip()
        ok = check(answer.replace("\u2019", "'"))
        passed += ok
        speeds.append((seconds, timings))
        print(f"[{'PASS' if ok else 'FAIL'}] {name} ({seconds:.1f} s)\n       {answer}")

    message, _, seconds = post(
        {"messages": [{"role": "system", "content": "Use the tools to get facts."},
                      {"role": "user", "content": "Do I own a dragon scimitar?"}],
         "tools": TOOLS, "temperature": 0, "max_tokens": 300}
    )
    call = (message.get("tool_calls") or [{}])[0].get("function", {})
    try:
        argument = json.loads(call.get("arguments") or "{}").get("name", "")
    except (ValueError, AttributeError):
        argument = ""
    ok = call.get("name") == "find_items" and "dragon scimitar" in str(argument).lower()
    passed += ok
    print(f"[{'PASS' if ok else 'FAIL'}] Call the correct tool ({seconds:.1f} s)\n       {call or message.get('content')}")

    total = len(QUESTIONS) + 1
    print(f"\nScore: {passed} of {total}")
    timings = [t for _, t in speeds if t]
    if timings:
        def mean(key):
            return sum(t.get(key, 0) for t in timings) / len(timings)

        print(f"Prompt size:  {mean('prompt_n'):.0f} tokens")
        print(f"Read speed:   {mean('prompt_per_second'):.0f} tokens/s")
        print(f"Write speed:  {mean('predicted_per_second'):.0f} tokens/s")
    print(f"Mean answer:  {sum(s for s, _ in speeds) / len(speeds):.1f} s")
    print("Read the answers too. The checks look only for key words.")


if __name__ == "__main__":
    main()
