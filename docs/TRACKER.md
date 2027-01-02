# Tracker

Read this file at the start of each work session. Update it at the end of each work session. `PLAN.md` holds the design. This file holds the state.

## Now

- **Milestone:** M3, text answers. Small parts of M1 and M2 are open
- **State:** `assistant-check players` ran on the server. 29 answers read: 9 good, 9 weak, 11 with a real mistake. The word check said 28 of 29. Most causes were in our code and are corrected (issues 25 to 32)
- **Next step:** owner updates the container and runs `assistant-check players` again. Claude reads each answer and compares. Then the market trends (M7). Voice (M4) only when the owner wants to test voice. Later: the price log misses 1 old hour, find out which one and why. Open in M1: a friend links a PC

## Session rules

1. Read "Now", "Open questions" and "Issue log" first.
2. Before you fix a problem, search the issue log for the same symptom.
3. If the symptom is there, add 1 to "Seen". Do not make a new line.
4. **Seen 2 times:** find the root cause. Add a test that fails without the fix.
5. **Seen 3 times:** stop. Do not patch again. Change the design and record a decision.
6. Write what you tried, also if it failed.
7. Mark a task done only when its test passes.
8. If the work does not agree with `PLAN.md`, change the plan first.
9. For each test or command that the owner must run, give: the exact command, how to do it, why, and the risk (🟢 reads only, 🟡 can be undone, 🔴 permanent).
10. Give the owner **one step at a time**. Wait for the output, compare it with the expected result, then give the next step.

## Open questions

| # | Question | Needed for | Answer |
|---|---|---|---|
| Q1 | What is the GitHub owner and repository name? Public or private? | M0 | `SilentChissi725/osrs-assistant`, public (`Chissi123` is the display name). Claude has access |
| Q2 | Can the owner create the Discord bot and keep its token in `.env`? | M0 | Yes, the bot exists |
| Q3 | Which contact data goes in the wiki User-Agent (Discord name or email)? | M1 | The owner types it in the field "Contact for the OSRS Wiki" of the container |
| Q7 | The repository was public on 2026-12-30. Did the owner want that? | M1 | Yes. Checked all versions of all files: no secrets, email addresses, IP addresses or Discord IDs |
| Q4 | Where is the data on Unraid? | M0 | `/mnt/user/appdata/OSRS_Assistant`. Cache preferred, overflow to the array. "Exclusive access" is not possible with overflow, see risk R7 |
| Q5 | Does the owner accept the backup wake method in risk R4, if it is necessary? | M4 | |
| Q8 | The virtual machine "Windows 11" is set to use the RTX 2000E. Does the owner still need that? The bot and the machine cannot use the card at the same time | M0 | Owner wants the A2000 for the machine. **Not safe now:** the A2000 is in one IOMMU group with the SATA controller, both NVMe drives, a USB controller and the network card. The cards cannot change slots (one is dual slot). Answer: the machine keeps the RTX 2000E and takes turns with the bot. It is used rarely, for game streaming (Sunshine and Moonlight) |
| Q9 | Does `/1h?timestamp=` of the price API v2 give old hours? A web tool got the newest hour for each time, but that tool possibly removes the time from the address | M1 | Yes. The server saved 68 old hours in the first 4 minutes, each with the correct time |
| Q6 | Does the existing bot already run a different program? | M0 | Yes, known since 2026-12-31: the owner's game bot, which creates, starts and stops Docker containers. The OSRS Assistant gets its own Discord application |

## Tasks

### M0 Base and risk test
- [x] Create the project layout
- [x] Push to the private GitHub repository (merged into `main`)
- [x] Automatic update script `deploy/update.sh`. 16 tests pass in `tests/test_update.sh`, with a fake docker
- [x] Update script works on the real server (`e6fe44b` to `99effb0`)
- [x] Hourly timer for the update script: cancelled. Unraid makes the updates (D16)
- [x] One Unraid container with the bot and the model. Tested here with the template code and update code of Unraid 7.1.4, and with a stand-in for llama.cpp
- [x] Container works on the real server: `/status` is green
- [x] The update button works (version `29a1637`)
- [x] GPU hand-over between the bot and a VM. 16 tests pass with false programs
- [x] GPU hand-over works on the real server
- [x] Remove the old installation
- [x] One OSRS folder in appdata: move the wiki copy, delete `OSRS_Voice_Bot`
- [x] Persistence mode stays on after a server restart. The line was already in `/boot/config/go`
- [x] Docker Compose with the RTX 2000E selected by its GPU ID (configuration checked only)
- [x] LLM check script
- [x] Voice test bot
- [x] Run llama.cpp with each test model. Record memory and speed
- [x] Voice receive test, short version: 1 speaker, 10 seconds of speech, clear
- [x] Decide: continue with voice

