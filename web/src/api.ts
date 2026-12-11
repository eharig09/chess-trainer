// Typed wrappers around the FastAPI endpoints.
import type { LineTree } from "./lib/lines";

export type Speed = "bullet" | "blitz" | "rapid" | "classical" | string;

export interface Meta {
  games: number;
  date_min: string;
  date_max: string;
  years: { y: string; n: number }[];
  speeds: { speed: Speed; n: number }[];
  time_controls: { time_control: string; speed: Speed; n: number }[];
  engine: { done: number; total: number; pct: number };
  explorer: boolean;
  /** The player's Lichess username (analysis/profile.py), null before a token is connected. */
  username: string | null;
}

/** Whose games these are, and where the Lichess token comes from. */
export interface Profile {
  username: string | null;
  token: "environment" | "app" | ".env" | null;
  token_page: string;
  scopes: string[];
}

/** Connect a Lichess token: checked with Lichess first; rejects with the server's reason. */
export async function connectToken(token: string): Promise<Profile> {
  const r = await fetch("/api/profile/token", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ token }) });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "Couldn't connect the token.");
  return j;
}

export interface Filters {
  dateFrom: string | null;
  dateTo: string | null;
  speeds: string[];
  timeControls: string[];
  ratedOnly: boolean;
}

export type WDL = { win: number; draw: number; loss: number };
export type GamesSummary = { white: WDL; black: WDL };

export type SquareMode = "find" | "name" | "color";
export type Side = "white" | "black";

export interface SquareAttempt {
  session_id: string;
  mode: SquareMode;
  orientation: Side;
  target: string;
  answer: string | null;
  correct: boolean;
  ms: number;
}

export interface SquareStat {
  target: string;
  attempts: number;
  correct: number;
  avg_ms: number | null;
}

export interface SquareStats {
  squares: Record<string, SquareStat>;
  sessions: {
    session_id: string;
    mode: SquareMode;
    orientation: Side;
    started: string;
    attempts: number;
    correct: number;
    avg_ms: number | null;
  }[];
}

// ---------------------------------------------------------------- openings
export interface OpeningStats {
  games: number;
  win: number;
  draw: number;
  loss: number;
  score: number | null;
  eval10: number | null;
  n_eval10: number;
  eval15: number | null;
  n_eval15: number;
  avg_loss: number | null;
  top_names: { name: string; games: number }[];
}
export interface OpeningRow extends OpeningStats {
  move: string;
  uci: string | null;
}
export interface OpeningSummary {
  white: OpeningRow[];
  black: (OpeningStats & { opp_move: string; opp_uci: string | null; replies: OpeningRow[] })[];
  families: Record<Side, (OpeningStats & { family: string })[]>;
  coverage: { games: number; with_eval10: number };
}
export interface TreeChild {
  uci: string;
  san: string;
  games: number;
  win: number;
  draw: number;
  loss: number;
  score: number | null;
  eval10: number | null;
  n_eval10: number;
  win_after: number | null;
  avg_loss: number | null;
}
export interface EngineInfo {
  win: number;
  lines: { uci: string; san: string; win: number; pv: string[] }[];
}
export interface TreeNode {
  color: Side;
  path: string[];
  san_path: string[];
  fen: string;
  my_turn: boolean;
  opening: { eco: string; name: string } | null;
  stats: OpeningStats;
  children: TreeChild[];
  engine: EngineInfo | null;
  explorer?: { total: number; moves: { uci: string; san: string; white: number; draws: number; black: number }[] };
}
export interface Leak {
  color: Side;
  path: string[];
  san_path: string[];
  fen: string;
  played_san: string;
  played_uci: string;
  best_san: string;
  best_uci: string;
  times_played: number;
  times_reached: number;
  avg_loss: number;
  win_before: number | null;
  win_after: number | null;
  opening: string;
  game_ids: string[];
  move_number: number;
  repeated: boolean;
}
export interface SetupInfo {
  name: string;
  lines: string[];
  plans: string;
  load: "low" | "medium" | "high";
  style: string[];
}
export interface Candidate {
  uci: string;
  san: string;
  overall: number | null;
  components: Partial<Record<"sound" | "results" | "fit" | "load", number>>;
  engine_win: number | null;
  explorer: { games: number; score: number | null } | null;
  mine: TreeChild | undefined | null;
  is_current: boolean;
  why: string[];
  adopted: boolean;
  setups: SetupInfo[];
}
export interface Suggestions {
  node: TreeNode;
  my_turn: boolean;
  candidates: Candidate[];
  explorer_available?: boolean;
  current?: string | null;
}
/** The engine check of one of my moves in a line (analysis/rep_prep.py). */
/** What an edit to my lines changed, to put it back. */
export interface RepUndo { drop: number[]; rows: Record<string, unknown>[]; drill: Record<string, unknown>[] }
export interface RepMoment {
  ply: number; uci: string; san: string; epd: string;
  kind: "key" | "flexible" | "plain"; why: string | null;
  /** other orders the drill accepts here (they come back to the line), and the ones that are slips */
  alts: { uci: string; san: string; loss: number; reply: string | null }[];
  bad: { uci: string; san: string; loss: number; reply: string | null }[];
}
/** One of my moves at a position on the way through a line, with my moves in any order (analysis/rep_prep.py).
 *  line: the line's move; fine / loose (a note) / slip by what it costs against the line's move (or the best way
 *  back, off the line); unchecked: not compared by the engine yet. `reply`: the opponent's best answer. */
export interface RepOrderMove {
  san: string; loss: number | null; tier: "line" | "fine" | "loose" | "slip" | "unchecked";
  reply: string | null; reply_uci: string | null;
  /** another order for my first two moves, which pick the opening */
  opening: boolean;
}
/** keyed by `${ply} ${pieces side castling}`; `prefer`: the move the drill expects there */
export interface RepOrderState { ply: number; on_line: boolean; prefer: string; moves: Record<string, RepOrderMove> }
export interface RepOrderNote { ply: number; uci: string; loss: number | null; opening: boolean }
export interface RepGap {
  path: string[]; uci: string; san: string; label: string; line: string; names: string[];
  kind: "hole" | "line_end"; mine: number; club_pct: number | null; score: number;
}

export interface RepertoireItem {
  id: number;
  color: Side;
  path: string;
  san_line: string;
  name: string | null;
  source: "adopted" | "current";
  note: string | null;
  created_at: string;
  chapter?: string | null;
  /** Drill record (from the chapters listing or the drill). */
  due?: string | null;
  streak?: number | null;
}

