# Ditto

**Ελληνικά** · [English](./README.en.md)

Το Ditto φτιάχνει το ψηφιακό αντίγραφο ενός ανθρώπου από το δικό του digital footprint: chats, emails, έγγραφα και σημειώσεις. Το αντίγραφο απαντά, γράφει και αποφασίζει όπως εκείνος, στο ύφος που έχει προς κάθε συνομιλητή, και δείχνει **γιατί** απάντησε έτσι.

Το repo περιέχει έναν επινοημένο άνθρωπο, τον Άρη, ώστε όλο το σύστημα να τρέχει χωρίς πραγματικά δεδομένα και χωρίς κλειδιά.

## Γρήγορη εκκίνηση

Χρειάζεσαι μόνο [Git](https://git-scm.com/) και [Docker](https://www.docker.com/products/docker-desktop/). Python και Node τρέχουν μέσα στα containers.

```bash
git clone https://github.com/Dodonaios/Ditto.git
```

```bash
cd Ditto
```

```bash
docker compose up --build
```

Άνοιξε το <http://localhost:5173>. Δεν χρειάζεται `.env` ούτε κλειδί. Το πρώτο build παίρνει μερικά λεπτά, γιατί κατεβάζει το μοντέλο της μνήμης (220 MB).

Για να μιλήσεις στο twin, βάλε ένα κλειδί LLM σε αρχείο `.env` και ξανασήκωσε το project. Υποστηρίζονται η OpenAI και η Anthropic:

```
LLM_PROVIDER=openai
LLM_MODEL=gpt-6-luna
LLM_API_KEY=<το κλειδί σου>
```

Για την Anthropic: `LLM_PROVIDER=anthropic` και π.χ. `LLM_MODEL=claude-opus-5-5`.

Το έτοιμο Persona Model του Άρη δεν είναι ακόμα στο repo (βλ. «Κατάσταση»). Μέχρι να μπει, παράγαγέ το μία φορά με το κλειδί σου, αφού έχει τρέξει το `up`:

```bash
docker compose run --rm demo-analyze run
```

## Τι θα δεις

Η σελίδα ακολουθεί τη διαδρομή από τα ωμά δεδομένα έως τις απαντήσεις, σε τέσσερα βήματα.

| Βήμα | Τι δείχνει | Θέλει κλειδί LLM; |
|---|---|---|
| 1 Δεδομένα | Τι μπήκε από κάθε πηγή, τι απορρίφθηκε επειδή κάποιος δεν είχε συναινέσει, και τι κρατήθηκε στην άκρη για την αξιολόγηση | Όχι |
| 2 Persona Model | Τι έμαθε το σύστημα για τον άνθρωπο: γνώση, ύφος ανά συνομιλητή, προτιμήσεις, μοτίβα αποφάσεων. Κάθε γραμμή ανοίγει και δείχνει τα μηνύματα που τη στηρίζουν | Για να παραχθεί |
| 3 Twin | Chat με το αντίγραφο και λειτουργία «απόφαση». Δίπλα, το πλαίσιο «Γιατί απάντησε έτσι» | Ναι |
| 4 Αξιολόγηση | Πόσο μοιάζουν οι απαντήσεις του twin με όσα έγραψε πραγματικά ο άνθρωπος, απέναντι σε ένα baseline | Για να τρέξει |

## Βασικά χαρακτηριστικά

- **Τέσσερις πηγές.** WhatsApp (Android και iPhone), emails (`.mbox` από Google Takeout), έγγραφα (`.docx`, `.pdf`, `.txt`, `.md`) και σημειώσεις, σε ένα κοινό σχήμα.
- **Συναίνεση πριν από οτιδήποτε άλλο.** Μια συζήτηση μπαίνει μόνο αν έχουν συναινέσει όλοι όσοι γράφουν σε αυτήν. Ό,τι απορρίπτεται δεν γράφεται πουθενά.
- **Persona Model που επιθεωρείται.** Κάθε ισχυρισμός παραπέμπει σε πραγματικά μηνύματα. Ό,τι δεν έχει απόδειξη πετιέται.
- **Ύφος ανά συνομιλητή.** Ο ίδιος άνθρωπος γράφει greeklish σε φίλους, ελληνικά στη μητέρα του και προσεγμένα στα emails. Το twin κάνει το ίδιο.
- **Ριπές μηνυμάτων.** Το twin στέλνει τρία σύντομα μηνύματα αντί για ένα μεγάλο, όταν έτσι γράφει ο άνθρωπος.
- **Απαντά και αποφασίζει.** Στη λειτουργία «απόφαση» παίρνει θέση σε ένα δίλημμα, με τα μοτίβα αποφάσεων του ανθρώπου.
- **Εξηγεί γιατί.** Κάθε απάντηση δείχνει ποια στοιχεία του Persona Model εφαρμόστηκαν και ποιες αναμνήσεις ανακλήθηκαν. Μέσα στη συζήτηση το twin δεν παραπέμπει ποτέ σε πηγές.
- **Μνήμη που καταλαβαίνει greeklish.** Η αναζήτηση ταιριάζει το «τηλέφωνα» με το «thlefwna».
- **Δύο μηχανές.** Ένα μεγάλο LLM πάνω στο Persona Model και στη μνήμη, και το ελληνικό Llama-Krikri-8B με LoRA εκπαιδευμένο στους διαλόγους του ανθρώπου.
- **Μετρήσιμη πιστότητα.** Replay test σε απαντήσεις που το σύστημα δεν είδε ποτέ, με baseline και τυφλό κριτή.

## Αρχιτεκτονική

Κάθε κομμάτι είναι ξεχωριστό container. Το `docker compose up` σηκώνει το web και το twin API, αφού περάσει το συνθετικό παράδειγμα από την pipeline.

```mermaid
flowchart LR
  A[Exports<br/>chats, emails,<br/>έγγραφα, σημειώσεις] --> B[ingest<br/>connectors +<br/>φίλτρο συναίνεσης]
  L[(Λίστα<br/>συναίνεσης)] --> B
  B --> C[(Κοινό σχήμα)]
  C --> S{split<br/>μία φορά}
  S --> T[(train μέρος)]
  S --> X[(held-out)]
  T --> D[analyze<br/>LLM]
  D --> E[Persona Model<br/>με αποδείξεις]
  T --> M[(Μνήμη<br/>υβριδική αναζήτηση)]
  T --> F[dataset<br/>διάλογοι]
  F --> G[train<br/>LoRA στο Krikri]
  E --> H[twin API]
  M --> H
  G -.->|δεύτερη μηχανή| H
  H --> W[web<br/>chat + «γιατί»]
  X --> K[eval<br/>replay, baseline,<br/>τυφλός κριτής]
  H --> K
```

| Service | Τι κάνει |
|---|---|
| `ingest` | Διαβάζει τα exports, εφαρμόζει το φίλτρο συναίνεσης, γράφει το κοινό σχήμα |
| `dataset` | Ορίζει το split και φτιάχνει το dataset διαλόγων για το LoRA |
| `analyze` | Βγάζει το Persona Model με LLM, μόνο από το train μέρος |
| `train` | Εκπαιδεύει το LoRA και σερβίρει το Krikri (μόνο σε μηχάνημα με GPU) |
| `twin` | Το twin API: μνήμη, μηχανές, «γιατί» |
| `eval` | Το replay test. Το μόνο βήμα που διαβάζει το held-out μέρος |
| `web` | Η διεπαφή, σε React |

Κοινός κώδικας: το `shared/schema` (σχήμα δεδομένων, split, Persona Model, πρωτόκολλο για τις ριπές) και το `shared/llm` (σύνδεση με LLM, ανεξάρτητη από πάροχο).

**Οι δύο μηχανές του twin**

- **LLM:** ένα μεγάλο μοντέλο μέσω API, της OpenAI ή της Anthropic. Παίρνει στο prompt το Persona Model και τις σχετικές αναμνήσεις. Τρέχει παντού με ένα κλειδί.
- **LoRA:** το Llama-Krikri-8B-Instruct του ΙΕΛ, με LoRA εκπαιδευμένο στους διαλόγους. Εδώ το ύφος είναι στα βάρη του μοντέλου, και το prompt λέει μόνο το όνομα και τον συνομιλητή. Θέλει μηχάνημα με GPU.

## Προσέγγιση και σκεπτικό

**Πώς μαθαίνει**

1. Τα exports γίνονται συζητήσεις και μηνύματα σε κοινό σχήμα. Κάθε άνθρωπος έχει το ίδιο αναγνωριστικό σε όλες τις πηγές.
2. Το τελευταίο 10% κάθε διαλόγου κρατιέται στην άκρη, μία φορά. Κανένα επόμενο βήμα δεν το βλέπει, εκτός από την αξιολόγηση.
3. Ένα LLM διαβάζει το υπόλοιπο και γράφει το Persona Model. Κάθε στοιχείο πρέπει να παραπέμπει σε μηνύματα που υπάρχουν, αλλιώς απορρίπτεται. Έτσι το twin δεν μαθαίνει στερεότυπα ως αλήθεια.
4. Τα ίδια μηνύματα γίνονται μνήμη: μικρά κομμάτια συζήτησης που ανακαλούνται με υβριδική αναζήτηση, ένα πολύγλωσσο μοντέλο για το νόημα μαζί με φωνητική αντιστοίχιση λέξεων για τα greeklish.
5. Οι διάλογοι γίνονται και δεδομένα εκπαίδευσης για το LoRA, με τις ριπές μηνυμάτων διατηρημένες.

**Πώς μετράμε την πιστότητα**

Για κάθε απάντηση του ανθρώπου που κρατήθηκε στην άκρη, κάθε μηχανή παίρνει τη συζήτηση μέχρι εκείνο το σημείο και απαντά. Συγκρίνουμε με αυτό που έγραψε πραγματικά:

- **Μετρήσεις μορφής, χωρίς LLM:** ίδια γραφή (ελληνικά ή greeklish), πλήθος μηνυμάτων, μήκος, κεφαλαία και στίξη, κοινές λέξεις.
- **Τυφλός κριτής:** ένα LLM βλέπει την πραγματική απάντηση και δύο υποψήφιες, χωρίς να ξέρει ποια μηχανή έγραψε ποια, και βαθμολογεί νόημα και ύφος.
- **Baseline:** το ίδιο LLM που ξέρει μόνο το όνομα του ανθρώπου. Η διαφορά του από το twin είναι ό,τι έμαθε το σύστημα από το footprint.

**Πώς προστατεύουμε την ιδιωτικότητα**

- Τα πραγματικά δεδομένα ζουν εκτός repo, σε φάκελο που ορίζει το `DATA_DIR`. Το `.gitignore`, ένα script και το CI εμποδίζουν δεδομένα, μοντέλα και κλειδιά να μπουν στο git.
- Κάθε παράδειγμα έχει λίστα συναίνεσης. Όποιος λείπει από τη λίστα δεν έχει συναινέσει, και κάθε συζήτηση όπου γράφει απορρίπτεται ολόκληρη.
- Κάθε container βλέπει μόνο τους φακέλους που χρειάζεται. Τα ωμά δεδομένα είναι παντού μόνο για ανάγνωση.
- Τα βήματα της pipeline τυπώνουν μόνο μετρήσεις, ποτέ ονόματα ή κείμενο.
- Στα αιτήματα προς την OpenAI ζητάμε να μην αποθηκευτεί η συνομιλία στους servers της (`store=false`).
- Την pipeline σε πραγματικά δεδομένα την ξεκινά πάντα άνθρωπος.
- Το twin λέει ότι είναι AI αντίγραφο όταν το ρωτήσουν ειλικρινά, και η σελίδα το γράφει πάντα, μαζί με την ημερομηνία του στιγμιότυπου.

## Κατάσταση

Τι έχει ελεγχθεί και τι όχι, μέχρι τις 16/11/2026:

- **Ελεγμένα:** το `docker compose up --build` σε καθαρό clone (και στο CI, σε Linux), το ingest και το split στο συνθετικό παράδειγμα, η μνήμη, και 107 αυτόματα tests.
- **Όχι ακόμα με πραγματικό LLM:** η ανάλυση, το chat και το replay test έχουν τρέξει μόνο με ψεύτικο LLM στα tests. Γι' αυτό το repo δεν περιέχει ακόμα το Persona Model και τα αποτελέσματα αξιολόγησης του Άρη.
- **Όχι ακόμα σε GPU:** το training του LoRA και ο model server δεν έχουν τρέξει σε πραγματική κάρτα.
- **Όχι ακόμα σε πραγματικά exports:** οι connectors έχουν δοκιμαστεί μόνο σε δικά μας δείγματα.

## Με δικά σου δεδομένα

1. Φτιάξε έναν φάκελο δεδομένων **εκτός repo**, π.χ. `D:/DittoData`. Όχι μέσα σε OneDrive, Dropbox ή άλλο φάκελο που συγχρονίζεται, και ιδανικά σε κρυπτογραφημένο δίσκο.

2. Αντίγραψε το `.env.example` σε `.env` και γράψε στο `DATA_DIR` τη διαδρομή του φακέλου.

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

4. Γράψε τη λίστα συναίνεσης στο `<DATA_DIR>/<SUBJECT_ID>/consent/people.json`. Το [`demo/persona/consent/people.json`](./demo/persona/consent/people.json) είναι υπόδειγμα.

5. Τρέξε τα βήματα με τη σειρά. Η ανάλυση και η αξιολόγηση θέλουν κλειδί LLM και κοστίζουν.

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
   docker compose up --build
   ```

Όσο το `.env` σου έχει `DATA_DIR`, η σελίδα δείχνει τα δικά σου δεδομένα. Για να δεις ξανά το συνθετικό παράδειγμα:

```bash
docker compose --env-file .env.example up --build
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
| Replay test με baseline (θέλει κλειδί LLM, κοστίζει) | `docker compose run --rm eval replay` |
| Dataset διαλόγων για το LoRA | `docker compose run --rm dataset build` |
| Training του LoRA v0 (μόνο σε μηχάνημα με GPU NVIDIA) | `docker compose --profile lora run --rm train-lora` |
| Model server για το LoRA (στο ίδιο μηχάνημα) | `docker compose --profile lora up lora-server` |
| Έλεγχος ότι ένα βήμα βλέπει τους φακέλους του | `docker compose run --rm ingest check` (το ίδιο για `dataset`, `analyze`, `train`) |
| Δομή των exports σου, χωρίς το περιεχόμενό τους | `python scripts/inspect_export_structure.py <DATA_DIR>/<SUBJECT_ID>/raw` |
| Έλεγχος ότι δεν μπήκαν δεδομένα ή κλειδιά στο git | `python scripts/check_forbidden_files.py` |

Το replay test δέχεται `--limit 20` για λιγότερες περιπτώσεις και `--no-judge` για να τρέξει χωρίς τον κριτή.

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
| 1. Σήκωσε το project. Χωρίς `.env` δουλεύει με το συνθετικό παράδειγμα. | `docker compose up --build -d` |
| 2. Φτιάξε το dataset. Για το συνθετικό παράδειγμα γράφει `examples=132`. | `docker compose run --rm dataset build` |
| 3. Εκπαίδευσε το LoRA. Την πρώτη φορά κατεβαίνει το Krikri (περίπου 16 GB). Στο τέλος τυπώνει `train_loss`. | `docker compose --profile lora run --rm train-lora` |
| 4. Σήκωσε τον model server. Το `http://localhost:8001/health` πρέπει να δείχνει `"lora": true`. | `docker compose --profile lora up -d lora-server` |
| 5. Γράψε στο `.env` `TWIN_MODEL_ENDPOINT=http://lora-server:8001/v1` και ξανασήκωσε το twin. | `docker compose up -d` |

Το αποτέλεσμα του training γράφεται στο `<DATA_DIR>/<SUBJECT_ID>/models/lora_v0/`. Το chat αποκτά διακόπτη LLM / LoRA, και το replay test μετράει και τη μηχανή LoRA.

Αν το twin τρέχει σε άλλο μηχάνημα, γράψε εκεί `TWIN_MODEL_ENDPOINT=http://<διεύθυνση του μηχανήματος με την GPU>:8001/v1`. Ο server δεν έχει κωδικό: άνοιξέ τον μόνο σε τοπικό ή ιδιωτικό δίκτυο.

**Μην τρέξεις `docker compose --profile lora up` χωρίς όνομα service.** Σηκώνει μαζί το training και τον server, και δεν χωράνε και τα δύο στην κάρτα.

Αν κάτι πάει στραβά:
- **`CUDA out of memory`:** κλείσε ό,τι άλλο χρησιμοποιεί την κάρτα. Γράψε `TRAIN_MAX_LENGTH=512` στο `.env`.
- **Σταματάει με `exit code 137`:** τελείωσε η RAM του WSL. Φτιάξε το `%UserProfile%\.wslconfig` με `[wsl2]` και `memory=24GB`, τρέξε `wsl --shutdown`, και ξανάνοιξε το Docker Desktop.
- **`no configuration file provided`:** το PowerShell δεν είναι μέσα στον φάκελο του repo.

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
  ├── analysis/     # το Persona Model: mind_snapshot.json, behavior_architecture.md
  ├── memory/       # το ευρετήριο της μνήμης του twin
  ├── eval/         # τα αποτελέσματα του replay test
  ├── datasets/     # τα δεδομένα εκπαίδευσης
  └── models/       # το LoRA
  ```

- Μπαίνουν μόνο συζητήσεις όπου **όλοι** όσοι γράφουν είναι στη λίστα συναίνεσης.
- Τα κλειδιά API μπαίνουν μόνο στο `.env`.
- Την pipeline σε πραγματικά δεδομένα την τρέχει πάντα άνθρωπος. Τα logs γράφουν μόνο μετρήσεις και ids.
- Στο repo ζει μόνο το συνθετικό παράδειγμα, στο [`demo/`](./demo/), και μικρά ψεύτικα δείγματα στο [`tests/fixtures/`](./tests/fixtures/).

## Για όσους γράφουν κώδικα

Το σχέδιο, οι αποφάσεις και η πρόοδος είναι στο [PLAN.md](./PLAN.md). Οι κανόνες για το Claude Code είναι στο [CLAUDE.md](./CLAUDE.md).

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
- Κανείς δεν κάνει push κατευθείαν στο `main`. Ενεργοποίησε μία φορά το hook που το μπλοκάρει:

  ```bash
  git config core.hooksPath .githooks
  ```

- Σε κάθε PR τρέχει το CI: έλεγχος για δεδομένα και κλειδιά, lint, tests, build του web και `docker compose up` σε καθαρό clone.

**Tests χωρίς Docker**

Με Python 3.12 ή νεότερη:

```bash
pip install -r requirements-dev.txt -e shared/schema -e shared/llm -e services/ingest -e services/dataset -e services/analyze -e services/train -e services/twin -e eval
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

- Στο `.env` γράψε το `DATA_DIR` με `/`, π.χ. `D:/DittoData`.
- Το repo κρατάει όλα τα αρχεία με LF (βλ. `.gitattributes`). Μην αλλάζεις τα line endings σε CRLF.
