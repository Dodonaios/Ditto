# Ditto: guide

[Ελληνικά](./guide.md) · **English** · [Back to the README](../README.en.md)

Everything needed to work with Ditto beyond "run it and look".

## With your own data

**From the page, with no setup:** on the twins screen, open **"Το δικό μου twin"** ("my own twin") or make one with **"Νέο twin"** ("new twin"). In step 0, drop all the exports together as you downloaded them: a WhatsApp zip, a Gmail `.mbox`, an Instagram or Facebook zip, documents. It also takes a `.rar`, as WinRAR makes them, even when it is named `.zip`. You can also paste text (notes, a bio), kept as a note. A file is deleted from Files: the free steps are built again on their own, and the Persona Model changes when you run the analysis again. The page works out what each one is. Then choose who you are and who has consented, and press "Build". The data stays on this computer in a Docker volume outside the repository (`own-data`) until you delete it. You move from one twin to another without a restart.

**With your own folder (`DATA_DIR`), from the command line:**

1. Create a data folder **outside the repository**, for example `D:/DittoData`. Not inside OneDrive, Dropbox or any other synced folder, and ideally on an encrypted disk.

2. Copy `.env.example` to `.env` and set `DATA_DIR` to that folder.

   ```bash
   cp .env.example .env
   ```

3. Put the exports under `<DATA_DIR>/<SUBJECT_ID>/raw/`, one folder per source:

   | Folder | What goes in |
   |---|---|
   | `whatsapp/` | The `.txt` files from "Export chat", from Android or iPhone. If the export is a `.zip`, unzip it. |
   | `email/` | The `.mbox` from Google Takeout |
   | `documents/` | `.docx`, `.pdf`, `.txt`, `.md` |
   | `notes/` | `.txt`, `.md` |
   | `instagram/`, `facebook/` | The export as unzipped. The `face` step takes photos from it, and it reads `.heic` too. On Instagram, profile photos are the ones listed in `your_instagram_activity/media/profile_photos.json`; elsewhere, the ones in a folder with "profile" in its name. Ingest reads the messages from `messages/inbox/*/message_*.json`. Keep only the `media/`, `your_instagram_activity/media/` and `messages/inbox/` folders (on Facebook `your_facebook_activity/messages/inbox/`): the others hold account details. |

   If the name of a document or note starts with a date (`2026-03-14 Title.md`), that is taken as its date.

4. Write the consent list at `<DATA_DIR>/<SUBJECT_ID>/consent/people.json`. [`demo/persona/consent/people.json`](../demo/persona/consent/people.json) is a template.

5. Run the steps in order. The analysis and the evaluation need an LLM key and cost money.

   ```bash
   docker compose run --rm ingest run
   ```

   ```bash
   docker compose run --rm dataset split
   ```

   ```bash
   docker compose run --rm analyze run
   ```

   ```bash
   docker compose run --rm face run
   ```

   ```bash
   docker compose up --build
   ```

While your `.env` sets `DATA_DIR`, the page shows your own data. To see the synthetic persona again:

```bash
docker compose --env-file .env.example up --build
```

## Commands

| What you want | Command |
|---|---|
| Everything, with the synthetic persona | `docker compose up --build` |
| The synthetic persona, while your `.env` sets `DATA_DIR` | `docker compose --env-file .env.example up --build` |
| Stop | `docker compose down` |
| Ingest your own data | `docker compose run --rm ingest run` |
| Split (once, and again when new data arrives) | `docker compose run --rm dataset split` |
| Persona Model for your own data (needs an LLM key, costs money) | `docker compose run --rm analyze run` |
| Only the psychometric profile, for a Persona Model built before it existed | `docker compose run --rm analyze psychometrics` |
| Persona Model of the synthetic persona, from scratch (needs an LLM key) | `docker compose run --rm demo-analyze run` |
| Replay test with a baseline (needs an LLM key, costs money) | `docker compose run --rm eval replay` |
| Dialog dataset for the LoRA | `docker compose run --rm dataset build` |
| Train LoRA v0 (only on a machine with an NVIDIA GPU) | `docker compose --profile lora run --rm train-lora` |
| Model server for the LoRA (on the same machine) | `docker compose --profile lora up lora-server` |
| Check that a step sees its folders | `docker compose run --rm ingest check` (same for `dataset`, `analyze`, `train`) |
| The structure of your exports, without their content | `python scripts/inspect_export_structure.py <DATA_DIR>/<SUBJECT_ID>/raw` |
| Check that no data or keys are tracked by git | `python scripts/check_forbidden_files.py` |

The replay test takes `--limit 150` for a sample spread over the people the person writes to, and `--no-judge` to skip the judge. It makes 8 LLM calls at once (`EVAL_WORKERS` in `.env` for another number) and tries again the ones the provider is too busy for. It tests only replies that have words: a bare photo, a sticker or a voice message without a transcript has nothing to compare.

It also runs from the page, in the Fidelity step. First the page shows how many replies will be tested, how many LLM calls it will make, and roughly what it will cost. You can choose whether the judge runs, and the size: Quick (5 replies), Normal (150, the default) or All. It also shows roughly how many minutes it will take. It runs in the background, one test at a time, with a progress bar. The result is written to the twin's `reports` volume, in a separate folder for each twin, and the data stays read-only.