export type RepStatus = "new" | "slipped" | "learning" | "solid";
export interface RepChapterLine extends RepertoireItem {
  last_result: string | null;
  status: RepStatus;
  is_due: boolean;
  /** Plies shared with the line before it in the chapter (the rest is what's new in this line). */
  shared: number;
  opening: string | null;
  /** The line's own variation beyond the chapter's opening ("" when it's the chapter's). */
  variation: string;
  keys: number;
  notes: number;
}
export interface RepChapter {
  name: string;
  start: string[];
  start_san: string;
  book: string | null;
  lines: RepChapterLine[];
  due: number;
  new: number; slipped: number; learning: number; solid: number;
}

// ---------------------------------------------------------------- endgames
export type EndgameGoal = "mate" | "win" | "draw" | "convert";
export interface StudyProgress {
  train_attempts?: number;
  train_wins?: number;
  test_attempts?: number;
  test_passes?: number;
  last_ts?: string;
  streak?: number;
  due?: string;
  last_result?: string;
  interval_days?: number;
}
export interface StudySummary {
  id: string;
  title: string;
  goal: EndgameGoal;
  color: Side;
  difficulty: number;
  summary: string;
  source: string;
  progress: StudyProgress;
  mastered: boolean;
  due: boolean;
}
export interface EndgameBook {
  id: string;
  title: string;
  description: string;
  studies: StudySummary[];
}
export interface StudyDetail extends StudySummary {
  fen: string;
  ideas: string[];
  hints: string[];
  max_moves: number;
  hold_moves: number;
  solution: string[];
  solution_notes: Record<string, string>;
  solution_moves?: { uci: string; san: string }[];
  variant_family?: string | null;
  /** The endgame-path topic that replaced this classic study. */
  retired_to?: string | null;
}
/** The judging step's answer (the endgame path). */
export interface EndgameQuizResult {
  correct: boolean; answer: string; explanation: string; zone: string[]; play_id: string; task_goal: string;
  /** Squares to point out after answering: "bad" (guarded by the other king), "good" (key squares). */
  marks?: Record<string, "good" | "bad">;
}
export type Verdict = {
  kind: "best" | "good" | "inaccuracy" | "mistake";
  text: string;
  san: string;
  best_san: string | null;
  best_uci: string | null;
  outcome_before: string | null;
  outcome_after: string | null;
  source: string;
};
export interface PlayResult {
  verdict: Verdict;
  reply: { uci: string; san: string } | null;
  status: "ongoing" | "success" | "failed" | "off_track";
  status_text: string;
  fen: string;
  my_moves: number;
  position: { outcome: string | null; text: string; source: string } | null;
}

// ---------------------------------------------------------------- study plan
export interface PlanPhase {
  n: number;
  title: string;
  weeks: [number, number];
  targets: Record<string, number>;
  bullets: string[];
  endgame_topics?: string[];
  themes?: Record<string, [string, string]>;
}
export interface PlanOverview {
  settings: {
    start_date: string;
    target_rapid: [number, number];
    puzzle_rating_start: number;
    repertoire: { white: string | null; black_vs_e4: string; black_vs_d4: string };
    baseline?: Record<string, { rating: number; date: string }>;
    target_overrides?: Record<string, Record<string, number>>;
  };
  today: {
    date: string; week: number; day: number; week_start: string; week_end: string; phase: number;
    finished: boolean; not_started: boolean;
    weekday: { day: string; task: string; time: string; link: string | null };
    first7: { text: string; link: string | null } | null;
    first7_index: number | null;
  };
  phases: PlanPhase[];
  weekday_plan: { day: string; task: string; time: string; link: string | null }[];
  first_seven_days: { text: string; link: string | null }[];
  thinking_routine: [string, string][];
  analysis_questions: string[];
  slow_puzzle: string[];
  error_types: string[];
  review_fields: [string, string, boolean][];
  history_units: [string, string][];
  target_labels: Record<string, string>;
  /** Per phase: the plan's weekly targets and the ones in use after my adjustments. */
  phase_targets: Record<string, { default: Record<string, number>; current: Record<string, number> }>;
  ratings: {
    baseline: Record<string, { rating: number; date: string }>;
    current: Record<string, { rating: number; date: string }>;
    puzzle_start: number;
  };
  checks: Record<string, number>;
  last_sync: { ts: string; added: number; error: string | null } | null;
  engine_running: boolean;
}
/** My Lichess puzzle rating right now; `error` set (and the last known rating kept) when Lichess can't be reached. */
export interface PuzzleRating {
  rating: number | null; rd: number | null; provisional: boolean; games: number | null; fetched_at: string | null;
  error: string | null; today_change: number | null; history_days: number; start: number | null;
}
/** An annotated opening study: built in (my repertoire) or imported from Lichess / PGN. */
export interface OpeningStudyInfo {
  id: string; title: string; about: string | null; source: "built-in" | "lichess" | "pgn"; url: string | null;
  color: Side | null; chapters: string[];
}
export interface StudyChapter { title: string; color: Side | null; start_fen: string; intro: string; tree: LineTree }
export interface OpeningStudy { id: string; title: string; about: string | null; source: string; url: string | null; chapters: StudyChapter[] }
/** A study's lines as repertoire lines (my moves only up to the study's own mistakes), and whether I have each. */
export interface StudyRepLines {
  lines: { path: string; san_line: string; color: Side; chapter: number; name: string; in_repertoire: boolean }[];
  missing: number;
}
/** A study move that reaches the explorer's position, with its comment. */
export interface StudyNote {
  study_id: string; study: string; chapter: string; ch: number; path: string[]; comment: string | null; glyph: string | null; next: string[];
}

export interface SyncResult {
  added: number; error: string | null; games: PlanGame[]; engine_started: boolean;
  /** A full sweep, and how many games Lichess sent (all of them, for a sweep). */
  full: boolean; checked: number;
  /** My Lichess puzzle activity imported with the sync. */
  puzzles?: { added: number; error: string | null };
}

