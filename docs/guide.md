# Ditto: οδηγός

**Ελληνικά** · [English](./guide.en.md) · [Πίσω στο README](../README.md)

Ό,τι χρειάζεται για να δουλέψεις με το Ditto πέρα από το «τρέξ' το και δες το».

## Με δικά σας δεδομένα

**Από τη σελίδα, χωρίς ρυθμίσεις:** στα «Twins», ανοίξτε το **«Το δικό μου twin»** ή φτιάξτε ένα με το **«Νέο twin»**. Στο βήμα 0 ρίξτε όλα τα exports μαζί, όπως τα κατεβάσατε: zip του WhatsApp, `.mbox` του Gmail, zip του Instagram ή του Facebook, έγγραφα. Δέχεται και `.rar`, όπως τα φτιάχνει το WinRAR, ακόμα κι αν λέγονται `.zip`. Μπορείτε και να επικολλήσετε κείμενο (σημειώσεις, ένα βιογραφικό), που κρατιέται ως σημείωση. Ένα αρχείο το σβήνετε από τα «Αρχεία»: τα δωρεάν βήματα ξαναχτίζονται μόνα τους, και το Persona Model αλλάζει όταν ξανατρέξετε την ανάλυση. Η σελίδα αναγνωρίζει μόνη της τι είναι το καθένα. Μετά διαλέγετε ποιος είναι ο άνθρωπος και ποιος έχει συναινέσει, και πατάτε «Χτίσε». Τα δεδομένα μένουν σε αυτόν τον υπολογιστή, σε ένα Docker volume εκτός repo (`own-data`), μέχρι να το σβήσετε. Περνάτε από ένα twin σε άλλο χωρίς restart.

**Με δικό σας φάκελο (`DATA_DIR`), από τη γραμμή εντολών:**

1. Φτιάξτε έναν φάκελο δεδομένων **εκτός repo**, π.χ. `D:/DittoData`. Όχι μέσα σε OneDrive, Dropbox ή άλλο φάκελο που συγχρονίζεται, και ιδανικά σε κρυπτογραφημένο δίσκο.

2. Αντιγράψτε το `.env.example` σε `.env` και γράψτε στο `DATA_DIR` τη διαδρομή του φακέλου.

   ```bash
   cp .env.example .env
   ```

3. Βάλτε τα exports στο `<DATA_DIR>/<SUBJECT_ID>/raw/`, έναν φάκελο ανά πηγή:

   | Φάκελος | Τι μπαίνει |
   |---|---|
   | `whatsapp/` | Τα `.txt` από το «Εξαγωγή συνομιλίας», από Android ή iPhone. Αν το export είναι `.zip`, αποσυμπίεσέ το. |
   | `email/` | Το `.mbox` από το Google Takeout |
   | `documents/` | `.docx`, `.pdf`, `.txt`, `.md` |
   | `notes/` | `.txt`, `.md` |
   | `instagram/`, `facebook/` | Το export όπως αποσυμπιέζεται. Το βήμα `face` παίρνει από εκεί φωτογραφίες, και διαβάζει και `.heic`. Στο Instagram, φωτογραφίες προφίλ είναι όσες δείχνει το `your_instagram_activity/media/profile_photos.json`, αλλού όσες βρίσκονται σε φάκελο με «profile» στο όνομα. Το ingest διαβάζει τα μηνύματα από το `messages/inbox/*/message_*.json`. Κρατήστε μόνο τους φακέλους `media/`, `your_instagram_activity/media/` και `messages/inbox/` (στο Facebook `your_facebook_activity/messages/inbox/`): οι υπόλοιποι έχουν στοιχεία του λογαριασμού. |

   Αν το όνομα ενός εγγράφου ή μιας σημείωσης ξεκινά με ημερομηνία (`2026-03-14 Τίτλος.md`), αυτή μετράει ως ημερομηνία του.

