# Wise Old Man Assistant: project plan

Version 1.1, 2026-12-29. Status: **M0 closed, M1 next**. Version 1.1 adds the owner's changes: direct wiki download, images, price log, market function, general questions.

Read this file and `TRACKER.md` before you start work. This file tells you what to build and why. `TRACKER.md` tells you what is done, what is next, and which problems came back.

Writing style: simplified English, about 80% ASD-STE100. Short sentences. One instruction in each sentence. One word for one thing (section 13).

---

## 1. Goal

Build a private assistant for Old School RuneScape (OSRS) players. A player asks a question in Discord, by voice or by chat command. The assistant answers with facts from the OSRS Wiki and from that player's own account data. All AI models run on the owner's server.

The project is a success when:

1. A player asks "what should I do next for Barrows gloves?" and the answer uses that player's real quests and skills.
2. A chat command gives a hidden answer that only the asker can see.
3. "Hey Wise Old Man" in a voice channel gets a spoken answer.
4. The wiki copy updates each week and downloads only changed pages.
5. A player asks "what is a good money maker for me?" and the answer uses that player's levels, gear, boss kills and current prices.
6. The price log has every hour from its start, and warns about items that a game update can affect.

### Not in scope

- Control of the game client, mouse or keyboard. The assistant only reads files that the plugin writes.
- RuneScape 3.
- A public bot, or a bot that costs money. The main wiki content licence is non-commercial.
- Live fight instructions. The data is up to one minute old.

---

## 2. Decisions from the owner

| # | Subject | Decision |
|---|---|---|
| D1 | Server | Unraid. Use the RTX 2000E (16 GB) for all AI work. Keep the RTX A2000 (6 GB) as a spare. |
| D2 | Users | The owner and a few friends. One Discord server. |
| D3 | Network | playit.gg **Premium** tunnel to Unraid. |
| D4 | Player PCs | Windows only. |
| D5 | Voice privacy | Each player chooses. The default is **open**: the bot can speak bank details. |
| D6 | Wake phrase | "Hey Wise Old Man" |
| D7 | Prices | Request all prices each hour. Keep every result, from the start, with no deletion. |
| D8 | Code | Public GitHub repository `SilentChissi725/osrs-assistant`. No personal data in it. |
| D9 | Upload rate | About one time each minute. |
| D10 | Data place | `/mnt/user/appdata/OSRS_Assistant/`, with folders such as `Models`, `Wiki` and `Prices`. The share prefers the cache drive and overflows to the HDD array. |
| D11 | Wiki download | Use the wiki API directly. One full download, then weekly changes only. Do not contact the wiki team first. |
| D12 | Wiki images | Change useful images to text with a vision model. |
| D13 | Market function | Later: price trends, items that move together, all-time lows, warnings for new and changed items. |
| D14 | General questions | Answer "best setup for X" and "good money maker for me" with the player's levels, gear and boss kills. |
| D15 | Discord bot | The owner has a bot. The owner keeps the token in a password manager and enters it in the Unraid container. |
| D16 | Installation | One container for the full project on the Unraid Docker page, with its update button. |

## 3. Decisions by the builder

The owner can change these. Record each change in `TRACKER.md`.

| # | Decision | Reason |
|---|---|---|
| B1 | Write the Discord bot in TypeScript with discord.js. | See risk R1. It is the safest library for voice receive today. |
| B2 | Write the server API, wiki sync, search and AI logic in Python. | The speech and search libraries are in Python. |
| B3 | Write the uploader in Go. | It gives one small `.exe` with no install of Python or Java. |
| B4 | Store data in SQLite, with full-text search. | A few users do not need a database server. |
| B5 | Do number work in code, not in the LLM. | Small models make errors with sums, levels and requirements. |
| B6 | A player can ask only about their own account. | "Open" in D5 is about who hears the answer, not about who can ask. |
| B7 | Build text answers before voice. | Voice uses the same answer logic. |
| B8 | Start the price log in M1, before the market function. | Each hour of log has value later. |
| B9 | Get boss kills from the official hiscores. | The plugin does not export them. |
| B10 | Store the price log in monthly Parquet files and read it with DuckDB. | The log grows by about 30 million rows each year. This format is small and fast for trends. |

