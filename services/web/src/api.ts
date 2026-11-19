// The shapes the twin API returns. The browser only talks to /api/*.

export type DataSource = "own" | "demo";

export type Footprint =
  | { available: false; data_source: DataSource; profile: string | null }
  | {
      available: true;
      data_source: DataSource;
      profile: string | null;
      subject: string | null;
      sources: Record<string, Record<string, number | string>>;
      split: { defined: boolean; train: number; held_out: number };
    };

export type Excerpt = {
  id: string;
  source: string;
  title: string | null;
  author: string | null;
  is_subject: boolean;
  timestamp: string;
  text: string;
};

export type PersonaItem = {
  // Each section uses some of these; the rest stay undefined.
  topic?: string;
  statement?: string;
  audience?: string;
  summary?: string;
  markers?: string[];
  pattern?: string;
  when?: string;
  evidence: Excerpt[];
};

export type SectionKey = "knowledge" | "style" | "preferences" | "decision_patterns";

// The psychometric profile: a short Big Five and a few situations, each with its evidence.
// For people to read; the twin never sees it.
export type Certainty = "low" | "medium" | "high";
export type TraitRow = {
  trait: string;
  level: "low" | "medium" | "high" | "unknown";
  certainty: Certainty;
  statement: string;
  evidence: Excerpt[];
};
export type SituationRow = { situation: string; answer: string; certainty: Certainty; evidence: Excerpt[] };
export type PsychometricsResponse =
  { available: false } | { available: true; generated_by: string; traits: TraitRow[]; situations: SituationRow[] };

export type PersonaResponse =
  | { available: false }
  | {
      available: true;
      subject: string;
      generated_by: string;
      messages_analyzed: number;
      sections: Record<SectionKey, PersonaItem[]>;
    };

export type Person = { id: string; name: string };

// Someone the twin can talk or write to, and where they talk with the person (whatsapp, email…).
export type Interlocutor = Person & { sources: string[] };

// Where chat contacts come from; email contacts are offered only when writing an email.
export const CHAT_SOURCES = ["whatsapp", "instagram", "messenger"];

export type TwinInfo =
  | { available: false }
  | {
      available: true;
      subject: Person;
      snapshot: string | null;
      interlocutors: Interlocutor[];
      memories: number;
      search: "hybrid" | "words";
      can_answer: boolean;
      engine: string | null;
      lora: string | null;
    };

// The person's portrait and the points of their face: x, y in 0..1 of the portrait, z depth.
export type FaceInfo =
  | { available: false }
  | { available: true; portrait: string; mask?: string; size: number; landmarks: [number, number, number][] };

// The person cut out of their photo's background, where the face step made a mask.
export const maskStyle = (mask: string | null): React.CSSProperties =>
  mask
    ? { maskImage: `url(${mask})`, WebkitMaskImage: `url(${mask})`, maskSize: "cover", WebkitMaskSize: "cover" }
    : {};

export type Why = {
  persona: { id: string; section: SectionKey; text: string }[];
  memories: {
    id: string;
    used: boolean;
    source: string;
    title: string | null;
    date: string;
    lines: { author: string; is_subject: boolean; text: string }[];
  }[];
  // Only with the "LoRA + LLM" engine: the LoRA's answers, the one picked, and why.
  pick?: { proposals: string[][]; chosen: number; reason: string };
};

export type ChatResponse =
  | { available: true; engine: string; messages: string[]; why: Why | null }
  | { available: false; reason: string; detail?: string };

// A whole piece written in the person's hand. Only the basic engine writes.
export type WriteResponse =
  | {
      available: true;
      engine: string;
      kind: "email" | "message" | "note";
      subject: string;
      body: string;
      why: Why;
    }
  | { available: false; reason: string; detail?: string };

export type Turn = { role: "them" | "twin"; text: string };

// How a turn of several messages is written as one text: the same marker as the dataset.
export const MESSAGE_BREAK = "<|next|>";

/** A count as people read it: 33.078, not 33078. */
export const count = (value: number) => value.toLocaleString("el-GR");

