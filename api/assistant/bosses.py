"""How difficult a money making fight is for a player who is new to bosses. Our own judgement: the wiki has no such list.

EASY: simple mechanics, a death costs little. GROUP: normally done with other players, or only with very strong gear.
All other fights with the wiki category "Combat/High" are for players with experience.
"""

EASY = ("scurrius", "barrows", "moons of peril", "blood moon", "blue moon", "eclipse moon", "giant mole", "sarachnis", "branda", "eldric", "royal titans",
        "amoxliatl", "kraken", "rex only", "gargoyles", "bryophyta", "obor", "hueycoatl", "ogress", "brutal black dragons", "green dragons", "blue dragons",
        "vyrewatch", "ankou", "fire giants", "cave horrors", "skeletal wyverns", "aviansie")
GROUP = ("corporeal beast", "nex", "nightmare", "chambers of xeric", "tombs of amascut", "theatre of blood", "yama", "kree'arra", "zilyana", "k'ril",
         "general graardor", "fractured archive", "callisto", "venenatis", "vet'ion", "barbarian assault", "maggot king")


def difficulty(title: str, kind: str) -> str:
    low = title.lower()
    if any(name in low for name in GROUP):
        return "very difficult alone"
    if any(name in low for name in EASY) or kind in ("Combat/Low", "Combat/Mid"):
        return "good for a beginner"
    return "for players with boss experience"