export interface PlanGame {
  id: string; date: string; speed: string; time_control: string; my_color: Side; opponent: string;
  result: "win" | "draw" | "loss"; termination: string; my_elo: number | null; my_rating_diff: number | null;
  opening: string | null; serious: number; analyzed: boolean; review_status?: string | null;
}
export interface PlanWeek {
  week: number; start: string; end: string; phase: number; theme: [string, string] | null;
  targets: Record<string, number>; counts: Record<string, number>; auto?: Record<string, number>; games: PlanGame[];
  review: Record<string, string>; lost_on_time: number; journal_week: Record<string, number>;
}
/** Work from a chess book, logged by hand (analysis/books.py). */
export interface BookEntry { id: number; day: string; book: string; kind: string; minutes: number; amount: number | null; note: string | null }
export type BookEntryIn = Omit<BookEntry, "id">;
export interface BookLog {
  kinds: { key: string; label: string; unit: string | null; counts: string }[];
  books: { title: string; kind: string; last_day: string; last_note: string | null; minutes: number; days: number }[];
  /** This week's entries and last week's, newest first. */
  entries: BookEntry[];
  today: string; week_start: string; earliest: string; minutes_today: number; minutes_week: number;
  sessions_week: number; target: number | null;
}
/** The opening book for a position (analysis/book.py). */
export type BookSource = "masters" | "club" | "mine";
export interface BookData {
  source: BookSource; fen: string; rep: string[]; opening: { eco: string; name: string } | null; error: string | null;
  moves: { uci: string; san: string; white: number; draws: number; black: number; rating: number | null }[] | null;
}
export interface Activity {
  today: string; since: string; streak: number; best_streak: number; active_today: boolean; study_days: number;
  labels: Record<string, string>;
  days: { date: string; total: number; kinds: Record<string, number> }[];
}
// ---------------------------------------------------------------- practice sets and mastery
export interface MasteryStatus {
  key: string; attempts: number; recent: number; clean: number; need: number; window: number; progress: number;
  mastered: boolean; mastered_at: string | null; review_due: boolean; next_review: string | null;
  review: { done: number; size: number; pass: number } | null;
  state: "new" | "practising" | "mastered" | "review"; streak: number; recent_list: number[];
  event?: "mastered" | "kept" | "lost" | null;
}
export interface DrillTopic {
  id: string; family: string; title: string; judge: boolean; about: string; status: MasteryStatus;
  tutorial_done: boolean; tutorial_steps: number;
}
export interface TutorialStep {
  title: string; text: string; fen: string; orientation: "white" | "black"; claim?: "win" | "draw" | "loss";
  marks?: Partial<Record<"zone" | "good" | "bad", string[]>>;
  task?: { move: string; san: string; accept: string[]; right: string; mate?: boolean };
  line?: string[]; line_san?: string[];
}
export interface Tutorial { topic: string; title: string; about: string; steps: TutorialStep[]; done: boolean; status: MasteryStatus }
export interface LibSet { id: string; title: string; count: number; status: MasteryStatus }
export interface DrillItem {
  topic: string; kind: "judge" | "play"; status: MasteryStatus;
  id?: string; fen?: string; question?: string; options?: string[]; title?: string; family?: string; study_id?: string;
  /** The side the question is about, when the server says (the board is shown from its side). */
  side?: "white" | "black";
}
export interface LibPuzzle {
  id: string; fen: string; moves: string[]; rating: number; themes: string[]; game_url: string | null; opening: string | null;
  set: string; set_title: string; my_rating: number; status: MasteryStatus;
  /** Mixed sessions: how many themes the puzzle was drawn from. */
  mix?: number;
}
/** Training that a reviewed game showed I need: each with a link, where it came from, and whether it's done. */
export interface FollowUp {
  kind: "puzzles" | "repertoire" | "endgame" | "convert"; title: string; detail: string; where: string; href: string;
  total: number; left: number; done: boolean; source: string; lesson?: { title: string; href: string } | null;
}
export interface GameFollowUps {
  game: { id: string; date: string; opponent: string; my_color: Side; result: string; review_status: string; since: string } | null;
  items: FollowUp[]; journal_cards: number; locked?: boolean;
}
export interface PlanMeasures {
  games: number; label: string; from?: string; to?: string; score?: number; lost_on_time_pct?: number;
  lost_after_material_lead_pct?: number; endgames_reached_pct?: number; blunders_per_game?: number | null;
  games_with_full_eval?: number; missed_tactics_per_game?: number; missed_tactics_pct?: number | null;
}
export interface TrackerRow {
  week: number; start: string; end: string; future?: boolean; counts?: Record<string, number>;
  targets?: Record<string, number>; theme?: string | null; completed?: boolean;
}

// ---------------------------------------------------------------- game review & journal
export interface GameListRow {
  id: string; date: string; speed: string; time_control: string; my_color: Side; opponent: string; opp_elo: number | null;
  result: "win" | "draw" | "loss"; termination: string; my_rating_diff: number | null; opening: string | null;
  serious: number; review_status: "notes" | "revealed" | "done" | null;
}
export interface ReviewMove {
  ply: number; san: string; uci: string; fen_before: string; fen_after: string; is_mine: number;
  clock_after: number | null; time_spent: number | null; clock_before: number | null;
}
export interface ReviewRecord {
  game_id: string; status: "notes" | "revealed" | "done"; confused_ply?: number | null; distrust_ply?: number | null;
  turning_ply?: number | null; considered?: string | null; expected?: string | null; deciding_error?: string | null;
  lesson?: string | null;
  /** "full": the engine stays hidden until my own first pass is done; "quick": the engine whenever I want. */
  mode?: "full" | "quick";
}
export interface Mistake {
  ply: number; label: string; san: string; uci: string; fen: string; best_san: string | null; best_uci: string | null;
  best_label: string | null; before: number; after: number; loss: number; severity: "blunder" | "mistake" | "inaccuracy";
  category: string | null; reason: string; kind: string;
  journal: { id: number; ply: number; category: string; lesson: string | null } | null;
}
export interface ReviewPayload {
  game: { id: string; date: string; speed: string; time_control: string; my_color: Side; opponent: string;
    opp_elo: number | null; my_elo: number | null; result: string; termination: string; opening: string | null;
    site: string; my_rating_diff: number | null };
  review: ReviewRecord;
  notes: Record<string, string>;
  moves: ReviewMove[];
  questions: string[];
  error_types: string[];
  engine?: {
    curve: { ply: number; win: number | null }[]; mistakes: Mistake[]; turning: Mistake | null; coverage: number;
    /** The engine's symbol for moves by both players (!!, !, !?, ?!, ?, ??). */
    marks: MoveMark[];
    glyph_counts: Record<"me" | "opponent", Record<Glyph, number>>;
  };
  comparison?: { ok: boolean | null; text: string }[];
}
export type Glyph = "!!" | "!" | "!?" | "?!" | "?" | "??";
export interface MoveMark { ply: number; glyph: Glyph; side: "me" | "opponent"; label: string; loss: number | null }
export interface JournalEntry {
  id: number; game_id: string; ply: number; fen: string; color: Side; played_san: string; played_uci: string;
  best_san: string | null; best_uci: string | null; loss: number | null; category: string; auto_category: string | null;
  lesson: string | null; created_at: string; streak: number; due: string | null; is_due: boolean;
  date: string; opponent: string; time_control: string; result: string;
  /** The move before the card's position (the opponent's), e.g. "29...Qxc2". */
  prev_san: string | null; prev_uci: string | null; prev_fen: string | null;
  /** Opening mistakes: how the entry is fixed in my repertoire. */
  fix?: RepFix | null;
}

/** An opening mistake from my journal and its fix in my repertoire (analysis/rep_fixes.py):
 *  extend = add the engine's move after where my lines stopped; replace = my repertoire's move was the mistake;
 *  drill = I had left my lines earlier in that game, so drill the line. */