### M1 Account data and price log
- [x] API and database (16 tests)
- [x] Certificate with fingerprint in the link text
- [x] Pairing and tokens
- [x] Windows uploader. The owner's PC is linked through the tunnel (2026-12-31)
- [x] `/register`, `/account`, `/status` with real Discord
- [x] playit.gg TCP tunnel
- [ ] A friend links a PC
- [x] Hiscores: boss kills and raid clears. The owner compared all numbers. 0 means "never done", not "unknown"
- [ ] Hourly price log, with fill of missed hours. Works on the server since 2026-12-31. Still to do: 7 days with no missing hour, after one planned stop
- [ ] Hour log back to 1 October 2026
- [ ] Test with two players

### M2 Wiki copy
- [x] Check the start copy, then download only changed pages. Full download with resume as backup
- [x] Page processing. `/home/claude/wikidata/pages.db` in the workspace of Claude is a copy for tests
- [x] Weekly check on the server. A second check downloads 0 pages
- [x] `/wiki update` in Discord
- [x] Search with names and words
- [x] Typing errors, short forms and "non-melee" in the search
- [x] Tables: gear by slot, money making methods
- [x] Search test: `python3 tests/search_questions.py pages.db`

### M3 Text answers
- [x] Player card
- [x] Lookups: wiki, page, gear, items, progress, kills, money makers, prices
- [x] The LLM plans, looks up, looks again, answers (built, not tested with a real model)
- [x] `assistant-check` on the server, first run
- [x] Quest check, next quests, item effects, prayers, boss difficulty
- [x] Conversation: 30 minutes, or as long as the player is in a voice channel
- [x] `assistant-check`, second run
- [x] Marks in the wiki text for levels and quests that the player does not have
- [ ] `assistant-check`, third run
- [ ] `/note`
- [x] `/ask` with hidden reply and `/forget`
- [x] Conversation memory
- [x] Model test. Owner selects the model
- [x] Tips for weapons
- [x] `assistant-check players` on the server, first run, each answer read
- [ ] `assistant-check players`, second run

### M4 Voice
- [ ] Collect real recordings of the wake phrase and of normal talk. The players must agree
- [ ] Train the wake phrase detector
- [ ] STT with OSRS word list
- [ ] TTS. Listen to each name in `names/pronunciation.yaml`
- [ ] `/join`, `/leave`, `/privacy`
- [ ] Voice test with the real bot. Include the checks moved from M0: 2 speakers, 10 minutes, 1 reconnect

### M5 Images
- [ ] Image list and filter
- [ ] Sample of 100 for the owner
- [ ] Descriptions at night
- [ ] Show images in answers

### M6 Finish
- [ ] Backup and restore
- [ ] Error alerts to the owner
- [ ] Automatic uploader builds
- [ ] Guide for the owner
- [ ] Guide for friends

### M7 Market
- [ ] Full daily history of each item
- [ ] Trends, lows and highs
- [ ] Related items
- [ ] Warnings: new item, changed item, supply, replacement, future update
- [ ] `/price` history and `/watch`
- [ ] Test the warnings on past updates

## Issue log

States: open, fixed, watching.

