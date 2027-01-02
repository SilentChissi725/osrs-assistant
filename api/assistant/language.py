"""The language of a question. Code decides it: with "German question, German answer" in the instructions, the model answered English questions in German."""

from __future__ import annotations

import re

# Only words that are clear. "was", "die", "hat" and "war" are words in English and in German.
WORDS = {
    "English": "the what whats how do does did is are can could should where which who why when my i im ive you your it and or to for with need get best good now next that this of a not have has much many",
    "German": "ich wie wo warum wer welche welcher welches der das und oder nicht ist sind kann soll muss mein meine mir mich ein eine einen für mit viele viel jetzt brauche bekomme gibt beste besten von zu auf gegen nach",
    "Danish or Norwegian": "jeg hvad hva hvordan hvor hvorfor hvem hvilken hvilke og eller ikke er kan skal min mit mitt mig meg en et ett til med på nå nu får trenger behøver bedste beste av af",
    "Swedish": "jag vad hur var varför vem vilken vilka och eller inte är kan ska min mitt mig en ett till med på nu får behöver bästa av",
    "Dutch": "ik wat hoe waar waarom wie welke het een en of niet is kan moet mijn mij voor met nu nodig krijg beste van naar",
    "French": "je quoi comment où pourquoi qui quel quelle le la les un une et ou pas est sont peux dois mon ma mes pour avec maintenant besoin meilleur meilleure de du des",
    "Spanish": "yo qué que cómo como dónde donde cuál cual el la los las un una y o no es son puedo debo mi mis para con ahora necesito mejor de del",
}
SETS = {name: set(words.split()) for name, words in WORDS.items()}


def language(question: str, earlier: list[str] | None = None) -> str:
    """`earlier`: the questions before in this conversation. "done" has no language of its own."""
    for text in (question, *reversed(earlier or [])):
        words = re.findall(r"[^\W\d_]+", text.lower().replace("'", ""))
        hits = {name: sum(word in known for word in words) for name, known in SETS.items()}
        best = max(hits.values())
        if best and hits["English"] < best and (best >= 2 or len(words) <= 3):
            return max(hits, key=lambda name: hits[name])
        if hits["English"]:
            return "English"
    return "English"