4. Γράψτε τη λίστα συναίνεσης στο `<DATA_DIR>/<SUBJECT_ID>/consent/people.json`. Το [`demo/persona/consent/people.json`](../demo/persona/consent/people.json) είναι υπόδειγμα.

5. Τρέξτε τα βήματα με τη σειρά. Η ανάλυση και η αξιολόγηση θέλουν κλειδί LLM και κοστίζουν.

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

Όσο το `.env` σας έχει `DATA_DIR`, η σελίδα δείχνει τα δικά σας δεδομένα. Για να δείτε ξανά το συνθετικό παράδειγμα:

```bash
docker compose --env-file .env.example up --build
```

## Εντολές

| Τι θέλετε | Εντολή |
|---|---|
| Όλα, με το συνθετικό παράδειγμα | `docker compose up --build` |
| Το συνθετικό παράδειγμα, ενώ το `.env` σας έχει `DATA_DIR` | `docker compose --env-file .env.example up --build` |
| Κλείσιμο | `docker compose down` |
| Ingest στα δικά σας δεδομένα | `docker compose run --rm ingest run` |
| Split (μία φορά, και ξανά όταν μπουν νέα δεδομένα) | `docker compose run --rm dataset split` |
| Persona Model στα δικά σας δεδομένα (θέλει κλειδί LLM, κοστίζει) | `docker compose run --rm analyze run` |
| Μόνο το ψυχομετρικό προφίλ, για Persona Model που φτιάχτηκε πριν από αυτό | `docker compose run --rm analyze psychometrics` |
| Persona Model του συνθετικού παραδείγματος, από την αρχή (θέλει κλειδί LLM) | `docker compose run --rm demo-analyze run` |
| Replay test με baseline (θέλει κλειδί LLM, κοστίζει) | `docker compose run --rm eval replay` |
| Dataset διαλόγων για το LoRA | `docker compose run --rm dataset build` |
| Training του LoRA v0 (μόνο σε μηχάνημα με GPU NVIDIA) | `docker compose --profile lora run --rm train-lora` |
| Model server για το LoRA (στο ίδιο μηχάνημα) | `docker compose --profile lora up lora-server` |
| Πορτρέτο και σημεία προσώπου από τις φωτογραφίες σας | `docker compose run --rm face run` |
| Έλεγχος ότι ένα βήμα βλέπει τους φακέλους του | `docker compose run --rm ingest check` (το ίδιο για `dataset`, `analyze`, `train`, `face`) |
| Δομή των exports σου, χωρίς το περιεχόμενό τους | `python scripts/inspect_export_structure.py <DATA_DIR>/<SUBJECT_ID>/raw` |
| Έλεγχος ότι δεν μπήκαν δεδομένα ή κλειδιά στο git | `python scripts/check_forbidden_files.py` |

Το replay test δέχεται `--limit 150` για ένα δείγμα, μοιρασμένο ανά συνομιλητή, και `--no-judge` για να τρέξει χωρίς τον κριτή. Κάνει 8 κλήσεις στο LLM ταυτόχρονα (`EVAL_WORKERS` στο `.env` για άλλο αριθμό), και ξαναδοκιμάζει όσες ο provider δεν προλαβαίνει. Δοκιμάζει μόνο απαντήσεις που έχουν λέξεις: μια σκέτη φωτογραφία, ένα sticker ή ένα φωνητικό χωρίς απομαγνητοφώνηση δεν έχουν τι να συγκριθεί.

Τρέχει και από τη σελίδα, στο βήμα «Πιστότητα». Πρώτα δείχνει πόσες απαντήσεις θα δοκιμαστούν, πόσες κλήσεις θα γίνουν στο LLM και περίπου τι θα κοστίσει. Μπορείτε να διαλέξετε αν θα τρέξει ο κριτής, και το μέγεθος: Γρήγορο (5 απαντήσεις), Κανονικό (150, η προεπιλογή) ή Όλες. Δείχνει και περίπου πόσα λεπτά θα πάρει. Τρέχει στο παρασκήνιο, ένα τεστ τη φορά, με μπάρα προόδου. Το αποτέλεσμα γράφεται στο volume `reports` του twin, σε ξεχωριστό φάκελο για κάθε twin, ενώ τα δεδομένα μένουν μόνο για ανάγνωση.

