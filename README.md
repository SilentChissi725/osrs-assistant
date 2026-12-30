# OSRS Assistant

A Discord assistant for Old School RuneScape. It answers with facts from the OSRS Wiki and from your own account data. All AI runs on your server.

- Design: [`docs/PLAN.md`](docs/PLAN.md)
- State, tasks and known problems: [`docs/TRACKER.md`](docs/TRACKER.md)

**Now:** the bot runs and has one command, `/status`. It does not answer questions yet.

Risk marks: 🟢 only reads or shows data. 🟡 changes something that you can undo. 🔴 cannot be undone.

## Containers

| Container | Function | Image |
|---|---|---|
| `OSRS-Assistant` | Discord bot. Later also prices, wiki copy and player data | `ghcr.io/silentchissi725/osrs-assistant:latest` |
| `OSRS-LLM` | Language model on the GPU | `ghcr.io/ggml-org/llama.cpp:server-cuda` (official) |

Only containers on the same server can reach the language model. It is not open to your network.

## Install on Unraid

You need the **Nvidia Driver** plugin.

**1. Add the templates** 🟡

```bash
bash /mnt/user/appdata/OSRS_Assistant/app/deploy/unraid/install-templates.sh
```

This puts two templates in the list of Unraid and fills in the values from `.env`. It starts nothing. Unraid keeps the templates, with the bot token, on its USB drive. Do not share a backup of that drive.

**2. Add the containers** 🟡

On the **Docker** page, select **Add Container**. In **Template**, select `OSRS-LLM`, then **Apply**. Do the same for `OSRS-Assistant`.

**3. Check** 🟢

Type `/status` in Discord. Only you can see the reply.

## Update

1. A merge into `main` starts a build on GitHub. The build stops if a test fails.
2. On the Unraid **Docker** page, select **Check for Updates**, then **apply update**.

For automatic updates, use the plugin **CA Auto Update Applications**.

Go back to an older version: edit the container and replace `latest` in **Repository** with an older version, for example `:99effb0`. The [package page](https://github.com/SilentChissi725/osrs-assistant/pkgs/container/osrs-assistant) shows all versions.

The official llama.cpp image has new versions very often. Update `OSRS-LLM` only if there is a reason.

## If there is a problem

Select the container icon on the Docker page, then **Logs**.

| Message | Do this |
|---|---|
| `The container cannot start. Correct these settings` | Edit the container and correct the fields in the list |
| `Discord login failed` | Check the bot token |
| `Could not set up the commands` | Check the server ID, and that the bot is in that server |
| `Language model: no answer` in `/status` | Start `OSRS-LLM` and look at its log |
| `port is already allocated` | A different container uses port 9931. Change it in **Extra Parameters** of `OSRS-LLM` and in **Language model address** of `OSRS-Assistant` |
| GPU memory is full | Set **Context size** of `OSRS-LLM` to `8192` |
| `not available` in the version column | Select **Check for Updates** again. If it stays, check that the package on GitHub is public |

## Develop

```bash
cd bot && npm ci && npm test
docker build --build-arg APP_VERSION=local -t test-image bot && bash tests/test_image.sh test-image
```

`docker-compose.yml` and `deploy/update.sh` are the old installation. They stay until the new containers work on the server.
