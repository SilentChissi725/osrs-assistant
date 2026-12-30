# OSRS Assistant

A Discord assistant for Old School RuneScape. It answers with facts from the OSRS Wiki and from your own account data. All AI runs on your server.

- Design: [`docs/PLAN.md`](docs/PLAN.md)
- State, tasks and known problems: [`docs/TRACKER.md`](docs/TRACKER.md)

**Now:** the bot runs and has one command, `/status`. It does not answer questions yet.

One container holds the full project: the Discord bot and the language model (llama.cpp). Later also prices, wiki copy, player data and speech. Only programs in the container can reach the language model.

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

## If there is a problem

Select the container icon on the Docker page, then **Logs**. Lines start with `[bot]` or `[model]`.

| Message | Do this |
|---|---|
| `The container cannot start` | Edit the container and correct the fields in the list |
| `[bot] Discord login failed` | Check the bot token |
| `[bot] Could not set up the commands` | Check the server ID, and that the bot is in that server |
| `[model] stopped` again and again | Read the `[model]` lines before it. If the GPU memory is full, stop other programs on the GPU or set **Context size** to `8192` |
| `unknown device: GPU-...` at the start | Run `nvidia-smi -L`. If the ID is different, correct **GPU ID**. If it is the same, the driver could not start the card. Turn on persistence mode (see below) and start the container again |
| `unknown runtime: nvidia` | Install the Nvidia Driver plugin, then restart Docker |
| `not available` in the version column | Select **Check for Updates** again. If it stays, check that the package on GitHub is public |

**Persistence mode** keeps the NVIDIA driver ready when no program uses the card. Without it, the start of the card can fail (`RmInitAdapter failed` in `dmesg`). It is off again after a restart of the server:

```bash
nvidia-smi -i GPU-your-id -pm 1
```

Do not start a virtual machine that uses the same GPU while the container runs. The server can freeze.

If one program stops, the container starts that program again. The other program continues.

## Develop

```bash
cd bot && npm ci && npm test
docker build --build-arg APP_VERSION=local -t test-image . && bash tests/test_image.sh test-image
```
