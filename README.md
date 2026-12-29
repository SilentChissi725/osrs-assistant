# OSRS Assistant

A private Discord assistant for Old School RuneScape. It answers with facts from the OSRS Wiki and from your own account data. All AI runs on your server.

- Design: [`docs/PLAN.md`](docs/PLAN.md)
- State, tasks and known problems: [`docs/TRACKER.md`](docs/TRACKER.md)

**Now: milestone 0.** This version has two tests. It does not answer questions yet.

Risk marks: 🟢 only reads or shows data. 🟡 changes something that you can undo. 🔴 cannot be undone.

## Before you start

On Unraid, install **Nvidia Driver** and **Docker Compose Manager** from Apps.

Run all commands in the Unraid web terminal (the `>_` icon). Run them one at a time.

## Part 1: set up

**1. Check the tools** 🟢

```bash
docker compose version
nvidia-smi
```

Why: both must work before the rest can work. `nvidia-smi` must show the RTX 2000E. Look at its memory use. If a different container uses it, there is less space for the model.

**2. Make a read-only key for GitHub** 🟡

```bash
mkdir -p /mnt/user/appdata/OSRS_Assistant/keys
cd /mnt/user/appdata/OSRS_Assistant
chmod 700 keys
ssh-keygen -t ed25519 -N "" -C "unraid-osrs-assistant" -f keys/github_readonly
cat keys/github_readonly.pub
```

Copy the line that starts with `ssh-ed25519`. On GitHub, open the repository, then Settings > Deploy keys > Add deploy key. Paste the line. Do **not** select "Allow write access".

Why: the repository is private, thus the server needs a key. This key can only read, and only this repository. Never share the file without `.pub`.

**3. Get the code** 🟡

The first line saves the official identity of GitHub ([source](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/githubs-ssh-key-fingerprints)). The server then refuses a false GitHub.

```bash
echo "github.com ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl" > keys/known_hosts
```

```bash
GIT_SSH_COMMAND="ssh -i $PWD/keys/github_readonly -o IdentitiesOnly=yes -o UserKnownHostsFile=$PWD/keys/known_hosts" git clone git@github.com:SilentChissi725/osrs-assistant.git app
cd app
```

**4. Make the settings file** 🟡

```bash
cp -n .env.example .env
chmod 600 .env
nvidia-smi -L
nano .env
```

Why: `.env` keeps secrets out of the code. `-n` does not replace a file that exists. `chmod 600` lets only root read it. `nvidia-smi -L` shows the ID of each card.

Fill in `DISCORD_TOKEN`, `DISCORD_GUILD_ID`, `OWNER_ID` and `GPU_UUID` (the complete `GPU-...` text of the **RTX 2000E**). Save with Ctrl+O, Enter. Close with Ctrl+X.

For the IDs: in Discord, turn on Settings > Advanced > Developer Mode. Right-click the server, then your name, and select Copy ID.

> The token gives full control of the bot. Type it only in this file, not in a command, because the terminal keeps a history. If it leaks, reset it in the Discord developer portal.

**5. Check the settings** 🟢

```bash
docker compose --profile test config --quiet && echo OK
```

Why: finds errors before anything starts. Keep `--quiet`. Without it, this command shows your token on the screen.

## Part 2: LLM test (alone, about 30 minutes, mostly download)

Why: shows if the model fits on the card, how fast it is, and if it follows simple rules.

**1. Start the first model** 🟡 downloads about 7.5 GB

```bash
docker compose up -d llm
docker logs -f osrs-llm
```

Wait until the log says that the server listens. Ctrl+C closes only the log. The model continues.

**2. Run the test** 🟢

```bash
docker compose --profile test run --rm -T llm-bench | tee result-qwen.txt
nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv | tee -a result-qwen.txt
```

`--rm` removes only the small test container after use. `tee` shows the result and also saves it.

**3. Change to the second model and test again** 🟡 downloads about 6.7 GB