export interface RepFix {
  journal_id: number; game_id: string; color: Side; ply: number; date: string; opponent: string;
  lesson: string | null; loss: number | null;
  kind: "extend" | "replace" | "drill";
  played: string; best: string; best_uci: string;
  /** The journal's own mistake, when the fix starts at an earlier slip in the game. */
  later: string | null;
  /** The line to add (the game's moves to the mistake, then the engine's move). */
  path: string[];
  /** replace: my repertoire's line through the mistake. */
  old: string[] | null;
  /** In my repertoire now (extend/replace), or drilled since the entry was made (drill). */
  fixed: boolean;
  line_id: number | null; chapter: string | null; noted: boolean;
  exit: { kind: string; ply: number | null; played: string | null; expected: string[] | null } | null;
}

/** The opening puzzle day (plan setting "opening_puzzles"): weekday (Monday = 0, null = off), opening groups left out,
 *  share solved from my side, and whether my own games' positions come in. */
export interface OpeningPuzzleSettings { day: number | null; exclude: string[]; my_side: number; own_games: boolean }
export interface OpeningPuzzleInfo {
  settings: OpeningPuzzleSettings;
  /** My openings: a family, or for a broad family ("Queen's Pawn Game") the variation. Counts are library puzzles;
   *  near = within 300 of my library rating, mine = of those, solved from my side. */
  groups: { key: string; label: string; colors: Side[]; on: boolean; total: number; near: number; mine: number }[];
  rating: number; own_games: number; side_choices: number[];
}

/** A position my repertoire answers differently depending on the move order (analysis/rep_conflicts.py). */
export interface RepConflict {
  epd: string; fen: string; ply: number;
  /** Reached by one move order only: two moves of mine in the same line of play. */
  one_order: boolean;
  orders: { path: string[]; san: string; chapter: string | null; moves: { uci: string; label: string; lines: number }[] }[];
  /** Every move my lines play here, with the engine's view (win % for me) when it has one. */
  moves: { uci: string; label: string; lines: number; win: number | null }[];
}

// ---------------------------------------------------------------- tactics
export type TacticsMode = "slow" | "missed" | "allowed" | "motif" | "due" | "game";

export interface Puzzle {
  id: string;
  /** null for library ("lib:") and Lichess ("li:") puzzles: they have no game of mine behind them. */
  game_id: string | null;
  ply: number | null;
  fen: string;
  solver: Side;
  source: "mine" | "opponent" | "quiet" | "library" | "lichess";
  is_tactic: boolean;
  found: boolean;
  line: string[];
  line_san: string[];
  motifs: string[];
  motif_labels: string[];
  gain: number | null;
  mate_in: number | null;
  phase: string;
  piece: string | null;
  win_best: number | null;
  false_alarm: boolean;
  played_san: string | null;
  played_uci: string | null;
  prev_san: string | null;
  prev_uci: string | null;
  prev_fen: string | null;
  best_moves: string[];
  forcing: string[];
  time_trouble: boolean;
  clock: number | null;
  game: { date: string; opponent: string; opp_elo: number | null; speed: string; time_control: string;
    my_color: Side; result: string } | null;
  review: { streak: number; due: string } | null;
  /** Library and Lichess puzzles: where it's from, its rating, and a link to it. */
  ext?: { origin: "library" | "lichess"; rating: number | null; url: string | null };
  /** In a session from my openings: the opening this position comes from. */
  opening?: string;
  /** A library puzzle from my openings: false when it's solved from my opponents' side of the opening. */
  opening_mine?: boolean;
}

export interface MissRate { key: string; label?: string; n: number; missed: number; rate: number | null }

/** One day's tactics added up across sittings: the slow sessions (with the plan sessions earned) or the practice. */
export interface TacticsDayTotals {
  sittings: number; seconds: number; attempted: number; solved: number; credit?: number;
  /** Slow days: the day's Lichess puzzles (their time counts toward the credit). */
  lichess?: { puzzles: number; solved: number; seconds: number; sittings: number };
  /** Slow days: tactics logged from books (time and puzzles both count). */
  book?: { seconds: number; puzzles: number };
}

export interface TacticsSession {
  id: number; mode: string; started_at: string; seconds: number; attempted: number; solved: number; counted: boolean;
  day: TacticsDayTotals;
}

export interface TacticsDay {
  day: string;
  slow: TacticsDayTotals & { credit: number };
  practice: TacticsDayTotals & { modes: string[] };
}

export interface TacticsOverview {
  counts: { missed: number; allowed: number; quiet: number; found: number; due: number; seen: number };
  report: {
    mine: MissRate;
    allowed: { n: number; punished: number };
    by_motif: MissRate[];
    by_phase: MissRate[];
    by_piece: MissRate[];
    by_clock: MissRate[];
    by_speed: MissRate[];
    by_kind: MissRate[];
    false_alarms: { n: number; count: number };
  };
  motif_options: { key: string; label: string; n: number }[];
  slow_puzzle: string[];
  training: { key: string; label: string; n: number; solved: number }[];
  decisions: { tactic_seen: number; tactic_n: number; quiet_seen: number; quiet_n: number };
  days: TacticsDay[];
  session_rule: { minutes: number; puzzles: number };
  guessable: { key: string; label: string }[];
}

export interface PuzzleAttemptResult {
  correct: boolean;
  decision_ok: boolean | null;
  line_match: number | null;
  line_written: string[];
  line_len: number;
  motif_ok: boolean | null;
  motif_labels: string[];
  /** Next review; null when a new library or Lichess puzzle was solved first time (it doesn't come back). */
  due: string | null;
  streak: number;
  session: TacticsSession | null;
  /** A library puzzle's first try: my library rating after it. */
  rating?: { rating: number; change: number } | null;
}

