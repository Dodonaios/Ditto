# Ditto

GenAI digital twin: ένα AI αντίγραφο ενός ανθρώπου που **είναι και συμπεριφέρεται** σαν αυτόν, χτισμένο από το digital footprint του.

- Το σχέδιο, οι αποφάσεις και οι φάσεις είναι στο [PLAN.md](./PLAN.md). Είναι η πηγή αλήθειας.
- Οι κανόνες για το Claude Code είναι στο [CLAUDE.md](./CLAUDE.md).

## Στήσιμο

Χρειάζεσαι μόνο [Git](https://git-scm.com/) και [Docker Desktop](https://www.docker.com/products/docker-desktop/) (σε Windows με WSL 2). Python και Node τρέχουν μέσα στα containers.

1. Κλωνοποίησε το repo:

   ```bash
   git clone https://github.com/Dodonaios/Ditto.git
   ```

2. Σήκωσε το project. Δεν χρειάζεται `.env` ούτε κλειδιά:

   ```bash
   docker compose up --build
   ```

3. Άνοιξε το <http://localhost:5173>. Δείχνει το footprint του **συνθετικού παραδείγματος**: ενός επινοημένου ανθρώπου που ζει στο [`demo/`](./demo/). Το `up` περνάει τα chats, τα emails, τα έγγραφα και τις σημειώσεις του από το ingest και το split.

Αν θα γράψεις κώδικα, ενεργοποίησε μία φορά το hook που μπλοκάρει το push απευθείας στο `main`:

```bash
git config core.hooksPath .githooks
```

### Με δικά σου δεδομένα

1. Φτιάξε έναν φάκελο δεδομένων **εκτός repo**, π.χ. `D:/DittoData`. Όχι μέσα σε OneDrive, Dropbox ή άλλο φάκελο που συγχρονίζεται, και ιδανικά σε κρυπτογραφημένο δίσκο.

2. Αντίγραψε το `.env.example` σε `.env` και γράψε στο `DATA_DIR` τη διαδρομή του φακέλου. Τα κλειδιά μένουν κενά μέχρι να χρειαστούν.

   ```bash
   cp .env.example .env
   ```

3. Βάλε τα exports στο `<DATA_DIR>/<SUBJECT_ID>/raw/`, έναν φάκελο ανά πηγή:

   | Φάκελος | Τι μπαίνει |
   |---|---|
   | `whatsapp/` | Τα `.txt` από το «Εξαγωγή συνομιλίας», από Android ή iPhone. Αν το export είναι `.zip`, αποσυμπίεσέ το. |
   | `email/` | Το `.mbox` από το Google Takeout |
   | `documents/` | `.docx`, `.pdf`, `.txt`, `.md` |
   | `notes/` | `.txt`, `.md` |

   Αν το όνομα ενός εγγράφου ή μιας σημείωσης ξεκινά με ημερομηνία (`2026-03-14 Τίτλος.md`), αυτή μετράει ως ημερομηνία του.

4. Γράψε τη λίστα συναίνεσης στο `<DATA_DIR>/<SUBJECT_ID>/consent/people.json`. Το [`demo/persona/consent/people.json`](./demo/persona/consent/people.json) είναι υπόδειγμα. Όποιος δεν είναι στη λίστα δεν έχει συναινέσει, και κάθε συζήτηση που τον περιέχει απορρίπτεται ολόκληρη.

5. Τρέξε τα βήματα:

   ```bash
   docker compose run --rm ingest run
   ```

   ```bash
   docker compose run --rm dataset split
   ```

   ```bash
   docker compose up --build
   ```

## Εντολές

| Τι θέλεις | Εντολή |
|---|---|
| Όλα, με το συνθετικό παράδειγμα | `docker compose up --build` |
| Το συνθετικό παράδειγμα, ενώ το `.env` σου έχει `DATA_DIR` | `docker compose --env-file .env.example up --build` |
| Κλείσιμο | `docker compose down` |
| Ingest στα δικά σου δεδομένα | `docker compose run --rm ingest run` |
| Split (μία φορά, και ξανά όταν μπουν νέα δεδομένα) | `docker compose run --rm dataset split` |
| Persona Model στα δικά σου δεδομένα (θέλει κλειδί LLM, κοστίζει) | `docker compose run --rm analyze run` |
| Persona Model του συνθετικού παραδείγματος, από την αρχή (θέλει κλειδί LLM) | `docker compose run --rm demo-analyze run` |
| Dataset διαλόγων για το LoRA | `docker compose run --rm dataset build` |
| Training του LoRA v0 (μόνο σε μηχάνημα με GPU NVIDIA) | `docker compose --profile lora run --rm train-lora` |
| Model server για το LoRA (στο ίδιο μηχάνημα) | `docker compose --profile lora up lora-server` |
| Replay test με baseline (θέλει κλειδί LLM, κοστίζει) | `docker compose run --rm eval replay` |
| Έλεγχος ότι ένα βήμα βλέπει τους φακέλους του | `docker compose run --rm ingest check` (το ίδιο για `dataset`, `analyze`, `train`) |
| Δομή των exports σου, χωρίς το περιεχόμενό τους | `python scripts/inspect_export_structure.py <DATA_DIR>/<SUBJECT_ID>/raw` |
| Έλεγχος ότι δεν μπήκαν δεδομένα ή κλειδιά στο git | `python scripts/check_forbidden_files.py` |

Τα βήματα τυπώνουν μόνο μετρήσεις: ποτέ ονόματα, τίτλους ή κείμενο μηνυμάτων. Το `train` έχει προς το παρόν μόνο την εντολή `check`.

Το κλειδί του LLM μπαίνει στο `.env` (`LLM_PROVIDER`, `LLM_MODEL`, `LLM_API_KEY`). Χωρίς κλειδί όλα τα υπόλοιπα δουλεύουν, και η οθόνη δείχνει το έτοιμο Persona Model του συνθετικού παραδείγματος. Το chat με το twin χρειάζεται κλειδί.

### Training του LoRA

Γίνεται σε μηχάνημα με κάρτα NVIDIA (σχεδιασμένο για 8 GB μνήμη κάρτας και 16 GB RAM και πάνω· δεν έχει δοκιμαστεί ακόμα σε πραγματική κάρτα), με τον τελευταίο driver της NVIDIA και Docker Desktop με WSL 2. Πρώτα φτιάχνεις το dataset (`dataset build`) και μετά τρέχεις το `train-lora`. Την πρώτη φορά κατεβαίνει το Krikri (περίπου 16 GB). Το αποτέλεσμα γράφεται στο `<DATA_DIR>/<SUBJECT_ID>/models/lora_v0/`. Αν η κάρτα ξεμείνει από μνήμη, μείωσε το `TRAIN_MAX_LENGTH` στο `.env` (π.χ. σε 512).

Για να μιλήσει το twin με το LoRA, σήκωσε στο ίδιο μηχάνημα το `lora-server` (θύρα 8001). Στο μηχάνημα που τρέχει το twin, γράψε στο `.env`: `TWIN_MODEL_ENDPOINT=http://<διεύθυνση του μηχανήματος με την GPU>:8001/v1`. Το chat αποκτά τότε διακόπτη LLM / LoRA, και το replay test μετράει και τη μηχανή LoRA.

### Αξιολόγηση

Το replay test παίρνει τις απαντήσεις που κρατήθηκαν στην άκρη στο split, δίνει σε κάθε μηχανή τη συζήτηση μέχρι εκείνο το σημείο και συγκρίνει την απάντησή της με την πραγματική. Το baseline είναι το ίδιο LLM που ξέρει μόνο το όνομα. Ένας τυφλός κριτής-LLM βαθμολογεί νόημα και ύφος χωρίς να ξέρει ποια μηχανή έγραψε τι. Με `--limit 20` τρέχει σε λιγότερες περιπτώσεις, και με `--no-judge` χωρίς τον κριτή.

## Κανόνες δεδομένων

Οι πλήρεις κανόνες είναι στην ενότητα 8 του [PLAN.md](./PLAN.md). Τα βασικά:

- **Κανένα προσωπικό δεδομένο, dataset ή μοντέλο στο git.** Ούτε προσωρινά.
- Τα πραγματικά δεδομένα ζουν μόνο στο `DATA_DIR`, ανά παράδειγμα:

  ```
  <DATA_DIR>/<SUBJECT_ID>/
  ├── raw/          # τα exports όπως κατέβηκαν (τα containers τα βλέπουν μόνο για ανάγνωση)
  ├── consent/      # η λίστα συναίνεσης
  ├── normalized/   # τα δεδομένα στο κοινό σχήμα
  ├── split/        # train και held-out
  ├── analysis/     # mind_snapshot.json, behavior_architecture.md
  ├── memory/       # το ευρετήριο της μνήμης του twin
  ├── eval/         # τα αποτελέσματα του replay test
  ├── datasets/
  └── models/
  ```

- Μπαίνουν μόνο συζητήσεις όπου **όλοι** οι συνομιλητές είναι στη λίστα συναίνεσης.
- Τα κλειδιά API μπαίνουν μόνο στο `.env`.
- Την pipeline σε πραγματικά δεδομένα την τρέχει πάντα άνθρωπος. Τα logs γράφουν μόνο μετρήσεις και ids.
- Τα tests χρησιμοποιούν μόνο ψεύτικα δείγματα από το [`tests/fixtures/`](./tests/fixtures/).

## Αν χρησιμοποιείς Claude Code

Το `.claude/settings.json` του repo απαγορεύει στο Claude Code να διαβάζει `data/`, `models/` και τα αρχεία `.env`. Το `DATA_DIR` είναι εκτός repo και διαφέρει σε κάθε μηχάνημα, οπότε κάθε μέλος προσθέτει τον δικό του κανόνα στο `.claude/settings.local.json` (δεν μπαίνει στο git):

```json
{
  "permissions": {
    "deny": [
      "Read(//d/DittoData/**)",
      "Edit(//d/DittoData/**)"
    ]
  }
}
```

Η διαδρομή γράφεται με `//` στην αρχή. Σε Windows το `D:\DittoData` γίνεται `//d/DittoData`. Σε macOS και Linux, π.χ. `//home/maria/ditto-data`.

## Δομή

```
services/
  ingest/     # exports → κοινό σχήμα, με φίλτρο συναίνεσης
  dataset/    # split και datasets εκπαίδευσης
  analyze/    # ερωτηματολόγιο και αναλυτής συμπεριφοράς
  train/      # LoRA στο Krikri
  twin/       # twin API (ο model server τρέχει σε serverless GPU)
  web/        # React
shared/schema/   # το κοινό σχήμα δεδομένων και το πρωτόκολλο εξόδου
eval/            # αξιολόγηση
tests/           # tests, με ψεύτικα δείγματα στο tests/fixtures/
scripts/         # βοηθητικά scripts
```

## Πώς δουλεύουμε

- Μια φάση του `PLAN.md` είναι ένα branch (`phase-<n>-<περιγραφή>`) και ένα PR.
- Κανείς δεν κάνει push κατευθείαν στο `main`.
- Σε κάθε PR τρέχει το CI: έλεγχος για δεδομένα και κλειδιά, lint, tests, build του web και `docker compose up`.

## Tests χωρίς Docker (προαιρετικό)

Με Python 3.12 ή νεότερη:

```bash
pip install -r requirements-dev.txt -e shared/schema -e services/ingest -e services/dataset -e services/analyze -e services/train -e services/twin
```

```bash
pytest
```

## Σημειώσεις για Windows

- Στο `.env` γράψε το `DATA_DIR` με `/`, π.χ. `D:/DittoData`.
- Το repo κρατάει όλα τα αρχεία με LF (βλ. `.gitattributes`). Μην αλλάζεις τα line endings σε CRLF.
