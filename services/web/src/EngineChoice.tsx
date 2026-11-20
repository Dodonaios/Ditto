import { useEffect, useRef, useState } from "react";

// Which engine a twin is built for: the LLM alone, or LoRA + LLM. The second needs an NVIDIA
// card to train on, so choosing it first shows everything it takes, and then the commands for
// this very twin. The build itself is the same: it always makes the dialogs the LoRA learns
// from. Only the training runs apart, on the machine with the card, from the command line.
type Engine = "llm" | "lora";

const KEY = (profile: string) => `ditto.engine.${profile}`;
function savedEngine(profile: string): Engine {
  try {
    return window.localStorage.getItem(KEY(profile)) === "lora" ? "lora" : "llm";
  } catch {
    return "llm";
  }
}

type Props = { profile: string; mode: "demo" | "own" | "example"; storage: "volume" | "folder" };

// The LoRA learns from files in a folder of this computer: a twin kept inside Docker's own
// volume has none the training container can see.
const trainable = ({ mode, storage }: Props) => mode === "demo" || storage === "folder";

function Command({ text }: { text: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="command">
      <code>{text}</code>
      <button
        type="button"
        className="ghost"
        onClick={() => {
          void navigator.clipboard?.writeText(text).then(() => {
            setCopied(true);
            window.setTimeout(() => setCopied(false), 1500);
          });
        }}
      >
        {copied ? "✓" : "Αντιγραφή"}
      </button>
    </div>
  );
}

function TrainingSteps(props: Props) {
  if (!trainable(props)) {
    return (
      <p className="notice">
        Αυτό το twin κρατά τα δεδομένα του μέσα στο Docker, όπου το training δεν τα βλέπει. Για LoRA, όρισε έναν φάκελο
        δεδομένων (<code>DATA_DIR</code> στο <code>.env</code>, δες τον οδηγό), ξανασήκωσε το project και χτίσε εκεί το
        twin.
      </p>
    );
  }
  const subject = props.mode === "demo" ? null : props.profile;
  return (
    <ol className="training-steps">
      <li>
        Πάτα «Χτίσε» και τρέξε την ανάλυση, όπως πάντα. Το χτίσιμο φτιάχνει και τους διαλόγους από τους οποίους μαθαίνει
        το LoRA.
      </li>
      <li>
        Στο μηχάνημα με την κάρτα, μέσα στον φάκελο του project, σε PowerShell:
        {subject && <Command text={`$env:SUBJECT_ID="${subject}"`} />}
        <Command text="docker compose --profile lora run --rm train-lora" />
        Την πρώτη φορά κατεβαίνει το Krikri (περίπου 16 GB). Στο τέλος γράφει <code>train_loss</code>.
      </li>
      <li>
        Σήκωσε τον model server (στο ίδιο PowerShell):
        <Command text="docker compose --profile lora up -d lora-server" />
        Το <code>http://localhost:8001/health</code> πρέπει να δείχνει <code>"lora": true</code>.
      </li>
      <li>
        Γράψε στο <code>.env</code> <code>TWIN_MODEL_ENDPOINT=http://lora-server:8001/v1</code>
        {subject && (
          <>
            {" "}
            και <code>TWIN_MODEL_PROFILE={subject}</code> (για να απαντά με αυτό μόνο αυτό το twin)
          </>
        )}{" "}
        και ξανασήκωσε το project:
        <Command text="docker compose up -d" />
        Το chat αποκτά διακόπτη LLM / LoRA / LoRA + LLM.
      </li>
    </ol>
  );
}

