"""For test_image.sh: does this model server accept the form of the plans?"""
import asyncio

from assistant.agent import FORM
from assistant.model import LlamaServer

text = asyncio.run(LlamaServer("http://127.0.0.1:8080").plan([{"role": "user", "content": "Once upon a time"}], FORM))
print("plan starts well" if text.lstrip().startswith("{") else "bad plan", repr(text[:80]))