### Training the LoRA

This runs on a machine with an NVIDIA card. It is sized for 8 GB of GPU memory (an RTX 3060 Ti, for example) and 16 GB of RAM or more. It needs about 40 GB of free disk for the images and Krikri.

**Once, on Windows:**

1. The latest NVIDIA driver.
2. `wsl --update` in PowerShell as administrator, then restart.
3. Docker Desktop, with "Use the WSL 2 based engine" turned on.
4. Check that Docker sees the card. It should print the card's name:
   ```
   docker run --rm -it --gpus=all nvcr.io/nvidia/k8s/cuda-sample:nbody nbody -gpu -benchmark
   ```

**Training and the server**, in a normal PowerShell, inside the repo folder:

| Step | Command |
|---|---|
| 1. Start the project. Without `.env` it uses the synthetic example. | `docker compose up --build -d` |
| 2. Build the dataset. For the synthetic example it prints `examples=132`. | `docker compose run --rm dataset build` |
| 3. Train the LoRA. The first run downloads Krikri (about 16 GB). At the end it prints `train_loss`. | `docker compose --profile lora run --rm train-lora` |
| 4. Start the model server. `http://localhost:8001/health` should show `"lora": true`. | `docker compose --profile lora up -d lora-server` |
| 5. Set `TWIN_MODEL_ENDPOINT=http://lora-server:8001/v1` in `.env` (and `TWIN_MODEL_PROFILE=<twin id>` for a twin made on the page) and restart the twin. Only that twin answers with the LoRA. | `docker compose up -d` |

The training result is written to `<DATA_DIR>/<SUBJECT_ID>/models/lora_v0/`. The chat gets an LLM / LoRA / LoRA + LLM switch, with LoRA + LLM chosen by default, and the replay test also measures both new engines.

If the twin runs on another machine, set `TWIN_MODEL_ENDPOINT=http://<address of the GPU machine>:8001/v1` there. The server has no password, so open it only on a local or private network.

**Don't run `docker compose --profile lora up` without a service name.** It starts the training and the server together, and the card can't hold both.

If something goes wrong:
- **`CUDA out of memory`:** close anything else that uses the card, and set `TRAIN_MAX_LENGTH=512` in `.env`.
- **It stops with `exit code 137`:** WSL ran out of RAM. Create `%UserProfile%\.wslconfig` with `[wsl2]` and `memory=24GB`, run `wsl --shutdown`, and reopen Docker Desktop.
- **`no configuration file provided`:** PowerShell is not inside the repo folder.

## Data rules

The full rules are in section 8 of [PLAN.md](../PLAN.md) (in Greek). In short:

- **No personal data, dataset or model in git.** Not even temporarily.
- Real data lives only under `DATA_DIR`, per subject:

  ```
  <DATA_DIR>/<SUBJECT_ID>/
  ├── raw/          # the exports as downloaded (read-only for every container)
  ├── consent/      # the consent list
  ├── normalized/   # the data in the common schema
  ├── split/        # train and held-out
  ├── analysis/     # the Persona Model: mind_snapshot.json, behavior_architecture.md
  ├── memory/       # the index of the twin's memory
  ├── face/         # the portrait and the points of the face
  ├── eval/         # the results of the replay test
  ├── datasets/     # the training data
  └── models/       # the LoRA
  ```

- Only conversations in which **everyone** who writes is on the consent list are kept.
- API keys go only in `.env`.
- A person always starts the pipeline on real data. Logs hold counts and ids only.
- The repository holds only the synthetic persona, in [`demo/`](../demo/), and small fake samples in [`tests/fixtures/`](../tests/fixtures/).

## For contributors

The plan, the decisions and the progress are in [PLAN.md](../PLAN.md). The rules for Claude Code are in [CLAUDE.md](../CLAUDE.md). Both are in Greek.

```
services/
  ingest/     # exports → common schema, with the consent filter
  dataset/    # split and dialog dataset
  analyze/    # Persona Model
  train/      # LoRA on Krikri, and the model server
  twin/       # twin API: memory and engines
  web/        # React
shared/
  schema/     # common schema, split, Persona Model, burst protocol
  llm/        # provider-agnostic LLM interface
eval/         # replay test
demo/         # the synthetic persona
tests/        # tests
scripts/      # helper scripts
```

**How we work**

- One phase of `PLAN.md` is one branch (`phase-<n>-<description>`) and one PR.
- Nobody pushes straight to `main`. Turn on the hook that blocks it, once:

  ```bash
  git config core.hooksPath .githooks
  ```

- CI runs on every PR: a check for data and keys, lint, tests, the web build, and `docker compose up` on a clean clone.

**Tests without Docker**

With Python 3.12 or newer:

```bash
pip install -r requirements-dev.txt -e shared/schema -e shared/llm -e services/ingest -e services/dataset -e services/analyze -e services/train -e services/face -e services/builder -e services/twin -e eval
```

```bash
pytest
```

**Notes for Windows**

- In `.env`, write `DATA_DIR` with `/`, for example `D:/DittoData`.
- The repository keeps every file with LF line endings (see `.gitattributes`). Do not change them to CRLF.