| # | Symptom | Where | Seen | Root cause | Tried and failed | Fix and test | State |
|---|---|---|---|---|---|---|---|
| 1 | A speaker becomes silent for the bot | Voice, discord.js library | 0 (found in source code) | The library closes the audio stream after repeated decryption failures | | Subscribe again on the next speech. Counted as "stream restarts" in the voice test | watching |
| 2 | Voice keys can show in logs | Voice, discord.js library | 0 (found in source code) | Debug messages contain session data | | Never print debug messages. Only count them | watching |
| 3 | Containers cannot reach the LLM | llama.cpp | 0 (found in documents) | New versions use port 9931 as default | | Port 8080 is set in `bot/src/services.ts` | fixed |
| 4 | "The operation was aborted" after `/osrs-voicetest reconnect` | Voice test bot | 1 | Our error. `disconnect()` in the discord.js library erases the channel ID, thus `rejoin()` asked for no channel | | Give the channel ID to `rejoin()`. Test in `bot/src/reconnect.test.ts` fails without the fix. The real bot must use the same function | watching. Not proven with Discord. Check in M4 |
| 5 | `unknown device: GPU-...`, container does not start. `RmInitAdapter failed (0x22:0x51:884)` in `dmesg` | NVIDIA driver on the server | 1 | The driver stops the RTX 2000E when no program uses it. The next start of the card sometimes fails. Other Unraid users report the same code. `/boot/config/go` has `nvidia-smi -pm 1` since 2026-11-23 and the server started on 2026-12-02, thus the setting was lost after the start. Probable reason, not proven: the VM used the card, and that resets the setting | | `nvidia-smi -i ID -pm 1` (persistence mode). Then the container started. The hand-over script turns it on again after each VM. If this symptom comes back without a VM, the reason above is wrong | watching |
| 6 | `error while loading shared libraries: libllama-server-impl.so` | Our container | 1 | Our error. The official image finds its libraries only from the folder `/app`, and we started it from a different folder. The image test accepted an error line as "started" | | Start the model in `/app`. The image test now runs the model server with `--version` and refuses library errors. It fails without the fix | fixed. Model ready on the server in 8 s |
| 7 | `/status` shows "Something went wrong. The admin can see details in the bot log", and our log shows `Unknown interaction` | Discord | 1 | That text is not in our code and not in the code of the earlier bot. The owner's game bot uses the same bot token, also has `/status`, and answered first | | Our bot gets its own Discord application and token. No reset is necessary, because both programs belong to the owner. The log now explains this case | open |
| 8 | The build of `main` fails at "Try the image", but the same code passed before | `tests/test_image.sh` | 1 | Our error. `docker logs` with `grep -q` and `pipefail`: the first match closes the pipe, docker fails, and the test says "absent". A check with `!` could pass although the bad text was there | | Read the full log first, then search. Shown with a false docker | watching |
| 9 | `[wiki] The check stopped: the wiki refused the question (params)` after all pages were downloaded | Wiki copy | 1 | Our error. MediaWiki does not permit `generator=allpages` together with `redirects`. Our false wiki accepted it | | Use the lists `allpages` and `allredirects`, checked in the source of MediaWiki. The false wiki now refuses the old request too. The log shows the reason that the wiki gives | fixed. Second check on the server is complete |
| 10 | `/wiki search` finds nothing useful for "whats the best setup for vorkatn, non-melee" | Wiki search | 1 | Our error. One typing error made the name unknown, "whats" matched a page name, and "melee" was searched although the player did not want it. All test questions had correct names | | Correct the spelling with the list of all names, know short forms, remove unwanted words. The question is now in the test. The larger fix is the new design: the LLM writes the search query | watching |
| 11 | `/ask` gives wrong advice although the lookups were good: Piety for a ranged setup, no antifire for Vorkath, Corporeal Beast for a beginner, recommended levels of the wiki told as the levels of the player, requirements of a finished quest | `assistant-check` | 1 | The results did not have the facts (prayers, effects, potions, difficulty), so the model used its memory. And the word check said 11 of 12, thus it was too weak | | Code gives these facts now. The prompt separates "the player has" from "the wiki recommends". The check also has patterns for mistakes | watching |
| 12 | `assistant-check` stops with `no such table: spelling` directly after an update | Search file | 1 | Our error. The new program read the search file of the old version. The wiki program needs about a minute to make it again. `/ask` had the same problem | | `Box.fresh()` compares the format. `/ask` says "try again soon", the check waits. Test: `test_an_old_search_file_gives_a_clear_message` | fixed |
| 13 | `/ask` says that the player has 84 Magic and finished A Kingdom Divided. Both are wrong, the wiki page only asks for them. Also: fire cape for a ranged setup, a Twisted bow as advice for a beginner, items of a quest not divided into "has" and "missing" | `assistant-check` and a real question of the owner | 1 | The small model mixes what a page needs with what the player has | | `marks.py` writes the difference into the wiki text. The gear list says USE. Money methods with a weapon that the player does not have are removed. `quest_check` always gives two item lists | watching |
| 14 | Item lists of quests: "8 oak planks" counted as owned with only one plank, a pickaxe counted as an axe, a title line shown as an item, the Seal of Passage in no list. Grim Tales shown as not possible although a boost is permitted. "Experienced" explained as experience points | Real questions of the owner | 1 | The code compared names only, without amounts. The LLM can leave out one item of a long list | | Amounts, groups and alternatives are in the search file (format 5). The code compares the answer with the list and adds forgotten items. `next_quests` gives reasons: what a quest opens, length, quest points | watching |
| 15 | `/ask` says that the player has no rake, secateurs or watering can, although they are in his bank | Real question of the owner, then a read-only look at the stored data | 1 | Our error. On a free-to-play world the game writes "Rake (Members)". The exact comparison of issue 14 did not know this. The sample data comes from a members world | | `Player.items()` removes the ending, thus it is correct for all lookups. Test: `test_items_from_a_free_to_play_world`. The check player has such names too | watching |
| 16 | "Whats the next step" gives a summary of the full quest, and says that the player has all items | Real question of the owner | 1 | The model read the full guide and had no place to start. The plugin does not say how far a quest is | | `quest_steps` finds the place from the words of the player and gives the next steps. If the place is not known, the bot asks | watching |
| 17 | "Ive done the quiz" gives the quiz again. The numbers of our steps look like talk options. "How do i start it" repeats the item list | Real quest of the owner | 1 | The wiki text lost which lines are below a step, so 7 quiz answers became 7 steps. And the model had to remember the place alone | | Lines below a step stay below it (search file format 6). The code keeps the steps that the player got, for 3 days, and selects the next ones. No step numbers. Test: all quests with a quick guide from start to end, each step one time | fixed |
| 18 | The steps of a quest have the titles "You have" and "Still to get" from the item lists. No hint that other parts are possible while the crops grow | Real quest of the owner | 1 | The model used the format of the item lists for the line "Always have on you" | | The code writes BRING. The player can ask what to do while he waits | watching |
| 19 | "Where do I get a whip" has no sources. 1,374 items had no "where to get" part, for example abyssal whip, berserker ring, ranger boots | Model test | 2 | Our error. A drop line with a footnote has a template in it, and the program skipped such lines. Different names such as "(uncharged)" were also missing | | Read nested templates and different names (search file format 7). Now 44 of 3,753 items have no sources | fixed |
| 20 | Both models do not know "tbow", and look up invented names | Model test | 1 | The wiki copy knows the nickname, but the model did not ask for it | | The code writes "tbow = Twisted bow" below the question. Only clear cases, because the model believes each name | watching |
| 21 | `/ask` answers English questions in German | Real questions of the owner | 2 | Our error. The instructions had the example "German question, German answer", and the model used it always | | The code finds the language and orders it at the end of each question. Test: `test_the_answer_has_the_language_of_the_question` | watching |
| 22 | `/ask` suggests a Masori body instead of a Crystal body | Real question of the owner | 1 | The upgrade list compared numbers only. Crystal armour makes the crystal bow and the Bow of faerdhinen stronger | | Armour stays if its effect names a weapon that the player has | fixed |
| 23 | `/ask` suggests a Twisted buckler as first upgrade to a player with a Bow of faerdhinen | Real question of the owner | 1 | The bow needs both hands, so he cannot use a shield. The list also showed the numbers of the new item and not the difference, so small gains looked large | | No shields if the best weapon is two-handed. The list shows the change against the item of now, and marks a SMALL gain | watching |
| 24 | The levels for 177 items were missing or wrong: Ancestral without 75 Magic, Dragon scimitar with "64 Magic" | Found while we made the weapon list | 1 | The program knew only 3 ways in which the wiki writes a level. The wiki has more: "level 65 in Ranged", "Attack and Strength levels of 75", "must have 70 Attack" | | More ways. Strong weapons without a level are not suggested. Test: `test_the_levels_of_gear` | fixed |
| 25 | "No, you do not need Desert Treasure for Barrows gloves" | `assistant-check players` | 1 | The page of the item names only the last quest | | The page of an item now gets the full row of quests before it. Test: `test_all_quests_before_an_item` | watching |
| 26 | `/ask` lists finished quests as missing for a diary | `assistant-check players` | 1 | No program compared diaries with the player | | `diaries.py`. Test: `test_a_diary_is_compared_with_the_player` | watching |
| 27 | Salve amulet against Jad, and Crystal armour for melee and magic | `assistant-check players` | 1 | The gear list gave extra points to each special effect, also if it does not help in this fight or style | | `only_against`, and crystal armour only for ranged. Test: `test_gear_that_helps_only_sometimes` | watching |
| 28 | "The Twisted bow does 26% less damage against bosses". Also "27% more accuracy", but this was the part of his money | `assistant-check players` | 1 | One percentage for two enemies together, and a second percentage for the money | | One percentage for each enemy. The price shows how much money stays | watching |
| 29 | "The whip is better than the fang" | `assistant-check players` | 1 | The model read two pages and guessed, although it could calculate | | If the player compares weapons, the code adds the calculation. Test: `test_it_calculates_if_the_player_compares_weapons` | watching |
| 30 | The next weapon for an ironman with 62 Slayer is the Noxious halberd. It needs 92 Slayer | `assistant-check players` | 1 | The list did not say where a weapon comes from | | The list gives the source, and "CANNOT GET IT YET" | watching |
| 31 | Blowpipes of wood look too strong | Found while we read the answers | 1 | Calculated with dragon darts, but they can shoot only adamant or rune darts | | The best dart for each blowpipe | fixed |
| 32 | Blast Furnace is "quite AFK"; a wrong "fastest" way to train Magic | `assistant-check players` | 1 | The effort of a method was not explained, and "Magic experience guide" did not find the training page | | Kind `afk`, and the training page is found | watching |