/** A count with its noun, singular or plural: "1 πηγή", "3 πηγές". */
export const counted = (value: number, one: string, many: string) => `${count(value)} ${value === 1 ? one : many}`;

export const SOURCE_LABELS: Record<string, string> = {
  whatsapp: "chat",
  email: "email",
  document: "έγγραφο",
  note: "σημείωση",
  instagram: "Instagram",
  messenger: "Messenger",
  correction: "διόρθωσή σου",
};

// How the person would really have answered, written under an answer of the twin.
export type CorrectionItem = {
  id: string;
  created: string;
  name: string | null;
  message: string;
  corrected: string[];
};
export type CorrectionsResponse = { available: false } | { available: true; items: CorrectionItem[] };

export const SECTION_LABELS: Record<SectionKey, string> = {
  knowledge: "Γνώση",
  style: "Ύφος",
  preferences: "Προτιμήσεις",
  decision_patterns: "Μοτίβα αποφάσεων",
};

// How a person writes, measured from their own messages: numbers only.
export type StyleMeasures = {
  messages: number;
  greeklish: number; // share of messages in Latin letters
  words: number; // per message
  burst: number; // messages sent in a row
  emoji: number; // share of messages with an emoji
  capitals: number; // share of messages starting with a capital
};

export type StyleResponse =
  | { available: false }
  | { available: true; overall: StyleMeasures | null; people: (StyleMeasures & { id: string; name: string })[] };

// One twin as the first screen shows it.
export type ProfileCard = {
  id: string;
  kind: DataSource;
  label: string | null;
  name: string | null;
  messages: number;
  sources: number;
  findings: number | null;
  portrait: string | null;
  mask: string | null;
  bursts: number | null;
  style: StyleMeasures | null;
  // The traits of the psychometric profile that stand out most, and the last replay test.
  traits: { trait: string; level: "low" | "high" }[];
  fidelity: { engine: string; wins: number; losses: number; ties: number } | null;
  // Whether the page may delete it (in a DATA_DIR folder, only twins the page made).
  deletable: boolean;
  progress: { data: boolean; consent: boolean; built: boolean; persona: boolean };
};

// "υψηλή ευσυνειδησία", "χαμηλός νευρωτισμός": a trait and its level, in words that agree.
const TRAIT_WORDS: Record<string, { name: string; masculine?: boolean }> = {
  openness: { name: "ανοιχτότητα" },
  conscientiousness: { name: "ευσυνειδησία" },
  extraversion: { name: "εξωστρέφεια" },
  agreeableness: { name: "προσήνεια" },
  neuroticism: { name: "νευρωτισμός", masculine: true },
};

// Analytics: each built twin's personality in numbers, and what stands out across them.
export type AnalyticsTwin = {
  id: string;
  kind: DataSource;
  name: string | null;
  portrait: string | null;
  mask: string | null;
  messages: number;
  sources: number;
  memories: number | null;
  corrections: number;
  personality: {
    traits: { trait: string; level: "low" | "medium" | "high" | "unknown"; certainty: Certainty; statement: string }[];
    situations: { situation: string; answer: string }[];
  } | null;
  persona: {
    knowledge: number;
    style: number;
    preferences: number;
    decision_patterns: number;
    moves: number | null; // null: none written down (a model made before moves were recorded)
    topics: string[];
  } | null;
  style: StyleMeasures | null; // in chats, everyone together
  fidelity: { engine: string; wins: number; losses: number; ties: number } | null;
  // The last replay test: how each engine and the real replies are written, and the judge.
  test: {
    cases: number;
    engines: Record<
      string,
      {
        writes: TestWrites | null;
        meaning: number | null;
        style: number | null;
        wins: number | null;
        losses: number | null;
      }
    >;
    real: TestWrites | null;
  } | null;
};
export type TestWrites = { words: number; burst: number; emoji: number; greeklish: number; capitals: number };
export type AnalyticsResponse = {
  twins: AnalyticsTwin[];
  highlights: {
    most_different?: { twins: string[]; distance: number };
    most_alike?: { twins: string[]; distance: number };
    tersest?: { twin: string; words: number };
    most_faithful?: { twin: string; wins: number; losses: number };
  };
};

