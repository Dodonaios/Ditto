// The first screen: every twin is a profile, a card of its own. The synthetic persona comes
// first; then the person's own twins, and a card to make a new one.
import { useState } from "react";

import { type ProfileCard, maskStyle, profileName } from "./api";
import { Ditto } from "./Ditto";
import { ColumnsIcon, PlusIcon } from "./Icons";

const percent = (value: number) => `${Math.round(value * 100)}%`;

function Bar({ value, tone = "violet" }: { value: number; tone?: "violet" | "sand" }) {
  return (
    <div className="mini-bar">
      <i className={tone} style={{ width: percent(Math.max(0, Math.min(1, value))) }} />
    </div>
  );
}

function Card({
  card,
  active,
  canForget,
  onOpen,
  onForget,
}: {
  card: ProfileCard;
  active: boolean;
  canForget: boolean;
  onOpen: (at?: "twin" | "persona") => void;
  onForget: () => void;
}) {
  const demo = card.kind === "demo";
  const steps = Object.values(card.progress).filter(Boolean).length;
  const ready = card.progress.persona;
  return (
    <article className={`profile-card ${demo ? "demo" : ""} ${active ? "active" : ""}`}>
      <div className="profile-head">
        {card.portrait ? (
          <img className="portrait" src={card.portrait} alt="" style={maskStyle(card.mask)} />
        ) : (
          <div className="profile-ditto">
            <Ditto size={52} mood="idle" />
          </div>
        )}
        <div>
          <div className="profile-name">
            {profileName(card)} <span className="mark">〃</span>
          </div>
          <span className={`tag ${demo ? "warn" : ready ? "accent" : ""}`}>
            {demo ? "παράδειγμα" : ready ? "έτοιμο" : "χτίζεται"}
          </span>
          {active && <span className="tag open">ανοιχτό</span>}
        </div>
      </div>

      {card.progress.built ? (
        <>
          <div className="profile-figures">
            <div>
              <div className="figure-value">{card.messages}</div>
              <div className="figure-name">μηνύματα</div>
            </div>
            <div>
              <div className="figure-value">{card.findings ?? "—"}</div>
              <div className="figure-name">ευρήματα</div>
            </div>
            <div>
              <div className="figure-value">{card.sources}</div>
              <div className="figure-name">πηγές</div>
            </div>
          </div>
          {card.style && (
            <div className="profile-style">
              <span>greeklish</span>
              <Bar value={card.style.greeklish} />
              <span className="value">{percent(card.style.greeklish)}</span>
              <span>ριπές</span>
              <Bar value={(card.style.burst - 1) / 2} tone="sand" />
              <span className="value">{card.style.burst.toFixed(1)}</span>
            </div>
          )}
        </>
      ) : (
        <div className="profile-progress">
          <p className="hint">Περιμένει τα δεδομένα για να πάρει μορφή.</p>
          <span>βήμα {Math.min(steps + 1, 4)} από 4</span>
          <Bar value={steps / 4} />
        </div>
      )}

      <div className="profile-actions">
        {ready && (
          <button className="send" onClick={() => onOpen("twin")}>
            Μίλα
          </button>
        )}
        <button
          className={ready ? "ghost" : "send"}
          onClick={() => onOpen(ready ? "persona" : undefined)}
          title={ready ? "Το Persona Model: τι έμαθε για τον άνθρωπο" : "Συνέχισε το χτίσιμο"}
        >
          {ready ? "Τι έμαθε" : "Συνέχισε"}
        </button>
        {canForget && (
          <button className="link danger" onClick={onForget} title="Σβήνει τα δεδομένα αυτού του twin">
            Διαγραφή
          </button>
        )}
      </div>
    </article>
  );
}

// "+ New twin": a name, and the page opens it at step 0.
function NewCard({
  open,
  setOpen,
  onCreate,
}: {
  open: boolean;
  setOpen: (open: boolean) => void;
  onCreate: (label: string) => void;
}) {
  const [label, setLabel] = useState("");
  if (!open) {
    return (
      <button className="profile-card new" onClick={() => setOpen(true)}>
        <span className="new-plus">
          <PlusIcon />
        </span>
        <span className="profile-name">Νέο twin</span>
        <span className="hint" style={{ margin: 0 }}>
          Ρίξε exports και φτιάξε ένα ακόμα προφίλ
        </span>
      </button>
    );
  }
  return (
    <form
      className="profile-card new"
      onSubmit={(event) => {
        event.preventDefault();
        onCreate(label);
      }}
    >
      <span className="profile-name">Νέο twin</span>
      <input
        autoFocus
        value={label}
        maxLength={60}
        placeholder="Πώς να το λέμε; π.χ. «Εγώ»"
        onChange={(event) => setLabel(event.target.value)}
        aria-label="Όνομα του νέου twin"
      />
      <div className="profile-actions">
        <button className="send" type="submit">
          Φτιάξ' το
        </button>
        <button className="ghost" type="button" onClick={() => setOpen(false)}>
          Άκυρο
        </button>
      </div>
    </form>
  );
}

export function Profiles({
  cards,
  active,
  canForget,
  onOpen,
  onCreate,
  onForget,
  onCompare,
}: {
  cards: ProfileCard[];
  active: string;
  canForget: boolean;
  onOpen: (id: string, at?: "twin" | "persona") => void;
  onCreate: (label: string) => void;
  onForget: (card: ProfileCard) => void;
  onCompare: () => void;
}) {
  const comparable = cards.filter((card) => card.progress.persona).length;
  const [creating, setCreating] = useState(false);
  const example = cards.find((card) => card.kind === "demo" && card.progress.persona);
  return (
    <section>
      <h2>Τα twins σου</h2>
      <div className="card start">
        <div>
          <div className="start-title">Από πού να ξεκινήσεις</div>
          <p className="hint" style={{ margin: 0 }}>
            Μίλα με τον Άρη, ένα συνθετικό παράδειγμα, για να δεις πώς απαντά ένα twin. Ή φτιάξε το δικό σου από τα
            exports σου: WhatsApp, Gmail, Instagram, έγγραφα. Όλα μένουν σε αυτόν τον υπολογιστή.
          </p>
        </div>
        <div className="start-actions">
          {example && (
            <button className="send" onClick={() => onOpen(example.id, "twin")}>
              Μίλα με το παράδειγμα
            </button>
          )}
          <button className="ghost" onClick={() => setCreating(true)}>
            Νέο twin
          </button>
        </div>
      </div>
      <div className="profile-grid">
        {cards.map((card) => (
          <Card
            key={card.id}
            card={card}
            active={card.id === active}
            canForget={canForget && card.kind === "own" && card.progress.data}
            onOpen={(at) => onOpen(card.id, at)}
            onForget={() => onForget(card)}
          />
        ))}
        <NewCard open={creating} setOpen={setCreating} onCreate={onCreate} />
      </div>
      {comparable > 0 && (
        <div className="card compare-teaser">
          <ColumnsIcon />
          <div>
            <div>Σύγκριση</div>
            <div className="hint" style={{ margin: 0 }}>
              Το ίδιο δίλημμα σε ένα twin και στο baseline, ή σε δύο twins, δίπλα-δίπλα.
            </div>
          </div>
          <button className="ghost" onClick={onCompare}>
            Άνοιγμα
          </button>
        </div>
      )}
    </section>
  );
}