## Session notes

- 2026-12-31: the owner has an earlier bot, `OSRS_Voice_Bot` ("JEV", Python, November 2026). Nobody used it with Discord. We read its code and notes, and ran its tests: 233 pass, 1 fails only because our workspace has no name lookup. We do not continue it: its voice part uses the Python library of risk R1 and was never tested with Discord. We keep the wiki copy, 42 search questions, the nicknames, the pronunciation list and the lessons in `PLAN.md` section 7 and risk R4. Its search score of 97.6% is for an index of 4,493 parts; the index on the server has 17,020 parts, thus the score does not apply to it. Its code is in `OSRS_Assistant/old-bot-review.tar.gz`
- 2026-12-30: GitHub Actions had long delays. The owner built the image on the server from `main` with `docker build`. Unraid uses a local image if it has the correct name. After GitHub publishes, select "force update" one time.
- A test must look for proof of success, not only for some output.
- 2026-12-29: both models failed the ironman question. The prompt gave only the name of the account type. Rule for the player card: give the effect of a fact, not only its name. The check in `llm_bench.py` was also too weak (it accepted the word "cannot"). It is now strict.
- 2026-12-29: Gemma is the temporary model. It added fewer false facts. Six questions are not sufficient for a decision.
- 2026-12-29: the first search for secrets before a push gave an error but showed "none". Second check was correct: no secrets. Rule: a check must stop on an error and must first find a fake value.