```bash
sed -i 's|^LLM_MODEL=.*|LLM_MODEL=unsloth/gemma-4-12B-it-qat-GGUF:UD-Q4_K_XL|' .env
docker compose up -d llm
docker compose --profile test run --rm -T llm-bench | tee result-gemma.txt
nvidia-smi --query-gpu=name,memory.used,memory.total --format=csv | tee -a result-gemma.txt
```

`sed -i` changes one line in `.env`: the model name.

**4. Stop the model** 🟡

```bash
docker compose stop llm
```

Why: frees the GPU. The downloads stay. `docker compose up -d llm` starts it again.

## Part 3: voice test (you and one friend, about 15 minutes)

Why: voice for bots is the largest risk in the project. If it fails, we must know before we build on it.

> This test records speech to files on your server. Tell your friend first. The bot also posts a notice in the channel.

**1. Start the test bot** 🟡

```bash
docker compose --profile test up --build voice-test
```

Wait for `Ready as ...`. Keep this window open.

**2. In Discord**

1. Join a voice channel with your friend.
2. Type `/osrs-voicetest start`. You must hear a short sound.
3. Talk normally, both of you, and sometimes at the same time.
4. After about 5 minutes, type `/osrs-voicetest reconnect`. Then both talk again. This shows if the bot still hears you after a lost connection.
5. After 11 minutes the bot posts PASS or FAIL.

**3. Stop the bot:** press Ctrl+C in the terminal. 🟢

**4. Listen to the files.** They are in `/mnt/user/appdata/OSRS_Assistant/VoiceTest`. If you cannot open that folder from Windows, copy it to a share: 🟢

```bash
cp -r /mnt/user/appdata/OSRS_Assistant/VoiceTest /mnt/user/YOUR_SHARE/
```

Why: the program counts errors, but only a person can hear static.

**5. Delete the recordings** 🔴 permanent

```bash
ls -R /mnt/user/appdata/OSRS_Assistant/VoiceTest
rm -r /mnt/user/appdata/OSRS_Assistant/VoiceTest
```

Look at the list first. `rm -r` deletes the complete folder with no recycle bin. Copy the line exactly. A space in the wrong place can delete a different folder. Delete the copy in your share too.

## Automatic updates

`deploy/update.sh` gets new versions from the `main` branch. Only a merge into `main` starts an update. If an update fails, the old version comes back and Unraid shows a notification. `.env`, models and data stay the same.

Look for an update without a change: 🟢

```bash
bash /mnt/user/appdata/OSRS_Assistant/app/deploy/update.sh --check
```

For the timer, make a new script in the **User Scripts** plugin with this content, and set it to run each hour:

```bash
#!/bin/bash
bash /mnt/user/appdata/OSRS_Assistant/app/deploy/update.sh
```

| Setting in `.env` | Effect |
|---|---|
| `AUTO_RESTART=no` | Update the files only. Use this during the tests |
| `AUTO_RESTART=yes` | Also build and restart the containers |

The log is `/mnt/user/appdata/OSRS_Assistant/updater/update.log`. Do not edit project files on the server. If you do, the updates stop so that your change is not lost.

## Send back

- `result-qwen.txt` and `result-gemma.txt`
- The voice report, and if the speech was clear

Do not send `.env`.

## Remove all of it

```bash
docker compose --profile test down
```

🟡 This stops and removes the containers. The models and settings stay.

## If there is a problem

| Problem | Do this |
|---|---|
| LLM does not start | `docker logs --tail 50 osrs-llm`. If memory is full, set `LLM_CONTEXT=8192` in `.env` |
| `unknown runtime: nvidia` | Install the Nvidia Driver plugin. Restart Docker |
| `Discord login failed` | Check the token in `.env` |
| `Missing Access` | Check `DISCORD_GUILD_ID`. If it is correct, invite the bot again with this link, with your application ID: `https://discord.com/oauth2/authorize?client_id=YOUR_APP_ID&scope=bot+applications.commands&permissions=3148800`. It asks for only four permissions: View Channel, Send Messages, Connect, Speak |
| The command does not show in Discord | Restart Discord |

## Develop

```bash
cd bot && npm ci && npm test
bash tests/test_update.sh   # from the main folder
```