### Training του LoRA

Γίνεται σε μηχάνημα με κάρτα NVIDIA. Είναι σχεδιασμένο για 8 GB μνήμη κάρτας (π.χ. RTX 3060 Ti) και 16 GB RAM και πάνω. Θέλει περίπου 40 GB ελεύθερο δίσκο, για τα images και το Krikri.

**Μία φορά, σε Windows:**

1. Τελευταίος driver της NVIDIA.
2. `wsl --update` σε PowerShell ως διαχειριστής, και επανεκκίνηση.
3. Docker Desktop, με το «Use the WSL 2 based engine» ενεργό.
4. Έλεγχος ότι το Docker βλέπει την κάρτα. Πρέπει να γράψει το όνομά της:
   ```
   docker run --rm -it --gpus=all nvcr.io/nvidia/k8s/cuda-sample:nbody nbody -gpu -benchmark
   ```

**Training και server**, σε κανονικό PowerShell, μέσα στον φάκελο του repo:

| Βήμα | Εντολή |
|---|---|
| 1. Σηκώστε το project. Χωρίς `.env` δουλεύει με το συνθετικό παράδειγμα. | `docker compose up --build -d` |
| 2. Φτιάξτε το dataset. Για το συνθετικό παράδειγμα γράφει `examples=132`. | `docker compose run --rm dataset build` |
| 3. Εκπαιδεύστε το LoRA. Την πρώτη φορά κατεβαίνει το Krikri (περίπου 16 GB). Στο τέλος τυπώνει `train_loss`. | `docker compose --profile lora run --rm train-lora` |
| 4. Σηκώστε τον model server. Το `http://localhost:8001/health` πρέπει να δείχνει `"lora": true`. | `docker compose --profile lora up -d lora-server` |
| 5. Γράψτε στο `.env` `TWIN_MODEL_ENDPOINT=http://lora-server:8001/v1` (και `TWIN_MODEL_PROFILE=<id του twin>` για twin από τη σελίδα) και ξανασηκώστε το twin. Μόνο αυτό το twin απαντά με το LoRA. | `docker compose up -d` |

Το αποτέλεσμα του training γράφεται στο `<DATA_DIR>/<SUBJECT_ID>/models/lora_v0/`. Το chat αποκτά διακόπτη LLM / LoRA / LoRA + LLM, με προεπιλογή το LoRA + LLM, και το replay test μετράει και τις δύο νέες μηχανές.

Αν το twin τρέχει σε άλλο μηχάνημα, γράψτε εκεί `TWIN_MODEL_ENDPOINT=http://<διεύθυνση του μηχανήματος με την GPU>:8001/v1`. Ο server δεν έχει κωδικό: ανοίξτε τον μόνο σε τοπικό ή ιδιωτικό δίκτυο.

**Μην τρέξετε `docker compose --profile lora up` χωρίς όνομα service.** Σηκώνει μαζί το training και τον server, και δεν χωράνε και τα δύο στην κάρτα.

Αν κάτι πάει στραβά:
- **`CUDA out of memory`:** κλείστε ό,τι άλλο χρησιμοποιεί την κάρτα. Γράψτε `TRAIN_MAX_LENGTH=512` στο `.env`.
- **Σταματάει με `exit code 137`:** τελείωσε η RAM του WSL. Φτιάξτε το `%UserProfile%\.wslconfig` με `[wsl2]` και `memory=24GB`, τρέξτε `wsl --shutdown`, και ξανανοίξτε το Docker Desktop.
- **`no configuration file provided`:** το PowerShell δεν είναι μέσα στον φάκελο του repo.