## Decision log

| Date | Decision | Reason |
|---|---|---|
| 2026-12-29 | D1 to D9 and B1 to B7 in `PLAN.md` | First plan |
| 2026-12-29 | D10 to D15 and B8 to B10. No contact with the wiki team before the download | Owner's changes, plan 1.1 |
| 2026-12-29 | playit.gg HTTPS tunnel with a domain name, not a fixed certificate | Owner has Premium |
| 2026-12-29 | Keep data on `/mnt/user`. One writer for each database, no WAL mode, daily backup | Owner wants overflow to the array |
| 2026-12-29 | Claude uses only the `osrs-assistant` repository for this project | The Claude app can see all repositories of the owner, for future projects |
| 2026-12-29 | New code goes on a branch. The owner merges it into `main` | The owner can look at each change first |
| 2026-12-29 | The server updates itself from `main`. It pulls with a read-only key for this repository only. It never updates from other branches | Owner's request. A merge by the owner is the approval |
| 2026-12-29 | Continue with voice. Move the checks for 2 speakers, 10 minutes and reconnect from M0 to M4 | Owner does not want to repeat the voice test. The largest risk (receive with encryption) is answered. Remaining risk is accepted |
| 2026-12-30 | One Unraid container for the full project, with an update button. It replaces `update.sh` and Docker Compose | Owner's request. The owner accepts slower updates |
| 2026-12-30 | The llama.cpp version is fixed in `Dockerfile`. Use the version that worked on the server | A normal update downloads only our small part, and a new llama.cpp cannot break the bot without a decision |
| 2026-12-30 | The model listens on `127.0.0.1` in the container and gets no Discord settings | Nothing outside the container can reach it |
| 2026-12-31 | The bot stops before a VM with its card starts, and starts again after it. A libvirt hook does this (`deploy/unraid/gpu-handover.sh`). If the card is not free, the VM does not start | Owner: take turns. An automatic stop prevents a server freeze. While the VM runs, the price log has a gap; it fills the missed hours later |
| 2026-12-30 | Publish images in the Docker format, not as a single OCI manifest | Unraid 7.1.4 does not ask for single OCI manifests and then shows "not available" |
| 2026-12-31 | Start the wiki copy from the earlier bot's copy | It is complete up to 2026-11-10, says its log. This puts less load on the wiki (risk R3) |
| 2026-12-31 | One OSRS folder in appdata: `OSRS_Assistant`, with `Models`, `Prices`, `Wiki`, `Accounts` | Owner's request |
| 2026-12-31 | The OSRS Assistant has its own Discord application. One token for each program | Two programs with one token both get each command, and can put the other out of a voice channel |
| 2026-12-31 | The server makes its own certificate, and the link text has its fingerprint. TCP tunnel, no Caddy, no domain name. This replaces the decision of 2026-12-29 | Fewer parts, works at home without a tunnel, and no other server can take its place |
| 2026-12-31 | The uploader uses only the standard library of Go and functions of Windows | No outside code in a program that friends install |
| 2026-12-31 | The upload address can be a name without a port. The uploader finds the port in the DNS entry `_minecraft._tcp` | Owner's request. playit.gg makes this entry also for a TCP tunnel that is not for Minecraft. If the tunnel gets a new port, no new link is necessary |
| 2026-12-31 | No "still online" message, no online time in Discord. No location, world, combat or health data. The uploader sends only when the account changed | Owner: this is a privacy matter. The first version also sent each minute while the player was logged in, because the plugin gives the inventory a new time with each export |
| 2026-12-31 | Ask the hiscores only when the player asks something that needs them, not more than one time each day. The command says that it sends the player name | Same privacy reason as for the uploader |
| 2026-12-31 | Each weekly check compares the revision numbers of all pages. No list of recent changes, no monthly check | 970 requests and about 15 minutes, most of them for the 222,787 other names. One method also finds deleted and moved pages |
| 2026-12-31 | Search with names and words, without an AI model | It passes the test, needs no GPU memory and takes 60 ms |
| 2027-01-01 | The LLM plans its own lookups (section 8 of `PLAN.md`). No "search, then answer from the text parts", no vector search | Owner: the assistant must act like a normal LLM and first find out what the question means. Questions of players are too vague for a search with the question itself |
| 2027-01-01 | The plan is JSON in a form that the model server forces, not the tool format of the model | It works the same with each model, so Qwen and Gemma can be compared, and a small model cannot write a damaged plan |
| 2027-01-01 | Conversation memory: 30 minutes, and no end while the player is in a voice channel (at most 6 hours) | Owner's request, mostly for quests. Before: 15 minutes |
| 2027-01-01 | Requirements of quests are compared in code, not by the LLM | The owner uses the bot mostly for quests, and B5: no number work in the LLM. All 209 quests of the plugin have a wiki page with readable requirements |
| 2027-01-01 | Gemma 4 12B stays the language model | Model test with 40 questions, each answer read. Good answers: Gemma 26, Qwen 10. Wrong or misleading: Gemma 5, Qwen 13. Gemma was also faster. Qwen invented items, bosses and quests. The test was not blind, because the key came together with the answers |
| 2027-01-02 | Code calculates the damage of weapons. The LLM only explains it | B5: no number work in the LLM. The formulas are on the wiki |
| 2027-01-02 | Test with our own questions and with questions in the style of real players. The owner does not have to invent questions | Owner's request. Order of work: weapons, then market trends, voice later |
| 2027-01-02 | Claude merges its own pull requests in `osrs-assistant` after all checks pass. Claude asks first for: saved data, privacy, secrets, open ports, the Windows uploader, and things that are hard to undo | The owner agreed. The owner still does the update on the server. Replaces the decision of 2026-12-29 that only the owner merges |

