# Ditto

[Ελληνικά](./README.md) · **English**

Ditto builds a digital twin of a person from their own digital footprint: chats, emails, documents and notes. The twin answers, writes and decides the way that person would, in the style they use with each person they talk to, and it shows **why** it answered as it did.

The repository includes an invented person, Aris, so the whole system runs without real data and without keys. Aris writes in Greek and in "greeklish" (Greek typed in Latin letters), as many Greek speakers do in chats. The interface is in Greek.

**The name.** From Ditto, the Pokémon that takes the shape of whoever it sees, and from the ditto mark 〃, which in a list means "the same as above". On the page Ditto appears when the twin opens and transforms into the person's face. It is a fan homage, drawn by us; it is not affiliated with Nintendo, Creatures, GAME FREAK or The Pokémon Company, who own the rights to Pokémon.

## Quick start

You need only [Git](https://git-scm.com/) and [Docker](https://www.docker.com/products/docker-desktop/). Python and Node run inside the containers.

```bash
git clone https://github.com/Dodonaios/Ditto.git
```

```bash
cd Ditto
```

```bash
docker compose up --build
```

Open <http://localhost:5173>. No `.env` and no key are needed. The first build takes a few minutes, because it downloads the memory's embedding model (220 MB).

To talk to the twin, put an LLM key in a file named `.env` and start the project again. OpenAI and Anthropic are supported:

```
LLM_PROVIDER=openai
LLM_MODEL=gpt-6-luna
LLM_API_KEY=<your key>
```

For Anthropic: `LLM_PROVIDER=anthropic` and, for example, `LLM_MODEL=claude-opus-5-5`.

Aris, the synthetic persona, comes ready and needs no key: Persona Model, psychometric profile, fidelity results and face. The key is needed to talk to him, to build a twin of your own, and to run the tests again.

## What you will see

The first screen shows **your twins (Τα twins σου)**, each one as a profile: Aris, the synthetic persona, and any of your own you make with "New twin" (Νέο twin). Each card shows how many messages and findings a twin has, the traits that stand out most in its personality, and what happened in the fidelity test against the baseline (winning, losing or even), or how far it is from ready. With the pointer over it, an "✕" deletes it, after asking. At the bottom, what the LLM has really cost so far. The sidebar leads to the twins, to the **comparison**, to **Files** (Αρχεία: what you uploaded to one twin, with an ✕ to delete a file) and to **Analytics**: one twin's personality in numbers (Big Five, "what they do when…", how they write, what was learned), and how it did in the fidelity test beside the real replies. "Compare with" (Σύγκρινε με) puts other twins or the baseline beside it.

A twin opens on the path from raw data to answers. In step 0 the twin is built from scratch, in front of you; the others show what was built.

| Step | What it shows | Needs an LLM key? |
|---|---|---|
| 0 Build (Δημιουργία) | Builds the twin from raw data: uploading the exports, who you are and who has consented, and the pipeline steps with their progress. Before the analysis it shows what it will cost | For the analysis |
| 1 Data (Δεδομένα) | What came in from each source, what was refused because someone had not consented, and what was set aside for the evaluation | No |
| 2 What it learned (Τι έμαθε) | The Persona Model: knowledge, style per audience, preferences, decision patterns, and the psychometric profile. Every line opens to show the messages that support it. Above them, the style fingerprint in numbers | To build it |
| 3 Talk (Μίλα) | Chat with the twin, a "decision" mode and a "write" mode. Next to it, its face (3D or "living photo") and the "why it answered this way" panel. Under each answer, "I wouldn't say it like that". A twin that is ready opens here | For the chat |
| 4 Fidelity (Πιστότητα) | How close the twin's answers are to what the person really wrote, against a baseline. And the game "Which one is real?" (Ποιο είναι το αληθινό;): the real reply and the twin's in random order, and you guess | To run the test; not for the game |

## Key features

- **Six sources.** WhatsApp (Android and iPhone), Instagram and Messenger messages (from Meta's «Download your information», with its broken Greek fixed), emails (`.mbox` from Google Takeout), documents (`.docx`, `.pdf`, `.txt`, `.md`) and notes, in one common schema.
- **Consent before anything else.** A conversation is kept only if everyone who writes in it has consented. What is refused is never written anywhere.
- **An inspectable Persona Model.** Every claim points at real messages. A claim with no evidence is dropped.
- **Style per audience.** The same person writes greeklish to friends, proper Greek to their mother and careful prose in emails. So does the twin.
- **Bursts of messages.** The twin sends three short messages instead of one long one, when that is how the person writes.
- **It answers, writes and decides.** In decision mode it takes a position on a dilemma, using the person's decision patterns. In write mode it writes a whole email, message or note the way the person would write it to that recipient, with texts of the same kind that the person wrote as samples.
- **Style fingerprint.** For each person they write to: how often in Greeklish, how many words, how many messages in a row, how many capitals and emoji. Measured from their messages, without an LLM, and shown only as numbers.
- **Many twins.** Each twin is a profile with its own data, memory and face. You open any of them without a restart, and delete any of them.
- **Comparison.** The same dilemma to a twin and to the baseline (the same LLM, told only the name), or to two twins, side by side.
- **Explains why.** Every answer shows which Persona Model items were applied and which memories were recalled. Inside the conversation the twin never cites sources.
- **A memory that understands greeklish.** Search matches "τηλέφωνα" with "thlefwna".
- **Two engines, and both together.** A large LLM over the Persona Model and the memory, and the Greek Llama-Krikri-8B with a LoRA trained on the person's dialogs. Together, the LoRA writes three answers in the person's voice and the LLM picks the one they would send.
- **Built from the page.** No command line: upload the exports (WhatsApp zip, `.mbox`, Instagram zip, documents), choose who you are and who has consented from the names found, and press "Build". Before the analysis you see the estimated cost. Without `DATA_DIR` it rebuilds the synthetic persona.
- **A face from the socials.** The system finds the person in the photos of their exports, starting from their profile photos, and picks the best portrait. On the page you see it in two ways: as a 3D face, or as a "living photo" with a little depth. In both, the eyes look around, follow the cursor and blink. It is always labelled "AI twin".
- **Measurable fidelity.** A replay test on replies the system has never seen, with a baseline and a blind judge.

## Architecture

Every part is its own container. `docker compose up` starts the web app and the twin API, after running the synthetic persona through the pipeline.

```mermaid
flowchart LR
  A[Exports<br/>chats, emails,<br/>documents, notes] --> B[ingest<br/>connectors +<br/>consent filter]
  L[(Consent<br/>list)] --> B
  B --> C[(Common schema)]
  C --> S{split<br/>once}
  S --> T[(train part)]
  S --> X[(held-out)]
  T --> D[analyze<br/>LLM]
  D --> E[Persona Model<br/>with evidence]
  T --> M[(Memory<br/>hybrid search)]
  T --> F[dataset<br/>dialogs]
  F --> G[train<br/>LoRA on Krikri]
  E --> H[twin API]
  M --> H
  G -.->|second engine| H
  H --> W[web<br/>chat + why<br/>+ 3D face]
  A -.->|photos| P[face<br/>portrait +<br/>face points]
  P --> H
  X --> K[eval<br/>replay, baseline,<br/>blind judge]
  H --> K
```

| Service | What it does |
|---|---|
| `ingest` | Reads the exports, applies the consent filter, writes the common schema |
| `dataset` | Defines the split and builds the dialog dataset for the LoRA |
| `analyze` | Builds the Persona Model with an LLM, from the train part only |
| `train` | Trains the LoRA and serves Krikri (only on a machine with a GPU) |
| `face` | Finds the person in their photos and keeps only their portrait, with the 478 points of the face |
| `builder` | Runs the same steps from the page, as jobs: upload, consent list, ingest, split, dialogs, face, analysis |
| `twin` | The twin API: memory, engines, the "why" |
| `eval` | The replay test. The only step that reads the held-out part |
| `web` | The interface, in React |

Shared code: `shared/schema` (data schema, split, Persona Model, the protocol for message bursts) and `shared/llm` (a provider-agnostic LLM interface).

**The twin's engines**

- **LLM:** a large model through an API, from OpenAI or Anthropic. Its prompt holds the Persona Model and the relevant memories. It runs anywhere with one key.
- **LoRA:** Llama-Krikri-8B-Instruct by ILSP, with a LoRA trained on the dialogs. Here the style lives in the model's weights, and the prompt says only the person's name and who they are talking to. It needs a machine with a GPU.
- **LoRA + LLM:** when both are there, the LoRA writes three answers and the LLM, with the Persona Model and the memories, picks the one the person would send. The words are always the LoRA's; the LLM only chooses, and says why. So the answer keeps the person's natural, often terse voice, and the choice keeps it to what they know and would say. The why panel shows all three proposals.

## Approach and rationale

**How it learns**

1. Exports become conversations and messages in a common schema. Each person has the same id across all sources.
2. The last 10% of every dialog is set aside, once. No later step sees it, except the evaluation.
3. An LLM reads the rest and writes the Persona Model. Every item must point at messages that exist, or it is rejected. This keeps the twin from learning stereotypes as facts. In the style it also records the person's "moves": what they do again and again in a reply, such as "closes with a short instruction".
   Beside the Persona Model a short **psychometric profile** is written: a Big Five, and what the person does in six common situations (when someone is late, when they are criticised, and so on). Every estimate has a certainty and the messages that show it, or it stays "unknown". It is only for people to read: the twin never sees it and it is not used in training, so that a label does not become the way the twin behaves. No diagnoses.
   The style is also measured in numbers, without an LLM, for each person they write to, for emails apart, and for everyone together in chats: words per message, messages in a row, emoji, greeklish, capitals. The numbers are given to the twin along with the Persona Model. A description says "short"; the numbers say how short.
4. The same messages become memory: short stretches of conversation, recalled by hybrid search. A multilingual embedding model finds similar meaning, and a phonetic word match handles greeklish.
   The person's replies in chats are also kept, each with the message it answers. On every turn the twin sees a few of them, to messages like the one it was sent, from the same person first. It takes their tone and moves from them, not their facts.
5. The dialogs also become training data for the LoRA, with the message bursts preserved.
6. The twin comes closer to the person the more it is used. Under each answer there is "I wouldn't say it like that" (Δεν θα το έλεγα έτσι): the person, or someone who knows them well, writes how they would really say it. The correction is kept with the message it answers. From then on, for messages like that one, the twin sees it first, before the person's past replies.

**How we measure fidelity**

For every reply of the person that was set aside, each engine is given the conversation up to that point and answers. We compare with what the person really wrote:

- **Surface measures, without an LLM:** same script (Greek or greeklish), number of messages, length, capitals and punctuation, similar words (three-letter pieces, the same for Greek and greeklish).
- **A blind judge:** an LLM sees the real reply and two candidates, without knowing which engine wrote which, and scores meaning and style. It judges every case twice, with the order swapped, so position does not count. A win counts only when the two readings do not disagree.
- **A baseline:** the same LLM, told only the person's name. Its gap from the twin is what the system learned from the footprint.
- **People as judges:** in "Which one is real?" whoever plays sees the same moments and guesses which reply is the real one. If the twin could not be told from the person at all, they would pick the right one about half the time.

**Results for Aris.** 16 replies kept aside, with the LLM engine. The judge was `gpt-6-luna`.

| | Twin | Baseline |
|---|---|---|
| Same script (Greek or Greeklish) | 1.00 | 1.00 |
| Number of messages (bursts) | **0.87** | 0.58 |
| Length | 0.59 | 0.56 |
| Capitals and punctuation | 0.99 | 0.96 |
| Shared words | 0.23 | 0.23 |
| Judge: style (1–5) | **3.6** | 2.8 |
| Judge: meaning (1–5) | 2.3 | 2.5 |
| Judge: preferred answer | 7 | 9 |

The twin clearly writes more like Aris: in bursts of short messages, in lower case, without emoji, and in the tone he keeps with each person. It does not predict what he says any better than the baseline. It often answers at more length than Aris and adds details or jokes he did not write. With 16 cases the judge's differences are small: they show a direction, not proof. The LoRA engine has not been measured yet.

**How we protect privacy**

- Real data lives outside the repository, in a Docker volume or in the folder that `DATA_DIR` names. `.gitignore`, a script and CI keep data, models and keys out of git.
- Each subject has a consent list. Anyone who is not on it has not consented, and every conversation they write in is refused whole.
- Each container sees only the folders it needs. Raw data is read-only everywhere except in the builder, when you upload exports. The twin API sees the data read-only and keeps its memory index in a volume of its own.
- Pipeline steps print counts only, never names or text.
- Other people appear in the photos too. The `face` step runs locally and never writes their faces anywhere, as images or as numbers. In the portrait it keeps, any other face inside the frame is blacked out.
- Requests to OpenAI ask for the conversation not to be stored on their servers (`store=false`).
- The real cost is recorded from the tokens the provider reports for each call, in the `ledger` volume: only when, which service, which model and how many tokens, never the content.
- A person always starts the pipeline on real data, from the command line or from step 0 of the page.
- Your own data, when `DATA_DIR` is not set, stays in the Docker volume `own-data`, outside the repository and unencrypted. Each twin is deleted from the page (the "✕" on its card), with its memory, corrections and tests, and all of them with `docker volume rm ditto_own-data`. Inside a `DATA_DIR` folder the page deletes only the twins it made itself (the `twin-…` folders). Your first twin, your own folder, it never deletes.
- The page and the twin API listen only on the same computer (`127.0.0.1`): they accept exports and spend the LLM key. From an Instagram or Facebook zip the photos and the text of conversations (DMs) are written, as a WhatsApp export is. A conversation reaches the twin only if everyone who writes in it has consented. Message requests, photos and videos sent in messages, and the account details never reach the disk.
- The twin says it is an AI copy when sincerely asked, and the page always says so, with the date of the snapshot.
- Corrections ("I wouldn't say it like that") are kept in the twin API's `memory` volume, one set per twin, never in the data or the repository. They can be deleted one by one from the page, and they are not used for training.

## Status

What has and has not been verified, as of 18 November 2026:

- **Verified:** `docker compose up --build` on a clean clone (also in CI, on Linux), ingest and split on the synthetic persona, the memory, the `face` step and the 3D face on Aris's photos, building from the page (the synthetic persona, and uploads into a temporary data folder), the comparison and the fidelity test from the page, and more than 180 automated tests.
- **On a GPU:** Aris's LoRA v0 trained on an RTX 3060 Ti with 8 GB (132 examples, 3 epochs). The replay test has not yet run with the LoRA engine.
- **With a real LLM:** Aris's analysis and replay test ran with `gpt-6-luna`. The Persona Model and the results are in [`demo/persona/`](./demo/persona/), so a clean clone shows them without a key.
- **Not yet on real exports:** the connectors have been tried only on our own samples.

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

4. Write the consent list at `<DATA_DIR>/<SUBJECT_ID>/consent/people.json`. [`demo/persona/consent/people.json`](./demo/persona/consent/people.json) is a template.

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

The replay test takes `--limit 20` to use fewer cases and `--no-judge` to skip the judge.

It also runs from the page, in the Fidelity step. First the page shows how many replies will be tested, how many LLM calls it will make, and roughly what it will cost. You can choose whether the judge runs, and run a quick test of 5 replies. It runs in the background, one test at a time, with a progress bar. The result is written to the twin's `reports` volume, in a separate folder for each twin, and the data stays read-only.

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
| 5. Set `TWIN_MODEL_ENDPOINT=http://lora-server:8001/v1` in `.env` and restart the twin. | `docker compose up -d` |

The training result is written to `<DATA_DIR>/<SUBJECT_ID>/models/lora_v0/`. The chat gets an LLM / LoRA / LoRA + LLM switch, with LoRA + LLM chosen by default, and the replay test also measures both new engines.

If the twin runs on another machine, set `TWIN_MODEL_ENDPOINT=http://<address of the GPU machine>:8001/v1` there. The server has no password, so open it only on a local or private network.

**Don't run `docker compose --profile lora up` without a service name.** It starts the training and the server together, and the card can't hold both.

If something goes wrong:
- **`CUDA out of memory`:** close anything else that uses the card, and set `TRAIN_MAX_LENGTH=512` in `.env`.
- **It stops with `exit code 137`:** WSL ran out of RAM. Create `%UserProfile%\.wslconfig` with `[wsl2]` and `memory=24GB`, run `wsl --shutdown`, and reopen Docker Desktop.
- **`no configuration file provided`:** PowerShell is not inside the repo folder.

## Data rules

The full rules are in section 8 of [PLAN.md](./PLAN.md) (in Greek). In short:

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
- The repository holds only the synthetic persona, in [`demo/`](./demo/), and small fake samples in [`tests/fixtures/`](./tests/fixtures/).

## For contributors

The plan, the decisions and the progress are in [PLAN.md](./PLAN.md). The rules for Claude Code are in [CLAUDE.md](./CLAUDE.md). Both are in Greek.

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