## Κανόνες δεδομένων

Οι πλήρεις κανόνες είναι στην ενότητα 8 του [PLAN.md](../PLAN.md). Τα βασικά:

- **Κανένα προσωπικό δεδομένο, dataset ή μοντέλο στο git.** Ούτε προσωρινά.
- Τα πραγματικά δεδομένα ζουν μόνο στο `DATA_DIR`, ανά παράδειγμα:

  ```
  <DATA_DIR>/<SUBJECT_ID>/
  ├── raw/          # τα exports όπως κατέβηκαν (τα containers τα βλέπουν μόνο για ανάγνωση)
  ├── consent/      # η λίστα συναίνεσης
  ├── normalized/   # τα δεδομένα στο κοινό σχήμα
  ├── split/        # train και held-out
  ├── analysis/     # το Persona Model: mind_snapshot.json, behavior_architecture.md
  ├── memory/       # το ευρετήριο της μνήμης του twin
  ├── face/         # το πορτρέτο και τα σημεία του προσώπου
  ├── eval/         # τα αποτελέσματα του replay test
  ├── datasets/     # τα δεδομένα εκπαίδευσης
  └── models/       # το LoRA
  ```

- Μπαίνουν μόνο συζητήσεις όπου **όλοι** όσοι γράφουν είναι στη λίστα συναίνεσης.
- Τα κλειδιά API μπαίνουν μόνο στο `.env`.
- Την pipeline σε πραγματικά δεδομένα την τρέχει πάντα άνθρωπος. Τα logs γράφουν μόνο μετρήσεις και ids.
- Στο repo ζει μόνο το συνθετικό παράδειγμα, στο [`demo/`](../demo/), και μικρά ψεύτικα δείγματα στο [`tests/fixtures/`](../tests/fixtures/).

## Για όσους γράφουν κώδικα

Το σχέδιο, οι αποφάσεις και η πρόοδος είναι στο [PLAN.md](../PLAN.md). Οι κανόνες για το Claude Code είναι στο [CLAUDE.md](../CLAUDE.md).

```
services/
  ingest/     # exports → κοινό σχήμα, με φίλτρο συναίνεσης
  dataset/    # split και dataset διαλόγων
  analyze/    # Persona Model
  train/      # LoRA στο Krikri και model server
  twin/       # twin API: μνήμη και μηχανές
  web/        # React
shared/
  schema/     # κοινό σχήμα, split, Persona Model, πρωτόκολλο για τις ριπές
  llm/        # σύνδεση με LLM, ανεξάρτητη από πάροχο
eval/         # replay test
demo/         # το συνθετικό παράδειγμα
tests/        # tests
scripts/      # βοηθητικά scripts
```

**Πώς δουλεύουμε**

- Μια φάση του `PLAN.md` είναι ένα branch (`phase-<n>-<περιγραφή>`) και ένα PR.
- Κανείς δεν κάνει push κατευθείαν στο `main`. Ενεργοποιήστε μία φορά το hook που το μπλοκάρει:

  ```bash
  git config core.hooksPath .githooks
  ```

- Σε κάθε PR τρέχει το CI: έλεγχος για δεδομένα και κλειδιά, lint, tests, build του web και `docker compose up` σε καθαρό clone.

**Tests χωρίς Docker**

Με Python 3.12 ή νεότερη:

```bash
pip install -r requirements-dev.txt -e shared/schema -e shared/llm -e services/ingest -e services/dataset -e services/analyze -e services/train -e services/face -e services/builder -e services/twin -e eval
```

```bash
pytest
```

**Αν χρησιμοποιείς Claude Code**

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

**Σημειώσεις για Windows**

- Στο `.env` γράψτε το `DATA_DIR` με `/`, π.χ. `D:/DittoData`.
- Το repo κρατάει όλα τα αρχεία με LF (βλ. `.gitattributes`). Μην αλλάζετε τα line endings σε CRLF.