// Files: what was uploaded to each twin of the person's own, to see and delete.
export type FileRow = { twin: string; kind: string; name: string; files: number; bytes: number; modified: string };
export type FilesResponse = { twins: { id: string; name: string }[]; files: FileRow[] };

export const TRAIT_NAMES: Record<string, string> = {
  openness: "Ανοιχτότητα",
  conscientiousness: "Ευσυνειδησία",
  extraversion: "Εξωστρέφεια",
  agreeableness: "Προσήνεια",
  neuroticism: "Νευρωτισμός",
};
export const LEVEL_NAMES: Record<string, string> = {
  low: "χαμηλή",
  medium: "μέτρια",
  high: "υψηλή",
  unknown: "άγνωστο",
};
export const CERTAINTY_NAMES: Record<string, string> = { low: "χαμηλή", medium: "μέτρια", high: "υψηλή" };

// The last replay test in words that say what happened: winning, losing or even.
export function fidelityPhrase(wins: number, losses: number): string {
  if (wins > losses) return `κερδίζει το baseline ${wins}–${losses}`;
  if (wins < losses) return `χάνει από το baseline ${wins}–${losses}`;
  return `ισοπαλία με το baseline ${wins}–${losses}`;
}

// What the LLM really cost so far, from the tokens the provider reported.
export type SpendResponse = {
  calls: number;
  usd: number;
  unpriced_calls: number;
  since: string | null;
};

export function traitPhrase(trait: string, level: "low" | "high"): string {
  const words = TRAIT_WORDS[trait] ?? { name: trait };
  const adjective = level === "high" ? (words.masculine ? "υψηλός" : "υψηλή") : words.masculine ? "χαμηλός" : "χαμηλή";
  return `${adjective} ${words.name}`;
}

export type ProfilesResponse = { active: string; profiles: ProfileCard[] };

export type CompareResponse =
  | { available: true; engine: string; answers: { who: string; name: string; messages: string[] }[] }
  | { available: false; reason: string; detail?: string };

// The name a twin goes by: whose data it is, or the name given when it was made.
export const profileName = (card: ProfileCard) =>
  card.name ?? card.label ?? (card.kind === "demo" ? "Άρης" : "Το δικό μου twin");

// What the steps fetch, kept while the same twin is shown: going back to a step shows it at
// once instead of loading it again. Cleared when the twin changes or something is rebuilt.
const cache = new Map<string, Promise<unknown>>();

export function clearCache() {
  cache.clear();
}

export function getCached<T>(url: string): Promise<T> {
  let found = cache.get(url) as Promise<T> | undefined;
  if (!found) {
    found = getJson<T>(url);
    cache.set(url, found);
    found.catch(() => cache.delete(url));
  }
  return found;
}

// The requests the page is waiting for. A change of view waits until there are none (or a
// moment has passed), so it shows the new view whole (App.tsx, transition).
let loading = 0;
const waiting: (() => void)[] = [];

function track<T>(request: Promise<T>): Promise<T> {
  loading += 1;
  const done = () => {
    loading -= 1;
    if (loading === 0) waiting.splice(0).forEach((resolve) => resolve());
  };
  request.then(done, done);
  return request;
}

/** Resolves when no request is in flight, or after `limitMs`, whichever comes first. */
export function settled(limitMs: number): Promise<void> {
  if (loading === 0) return Promise.resolve();
  return new Promise((resolve) => {
    waiting.push(resolve);
    window.setTimeout(resolve, limitMs);
  });
}

export function getJson<T>(url: string): Promise<T> {
  return track(
    fetch(url).then((res) => {
      if (!res.ok) throw new Error(String(res.status));
      return res.json() as Promise<T>;
    }),
  );
}

/** Start loading what a view will ask for, before it is opened (on hover, for instance). */
export function prefetch(urls: string[]) {
  for (const url of urls) getCached(url).catch(() => undefined);
}

export async function postJson<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(String(res.status));
  return res.json();
}