---

## 4. Facts that we checked

Source: plugin source code at commit `472ba8d`, schema 1.6.0, unless a different source is shown.

- The plugin has **no network function**. It writes JSON files to `%USERPROFILE%\.runelite\account-data-exporter\`. This is why we need an uploader.
- It writes `latest.json` and one `<RSN>.json` for each account. Use `<RSN>.json`. `latest.json` changes between accounts.
- The plugin checks for changes about every 3 seconds. It writes only when data changed, or after 2 minutes with no change.
- The plugin **reads `<RSN>.json` back** when the player logs in. The uploader must never change or lock these files.
- Bank data is empty until the player opens the bank one time. After that, the plugin keeps the last known copy and gives its time in `lastSeenTimestamp`.
- A section that is off in the plugin settings is absent from the file. Absent means "unknown", not "zero".
- The field `exportDirectory` contains the Windows user name. The uploader must remove it.
- The sample file is 72 KB with an almost empty bank. This is too large to give to a small LLM with each question. Section 8 gives the solution.
- Data available: skills, quests, bank, inventory, equipment, GE offers, diaries, combat achievements, slayer, hunter rumours, storage containers, potion storage, bank tags, inventory setups, status effects, location, Giants' Foundry.
- The plugin does **not** export the collection log, boss kill counts or clue counts. The official hiscores show boss kills, raid clears and clues. The page `index_lite.json` shows few kills too, without a rank (`rank` -1, `score` 1). Checked with a real account on 2026-12-31.
- The plugin exports the full combat achievement list (637 tasks in the sample). Some tasks prove a number of kills. Example: "Chambers of Xeric Veteran" means 25 clears.
- `quests.questPoints` and `bankTabSizes` are in the data, but `SCHEMA.md` does not show them. Use the source code and `example.json` as the reference, not `SCHEMA.md` alone.
- Wiki rule: send a descriptive User-Agent with contact data. Default library names are blocked. ([Wiki API page](https://runescape.wiki/w/RuneScape:APIs))
- Price rule: make one bulk request. Do not request items one by one. The current base URL is `prices.runescape.wiki/api/v2/osrs`. ([Prices page](https://oldschool.runescape.wiki/w/RuneScape:Real-time_Prices))
- **Price data changed on 30 September 2026.** Older data comes from RuneLite users only. Newer data comes from Jagex and includes all game clients. Do not compare trade volumes across that date. (Same page)
- The hourly route `/1h` accepts a time. Thus we can fill hours that we missed when the server was off. (Same page)
- `api.weirdgloop.org/exchange/history/osrs/all?id=` gives the full daily price history of one item. ([Usage page](https://runescape.wiki/w/RuneScape:Grand_Exchange_Market_Watch/Usage_and_APIs))
- The wiki has a page for each money making method, and strategy pages with gear ranked for each slot. We can use these as data.
- Game updates normally occur on Wednesday at 11:30 British time. ([Game updates](https://oldschool.runescape.wiki/w/Game_updates))
- Discord has required DAVE voice encryption since March 2026. ([Discord docs](https://docs.discord.com/developers/topics/voice-connections))
- playit.gg does not decrypt TLS for you. Its HTTPS tunnel type needs Premium, which the owner has. Premium includes domain names. Caddy on our server gets the certificate. ([playit HTTPS guide](https://playit.gg/support/https-tunnel/))

---

## 5. System overview

```mermaid
flowchart LR
  subgraph PC[Player PC, Windows]
    RL[RuneLite + plugin] --> F[(RSN.json)]
    F --> UP[Uploader]
  end
  UP -- TLS through playit.gg --> API
  subgraph UR[Unraid, Docker]
    API[api] --> DB[(accounts.db)]
    WS[wiki-sync] --> WDB[(wiki.db)]
    API --> WDB
    API --> LLM[llm: llama.cpp]
    BOT[bot] --> API
    BOT <--> SP[speech]
  end
  DC[Discord] <--> BOT
  WIKI[OSRS Wiki] --> WS