function LoraNeeds(props: Props & { onAccept: () => void; onCancel: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const shown = dialog.current;
    shown?.showModal();
    return () => shown?.close();
  }, []);
  return (
    <dialog
      ref={dialog}
      className="modal"
      aria-labelledby="lora-needs-title"
      onCancel={(event) => {
        event.preventDefault();
        props.onCancel();
      }}
    >
      <h3 id="lora-needs-title">LoRA + LLM: τι χρειάζεται</h3>
      <p className="hint">
        Το LoRA μαθαίνει τη φωνή του ανθρώπου μέσα στα βάρη ενός ελληνικού μοντέλου, του Llama-Krikri-8B, από τους
        διαλόγους του. Στο chat γράφει τρεις προτάσεις, και το LLM, με το Persona Model και τη μνήμη, διαλέγει αυτή που
        θα έστελνε ο άνθρωπος. Οι λέξεις είναι πάντα του LoRA.
      </p>
      <ul className="needs">
        <li>
          <b>Κάρτα γραφικών NVIDIA με 8 GB μνήμη ή περισσότερη</b>, π.χ. RTX 3060 Ti. Κάρτες AMD ή Intel και Mac δεν
          υποστηρίζονται.
        </li>
        <li>
          <b>16 GB RAM ή περισσότερα.</b> Στα Windows, αν σταματήσει με <code>exit code 137</code>, δώσε περισσότερη
          μνήμη στο WSL (<code>memory=24GB</code> στο <code>.wslconfig</code>).
        </li>
        <li>
          <b>Περίπου 40 GB ελεύθερος δίσκος:</b> τα images της GPU και το Krikri (περίπου 16 GB, κατεβαίνει μία φορά).
        </li>
        <li>
          <b>Λογισμικό:</b> ο τελευταίος driver της NVIDIA, <code>wsl --update</code> και Docker Desktop με το WSL 2. Σε
          Linux, το NVIDIA Container Toolkit. Έλεγχος ότι το Docker βλέπει την κάρτα (πρέπει να γράψει το όνομά της):
          <Command text="docker run --rm -it --gpus=all nvcr.io/nvidia/k8s/cuda-sample:nbody nbody -gpu -benchmark" />
        </li>
        <li>
          <b>Κλειδί LLM στο .env</b>, όπως και χωρίς LoRA: για την ανάλυση και για τη διαλογή.
        </li>
        <li>
          <b>Τα δεδομένα σε φάκελο</b> (<code>DATA_DIR</code>): το training διαβάζει τους διαλόγους από εκεί.
          {!trainable(props) && " Αυτό το twin είναι μέσα στο Docker: δες παρακάτω."}
        </li>
        <li>
          <b>Ένα LoRA τη φορά:</b> ο model server σερβίρει το twin για το οποίο εκπαιδεύτηκε. Για άλλο twin, ξανατρέχεις
          το training και τον server.
        </li>
        <li>
          <b>Χρόνος:</b> το LoRA του Άρη (132 διάλογοι, 3 εποχές) εκπαιδεύτηκε σε RTX 3060 Ti 8 GB. Με περισσότερους
          διαλόγους παίρνει περισσότερο. Σε μεγάλα twins δεν έχει μετρηθεί ακόμα.
        </li>
      </ul>
      <div className="why-label">Τα βήματα, για αυτό το twin</div>
      <TrainingSteps {...props} />
      <div className="run-actions">
        <button type="button" className="send" autoFocus onClick={props.onAccept}>
          Με LoRA + LLM
        </button>
        <button type="button" className="ghost" onClick={props.onCancel}>
          Άκυρο, μόνο LLM
        </button>
      </div>
    </dialog>
  );
}

export function EngineChoice(props: Props) {
  const [engine, setEngine] = useState<Engine>(() => savedEngine(props.profile));
  const [asking, setAsking] = useState(false);
  useEffect(() => setEngine(savedEngine(props.profile)), [props.profile]);

  const choose = (next: Engine) => {
    setEngine(next);
    setAsking(false);
    try {
      window.localStorage.setItem(KEY(props.profile), next);
    } catch {
      // Not kept: this browser stores nothing for the page.
    }
  };

  return (
    <div className="engine-choice">
      <div className="why-label">Μηχανή του twin</div>
      <div className="mode">
        <button type="button" className={engine === "llm" ? "active" : ""} onClick={() => choose("llm")}>
          LLM
        </button>
        <button type="button" className={engine === "lora" ? "active" : ""} onClick={() => setAsking(true)}>
          LoRA + LLM
        </button>
      </div>
      <p className="hint">
        {engine === "llm"
          ? "Ένα μεγάλο LLM μέσω API, με το Persona Model και τη μνήμη. Αρκεί ένα κλειδί."
          : "Το LoRA γράφει με τη φωνή του ανθρώπου και το LLM διαλέγει. Θέλει κάρτα NVIDIA για το training."}{" "}
        {engine === "lora" && (
          <button type="button" className="link" onClick={() => setAsking(true)}>
            Τι χρειάζεται;
          </button>
        )}
      </p>
      {engine === "lora" && <TrainingSteps {...props} />}
      {asking && <LoraNeeds {...props} onAccept={() => choose("lora")} onCancel={() => setAsking(false)} />}
    </div>
  );
}
