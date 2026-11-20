# Ditto

[Ελληνικά](./README.md) · **English**

Ditto builds a digital copy of a person (a "twin") from their own digital footprint: chats, emails, documents and notes. The twin answers, writes and decides the way that person would, in the style they use with each person they talk to, and it shows **why** it answered as it did.

The repository includes two invented people, Aris and Maria, so the whole system runs without real data and without keys. Aris writes in Greek and in "greeklish" (Greek typed in Latin letters), as many Greek speakers do in chats. The interface is in Greek.

## Quick start

You need only [Git](https://git-scm.com/) and [Docker](https://www.docker.com/products/docker-desktop/).

```bash
git clone https://github.com/Dodonaios/Ditto.git
cd Ditto
docker compose up --build
```

Open <http://localhost:5173>. The first build takes a few minutes (it downloads a 220 MB model for the memory).

Without a key you already see both twins: Persona Model, psychometric profile, fidelity results and face. To talk to them, build a twin of your own or run the tests again, put an LLM key in a file named `.env` and start the project again:

```
LLM_PROVIDER=openai
LLM_MODEL=gpt-6-luna
LLM_API_KEY=<your key>
```

For Anthropic: `LLM_PROVIDER=anthropic` and, for example, `LLM_MODEL=claude-opus-5-5`.

## What it does

- **Learns from six sources:** WhatsApp, Instagram, Messenger, emails (`.mbox`), documents and notes.
- **Consent first:** a conversation is kept only if everyone who writes in it has consented.
- **A Persona Model you can check:** knowledge, style, preferences and decision patterns. Every claim shows the messages that support it.
- **Style per person:** greeklish to friends, proper Greek to their mother, careful prose in emails. And three short messages in a row, if that is how the person writes.
- **Answers, writes, decides, and explains why:** next to every answer you see what from the Persona Model was applied and which memories were recalled.
- **Measurable fidelity:** a test on replies the twin never saw, against a baseline, with a blind judge. And a game for people: "Which one is real?" (Ποιο είναι το αληθινό;).
- **Gets better with use:** under every answer, "I wouldn't say it like that" (Δεν θα το έλεγα έτσι) keeps the right wording for next time.
- **Psychometric profile:** Big Five and what the person does in six situations, with evidence. For people to read, not for the twin.
- **A face from the socials:** their best portrait becomes a whole 3D head whose eyes look around and blink (and, with a switch, follow the cursor). You can choose another of their photos: the same one becomes the profile photo. It always says "AI twin".
- **Everything from the page:** upload exports, see the cost before the analysis, build, compare twins, read Analytics.

## The page

The first screen shows your twins as cards. The sidebar leads to **Compare** (Σύγκριση: the same question to two twins, or to a twin and the baseline), to the **Files** you uploaded (Αρχεία) and to **Analytics** (a twin's personality in numbers).

A twin opens in five steps, from raw data to answers:

| Step | What it shows | LLM key? |
|---|---|---|
| Build (Δημιουργία) | Uploading exports, who you are, who consented, and the build with its progress | For the analysis |
| Data (Δεδομένα) | What came in from each source, what was refused, what was kept for the test | No |
| What it learned (Τι έμαθε) | The Persona Model and the psychometric profile, with the messages behind every line | To build it |
| Talk (Μίλα) | Chat, "decision" and "write" modes, with the face and "why it answered this way" beside them | Yes |
| Fidelity (Πιστότητα) | The fidelity test and "Which one is real?" | For the test |

## Architecture

Every part is a separate container.

```mermaid
flowchart LR
  A[Exports<br/>chats, emails,<br/>documents, notes] --> B[ingest<br/>+ consent filter]
  B --> S{split}
  S --> T[(train)]
  S --> X[(held-out)]
  T --> D[analyze<br/>LLM]
  D --> E[Persona Model]
  T --> M[(Memory)]
  T --> G[LoRA<br/>on Krikri]
  A -.->|photos| P[face]
  E --> H[twin API]
  M --> H
  G -.-> H
  P --> H
  H --> W[web]
  X --> K[eval<br/>replay + judge]
  H --> K
```

| Service | What it does |
|---|---|
| `ingest` | Exports → common schema, with the consent filter |
| `dataset` | The split, and the dialogs for the LoRA |
| `analyze` | Persona Model and psychometric profile, with an LLM, from the train part only |
| `face` | The portrait and the 478 points of the face |
| `train` | LoRA training and the model server (GPU only) |
| `builder` | Runs the steps above from the page |
| `twin` | The twin API: memory, engines, "why" |
| `eval` | The fidelity test. The only part that sees the held-out data |
| `web` | The page, in React and Three.js |

The twin has two engines: a large **LLM** through an API (OpenAI or Anthropic) with the Persona Model and the memory in its prompt, and the Greek **Llama-Krikri-8B with a LoRA** trained on the person's dialogs. Together, the LoRA writes three replies in the person's voice and the LLM picks the one they would send.

## How it learns

1. Exports become messages in a common schema, with the same id for each person across all sources.
2. The last 10% of every dialog is set aside for the test. No other step sees it.
3. An LLM reads the rest and writes the Persona Model. Anything that does not point at real messages is rejected, so the twin does not learn stereotypes.
4. The style is also measured in numbers, for each person they write to: words per message, messages in a row, emoji, greeklish, capitals. With each reply the twin also gets a short note: write in the script of your own last message in the conversation, and at about the length you write to this person.
5. The messages become memory with hybrid search, which also matches «τηλέφωνα» with "thlefwna". The person's past replies are kept as examples of tone.
6. The dialogs become training data for the LoRA. Corrections ("I wouldn't say it like that") go into the prompt, not into training.

## How we measure fidelity

For every reply of the person that was set aside, the twin gets the conversation up to that point and answers. We compare with what the person really wrote:

- **Measures without an LLM:** same script (Greek or greeklish), number of messages, length, capitals and punctuation, similar words.
- **Baseline:** the same LLM, told only the person's name. Its gap from the twin is what the system learned.
- **Blind judge:** an LLM sees the real reply and two candidates without knowing which is which, and judges twice with the order swapped.
- **People:** in "Which one is real?", if the twin could not be told apart at all, you would pick the right one about half the time.

Only replies with words count: a bare photo or a sticker is not compared. From the page the test takes a sample of 150 replies, spread over the people the person writes to, and makes 8 LLM calls at once.

**Results for Aris** (16 replies, judged by `gpt-6-luna`):

| | Twin | Baseline |
|---|---|---|
| Same script | 1.00 | 1.00 |
| Number of messages (bursts) | **0.85** | 0.68 |
| Length | 0.64 | 0.61 |
| Capitals and punctuation | **0.97** | 0.90 |
| Same words | 0.20 | 0.20 |
| Judge: style (1–5) | **3.7** | 3.1 |
| Judge: meaning (1–5) | 2.1 | 2.4 |
| Judge: preferred (3 ties) | 7 | 6 |

The twin clearly writes more like Aris: in bursts, in lower case, without emoji. In what it says it does no better than the baseline. With 16 cases, the judge's differences show a direction, not proof: an earlier run on the same replies gave 9–4.

**Results for Maria** (31 replies): the judge preferred the twin 18 times, the baseline 9 (4 ties). On capitals and punctuation the twin scores 0.98, the baseline 0.83.

**On a real twin** (33,078 messages, with consent; aggregate numbers only):

- Over 462 replies, the judge preferred the twin 241 times and the baseline 124 (97 ties). The chance of that happening by luck is about 1 in a billion.
- On 150 of them, with the per-reply guidance on script and length:
  - the right script (Greek or greeklish) 81%, up from 63%, against the baseline's 58%;
  - the judge preferred the twin 78 times, the baseline 42.
- In meaning they tie: neither knows the facts behind a reply.

## Privacy

- Real data never enters the repository: it stays in a Docker volume or in a folder of your own. `.gitignore`, a script and CI check this. The repository holds only the two invented people.
- Anyone not on the consent list is left out, and so are the conversations they write in.
- Each container sees only the folders it needs. Logs hold counts only, never names or text.
- In the photos, other people's faces are never written anywhere, and in the portrait they are blacked out.
- The page listens only on the same computer. Each twin is deleted from its card, with its memory and tests.
- OpenAI does not keep the conversations (`store=false`). The cost is recorded only as tokens, never as content.
- The twin says it is an AI when sincerely asked, and the page always says so.

## With your own data

On the page, press **"Νέο twin"** ("new twin"). In the Build step, drop the exports as you downloaded them (a WhatsApp zip, a Gmail `.mbox`, an Instagram or Facebook zip, documents), choose who you are and who has consented, and press "Χτίσε" ("Build"). The data stays on this computer.

For a data folder of your own, the command line and LoRA training on a GPU, see the [guide](./docs/guide.en.md).

## Status (20 November 2026)

- **Verified:** `docker compose up --build` on a clean clone (also in CI, on Linux), the whole pipeline on Aris, building from the page, the comparison, the fidelity test and more than 200 automated tests.
- **With a real LLM:** Aris's and Maria's analysis and test, with `gpt-6-luna`. The results are in [`demo/`](./demo/).
- **On a GPU:** Aris's LoRA trained on an RTX 3060 Ti with 8 GB. It has not yet been measured in the fidelity test.
- **On real exports:** a twin with 33,078 messages was built from the page. Its data is not in the repository.

## More

- [Guide](./docs/guide.en.md): your own data, every command, LoRA training, data rules, notes for developers.
- [PLAN.md](./PLAN.md) (in Greek): the decisions, the architecture and the progress of each phase.

**The name.** From Ditto, the Pokémon that takes the shape of whoever it sees, and from the ditto mark 〃, which in a list means "the same as above". On the page Ditto transforms into the person's face. It is a fan homage, drawn by us. It is not affiliated with Nintendo, Creatures, GAME FREAK or The Pokémon Company, who own the rights to Pokémon.
