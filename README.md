# OSRS Assistant

A Discord assistant for Old School RuneScape. It answers with facts from the OSRS Wiki and from your own account data. All AI runs on your server.

- Design: [`docs/PLAN.md`](docs/PLAN.md)
- State, tasks and known problems: [`docs/TRACKER.md`](docs/TRACKER.md)

**Now:** `/ask` answers questions in normal language. The language model decides itself what it must look up: wiki pages, your bank and gear, quests, boss kills, prices. Link your RuneScape account with `/register`, then the answers fit your account. Voice comes later.

One container holds the full project: the Discord bot and the language model (llama.cpp). It also holds the price log. It also holds the data of linked accounts. It also holds an offline copy of the OSRS Wiki, with a check each Thursday. Later also speech. Only programs in the container can reach the language model. Other computers can reach only the upload server for account data (port 28443).

Risk marks: 🟢 only reads or shows data. 🟡 changes something that you can undo. 🔴 cannot be undone.

## Install on Unraid

You need an NVIDIA GPU with 10 GB of free memory and the **Nvidia Driver** plugin.

**1. Add the template** 🟡

```bash
curl -fsSL https://raw.githubusercontent.com/SilentChissi725/osrs-assistant/main/deploy/unraid/install-template.sh -o /tmp/osrs-template.sh
bash /tmp/osrs-template.sh
```

This puts one template in the list of Unraid and starts nothing. Unraid keeps the template, with the bot token, on its USB drive. Do not share a backup of that drive.

**2. Add the container** 🟡

On the **Docker** page, select **Add Container**. In **Template**, select `OSRS-Assistant`. Fill in the empty fields, then select **Apply**. The first start downloads the model (about 7 GB) if it is not there.

**3. Check** 🟢

Type `/status` in Discord. Only you can see the reply.

## Update

1. A merge into `main` starts a build on GitHub. If a test fails, nothing is published.
2. On the Unraid **Docker** page, select **Check for Updates**, then **apply update**.

An update restarts the model too. That takes some seconds. For automatic updates, use the plugin **CA Auto Update Applications**.

Go back to an older version: edit the container and replace `latest` in **Repository** with an older version. The [package page](https://github.com/SilentChissi725/osrs-assistant/pkgs/container/osrs-assistant) shows all versions.

The model server has a fixed version in `Dockerfile` (`LLAMA_IMAGE`). A normal update thus downloads only our small part.

## Share the GPU with a virtual machine

The bot and a virtual machine (VM) cannot use one card at the same time. Without protection, the start of the VM can freeze the server. This script makes them take turns: 🟡

```bash
curl -fsSL https://raw.githubusercontent.com/SilentChissi725/osrs-assistant/main/deploy/unraid/install-gpu-handover.sh -o /tmp/osrs-gpu.sh
bash /tmp/osrs-gpu.sh
```

- Before a VM with this card starts, the bot stops. If the card does not become free, the VM does not start, and Unraid shows the reason.
- After the VM stops, the bot starts again, if it was running before.
- VMs that do not use this card change nothing.

The installer starts a very small test VM for one moment, to prove that Unraid calls the script. The log is `/var/log/osrs-gpu-handover.log`. Run the installer again if you move the card to a different slot. Remove it with `bash /tmp/osrs-gpu.sh --remove`.

## If there is a problem

Select the container icon on the Docker page, then **Logs**. Lines start with `[bot]`, `[model]`, `[prices]`, `[wiki]`, `[accounts]` or `[assistant]`.

| Message | Do this |
|---|---|
| `The container cannot start` | Edit the container and correct the fields in the list |
| `[bot] Discord login failed` | Check the bot token |
| `[bot] /status failed: Unknown interaction`, and Discord shows an answer that is not ours | A second program uses the same bot token. Reset the token in the [Developer Portal](https://discord.com/developers/applications) and put the new one in the container |
| `[bot] Could not set up the commands` | Check the server ID, and that the bot is in that server |
| `[model] stopped` again and again | Read the `[model]` lines before it. If the GPU memory is full, stop other programs on the GPU or set **Context size** to `8192` |
| `[prices] The price log cannot start` | Edit the container and fill in **Contact for the OSRS Wiki** |
| `unknown device: GPU-...` at the start | Run `nvidia-smi -L`. If the ID is different, correct **GPU ID**. If it is the same, the driver could not start the card. Turn on persistence mode (see below) and start the container again |
| `unknown runtime: nvidia` | Install the Nvidia Driver plugin, then restart Docker |
| `not available` in the version column | Select **Check for Updates** again. If it stays, check that the package on GitHub is public |

**Persistence mode** keeps the NVIDIA driver ready when no program uses the card. Without it, the start of the card can fail (`RmInitAdapter failed` in `dmesg`). It is off again after a restart of the server, and after a virtual machine used the card. The script for the GPU hand-over turns it on again after a virtual machine. For a restart of the server, put this line at the end of `/boot/config/go`:

```bash
nvidia-smi -pm 1
```


## Test the answers

🟢 This only reads. It uses an invented player, so the output has no personal data. It takes about 5 minutes.

```bash
docker exec OSRS-Assistant assistant-check
docker exec OSRS-Assistant assistant-check "best gear for zulrah, cheap"
```

This one asks 29 questions in the style of real players, for four invented accounts. It takes about 10 minutes. The answers are also in `Check/players.txt` in the appdata folder:

```bash
docker exec OSRS-Assistant assistant-check players
```

For each question it shows what the model understood, what it looked up, the answer and the time.

To compare two models with the same 40 questions:

```bash
docker exec OSRS-Assistant assistant-compare
```

It takes about 20 minutes, and downloads the second model the first time (about 7 GB). The graphics card needs 16 GB, and the virtual machine must be off. The answers are in `Compare/answers.md` in the appdata folder. `Compare/key.txt` says which model is which.

If one program stops, the container starts that program again. The other program continues.

## Develop

```bash
cd bot && npm ci && npm test
cd ../wiki-sync && pip install -r requirements.txt && python3 -m unittest
cd ../api && pip install -r requirements.txt && PYTHONPATH=../wiki-sync python3 -m unittest
cd .. && bash tests/test_gpu_handover.sh && bash tests/test_link.sh
docker build --build-arg APP_VERSION=local -t test-image . && bash tests/test_image.sh test-image
```