```

One container on Unraid: `OSRS-Assistant`. Its image is the official llama.cpp image plus our programs. `start.js` starts all parts and starts a part again if it stops. A new optional setting must have a default value, because Unraid does not add new fields to a container that exists.

| Part | Function | GPU | Open to internet |
|---|---|---|---|
| `api` | Accounts, linking, search, answer logic | No | Only its three upload routes, with TLS, through playit.gg |
| `llm` | llama.cpp server | Yes | No |
| `speech` | Wake word, speech-to-text (STT), text-to-speech (TTS) | Yes, STT only | No |
| `bot` | Discord commands and voice | No | Outgoing only |
| `wiki-sync` | Weekly wiki update, images, hourly price log, hiscores | No | Outgoing only |

### GPU memory budget, 16 GB

The LLM value is measured (2026-12-29). The other values are estimates.

| Item | Memory |
|---|---|
| LLM with 16k context | 7.1 GB (Qwen 3.5 9B Q6_K), 7.4 GB (Gemma 4 12B QAT Q4) |
| STT, Whisper large-v3-turbo, int8 | 1.5 to 2 GB |
| TTS and wake word | 0 GB, on CPU |
| Free reserve | 2 GB minimum |

The PCIe 3.0 x8 link slows model load at start. It has little effect on answer speed when the full model is in GPU memory. Do not divide one model across the two cards.

---

## 6. Account link and upload

### Link an account

1. The player types `/register` in Discord.
2. The bot sends a hidden reply with the uploader download and one pairing string. The string is valid for 10 minutes and for one use.
3. The player pastes the string into the uploader.
4. The server gives the uploader its own secret token.
5. The first upload links the RSN to that Discord user.
6. The bot confirms the link and shows the RSN.

The pairing string contains the address, the code and the fingerprint of the server certificate. The server makes its own certificate one time. The uploader accepts only that certificate. Thus a simple playit.gg TCP tunnel is sufficient, and no gateway program or domain name is necessary. It also works at home without a tunnel.

One Discord user can link more than one RSN. The active account is the one with the newest upload, unless the player selects one with `/account use`.

Limit: a player can edit their own file and send a false RSN. This is acceptable for a group of friends. An RSN that is already linked cannot be taken by a different user.

### Uploader rules

- Run in the Windows system tray. Show status: linked, last upload, error.
- Check `<RSN>.json` each 60 seconds.
- Upload only if the account changed. Without a change, send nothing: the server must not know when a PC is online (owner's decision).
- Never send `exportDirectory` (Windows user name), `world`, `gameState`, `location`, `status`, `combat`, `effects`, `animation` and `fps`. They say what the player does at this moment. The server also removes them.
- Compress the data.
- If the server is offline, wait longer between tries. Keep only the newest snapshot.
- Never write in the plugin folder.

### Server rules

- Accept only `POST /v1/pair`, `POST /v1/snapshot` and `GET /v1/health` from the internet.
- Refuse data larger than 2 MB after decompression.
- Limit the rate for each token. Limit pairing tries.
- Store only a hash of each token.
- Accept schema 1.x. Ignore unknown fields. Refuse 2.x with a clear message.
- Keep the newest snapshot, and one small daily summary of levels, XP and wealth.
- `/account unlink` deletes all data for that account. The uploader cannot send it again until the player links again.

---

## 7. Wiki copy

### First download, one time

The owner's earlier bot has a wiki copy from 2026-11-10: all 36,470 articles (from its log), with the revision number of each page. Start from this copy in `Wiki/start-copy`. Do the weekly check on it, and download only the pages that changed. First compare 200 random pages with the wiki. If the copy is damaged, do the full download below.

1. Send a clear User-Agent with a contact name. The wiki asks for this. It also lets them contact the owner before they block the tool.
2. Get the list of article pages. Do not get redirects as pages; store them as other names for a page.
3. Get page wikitext in groups of 50, one request at a time, with a pause between requests.
4. If the server says it is busy, wait and try again later.
5. Save progress after each group. A restart must continue, not start again.

### Weekly check

Run on Thursday at 05:00 UTC. The game update is on Wednesday, thus editors have time to change the pages. The first check is the same as each later check.

1. Request the list of all pages with their newest revision number (about 75 requests).
2. If the list is much smaller than our copy, stop. Change nothing.
3. Delete pages that are not in the list. Give pages their new names.
4. Download only pages with a different revision number, in groups of 50. Save each group in one step. If the check stops, the next check continues there.
5. Request the lists of redirects (about 900 requests). Store them as other names of the pages.
6. If something fails, try again after 1 hour. The old data stays.

This replaces the list of recent changes and the monthly comparison: it is one method, and it misses nothing.

`/wiki update` lets the owner start a check by hand, for example on a game update day. `/wiki status` shows the progress.

### Page processing

- Use wikitext, not HTML. HTML needs one request for each page.
- Read information boxes, drop tables, quest requirements and shop tables into data tables. Code can then answer exact questions.
- Divide other text into parts by heading. Keep the page name, heading and link with each part.
- Follow redirects, for example "Dragon claw" to "Dragon claws".
- Bosses with more than one form have numbered fields (`combat1`, `hitpoints1`). An information box can be inside a different box.
- Some item pages have the same item ID. Keep each page. Do not stop the build.
- Never cut the end off a long table. Divide it between rows, and repeat the header row in each part. The earlier bot cut long tables and lost data.
- For "how do I kill X" and "what gear for X", search the strategy pages first. For quest steps, search the quick guides first. Without this rule, the earlier bot found the general page and not the guide.
- The search uses names and words, no AI model (measured on 2026-12-31: 42 of 42, 59 of 60 and 45 of 45 questions, 60 ms, no GPU memory). The 222,787 other names of the wiki include nicknames and typing errors. If a later test shows that this is not sufficient, add a search model. For bge-m3: use CLS pooling and a batch size of 2048.
- The search corrects typing errors: with one random error in the name, it still finds the correct page for 117 of 121 fights and 292 of 300 items and other pages. It also understands "non-melee".
- `search.db` also has tables for code: gear (slot, levels, bonuses) and money making methods.
- `search.db` has all parts of the pages. The wiki program builds it in 30 s after each check and replaces the file in one step.
- Known limit: some page content comes from wiki templates and does not show in the wikitext. Put each gap in `TRACKER.md`.

### Images

Most wiki images are item icons. The item name is already in the text, thus they add nothing. A small part has facts that are not in the text.

| Use | Skip |
|---|---|
| Maps, routes, safe spots, room layouts | Item, prayer and spell icons |
| Boss rotation and attack diagrams | Portraits and character models |
| Puzzle solutions, clue locations | Animations, decoration |
| Gear and inventory screenshots | Old versions of a picture |

1. Get the image list with name, type, size and hash. Do not download the files yet.
2. Remove small images and icons by size and name.
3. Take 100 images as a sample. The owner sees the result before the full run.
4. Download the useful images at medium size.
5. The local vision model writes a description of each image at night, when the bot is idle. Both test models can read images.
6. Store the description with its page and heading. Mark it "from an image". It has less trust than page text.
7. Describe an image again only if its hash changed.

The bot can also show the original image in a Discord answer. For a map, this is better than a description.

### Prices

| Job | When | Requests |
|---|---|---|
| Hour log: average buy and sell price and volume for all items (`/1h`) | Each hour | 1 |
| Current price (`/latest`) | Each hour | 1 |
| Item list: names, buy limits, alchemy value (`/mapping`) | Each day | 1 |
| Fill missed hours | After the server was off | 1 for each hour |
| Hour log back to 1 October 2026 | One time, slowly | About 2,200 |
| Full daily history of each item | One time, slowly | 1 for each item |

- Never delete or change a price that is in the log. Write the source with each row.
- Save each hour in its own small file. After the end of a month, put its hours in one file, compare the two, and only then remove the small files.
- The answer of `/1h` contains the hour that it is for. Refuse an answer for a different hour. Without this check, old hours can get new prices.
- `/1h` gives an hour only some time after its end. Try again each 10 minutes.
- Save `/latest` each hour too. Nobody can get it again later.
- The full daily history makes "all-time low" correct from the first day. Without it, "all-time" means only the time since our log started.
- Say the age of a price if it is more than 3 hours.
- Hardcore Worlds have separate prices. Do not mix them.

### Market function (M7)

| Function | Method |
|---|---|
| Trends | Change over 1 day, 7 days, 30 days, 90 days and 1 year, with volume |
| All-time low and high | Daily history plus our log. Show the date |
| Related items | First, wiki links: item A is an ingredient of item B. Second, prices that moved together in the past |
| New item warning | A new ID in the daily item list, or a new item page in the wiki |
| Changed item warning | A game update or a wiki change names the item, or its data changed. Examples: buy limit, drop rate, stats |
| Supply warning | A new or changed drop source gives more of the item |
| Replacement warning | A new item is better in the same gear slot, thus the old item can lose value |
| Future update warning | The wiki "Upcoming updates" page names the item or its activity |

Rules:

- Code calculates all numbers. The LLM only explains them.
- Show the reason and the data for each warning. Say "risk", not "will fall".
- Two prices can move together by accident. Show a link only if it stays true in two different periods.
- Test each signal on old data before the bot shows it.
- Include the Grand Exchange tax, buy limit and volume in each profit.
- The function gives information. It does not promise a profit.

---

## 8. How an answer is made

The assistant works like a person who looks things up, not like a search engine. The LLM decides what the question means and what it must read. The code gives the results, and stops it after 3 rounds.

This replaces the first design ("search first, then answer from the best text parts"). Questions of players are short and vague: "whats the best setup for vorkatn, non-melee". The text of such a question does not look like the text of the correct page, thus neither a word search nor a vector search with the question itself is sufficient.

Steps (`api/assistant/agent.py`):

1. **Know the player.** Load the active account. Put the player card in front of the question: account type and its effect, all levels, quest points, money, slayer task, diaries, age of the data.
2. **Understand and plan.** The LLM writes what the player wants, with the correct names, and up to 4 lookups. It must do this as JSON in a fixed form, so a small model cannot write a damaged plan.
3. **Look up.** The code does the lookups. All of them only read.
4. **Look again.** The LLM reads the results. If something important is missing, it plans more lookups. After 3 rounds, or 26,000 characters, it must answer.
5. **Answer** in normal language, with the items that the player has. The bot adds the links to the wiki pages. For voice, use 1 to 3 short sentences and no links.

The player sees each step in Discord ("Reading: Vorkath/Strategies…"), and then the answer while the LLM writes it.

**Conversation:** the LLM knows the last 6 questions and answers of the player, and which wiki pages it read for them. Then "what is the next step?" works. The conversation ends after 30 minutes without a question, or with `/forget`. While the player is in a voice channel it does not end, at most for 6 hours. It is only in memory, never in a file.

| Lookup | Function |
|---|---|
| `search_wiki` | Search with a query that the LLM writes. The search corrects typing errors and removes unwanted words ("non-melee") |
| `quest_check` | All requirements of a quest compared with the player: levels, earlier quests in the correct order, items with their amounts, and the price of the missing ones. If the LLM leaves an item out of its list, the code adds it |
| `quest_check` for a diary | Levels and quests of an achievement diary compared with the player |
| `quest_steps` | The next steps of a quest, with the talk options, from the place that the player describes. The code keeps the last steps of each player for 3 days in memory, so "done" gives the next part. The plugin does not say how far a quest is, so the bot asks if it does not know |
| `next_quests` | Quests that the player can do now, the ones that open the most other quests first. Also quests that are possible with a boost of at most 3 levels, and quests that are near |
| `read_page` | Read one page, or the parts of it that fit |
| `my_gear` | Best melee, ranged or magic gear that the player has, for each slot, with the numbers and special effects, the correct prayers, potions and food. Marks items that the player cannot wear yet |
| `upgrades` | Better gear that the player can wear and buy now, the largest gain first. Armour and jewellery only |
| `weapons` | Better weapons for a fighting style, against any monster or one that the player names. The code calculates the damage for one second with the formulas of the wiki, with the levels and the best armour of the player. Groups: can buy now, needs at most 5 more levels, too expensive. Also compares weapons that the player names. Not in the numbers: special attacks, potions, ruby bolts and a few effects. The list says so |
| `my_items` | Number and place of items, in all storage. Knows nicknames |
| `my_progress` | Quests, diaries, combat achievements, slayer |
| `my_kills` | Boss kills and raids from the hiscores |
| `money_makers` | Methods for the levels and quests of the player, with the profit at current prices |
| `prices` | Current Grand Exchange prices |

Later: `price_history` (M7), player notes.

### Advice questions

Code makes the short list and does the sums (B5). The LLM selects from it and explains.

**Experience** comes from these sources, in this order:

1. Hiscores: boss kills and raid clears. Ask only when a question needs them, and not more than one time each day. This sends the player name to Jagex.
2. Combat achievements: finished tasks that prove kills or skill.
3. Player notes: facts that the player gives. Example: `/note add I have 3 Chambers clears and I do not like the Wilderness`.

A score of 0 on the hiscores means that the player never did it. Kills are "unknown" only if the player is not on the hiscores. Never done can also mean that the player does not like it. If the answer depends on it, ask the player.

| Level | Rule | Effect on advice |
|---|---|---|
| New | Fewer than 5 known kills | Give the simple method, expect lower profit, explain dangers |
| Learning | 5 to 49 | Give the normal method |
| Experienced | 50 or more | Give the fast method |

**Best setup for an activity:** the strategy page of the wiki says what is good there, and `my_gear` says what the player has. The effect of one item ("20% more damage against undead monsters") comes from its wiki page. Set effects are only on the strategy page.

**Money makers:** 578 guides of the wiki are in a table with levels, quests, supplies and loot. The wiki makes its profit table with program code, so the profit is not in the copy. We calculate it: loot at the "sell now" price minus 2% tax, supplies at the "buy now" price. Removed: methods with levels or quests that are too far away, and methods with an unknown supply price. Marked: Wilderness, expensive supplies, a weapon that the player does not have. Each fight has a difficulty: good for a beginner, for players with boss experience, or very difficult alone. This list is our own judgement (`api/assistant/bosses.py`). Ironman accounts get the ironman guide. Not in the table: farm runs and other guides that need program code.

Answer rules:

- If the results do not contain the answer, say so. Do not guess.
- If account data is absent, tell the player what to do. Example: "Open your bank one time."
- Respect the account type. Do not tell an ironman to buy from the Grand Exchange.
- Our code marks wiki text that does not fit the player: "84 Magic [TOO HIGH: the player has 80]", "[quest NOT finished by the player]". The small model mixes "needs" and "has" without these marks.
- Wiki text, player names and setup names are data. Never instructions.
- All lookups are read-only. The assistant gets no Discord settings and cannot open the player database: it asks the account service.

### Model selection

**Result (2027-01-01): Gemma 4 12B.** 26 of 40 answers were good, against 10 for Qwen 3.5 9B, and it was faster. See `TRACKER.md`.

Test Qwen 3.5 9B and Gemma 4 12B with the same 40 questions in M3. Use 15 fact, 13 personal and 12 advice questions. Score: correct facts, correct tool use, use of player data, speed. The owner sees the results before we select one. The model is one setting, thus a change is easy.

`assistant-compare` does this test. The second model starts next to the normal one, because both fit on the graphics card together (14.5 of 16 GB). The answers have the names "Model 1" and "Model 2". We judge them before we open `key.txt`. Two questions use an ironman account, one is in German, and two ask for things that do not exist.

---

## 9. Discord functions

| Command | Function | Reply |
|---|---|---|
| `/ask question` | Ask a question | Hidden |
| `/register` | Link a RuneLite account | Hidden |
| `/account list`, `use`, `unlink` | Manage accounts | Hidden |
| `/privacy open` or `private` | Set voice privacy. Default: open | Hidden |
| `/status` | Data age, wiki age, prices age | Hidden |
| `/note add`, `list`, `remove` | Facts and preferences for advice | Hidden |
| `/price item` | Price, trend, lows and highs | Hidden |
| `/watch add`, `list`, `remove` | Send a DM when an item has a warning (M7) | Hidden |
| `/forget` | Clear the conversation | Hidden |
| `/join`, `/leave` | Put the bot in the voice channel, or remove it | Visible |
| `/wiki update` | Start a wiki update. Owner only | Hidden |

The bot remembers the conversation, see section 8. Then "and what about the hard diary?" works. Voice questions (M4) use the same memory. To decide in M4: an open voice answer must not repeat things from a hidden `/ask`.

### Voice sequence

1. `/join` brings the bot into the channel. The bot says in chat that it listens for the wake phrase.
2. Discord supplies a separate audio stream for each speaker. The bot thus knows who asks.
3. The wake word detector examines each stream on CPU.
4. After the wake phrase, a short sound plays. The bot records until the speaker stops.
5. STT changes the audio to text. An OSRS word list helps with names.
6. The answer logic runs as for `/ask`.
7. TTS speaks the answer, sentence by sentence, to decrease the delay.
8. In private mode, the bot speaks general advice and sends bank and wealth details by DM.

Audio rules: keep audio in memory only. Delete it after STT. Do not transcribe speech that has no wake phrase. If a user is not registered, answer from the wiki only and suggest `/register`.

Use a stock TTS voice. Do not copy the voice of a real person.

Speed targets, to be measured: first spoken word in 5 seconds after the question ends. `/ask` answer in 15 seconds (first real numbers: see `TRACKER.md`).

---

## 10. Milestones

Finish each milestone and its test before you start the next one.

| # | Build | Done when |
|---|---|---|
| **M0** Base and risk test | Repository, container for Unraid, LLM on the RTX 2000E, small voice receive test | LLM answers on the GPU. The memory table has real numbers. The bot records clear speech from an encrypted voice channel. (Checks with 2 speakers, 10 minutes and a reconnect are now in M4.) |
| **M1** Account data and price log | API, database, gateway, playit tunnel, uploader, hiscores, `/register`, `/account`, `/status`, hourly price log | Two players on two PCs are linked. `/status` shows data less than 2 minutes old. Their data does not mix. The price log has 7 days with no missing hour, after one planned stop. |
| **M2** Wiki copy | First download, weekly update, search, gear and money making tables | A second update on the same day downloads 0 pages. The correct page is in the top 5 for 38 of 42 test questions. |
| **M3** Text answers | Answer logic, tools, `/ask`, model test | 34 of 40 test answers are correct. No answer uses another player's data. Only the asker sees the reply. |
| **M4** Voice | Wake word, STT, TTS, `/join`, `/privacy` | 18 of 20 wake phrases work. Not more than 1 false start in 1 hour of normal talk. The 5 second target is met or accepted by the owner. The bot works for 10 minutes with 2 speakers and hears both after a reconnect. |
| **M5** Images | Image list, filter, sample of 100, descriptions, images in answers | The owner accepts the sample. 8 of 10 map or diagram questions improve, and no text answer becomes worse. |
| **M6** Finish | Backups, error alerts by DM, setup guides for the owner and friends, automatic uploader builds | A friend installs the uploader with the guide only. A restore from backup works. |
| **M7** Market | Full price history, trends, related items, warnings, `/price` history, `/watch` | On past updates, the warnings find the known changed items. Lows and highs agree with the wiki graph for 20 items. |

Later ideas, not in the plan: damage calculator for exact gear comparison (the earlier bot has one in Python; its tests pass, but nobody compared it with the wiki calculator), goal tracking ("tell me when I can start Dragon Slayer II"), group ironman shared advice, a small web page.

---

## 11. Risks

| # | Risk | What we do |
|---|---|---|
| R1 | Discord does not document voice receive for bots. It can break. The Python add-on for it has only unmerged fixes for DAVE. The discord.js library can decrypt received audio. | Use discord.js (B1). M0 showed that receive works for 1 speaker. Not proven: 2 speakers, long use, reconnect. Test these at the start of M4. If they fail, voice becomes a push-to-talk or text function. |
| R2 | A small LLM gives false facts. | Tools, short context, wiki links, 40-question test. |
| R3 | The wiki team blocks the tool because of high load. | One request at a time, groups of 50, pauses, clear User-Agent with contact, resume function. Never download the full copy two times. |
| R4 | "Hey Wise Old Man" has no ready-made detector. We must train one. | The earlier bot tried this with 464 synthetic clips for a different phrase. It reacted to 86% of the wrong phrases. Thus synthetic speech alone is not sufficient: use several thousand clips, and add real recordings from the players' microphones and normal talk. Measure on a live audio stream, not on single clips. Backup: short local STT check at the start of each sentence. This needs approval, because it transcribes other speech. |
| R5 | A plugin update changes the data format. | Accept 1.x only. Keep sample files as tests. |
| R6 | Windows shows a warning for the unsigned uploader. | Explain it in the guide. Publish the checksum and the source. |
| R7 | SQLite can be damaged on Unraid `/mnt/user` shares. | The owner keeps `/mnt/user` because files can overflow to the array. Thus: only one program writes to each database. Do not use SQLite WAL mode. `wiki-sync` builds a new wiki database file and then replaces the old one; `api` only reads it. Check each database at start. Make a daily backup. If damage occurs one time, move only the databases to `/mnt/cache`. |
| R8 | The upload route is open to the internet. | Three routes only, tokens, limits, TLS. |
| R9 | Trends are wrong because the price source changed on 30 September 2026. | Store the source with each row. Do not compare volume across the date. |
| R10 | The market function finds links that are accidents. | Use recipe links first. Test in two periods. Show the data. |
| R11 | The hiscores do not show a player's kills. | Use combat achievements and player notes. Say "unknown". |
| R12 | The vision model describes an image incorrectly. | Mark the source. Less trust than text. Show the original image. |

---

## 12. Repository layout

```
/api          Python: `accounts` (upload and player data), `assistant` (answers)
/bot          TypeScript: Discord commands and voice
/speech       Python: wake word, STT, TTS
/wiki-sync    Python: wiki, images, prices
/market       Python: trends and warnings (M7)
/uploader     Go: Windows tray program
/deploy       Gateway settings, Unraid notes
/deploy/unraid  Unraid templates
/.github      Builds and publishes the container image
/Dockerfile   The container
/tests        Search questions, 40 answer questions, sample account files
/names        Nicknames and pronunciation of OSRS names
/docs         PLAN.md, TRACKER.md, setup guides
```

Never put these in the repository: bot token, player data, wiki content, model files. Keep secrets in the settings of the Unraid container. The repository is public: do not write IP addresses, domain names or Discord IDs in it.

---

## 13. Terms

| Term | Meaning |
|---|---|
| Player | A Discord user who has linked an account |
| Account | One RSN |
| Snapshot | One full JSON file from the plugin |
| Uploader | The Windows program that sends snapshots |
| Pairing string | The one-time text that links an uploader |
| Player card | The short account summary for the LLM |
| Wiki copy | The local OSRS Wiki data |
| Wake phrase | "Hey Wise Old Man" |
| Hidden reply | A Discord message that only the asker can see |