// ---------------------------------------------------------------- thinking routine & calculation
export interface DrillPosition {
  game_id: string; ply: number; fen: string; color: Side; played_san: string; played_uci: string;
  last_move: { uci: string; san: string; label: string; fen_before: string } | null;
  game: { date: string; opponent: string; opp_elo: number | null; speed: string; time_control: string; my_color: Side; result: string };
  routine: { label: string; text: string }[];
}
export interface JudgedMove { uci: string; san: string; win: number | null; loss: number | null; ok: boolean }
export interface EngineMove { uci: string; san: string; win: number }
export interface SetResult { correct: string[]; found: string[]; missed: string[]; extra: string[]; score: number; details?: string[] }
export type RoutineStepResult = SetResult & {
  captured?: string | null; check?: boolean;
  threat?: { uci: string; san: string; swing: number; real: boolean } | null;
  mine?: string[]; theirs?: string[]; missed_mine?: string[]; missed_theirs?: string[]; captures?: string[];
  moves?: JudgedMove[]; engine_best?: EngineMove[]; has_best?: boolean;
  san?: string; loss?: number | null; ok?: boolean; played_in_game?: string;
};
export interface WorksheetResult {
  score: number; engine_best: EngineMove[]; played_in_game: string;
  candidates: { moves: JudgedMove[]; error: string | null; has_best: boolean; score: number };
  line: { plies: (JudgedMove & { mine: boolean; best_san: string | null; best_uci: string | null })[]; error: string | null;
    legal: boolean; score: number; end_win: number | null };
  defence: { score: number; given: string | null; engine: string | null; exact?: boolean; ok?: boolean; error?: string; na?: boolean };
  evaluation: { given: string | null; engine: string | null; win: number | null; score: number };
}
export interface DrillSession { id: number; kind: string; started_at: string; seconds: number; attempted: number; counted: boolean }
export interface DrillSummary {
  routine: Record<string, { n: number; avg: number }>;
  calc: Record<string, { n: number; avg: number }>;
  sessions: DrillSession[];
  counts: Record<string, number>;
  rule: { minutes: number; worksheets: number };
  routine_questions: { label: string; text: string }[];
}

// ---------------------------------------------------------------- positional themes & master games
export interface ThemeKind { kind: string; label: string; n: number; tried: number; correct: number }
export interface MasterGameRow {
  id: string; theme: string; start_name: string; white: string; black: string; white_elo: number | null;
  black_elo: number | null; year: number | null; winner: string | null; best: number | null; finished: number | null;
}
export interface ThemeInfo {
  id: string; week: number; title: string; focus: string; kinds: ThemeKind[];
  starts: { name: string; line: string }[]; masters: MasterGameRow[];
}
export interface ThemeExample {
  id: string; theme: string; kind: string; label: string; fen: string; color: Side; game_id: string; ply: number;
  game: { date: string; opponent: string; opp_elo: number | null; time_control: string; my_color: Side };
  last_move: { uci: string; label: string } | null;
}
export interface ThemeAttemptResult {
  correct: boolean; exact: boolean; san: string; best_san: string; best_uci: string; played_san: string;
  played_uci: string; game_loss: number; loss: number; note: string;
}
// ---- blunder check and scan (analysis/safety.py)
export interface SafetyGame { date: string; opponent: string; opp_elo: number | null; time_control: string; my_color: Side }
export interface SafetyItem {
  game_id: string; ply: number; fen: string; color: Side; game: SafetyGame;
  move: { uci: string; san: string; label: string }; last_move: { uci: string; label: string } | null;
}
export interface SafetyResult {
  unsafe: boolean; correct: boolean; said_unsafe: boolean; win_before: number | null; win_after: number | null;
  reply: { uci: string; san: string; my_win_after: number | null; ok: boolean; answer: string | null } | null;
  better?: { uci: string; san: string }; line?: string[]; line_san?: string[]; line_text?: string; motifs?: string[];
  opponent_found?: boolean; opponent_played?: string | null; their_best?: { uci: string; san: string };
}
export interface ScanItem {
  game_id: string; ply: number; fen: string; color: Side; seconds: number; game: SafetyGame;
  last_move: { uci: string; label: string } | null;
}
export type ScanMark = "loose" | "hanging";
export interface ScanResult {
  correct: boolean;
  /** Squares: marked right, marked the other kind, not marked, marked but neither. */
  found: string[]; wrong: string[]; missed: string[]; extra: string[];
  /** What each loose or hanging piece really was. */
  pieces: { square: string; kind: ScanMark; mine: boolean; name: string }[];
  details: string[];
}
export interface SafetySummary {
  safety: { n: number; ok: number; missed_blunders: number; false_alarms: number; wrong_reply: number; n_unsafe: number; n_safe: number };
  scan: { n: number; ok: number; missed_mine: number; missed_theirs: number; missed_loose: number; wrong_kind: number;
    extra: number; hanging: number; loose: number };
  today: { safety: number; scan: number }; daily: { safety: number; scan: number }; pool: number;
}
export interface MasterMove { ply: number; san: string; uci: string; fen_before: string; notes: { theme: string; text: string }[] }
export interface MasterGame extends Omit<MasterGameRow, "best" | "finished"> {
  start_line: string; moves: MasterMove[]; start_ply: number; result: string; event: string; date: string;
  /** History games: the side to guess and the era. */
  guess?: Side; history?: { unit: string; unit_title: string; why: string };
}
export interface MasterGuess {
  exact: boolean; points: number; guess_san: string; master_san: string; diff: number | null;
  master_win?: number | null; guess_win?: number | null;
  /** The master went wrong and the guess matches the engine's best instead. */
  better?: boolean; best_san?: string | null; refutation?: string | null;
}
export type MasterMomentKind = "only" | "tactic" | "punish" | "mistake";
export interface MasterMoment {
  symbol: string; key: boolean; kind: MasterMomentKind | null; loss: number; notes: string[]; best: string; best_san: string;
  /** Not a key moment, but the best move stands out from the rest: worth a guess. */
  choice: boolean;
}
export interface MasterNotes {
  progress: { done: number; total: number; running: boolean } | null;
  moves: Record<string, MasterMoment>;
  /** White's win% after each ply from the end of the book on (null: not analysed yet). */
  curve: (number | null)[];
}

// ---------------------------------------------------------------- repertoire workflow
export interface RepNote {
  id: number; color: Side; path: string; epd: string; field: string; text: string; game_id: string | null;
  ply: number | null; created_at: string; game_date: string | null; opponent: string | null;
}
export interface RepExit {
  kind: "mine" | "theirs" | "line_end" | "not_covered" | "no_repertoire" | "complete" | "unknown";
  color: Side; ply?: number; fen?: string; epd?: string; played?: string; played_uci?: string; expected?: string[];
  rep_path?: string[] | null; names?: string[]; noted?: boolean; default_field?: string | null; fields?: Record<string, string>;
}
export interface RepGame { id: string; date: string; opponent: string; my_color: Side; result: string; time_control: string; exit: RepExit }

export interface AnalysisLine {
  uci: string; cp: number | null; mate: number | null; win_white: number; pv: string[]; pv_san: string[]; labels: string[];
}

export function filterQuery(f: Filters): string {
  const p = new URLSearchParams();
  if (f.dateFrom) p.set("date_from", f.dateFrom);
  if (f.dateTo) p.set("date_to", f.dateTo);
  f.speeds.forEach((s) => p.append("speed", s));
  f.timeControls.forEach((t) => p.append("tc", t));
  if (f.ratedOnly) p.set("rated_only", "true");
  return p.toString();
}

/** Positions already shown this session, which the server leaves out (the current one isn't answered yet). */
type Shown = { game_id: string; ply: number }[];
const skipQuery = (shown: Shown) =>
  shown.length ? "?" + shown.map((p) => `skip=${encodeURIComponent(`${p.game_id}:${p.ply}`)}`).join("&") : "";

