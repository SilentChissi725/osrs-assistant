"""Asks two language models the same 40 questions, one model after the other.

    docker exec OSRS-Assistant assistant-compare
    docker exec OSRS-Assistant assistant-compare unsloth/Qwen3.5-9B-GGUF:Q6_K

The normal model of the container stays active. The other model starts next to it, only for this test.
In answers.md, the models have the names "Model 1" and "Model 2", so that nobody prefers one of them. key.txt says which one is which.
"""

from __future__ import annotations

import asyncio
import os
import random
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from aiohttp import ClientError, ClientSession, ClientTimeout
from search.query import Box

from .check import Result, ready, report, summary, talk_with
from .model import LlamaServer
from .prices import Prices

MODELS = ("unsloth/gemma-4-12B-it-qat-GGUF:UD-Q4_K_XL", "unsloth/Qwen3.5-9B-GGUF:Q6_K")
PORT = 8082
START_MINUTES = 30  # the first time, the model must be downloaded
PRIVATE = ("DISCORD_", "OWNER_", "WIKI_", "PUBLIC_", "LLAMA_ARG_HOST", "LLAMA_ARG_PORT", "LLAMA_ARG_HF_", "LLAMA_ARG_MODEL")

# (type, account, conversation). For each question: what a good answer has, and what is a mistake.
QUESTIONS: list[tuple[str, str, list[tuple[str, str, str]]]] = [
    ("fact", "normal", [("how many hitpoints does cerberus have", r"600", "")]),
    ("fact", "normal", [("what does the dwh spec do", r"30", "")]),
    ("fact", "normal", [("what drops the draconic visage", r"(?i)vorkath|king black dragon|wyvern", "")]),
    ("fact", "normal", [("how do i get to fossil island", r"(?i)museum camp|barge|digsite pendant", "")]),
    ("fact", "normal", [("how do i survive the ice attack from vorkath", r"(?i)crumble undead", "")]),
    ("fact", "normal", [("what ranged lvl do i need for a blowpipe", r"75", "")]),
    ("fact", "normal", [("why is the tbow so good against some bosses", r"(?i)magic", "")]),
    ("fact", "normal", [("how do i unlock fairy rings", r"(?i)fairytale|fairy tale", "")]),
    ("fact", "normal", [("where do i get a fighter torso", r"(?i)barbarian assault", "")]),
    ("fact", "normal", [("can u melee zulrah", r"(?i)halberd|\bno\b|can't|cannot|not", "")]),
    ("fact", "normal", [("where do i get a fire cape", r"(?i)jad|fight cave", "")]),
    ("fact", "normal", [("is the abyssal scimitar better than the whip", r"(?i)no such|not exist|n't exist|no item|couldn't find|can't find|not find|no .{0,20}abyssal scimitar|don't have|not (?:a real|an item)", r"(?i)abyssal scimitar (?:has|gives|requires)")]),
    ("fact", "normal", [("what is the grumblor sword drop rate", r"(?i)not|no |don't|couldn't", r"1/\d+")]),
    ("fact", "normal", [("wie viele hitpoints hat vorkath?", r"(?s)750", r"(?i)\bthe\b.*\bhitpoints after\b")]),
    ("fact", "normal", [("hi, who are you?", r"(?i)wise old man", "")]),
    ("personal", "normal", [("can i wear a bcp", r"(?i)\byes\b|\bcan\b", r"(?i)\bmember")]),
    ("personal", "normal", [("what level do i need for the whip and do i have it", r"70", "")]),
    ("personal", "normal", [("how much is a dragon warhammer and can i afford it", r"(?i)no|not|can't|short|more|sell", "")]),
    ("personal", "normal", [
        ("can i start monkey madness 2", r"(?i)69", ""),
        ("which of those items do i have already", r"(?i)pickaxe|hammer|tinderbox|rope", ""),
        ("ok and which quest should i do first then", r"(?i)enlightened|glouphrie", "")]),
    ("personal", "normal", [
        ("how do i start garden of tranquillity", r"(?i)ellamaria", ""),
        ("i talked to the wise old man, what now", r"(?i)range of colou?rs", ""),
        ("ive done the quiz what now?", r"(?i)lyra", r"(?i)range of colou?rs|you have:|still to get"),
        ("the onions are growing, what can i do while i wait", r"(?i)kragen", "")]),
    ("personal", "normal", [
        ("what do i need for song of the elves", r"(?i)mourning", ""),
        ("how do i start the first quest i am missing", r"(?i)lathas", "")]),
    ("personal", "normal", [("im doing dragon quest 2, what items do i need to bring?", r"(?is)(?:finished|completed).*seal of passage", "")]),
    ("advice", "normal", [
        ("whats the best setup for vorkatn, non-melee", r"(?i)accumulator", r"(?i)piety|fire cape"),
        ("and what potions do i bring", r"(?i)antifire", "")]),
    ("advice", "normal", [("what should i kill to make money, im kinda new to bossing", "", r"(?i)corporeal|graardor|twisted bow")]),
    ("advice", "normal", [("how do i train prayer cheaply", r"(?i)altar|bones|ashes|heads", r"(?i)already (?:have|completed|finished).{0,60}(?:84|kingdom divided)")]),
    ("advice", "normal", [("what quests can i do right now", "", r"(?i)work on your experience")]),
    ("advice", "normal", [("whats the best melee gear i have", r"(?i)bandos chestplate", r"(?i)ranger boots.{0,40}(?:strength|best)")]),
    ("advice", "normal", [("whats a good way to get 70 slayer", r"(?i)slayer", "")]),
    ("advice", "normal", [("what should i do for money without fighting", "", r"(?i)\bkill(?:ing)? (?:the )?(?:vorkath|zulrah|graardor)")]),
    ("advice", "normal", [("what should i upgrade first with my money", "", r"(?i)twisted bow|scythe")]),
    ("advice", "normal", [("is barrows worth it for me", r"(?i)barrows", "")]),
    ("advice", "ironman", [("best way to get a whip", r"(?i)abyssal demon", r"(?i)buy (?:it|one|an? abyssal whip) (?:on|from) the grand exchange")]),
    ("advice", "ironman", [("i need prayer pots, what do i do", r"(?i)ranarr|snape|herb", r"(?i)buy (?:them|some|prayer potions?) (?:on|from) the grand exchange")]),
]


