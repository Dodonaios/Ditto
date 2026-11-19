import { useCallback, useEffect, useRef, useState } from "react";

import { getJson, postJson } from "./api";

// Another photo for the twin's face: the portraits of the person the face step kept from what
// was uploaded (other faces in them blacked out), the best first. The one chosen becomes both
// the profile photo and the 3D face, and stays when the twin is built again.
type Choices = {
  choices: { number: number; chosen: boolean; version: number }[];
  can_search: boolean;
  running: boolean;
};

// Everything that shows the face listens for this, and loads it again.
export const FACE_CHANGED = "ditto:face-changed";

const sleep = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms));

export function PhotoChoice({ onClose }: { onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [found, setFound] = useState<Choices | null>(null);
  const [busy, setBusy] = useState<"search" | number | null>(null);
  const [problem, setProblem] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setFound(await getJson<Choices>("/api/build/face/choices"));
    } catch {
      setProblem("Δεν απαντά ο builder.");
    }
  }, []);

  useEffect(() => {
    const shown = dialog.current;
    shown?.showModal();
    void load();
    return () => shown?.close();
  }, [load]);

  async function choose(number: number) {
    setBusy(number);
    setProblem(null);
    try {
      setFound(await postJson<Choices>("/api/build/face/choose", { number }));
      window.dispatchEvent(new Event(FACE_CHANGED));
      onClose();
    } catch (error) {
      setProblem(
        error instanceof Error && error.message === "409"
          ? "Τρέχει ένα χτίσιμο: διάλεξε όταν τελειώσει."
          : "Δεν άλλαξε η φωτογραφία.",
      );
    } finally {
      setBusy(null);
    }
  }

  // For a twin built before the photos were kept: the face step alone, and wait for it.
  async function search() {
    setBusy("search");
    setProblem(null);
    try {
      const response = await fetch("/api/build/face/run", { method: "POST" });
      if (!response.ok) throw new Error(String(response.status));
      for (;;) {
        await sleep(1000);
        const status = await getJson<{ running: boolean }>("/api/build/status");
        if (!status.running) break;
      }
      await load();
      window.dispatchEvent(new Event(FACE_CHANGED));
    } catch (error) {
      setProblem(
        error instanceof Error && error.message === "409"
          ? "Τρέχει ήδη ένα χτίσιμο, ή δεν υπάρχουν φωτογραφίες."
          : "Δεν βρέθηκαν φωτογραφίες.",
      );
    } finally {
      setBusy(null);
    }
  }

  return (
    <dialog
      ref={dialog}
      className="modal photo-choice"
      aria-labelledby="photo-choice-title"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      onClick={(event) => event.stopPropagation()}
    >
      <h3 id="photo-choice-title">Φωτογραφία του twin</h3>
      <p className="hint">
        Οι φωτογραφίες όπου βρέθηκε ο ίδιος, από όσα ανέβηκαν, η καλύτερη πρώτη. Τα άλλα πρόσωπα σε αυτές είναι
        μαυρισμένα. Αυτή που διαλέγεις γίνεται και η φωτογραφία προφίλ και το 3D πρόσωπο.
      </p>
      {found === null ? (
        <p className="hint">Φόρτωση…</p>
      ) : found.choices.length > 0 ? (
        <div className="photo-grid">
          {found.choices.map((choice) => (
            <button
              key={choice.number}
              type="button"
              className={`photo-option ${choice.chosen ? "chosen" : ""}`}
              aria-pressed={choice.chosen}
              aria-label={
                choice.chosen ? `Φωτογραφία ${choice.number + 1}, η τωρινή` : `Φωτογραφία ${choice.number + 1}`
              }
              disabled={busy !== null || choice.chosen}
              onClick={() => void choose(choice.number)}
            >
              <img src={`/api/build/face/choices/${choice.number}.jpg?v=${choice.version}`} alt="" />
              {choice.chosen && <span className="photo-tag">τωρινή</span>}
              {busy === choice.number && <span className="photo-tag">…</span>}
            </button>
          ))}
        </div>
      ) : (
        <div className="photo-empty">
          <p className="hint">
            Αυτό το twin χτίστηκε πριν κρατιούνται φωτογραφίες για επιλογή. Το βήμα «Πρόσωπο» μπορεί να τις βρει τώρα,
            από όσα έχουν ανέβει (δωρεάν, σε αυτόν τον υπολογιστή, μπορεί να πάρει λίγα λεπτά).
          </p>
          <button
            type="button"
            className="send"
            disabled={!found.can_search || found.running || busy !== null}
            onClick={() => void search()}
          >
            {busy === "search" ? "Ψάχνει…" : "Βρες φωτογραφίες"}
          </button>
        </div>
      )}
      {problem && <p className="notice">{problem}</p>}
      <div className="run-actions">
        <button type="button" className="ghost" onClick={onClose}>
          Κλείσιμο
        </button>
      </div>
    </dialog>
  );
}