async function get<T>(path: string): Promise<T> {
  const r = await fetch(path);
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const r = await fetch(path, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!r.ok) throw new Error(`${method} ${path}: ${r.status}`);
  return r.json();
}

const withFilters = (base: string, f: Filters, extra: Record<string, string> = {}) => {
  const q = new URLSearchParams(filterQuery(f));
  Object.entries(extra).forEach(([k, v]) => q.set(k, v));
  return `${base}?${q}`;
};

export const api = {
  games: (opts: { serious?: boolean; unreviewed?: boolean; limit?: number } = {}) => {
    const q = new URLSearchParams();
    if (opts.serious) q.set("serious", "true");
    if (opts.unreviewed) q.set("unreviewed", "true");
    if (opts.limit) q.set("limit", String(opts.limit));
    return get<GameListRow[]>(`/api/games?${q}`);
  },
  review: (id: string) => get<ReviewPayload>(`/api/review/${id}`),
  saveReview: (id: string, fields: Partial<ReviewRecord>) => send<ReviewRecord>("PUT", `/api/review/${id}`, fields),
  saveNote: (id: string, ply: number, note: string) => send<{ ok: boolean }>("PUT", `/api/review/${id}/note`, { ply, note }),
  reveal: (id: string) => send<ReviewPayload>("POST", `/api/review/${id}/reveal`),
  completeReview: (id: string, lesson: string) => send<ReviewPayload>("POST", `/api/review/${id}/complete`, { lesson }),
  journal: () => get<{ entries: JournalEntry[]; counts: Record<string, number>; due: number; categories: string[] }>("/api/journal"),
  addJournal: (game_id: string, ply: number, category: string, lesson: string) =>
    send<{ ok: boolean }>("POST", "/api/journal", { game_id, ply, category, lesson }),
  deleteJournal: (id: number) => send<{ ok: boolean }>("DELETE", `/api/journal/${id}`),
  journalAttempt: (id: number, uci: string) =>
    send<{ correct: boolean; san: string; best_san: string | null; best_uci: string | null; loss: number; due: string;
      streak: number; lesson: string | null; played_san: string }>("POST", `/api/journal/${id}/attempt`, { uci }),
  drillPosition: (kind: "routine" | "calc") => get<DrillPosition>(`/api/drills/position?kind=${kind}`),
  routineStep: (b: { game_id: string; ply: number; step: string; squares?: string[]; moves?: string[]; their_moves?: string[] }) =>
    send<RoutineStepResult>("POST", "/api/drills/routine/step", b),
  gradeWorksheet: (b: { game_id: string; ply: number; candidates: string; line: string; defence: string; evaluation: string }) =>
    send<WorksheetResult>("POST", "/api/drills/calc/grade", b),
  drillSession: (kind: "routine" | "calc") => send<{ id: number }>("POST", "/api/drills/session", { kind }),
  drillAttempt: (b: { session_id: number | null; kind: "routine" | "calc"; game_id: string; ply: number; seconds: number;
    score: number; detail: Record<string, number> }) => send<{ ok: boolean; session: DrillSession | null }>("POST", "/api/drills/attempt", b),
  drillSummary: () => get<DrillSummary>("/api/drills/summary"),
  themes: () => get<{ themes: ThemeInfo[]; week: number; has_token: boolean }>("/api/themes"),
  themeExample: (theme: string, kind?: string | null) =>
    get<ThemeExample>(`/api/themes/example?theme=${theme}${kind ? `&kind=${kind}` : ""}`),
  themeAttempt: (id: string, uci: string) => send<ThemeAttemptResult>("POST", `/api/themes/example/${id}/attempt`, { uci }),
  fetchMasters: (theme: string) => send<{ added: number }>("POST", `/api/themes/${theme}/masters/fetch`),
  safetySummary: () => get<SafetySummary>("/api/safety/summary"),
  safetyPosition: (shown: Shown) => get<SafetyItem>(`/api/safety/position${skipQuery(shown)}`),
  safetyAnswer: (b: { game_id: string; ply: number; said_unsafe: boolean; reply_uci?: string | null; seconds?: number }) =>
    send<SafetyResult>("POST", "/api/safety/answer", b),
  scanPosition: (shown: Shown) => get<ScanItem>(`/api/safety/scan/position${skipQuery(shown)}`),
  scanAnswer: (b: { game_id: string; ply: number; picked: Record<string, ScanMark>; seconds?: number }) =>
    send<ScanResult>("POST", "/api/safety/scan/answer", b),
  masterGame: (id: string) => get<MasterGame>(`/api/masters/${id}`),
  masterAnalyse: (id: string) => send<{ done: number; total: number; running: boolean }>("POST", `/api/masters/${id}/analyse`),
  masterNotes: (id: string) => get<MasterNotes>(`/api/masters/${id}/notes`),
  masterGuess: (id: string, ply: number, uci: string) => send<MasterGuess>("POST", `/api/masters/${id}/guess`, { ply, uci }),
  masterFinish: (id: string, b: { side: Side; guessed: number; exact: number; points: number; max_points: number; finished: boolean }) =>
    send<{ ok: boolean; counted: boolean }>("POST", `/api/masters/${id}/finish`, b),
  repNotes: (color: Side) => get<{ notes: RepNote[]; fields: Record<string, string> }>(`/api/repertoire/notes?color=${color}`),
  addRepNote: (b: { color: Side; path: string[]; field: string; text: string; game_id?: string | null; ply?: number | null }) =>
    send<{ id: number }>("POST", "/api/repertoire/notes", b),
  deleteRepNote: (id: number) => send<{ ok: boolean }>("DELETE", `/api/repertoire/notes/${id}`),
  repExit: (gameId: string) => get<RepExit>(`/api/repertoire/exit/${gameId}`),
  repGames: (limit = 15) => get<RepGame[]>(`/api/repertoire/games?limit=${limit}`),
  repMoments: (color: Side) => get<{ lines: Record<string, RepMoment[]>; pending: number }>(`/api/repertoire/moments?color=${color}`),
  repOrders: (color: Side) => get<{ lines: Record<string, Record<string, RepOrderState>> }>(`/api/repertoire/orders?color=${color}`),
  repGaps: (color: Side) => get<{ gaps: RepGap[]; my_games: number; club_missing: number }>(`/api/repertoire/gaps?color=${color}`),
  /** `due`: this colour's part of today's share (`cap` lines a day); `waiting`: due lines held over for a later day,
   *  which `extra` drills anyway. */
  repDrillNext: (color: Side, after?: number, any = false, extra = false) =>
    get<{ line: RepertoireItem | null; due: number; waiting: number; cap: number }>(
      `/api/repertoire/drill/next?color=${color}${after ? `&after=${after}` : ""}${any ? "&any=true" : ""}${extra ? "&extra=true" : ""}`),
  /** `notes`: looser move orders I played, accepted but noted */
  repDrillDone: (repId: number, ok: boolean, practice = false, notes: RepOrderNote[] = []) =>
    send<{ streak: number; due: string | null; practice: boolean }>("POST", `/api/repertoire/drill/${repId}`, { ok, practice, notes }),
  analyse: (fen: string) => send<{ lines: AnalysisLine[] }>("POST", "/api/lines/analyse", { fen }),
  getLines: (key: string) => get<{ tree: LineTree; line: string[]; updated_at: string } | null>(`/api/lines/${key}`),
  saveLines: (key: string, tree: LineTree, line: string[]) => send<{ ok: boolean }>("PUT", `/api/lines/${key}`, { tree, line }),
  tacticsOverview: (f: Filters) => get<TacticsOverview>(withFilters("/api/tactics/overview", f)),
  tacticsSession: (mode: TacticsMode) => send<{ id: number; day: TacticsDayTotals }>("POST", "/api/tactics/session", { mode }),
  tacticsNext: (mode: TacticsMode, session: number | null, motif?: string | null) => {
    const q = new URLSearchParams({ mode });
    if (session) q.set("session", String(session));
    if (motif) q.set(mode === "game" ? "game" : "motif", motif);   // game mode: motif carries the game id
    return get<{ puzzle: Puzzle | null }>(`/api/tactics/next?${q}`);
  },
  tacticsCheck: (id: string, fen: string, uci: string) =>
    send<{ ok: boolean; mate: boolean; san: string; win: number; expected?: number }>(
      "POST", `/api/tactics/puzzle/${id}/check`, { fen, uci }),
  tacticsAttempt: (id: string, a: { session_id: number | null; decision: "tactic" | "quiet" | null; solved: boolean;
    first_uci: string | null; seconds: number; line_text: string | null; motif_guess: string | null; hints: number }) =>
    send<PuzzleAttemptResult>("POST", `/api/tactics/puzzle/${id}/attempt`, a),
  plan: () => get<PlanOverview>("/api/plan"),
  planQueue: () => get<{ tactics: number; library?: number; endgames: number; journal: number; repertoire: Record<Side, number>; repertoire_waiting?: number;
    unreviewed: { id: string; date: string; opponent: string; my_color: Side; result: string }[]; history: number }>("/api/plan/queue"),
  planWeek: (w: number) => get<PlanWeek>(`/api/plan/week/${w}`),
  puzzleRating: (force = false) => get<PuzzleRating>(`/api/plan/puzzle-rating${force ? "?force=true" : ""}`),
  activity: () => get<Activity>("/api/activity"),
  practiceEndgames: () => get<{ topics: DrillTopic[]; puzzles: LibSet[]; rating: { rating: number; games: number }; rule: { window: number; need: number } }>("/api/practice/endgames"),
  practiceTutorial: (topic: string) => get<Tutorial>(`/api/practice/endgames/${topic}/tutorial`),
  practiceTutorialDone: (topic: string) => send<{ ok: boolean }>("POST", `/api/practice/endgames/${topic}/tutorial/done`, {}),
  practiceEndgameNext: (topic: string) => get<DrillItem>(`/api/practice/endgames/${topic}/next`),
  practiceEndgameResult: (topic: string, b: { item_id: string | null; judged: boolean | null; played: boolean | null; seconds: number }) =>
    send<MasteryStatus>("POST", `/api/practice/endgames/${topic}/result`, b),
  practiceLibrary: (group: "tactics" | "endgame") =>
    get<{ sets: LibSet[]; rating: { rating: number; games: number }; total: number; rule: { window: number; need: number } }>(`/api/practice/library?group=${group}`),
  practiceLibraryNext: (theme: string) => get<LibPuzzle>(`/api/practice/library/${theme}/next`),
  /** A random puzzle from these themes (all of the group's themes when the list is empty). */
  practiceLibraryMix: (themes: string[], group: "tactics" | "endgame" = "tactics") =>
    get<LibPuzzle>(`/api/practice/library/mix/next?${new URLSearchParams({ themes: themes.join(","), group })}`),
  reviewFollowups: (gameId: string) => get<GameFollowUps>(`/api/review/${gameId}/followups`),
  practiceLibraryResult: (pid: string, b: { theme: string; solved: boolean; seconds: number }) =>
    send<MasteryStatus & { my_rating: number; rating_change: number }>("POST", `/api/practice/library/${pid}/result`, b),
  planTracker: () => get<TrackerRow[]>("/api/plan/tracker"),
  planMeasures: () => get<Record<"baseline" | "since_all" | "since_serious", PlanMeasures>>("/api/plan/measures"),
  planCheck: (key: string, done: boolean, note?: string) => send<{ ok: boolean }>("POST", "/api/plan/check", { key, done, note }),
  planWeekly: (week: number, field: string, value: string) =>
    send<{ ok: boolean }>("POST", "/api/plan/weekly", { week, field, value }),
  books: () => get<BookLog>("/api/books"),
  book: (fen: string, source: BookSource, color: Side, path: string[] | null) => {
    const q = new URLSearchParams({ fen, source, color });
    if (path?.length) q.set("path", path.join(","));
    return get<BookData>(`/api/book?${q}`);
  },
  saveBookEntry: async (e: BookEntryIn, id?: number): Promise<BookEntry> => {
    const r = await fetch(id ? `/api/books/${id}` : "/api/books", {
      method: id ? "PUT" : "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(e),
    });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "Couldn't save it.");
    return j;
  },
  removeBookEntry: (id: number) => send<{ ok: boolean }>("DELETE", `/api/books/${id}`),
  planSetting: (key: string, value: unknown) => send<{ ok: boolean }>("POST", "/api/plan/settings", { key, value }),
  studies: () => get<OpeningStudyInfo[]>("/api/studies"),
  study: (id: string) => get<OpeningStudy>(`/api/studies/${encodeURIComponent(id)}`),
  studyNotesAt: (fen: string) => get<StudyNote[]>(`/api/studies/at?fen=${encodeURIComponent(fen)}`),
  studyRepertoire: (id: string, ch?: number) =>
    get<StudyRepLines>(`/api/studies/${encodeURIComponent(id)}/repertoire${ch === undefined ? "" : `?chapter=${ch}`}`),
  studyToRepertoire: (id: string, ch?: number) =>
    send<{ added: number; lines: number }>("POST", `/api/studies/${encodeURIComponent(id)}/repertoire${ch === undefined ? "" : `?chapter=${ch}`}`),
  /** A finished quiz of a chapter (counts as repertoire work for the plan). */
  studyQuizDone: (id: string, ch: number, lines: number, clean: number) =>
    send<{ ok: boolean }>("POST", `/api/studies/${encodeURIComponent(id)}/quiz`, { chapter: ch, lines, clean }),
  studyDelete: (id: string) => send<{ ok: boolean }>("DELETE", `/api/studies/${encodeURIComponent(id)}`),
  /** Import a Lichess study (by link) or pasted PGN; the error carries Lichess's or the parser's reason. */
  studyImport: async (body: { url?: string; pgn?: string; title?: string }) => {
    const r = await fetch("/api/studies/import", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : `Import failed (${r.status})`);
    return d as { id: string; title: string; chapters: number };
  },
  /** Import new games from Lichess; `full` sweeps the whole history for any game that's missing. */
  sync: (full = false) => send<SyncResult>("POST", `/api/sync${full ? "?full=true" : ""}`),
  endgameBooks: () => get<EndgameBook[]>("/api/endgames/books"),
  /** `prove`: a test, where the play-out is the side my answer commits me to (and the verdict waits until it's played). */
  quizAnswer: (id: string, answer: string, prove = false) =>
    send<EndgameQuizResult>("POST", `/api/endgames/quiz/${id}/answer`, { answer, prove }),
  endgameVariant: (studyId: string) => send<{ id: string }>("POST", `/api/endgames/variant/${encodeURIComponent(studyId)}`),
  endgameStudy: (id: string) => get<StudyDetail>(`/api/endgames/studies/${encodeURIComponent(id)}`),
  endgamePlay: (study_id: string, moves: string[], mode: "train" | "test") =>
    send<PlayResult>("POST", "/api/endgames/play", { study_id, moves, mode }),
  endgameHint: (study_id: string, moves: string[]) =>
    send<{ best_uci: string | null; best_san?: string; outcome?: string; text?: string; n_good?: number }>(
      "POST", "/api/endgames/hint", { study_id, moves }),
  endgameAttempt: (a: { study_id: string; mode: "train" | "test"; result: "success" | "failed" | "abandoned";
    my_moves: number; hints: number; mistakes: number }) =>
    send<{ ok: boolean; review: { streak: number; interval_days: number; due: string } | null }>(
      "POST", "/api/endgames/attempts", a),
  openingSummary: (f: Filters) => get<OpeningSummary>(withFilters("/api/openings/summary", f)),
  openingTree: (color: Side, path: string[], f: Filters) =>
    get<TreeNode>(withFilters("/api/openings/tree", f, { color, path: path.join(",") })),
  openingLeaks: (f: Filters) => get<Leak[]>(withFilters("/api/openings/leaks", f)),
  openingSuggestions: (color: Side, path: string[], f: Filters) =>
    get<Suggestions>(withFilters("/api/openings/suggestions", f, { color, path: path.join(",") })),
  repertoire: (color?: Side) => get<RepertoireItem[]>(`/api/repertoire${color ? `?color=${color}` : ""}`),
  /** Adds a line; a shorter line it continues grows in place (`extended`: that line before). */
  addRepertoire: (item: { color: Side; path: string[]; name?: string; source?: "adopted" | "current"; note?: string; keep_both?: boolean }) =>
    send<{ ok: boolean; id: number; san_line: string; name: string | null; extended: string | null; undo: RepUndo }>("POST", "/api/repertoire", item),
  /** remove: the last move of `path` and everything after it; replace: my move at the end of `path` becomes `new_path`. */
  repEdit: (b: { op: "remove" | "replace"; color: Side; path: string[]; new_path?: string[] }) =>
    send<{ removed: string[]; kept?: string | null; added?: string; undo: RepUndo }>("POST", "/api/repertoire/edit", b),
  repUndo: (u: RepUndo) => send<{ ok: boolean }>("POST", "/api/repertoire/undo", u),
  repChapters: (color: Side) => get<{ chapters: RepChapter[] }>(`/api/repertoire/chapters?color=${color}`),
  repMoveLines: (ids: number[], chapter: string) =>
    send<{ chapter: string; undo: RepUndo }>("POST", "/api/repertoire/chapters/move", { ids, chapter }),
  repRenameChapter: (color: Side, old: string, name: string) =>
    send<{ chapter: string; undo: RepUndo }>("POST", "/api/repertoire/chapters/rename", { color, old, new: name }),
  repRegroup: (color: Side) => send<{ undo: RepUndo }>("POST", "/api/repertoire/chapters/regroup", { color }),
  repFixes: (color?: Side, open = false) =>
    get<{ fixes: RepFix[] }>(`/api/repertoire/fixes?${new URLSearchParams({ ...(color ? { color } : {}), ...(open ? { open: "true" } : {}) })}`),
  repFix: (journalId: number) => get<RepFix>(`/api/repertoire/fix/${journalId}`),
  openingPuzzles: () => get<OpeningPuzzleInfo>("/api/tactics/openings"),
  repConflicts: (color: Side) => get<{ conflicts: RepConflict[] }>(`/api/repertoire/conflicts?color=${color}`),
  repResolveConflict: (color: Side, epd: string, keep: string) =>
    send<{ text: string; undo: RepUndo }>("POST", "/api/repertoire/conflicts/resolve", { color, epd, keep }),
  repKeepConflict: (color: Side, epd: string, ok = true) =>
    send<{ ok: boolean }>("POST", "/api/repertoire/conflicts/keep", { color, epd, ok }),
  repApplyFix: (journalId: number, chapter?: string | null) =>
    send<{ id: number; san_line: string; chapter: string | null; undo: RepUndo; extended: string | null; kind: string }>(
      "POST", `/api/repertoire/fix/${journalId}`, { chapter: chapter ?? null }),
  repRename: (id: number, name: string) => send<{ name: string | null }>("PATCH", `/api/repertoire/line/${id}`, { name }),
  deleteRepertoire: (id: number) => send<{ deleted: number }>("DELETE", `/api/repertoire/${id}`),
  meta: () => get<Meta>("/api/meta"),
  profile: () => get<Profile>("/api/profile"),
  forgetToken: () => send<Profile>("DELETE", "/api/profile/token"),
  ratings: (speed: string) => get<import("./components/RatingChart").RatingPoint[]>(`/api/games/ratings?speed=${speed}`),
  gamesSummary: (f: Filters) => get<GamesSummary>(`/api/games/summary?${filterQuery(f)}`),
  squareStats: (mode?: SquareMode, orientation?: Side) => {
    const p = new URLSearchParams();
    if (mode) p.set("mode", mode);
    if (orientation) p.set("orientation", orientation);
    return get<SquareStats>(`/api/squares/stats?${p}`);
  },
  saveSquareAttempts: async (attempts: SquareAttempt[]) => {
    const r = await fetch("/api/squares/attempts", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(attempts),
    });
    if (!r.ok) throw new Error(`save failed: ${r.status}`);
    return r.json() as Promise<{ saved: number }>;
  },
};