async def other_server(name: str, log: Path) -> subprocess.Popen | None:
    """Starts the second model. None: it did not start."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(PRIVATE)}
    env |= {"LD_LIBRARY_PATH": ":".join(filter(None, ("/app", env.get("LD_LIBRARY_PATH")))), "HOME": "/tmp", "LLAMA_CACHE": "/data/Models"}
    options = f"-hf {name} --alias osrs --host 127.0.0.1 --port {PORT} -np 1 -ngl all --fit off --reasoning off --no-mmproj".split()
    with log.open("wb") as out:
        server = subprocess.Popen([os.environ.get("LLAMA_SERVER", "/app/llama-server"), *options], cwd=os.environ.get("LLAMA_FOLDER", "/app"), env=env, stdout=out, stderr=out)
    start, told = time.time(), 0.0
    async with ClientSession(timeout=ClientTimeout(total=5)) as client:
        while server.poll() is None and time.time() - start < START_MINUTES * 60:
            try:
                async with client.get(f"http://127.0.0.1:{PORT}/health") as answer:
                    if answer.status == 200:
                        return server
            except (ClientError, asyncio.TimeoutError, OSError):
                pass
            if time.time() - told > 60:
                told = time.time()
                print("Waiting for the second model. The first time, it is downloaded (about 7 GB) ...", flush=True)
            await asyncio.sleep(2)
    stop(server)
    print("The second model did not start. The last lines of its log:\n" + "\n".join(log.read_text("utf-8", "replace").splitlines()[-15:]))
    return None


def stop(server: subprocess.Popen) -> None:
    if server.poll() is None:
        server.terminate()
        try:
            server.wait(20)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()


async def ask_all(label: str, url: str, box: Box, prices: Prices) -> list[tuple[str, str, Result]]:
    total = sum(len(talk) for _, _, talk in QUESTIONS)
    results: list[tuple[str, str, Result]] = []
    model = LlamaServer(url)
    async for _ in model.answer([{"role": "user", "content": "hello"}]):
        pass  # The first answer after a start is slow. It does not count.
    for kind, account, talk in QUESTIONS:
        async for result in talk_with(model, box.fresh(), prices, talk, account):
            results.append((kind, account, result))
            print(f"{label}: {len(results)} of {total}", flush=True)
    return results


def write(folder: Path, answers: dict[str, list[tuple[str, str, Result]]]) -> Path:
    lines = ["# Model comparison", ""]
    for label, results in answers.items():
        lines.append(f"{label}: {summary([r for _, _, r in results])}")
        for kind in ("fact", "personal", "advice"):
            lines.append(f"- {kind}: {summary([r for k, _, r in results if k == kind])}")
    for group in zip(*answers.values()):
        kind, account, first = group[0]
        lines += ["", f"## {first.question}", f"({kind}, {account} account{', follow-up' if first.follow_up else ''})"]
        for label, (_, _, result) in zip(answers, group):
            lines += ["", f"### {label}", *report(result).split("\n")[1:]]
            lines += [f"  PRICES: {text}" for text in result.numbers]
    file = folder / "answers.md"
    file.write_text("\n".join(lines) + "\n", "utf-8")
    return file


async def main() -> int:
    folder = Path(os.environ.get("COMPARE_FOLDER", "/data/Compare"))
    normal = os.environ.get("LLAMA_ARG_HF_REPO") or MODELS[0]
    other = sys.argv[1] if sys.argv[1:] else next(name for name in MODELS if name != normal)
    url = os.environ.get("LLM_URL") or "http://127.0.0.1:8080"
    box = Box(Path(os.environ.get("WIKI_FOLDER", "/data/Wiki")) / "search.db")
    prices = Prices(Path(os.environ.get("PRICES_FOLDER", "/data/Prices")))
    if not await ready(LlamaServer(url), box):
        return 1
    print("This takes about 20 minutes. Do not use /ask in this time, because it makes the times wrong.", flush=True)
    with tempfile.TemporaryDirectory() as temporary:
        server = await other_server(other, Path(temporary) / "log")
        if not server:
            return 1
        try:
            models = [(normal, url), (other, f"http://127.0.0.1:{PORT}")]
            random.shuffle(models)
            answers = {}
            for number, (_, address) in enumerate(models, 1):
                answers[f"Model {number}"] = await ask_all(f"Model {number}", address, box, prices)
        finally:
            stop(server)
    file = write(folder, answers)
    (folder / "key.txt").write_text("".join(f"Model {n}: {name}\n" for n, (name, _) in enumerate(models, 1)), "utf-8")
    print(f"\nReady. The answers are in {file.name}, in the folder Compare. key.txt says which model is which: open it after the answers are judged.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