## Measurements

| Date | What | Result | Target |
|---|---|---|---|
| 2026-12-29 | Server | Host name `Unraid`, Unraid 7.1.4, git 2.49.0. Docker Compose 2.40.3. NVIDIA driver 580.82.09, CUDA 13.0. RTX 2000E: 0 of 16380 MiB used. RTX A2000: 0 of 6138 MiB used | Both cards visible |
| 2026-12-29 | LLM memory, 16k context | Qwen 3.5 9B Q6_K: 7101 MiB. Gemma 4 12B QAT Q4: 7393 MiB | 12 GB maximum with context |
| 2026-12-29 | LLM speed, 1.9k token prompt | Qwen: read 1117, write 26 tokens/s, mean 3.2 s. Gemma: read 949, write 26 tokens/s, mean 2.7 s | Record only |
| 2026-12-29 | LLM first check, 6 questions | Qwen: script 6 of 6, but 1 answer was wrong (ironman) and 2 had false or mixed facts. Gemma: 5 of 6, 1 wrong (ironman), no false extra facts | Real test is in M3 |
| 2026-12-29 | LLM check again, with the effect of the account type in the prompt | Gemma: 6 of 6, all answers correct when read. Mean 2.9 s | |
| 2026-12-29 | Voice receive, 1 speaker | 483 packets, 0 decode errors, 2 decryption failures (0.41%). Recording is clear | Less than 1% bad |
| 2026-12-31 | Container on the server, version `3a5e486` | Model ready after 8 s. RTX 2000E: 7385 MiB used | |
| 2026-12-31 | GPU hand-over on the server | Bot stopped at 01:18:21, VM started. VM stopped at 01:20:56, bot runs again at 01:20:59 | |
| 2026-12-31 | Size of the price log, random test data | One month: 32 MB in one file, 49 MB in small files. Joining a month: 3 s, 0.7 GB of memory | |
| 2026-12-31 | First wiki check | 37,040 pages, 5,840 new or changed since 2026-11-10, 35 new names, 10 deleted. `pages.db`: 52 MB | |
| 2026-12-31 | Wiki search, real pages | Correct page in the top 5: 42 of 42 and 59 of 60. Answer in the text: 45 of 45. The text has 11,000 characters on average, 20,000 at most | 38 of 42 |
| 2027-01-01 | Search with one random typing error in the name | Fights: 117 of 121. Items and other pages: 292 of 300 | |
| 2027-01-01 | `/ask`, first run with Gemma on the server, 12 questions | Mean 17.3 s, slowest 48.0 s. 11 of 12 passed the word check, but 4 answers had errors when read | 15 s |
| 2027-01-01 | `/ask`, second run with Gemma on the server, 17 questions | Mean 12.0 s, first word after 6.8 s, slowest 19.3 s. 16 of 17 passed the word check. Read: about 5 answers with a wrong detail | 15 s |
| 2027-01-01 | `/ask` with the real account of the owner, 3 quest questions | 14, 15 and 18 s | 15 s |
| 2027-01-01 | Model test, 40 questions, both models on the graphics card | Gemma: 26 good, 9 with a wrong detail, 5 wrong, mean 18.9 s. Qwen: 10 good, 17 with a wrong detail, 13 wrong, mean 22.9 s. The word check said 35 and 37, thus it is too weak for this decision | |
| | `/ask` time | | 15 s |
| | First spoken word | | 5 s |
| | Wake phrase success | | 18 of 20 |
