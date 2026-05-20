import { useEffect, useMemo, useState } from 'react';

type RawQuestion = {
  number: number;
  subject: string;
  topic?: string;
  question: string;
  choices: string[];
  answer: number;
  answerText: string;
  answerExplanation: string;
  choiceExplanations?: string[];
  studyGuide?: StudyGuide;
  image?: string;
  images?: string[];
};

type StudyGuide = {
  title: string;
  importance: '상' | '중' | '하';
  importanceReason: string;
  conceptSummary: string;
  memorizationPoints: string[];
  examPatterns: string[];
  memoryTip: string;
};

type ExamRound = {
  round: number;
  title: string;
  questions: RawQuestion[];
};

type Question = RawQuestion & {
  id: string;
  round: number;
  roundTitle: string;
};

type Result = {
  solved: number;
  correct: number;
  guessedCorrect?: number;
};

type MockAnswer = {
  selectedChoice: number;
  correct: boolean;
  guessed: boolean;
};

type MockAnswerMap = Record<string, MockAnswer>;

type MockResultSubjectStat = {
  subject: string;
  total: number;
  solved: number;
  correct: number;
  score: number;
  passedMinimum: boolean;
};

type MockReviewReason = 'wrong' | 'guessedCorrect' | 'both';

type MockResultLog = {
  id: string;
  createdAt: string;
  kind: MockKind;
  round?: number;
  total: number;
  solved: number;
  correct: number;
  guessedCorrect: number;
  score: number;
  passed: boolean;
  subjectStats: MockResultSubjectStat[];
  reviewQuestionIds: string[];
  reviewReasons: Record<string, MockReviewReason>;
};

type StoredSession = {
  selectedRounds?: number[];
  selectedSubject?: string;
  practiceMode?: PracticeMode;
  currentQuestionId?: string;
  mockKind?: MockKind;
  mockRound?: number;
  mockQuestionIds?: string[];
  mockIndex?: number;
  result?: Result;
  selectedChoice?: number | null;
  guessedAnswer?: boolean;
  checked?: boolean;
  mockAnswers?: MockAnswerMap;
};

type QuestionHistory = {
  attempts: number;
  correct: number;
  wrong: number;
  guessedCorrect?: number;
  streak: number;
  lastAnsweredAt: string;
  lastChoice: number;
  lastWasGuess?: boolean;
};

type HistoryMap = Record<string, QuestionHistory>;

type SubjectStat = {
  subject: string;
  total: number;
  attempted: number;
  correct: number;
  wrong: number;
  guessedCorrect: number;
  accuracy: number | null;
};

type PracticeMode = 'all' | 'review' | 'frequentWrong' | 'recentWrong' | 'guessedCorrect' | 'unseen';
type MockKind = 'round' | 'balanced';

const WRONG_IDS_KEY = 'jungcheogi-wrong-ids';
const HISTORY_KEY = 'jungcheogi-question-history';
const SUBJECT_STATS_COLLAPSED_KEY = 'jungcheogi-subject-stats-collapsed';
const SESSION_KEY = 'jungcheogi-session-state';
const MOCK_RESULTS_KEY = 'jungcheogi-mock-results';

const examModules = import.meta.glob('../data/exams/round*.json', {
  eager: true,
  import: 'default',
}) as Record<string, ExamRound>;

const exams = Object.entries(examModules)
  .filter(([path]) => /\/round\d+\.json$/.test(path))
  .map(([, exam]) => exam)
  .sort((left, right) => left.round - right.round);
const imageUrls = import.meta.glob(
  [
    '../assets/exam/*.svg',
    '../assets/exam/*.png',
    '../assets/exam/*.jpg',
    '../assets/exam/*.jpeg',
    '../assets/exam/*.webp',
    '../assets/exam/*.gif',
  ],
  {
    eager: true,
    query: '?url',
    import: 'default',
  },
) as Record<string, string>;

const missingImagePaths = new Set<string>();

function resolveImage(path?: string) {
  if (!path) return undefined;
  const imageUrl = imageUrls[`../${path}`];
  if (!imageUrl && !missingImagePaths.has(path)) {
    missingImagePaths.add(path);
    console.warn(`Missing exam image asset: ${path}`);
  }
  return imageUrl;
}

function getQuestionImagePaths(question: RawQuestion) {
  const paths: string[] = [];
  if (question.image) paths.push(question.image);

  const images = question.images ?? [];
  if (!question.image && images.length !== 4) {
    paths.push(...(images.length === 5 ? images.slice(0, 1) : images));
  }

  return paths;
}

function getChoiceImagePath(question: RawQuestion, choiceIndex: number) {
  const images = question.images ?? [];
  if (images.length === 4) return images[choiceIndex];
  if (images.length === 5) return images[choiceIndex + 1];
  return undefined;
}

function resolveImages(paths: string[]) {
  return paths.map((path) => resolveImage(path)).filter((path): path is string => Boolean(path));
}

const allQuestions: Question[] = exams.flatMap((exam) =>
  exam.questions.map((question) => ({
    ...question,
    id: `round${exam.round}-${question.number}`,
    round: exam.round,
    roundTitle: exam.title,
  })),
);
const questionById = new Map(allQuestions.map((question) => [question.id, question]));

function readStoredJson<T>(key: string, fallback: T): T {
  try {
    const saved = localStorage.getItem(key);
    return saved ? (JSON.parse(saved) as T) : fallback;
  } catch {
    return fallback;
  }
}

function pickRandom<T>(items: T[]) {
  return items[Math.floor(Math.random() * items.length)];
}

function shuffle<T>(items: T[]) {
  const next = [...items];
  for (let index = next.length - 1; index > 0; index -= 1) {
    const swapIndex = Math.floor(Math.random() * (index + 1));
    [next[index], next[swapIndex]] = [next[swapIndex], next[index]];
  }
  return next;
}

function createId() {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) {
    return crypto.randomUUID();
  }
  return `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function formatDateTime(value: string) {
  return new Intl.DateTimeFormat('ko-KR', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value));
}

function mockKindLabel(kind: MockKind, round?: number) {
  return kind === 'round' ? `${round ?? '-'}회차 순서` : '균형 랜덤 100';
}

function reviewReasonLabel(reason: MockReviewReason) {
  if (reason === 'wrong') return '오답';
  if (reason === 'guessedCorrect') return '찍맞';
  return '오답+찍맞';
}

function isCodeLikeLine(line: string) {
  const trimmed = line.trim();
  if (!trimmed) return false;
  return (
    /^#include\b/.test(trimmed) ||
    /^(public|private|protected|static|class|struct|int|char|float|double|void|for|while|if|else|switch|case|break|return)\b/.test(
      trimmed,
    ) ||
    /^(SELECT|FROM|WHERE|GROUP BY|ORDER BY|GRANT|REVOKE|CREATE|DELETE|DROP|UPDATE|INSERT)\b/i.test(trimmed) ||
    /^(print|printf|scanf|System\.out\.print)/.test(trimmed) ||
    /^[{}();]+$/.test(trimmed) ||
    /[{};]$/.test(trimmed) ||
    /^[A-Za-z_][\w\s,[\]]*=/.test(trimmed) ||
    /^[A-Za-z0-9_()[\]\s+\-*/%<>=!&|.]+(?:&&|\|\||<<|>>|<=|>=|==|!=)[A-Za-z0-9_()[\]\s+\-*/%<>=!&|.]+$/.test(
      trimmed,
    )
  );
}

function splitCodeStatements(source: string) {
  const statements: string[] = [];

  for (const sourceLine of source.split('\n')) {
    let current = '';
    let parenDepth = 0;
    let stringQuote = '';

    for (const char of sourceLine.trim()) {
      if (stringQuote) {
        current += char;
        if (char === stringQuote) stringQuote = '';
        continue;
      }

      if (char === '"' || char === "'" || char === '`') {
        stringQuote = char;
        current += char;
        continue;
      }

      if (char === '(') parenDepth += 1;
      if (char === ')') parenDepth = Math.max(0, parenDepth - 1);

      if (parenDepth === 0 && char === '{') {
        current = `${current.trimEnd()} {`;
        if (current.trim()) statements.push(current.trim());
        current = '';
        continue;
      }

      if (parenDepth === 0 && char === '}') {
        if (current.trim()) statements.push(current.trim());
        statements.push('}');
        current = '';
        continue;
      }

      current += char;

      if (parenDepth === 0 && char === ';') {
        statements.push(current.trim());
        current = '';
      }
    }

    if (current.trim()) statements.push(current.trim());
  }

  return statements.flatMap((statement) => {
    const controlWithBody = statement.match(/^((?:for|while|if|else if)\s*\(.+\))\s+(.+;)$/);
    if (controlWithBody) return [controlWithBody[1], controlWithBody[2]];
    const elseWithBody = statement.match(/^(else)\s+(.+;)$/);
    if (elseWithBody) return [elseWithBody[1], elseWithBody[2]];
    return statement;
  });
}

function formatCodeBlock(source: string) {
  const statements = splitCodeStatements(source);
  const formatted: string[] = [];
  const unbracedControls: Array<{ type: 'for' | 'while' | 'if' | 'else-if' | 'else'; consumed: boolean }> = [];
  let blockIndent = 0;

  function isElseStatement(statement: string) {
    return /^else(?:\b|\s+if\b)/.test(statement);
  }

  function isUnbracedControl(statement: string) {
    if (statement.endsWith('{')) return false;
    if (/^(for|while|if|else if)\s*\(.+\)$/.test(statement)) return true;
    return statement === 'else';
  }

  function controlType(statement: string): 'for' | 'while' | 'if' | 'else-if' | 'else' {
    if (statement.startsWith('for')) return 'for';
    if (statement.startsWith('while')) return 'while';
    if (statement.startsWith('else if')) return 'else-if';
    if (statement.startsWith('if')) return 'if';
    return 'else';
  }

  function closeConsumedControls() {
    while (unbracedControls.at(-1)?.consumed) {
      unbracedControls.pop();
    }
  }

  for (const statement of statements) {
    const trimmed = statement.trim();
    if (!trimmed) continue;
    const elseStatement = isElseStatement(trimmed);

    if (elseStatement && unbracedControls.at(-1)?.consumed) {
      unbracedControls.pop();
    } else {
      closeConsumedControls();
    }

    if (trimmed === '}' || trimmed.startsWith('} ')) {
      closeConsumedControls();
      blockIndent = Math.max(0, blockIndent - 1);
    }

    let lineIndent = blockIndent + unbracedControls.length;

    if (/^(case\b.+:|default:)$/.test(trimmed)) {
      lineIndent = Math.max(0, blockIndent - 1);
    }

    formatted.push(`${'  '.repeat(lineIndent)}${trimmed}`);

    if (trimmed.endsWith('{')) {
      blockIndent += 1;
      continue;
    }

    if (isUnbracedControl(trimmed)) {
      if (unbracedControls.length) {
        unbracedControls[unbracedControls.length - 1].consumed = true;
      }
      unbracedControls.push({ type: controlType(trimmed), consumed: false });
      continue;
    }

    if (/^(case\b.+:|default:)$/.test(trimmed)) {
      blockIndent += 1;
    } else if (unbracedControls.length) {
      unbracedControls[unbracedControls.length - 1].consumed = true;
    }
  }

  return formatted.join('\n');
}

function normalizeDisplayText(text: string) {
  return text.replace(/\\r\\n|\\n|\\r/g, '\n').replace(/\\t/g, '  ');
}

function renderQuestionText(text: string) {
  const lines = normalizeDisplayText(text).split('\n');
  const blocks: Array<{ type: 'text' | 'code'; content: string }> = [];
  let textLines: string[] = [];
  let codeLines: string[] = [];
  let inCode = false;

  function flushText() {
    const content = textLines.join('\n').trim();
    if (content) blocks.push({ type: 'text', content });
    textLines = [];
  }

  function flushCode() {
    const content = codeLines.join('\n').trim();
    if (content) blocks.push({ type: 'code', content });
    codeLines = [];
  }

  for (const line of lines) {
    const codeLike = isCodeLikeLine(line);

    if (codeLike) {
      if (!inCode) {
        flushText();
        inCode = true;
      }
      codeLines.push(line.trimEnd());
      continue;
    }

    if (inCode) {
      if (!line.trim()) {
        continue;
      }
      flushCode();
      inCode = false;
    }

    textLines.push(line);
  }

  if (inCode) {
    flushCode();
  } else {
    flushText();
  }

  return (
    <div className="question-text">
      {blocks.map((block, index) =>
        block.type === 'code' ? (
          <pre key={`code-${index}`} className="code-block">
            <code>{formatCodeBlock(block.content)}</code>
          </pre>
        ) : (
          <div key={`text-${index}`} className="question-copy">
            {block.content.split('\n\n').map((paragraph, paragraphIndex) => (
              <p key={`paragraph-${index}-${paragraphIndex}`}>{paragraph}</p>
            ))}
          </div>
        ),
      )}
    </div>
  );
}

function subjectStatus(stat: SubjectStat) {
  if (stat.attempted === 0) return { label: '미풀이', tone: 'muted' };
  if ((stat.accuracy ?? 0) < 40) return { label: '과락 위험', tone: 'danger' };
  if ((stat.accuracy ?? 0) < 70) return { label: '보강 필요', tone: 'warning' };
  return { label: '안정권', tone: 'safe' };
}

function reviewStatus(history?: QuestionHistory) {
  if (!history) return { label: '미풀이', tone: 'muted' };
  const needsReview = (history.wrong > 0 || (history.guessedCorrect ?? 0) > 0) && history.streak < 2;
  if (history.wrong > 0 && history.streak === 0) return { label: '틀림', tone: 'danger' };
  if ((history.guessedCorrect ?? 0) > 0 && history.streak === 0) return { label: '찍맞 · 복습', tone: 'warning' };
  if (history.wrong > 0 && history.streak === 1) return { label: '다시 맞힘', tone: 'warning' };
  if (needsReview) return { label: '복습 중', tone: 'warning' };
  if ((history.wrong > 0 || (history.guessedCorrect ?? 0) > 0) && history.streak >= 2) {
    return { label: '완료', tone: 'safe' };
  }
  return { label: '정답', tone: 'safe' };
}

function matchesPracticeMode(question: Question, mode: PracticeMode, history: HistoryMap, wrongIds: string[]) {
  const item = history[question.id];
  if (mode === 'all') return true;
  if (mode === 'review') return wrongIds.includes(question.id);
  if (mode === 'frequentWrong') return (item?.wrong ?? 0) >= 2;
  if (mode === 'recentWrong') return wrongIds.includes(question.id) && (item?.wrong ?? 0) > 0 && item?.lastAnsweredAt;
  if (mode === 'guessedCorrect') return (item?.guessedCorrect ?? 0) > 0 && item.streak < 2;
  if (mode === 'unseen') return !item;
  return true;
}

function buildMockResultLog(kind: MockKind, round: number, questions: Question[], answers: MockAnswerMap): MockResultLog {
  const total = questions.length;
  const solved = questions.filter((question) => answers[question.id]).length;
  const correct = questions.filter((question) => answers[question.id]?.correct).length;
  const guessedCorrect = questions.filter((question) => answers[question.id]?.correct && answers[question.id]?.guessed).length;
  const reviewReasons: Record<string, MockReviewReason> = {};

  questions.forEach((question) => {
    const answer = answers[question.id];
    if (!answer) return;
    if (!answer.correct) {
      reviewReasons[question.id] = 'wrong';
      return;
    }
    if (answer.guessed) {
      reviewReasons[question.id] = 'guessedCorrect';
    }
  });

  const subjectStats = Array.from(new Set(questions.map((question) => question.subject)))
    .sort()
    .map((subject) => {
      const subjectQuestions = questions.filter((question) => question.subject === subject);
      const subjectSolved = subjectQuestions.filter((question) => answers[question.id]).length;
      const subjectCorrect = subjectQuestions.filter((question) => answers[question.id]?.correct).length;
      const score = subjectQuestions.length ? Math.round((subjectCorrect / subjectQuestions.length) * 100) : 0;
      return {
        subject,
        total: subjectQuestions.length,
        solved: subjectSolved,
        correct: subjectCorrect,
        score,
        passedMinimum: score >= 40,
      };
    });

  const score = total ? Math.round((correct / total) * 100) : 0;

  return {
    id: createId(),
    createdAt: new Date().toISOString(),
    kind,
    round: kind === 'round' ? round : undefined,
    total,
    solved,
    correct,
    guessedCorrect,
    score,
    passed: score >= 60 && subjectStats.every((stat) => stat.passedMinimum),
    subjectStats,
    reviewQuestionIds: Object.keys(reviewReasons),
    reviewReasons,
  };
}

function App() {
  const [storedSession] = useState<StoredSession>(() => readStoredJson<StoredSession>(SESSION_KEY, {}));
  const [selectedRounds, setSelectedRounds] = useState<number[]>(
    () => storedSession.selectedRounds?.filter((round) => exams.some((exam) => exam.round === round)) ?? exams.map((exam) => exam.round),
  );
  const [selectedSubject, setSelectedSubject] = useState(() => storedSession.selectedSubject ?? '전체');
  const [practiceMode, setPracticeMode] = useState<PracticeMode>(() => storedSession.practiceMode ?? 'all');
  const [wrongIds, setWrongIds] = useState<string[]>(() => readStoredJson<string[]>(WRONG_IDS_KEY, []));
  const [history, setHistory] = useState<HistoryMap>(() => readStoredJson<HistoryMap>(HISTORY_KEY, {}));
  const [current, setCurrent] = useState<Question>(
    () => questionById.get(storedSession.currentQuestionId ?? '') ?? pickRandom(allQuestions),
  );
  const [mockQuestions, setMockQuestions] = useState<Question[]>(() =>
    (storedSession.mockQuestionIds ?? []).map((id) => questionById.get(id)).filter((question): question is Question => Boolean(question)),
  );
  const [mockRound, setMockRound] = useState<number>(() =>
    exams.some((exam) => exam.round === storedSession.mockRound) ? Number(storedSession.mockRound) : (exams[0]?.round ?? 1),
  );
  const [mockKind, setMockKind] = useState<MockKind>(() => storedSession.mockKind ?? 'round');
  const [mockIndex, setMockIndex] = useState(() => storedSession.mockIndex ?? 0);
  const [subjectStatsCollapsed, setSubjectStatsCollapsed] = useState<boolean>(() =>
    readStoredJson<boolean>(SUBJECT_STATS_COLLAPSED_KEY, false),
  );
  const [selectedChoice, setSelectedChoice] = useState<number | null>(() => storedSession.selectedChoice ?? null);
  const [guessedAnswer, setGuessedAnswer] = useState(() => storedSession.guessedAnswer ?? false);
  const [checked, setChecked] = useState(() => storedSession.checked ?? false);
  const [result, setResult] = useState<Result>(() => storedSession.result ?? { solved: 0, correct: 0 });
  const [mockAnswers, setMockAnswers] = useState<MockAnswerMap>(() => storedSession.mockAnswers ?? {});
  const [mockResultLogs, setMockResultLogs] = useState<MockResultLog[]>(() =>
    readStoredJson<MockResultLog[]>(MOCK_RESULTS_KEY, []),
  );
  const [viewMode, setViewMode] = useState<'quiz' | 'mockLogs'>('quiz');

  const subjects = useMemo(
    () => ['전체', ...Array.from(new Set(allQuestions.map((question) => question.subject))).sort()],
    [],
  );

  const pool = useMemo(() => {
    return allQuestions.filter((question) => {
      const matchesRound = selectedRounds.includes(question.round);
      const matchesSubject = selectedSubject === '전체' || question.subject === selectedSubject;
      const matchesMode = matchesPracticeMode(question, practiceMode, history, wrongIds);
      return matchesRound && matchesSubject && matchesMode;
    });
  }, [selectedRounds, selectedSubject, practiceMode, history, wrongIds]);

  const activeQuestion = mockQuestions[mockIndex] ?? current;
  const isMockMode = mockQuestions.length > 0;
  const questionImageUrls = resolveImages(getQuestionImagePaths(activeQuestion));
  const isCorrect = selectedChoice === activeQuestion.answer;
  const accuracy = result.solved ? Math.round((result.correct / result.solved) * 100) : 0;

  useEffect(() => {
    window.scrollTo({ top: 0, left: 0, behavior: 'smooth' });
  }, [activeQuestion.id]);

  const subjectStats = useMemo<SubjectStat[]>(() => {
    return subjects
      .filter((subject) => subject !== '전체')
      .map((subject) => {
        const questions = allQuestions.filter(
          (question) => selectedRounds.includes(question.round) && question.subject === subject,
        );
        const totals = questions.reduce(
          (acc, question) => {
            const item = history[question.id];
            if (!item) return acc;
            acc.attempted += item.attempts;
            acc.correct += item.correct;
            acc.wrong += item.wrong;
            acc.guessedCorrect += item.guessedCorrect ?? 0;
            return acc;
          },
          { attempted: 0, correct: 0, wrong: 0, guessedCorrect: 0 },
        );

        return {
          subject,
          total: questions.length,
          attempted: totals.attempted,
          correct: totals.correct,
          wrong: totals.wrong,
          guessedCorrect: totals.guessedCorrect,
          accuracy: totals.attempted ? Math.round((totals.correct / totals.attempted) * 100) : null,
        };
      });
  }, [history, selectedRounds, subjects]);

  const weakSubject = useMemo(() => {
    const attempted = subjectStats.filter((stat) => stat.attempted > 0);
    if (!attempted.length) return subjectStats.find((stat) => stat.total > 0);
    return [...attempted].sort((left, right) => {
      const accuracyDiff = (left.accuracy ?? 0) - (right.accuracy ?? 0);
      if (accuracyDiff !== 0) return accuracyDiff;
      return right.wrong - left.wrong;
    })[0];
  }, [subjectStats]);

  useEffect(() => {
    if (mockIndex >= mockQuestions.length && mockQuestions.length > 0) {
      setMockIndex(0);
    }
  }, [mockIndex, mockQuestions.length]);

  useEffect(() => {
    const session: StoredSession = {
      selectedRounds,
      selectedSubject,
      practiceMode,
      currentQuestionId: current.id,
      mockKind,
      mockRound,
      mockQuestionIds: mockQuestions.map((question) => question.id),
      mockIndex,
      result,
      selectedChoice,
      guessedAnswer,
      checked,
      mockAnswers,
    };
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  }, [
    selectedRounds,
    selectedSubject,
    practiceMode,
    current,
    mockKind,
    mockRound,
    mockQuestions,
    mockIndex,
    result,
    selectedChoice,
    guessedAnswer,
    checked,
    mockAnswers,
  ]);

  function persistWrongIds(next: string[]) {
    setWrongIds(next);
    localStorage.setItem(WRONG_IDS_KEY, JSON.stringify(next));
  }

  function persistHistory(next: HistoryMap) {
    setHistory(next);
    localStorage.setItem(HISTORY_KEY, JSON.stringify(next));
  }

  function persistMockResultLogs(next: MockResultLog[]) {
    setMockResultLogs(next);
    localStorage.setItem(MOCK_RESULTS_KEY, JSON.stringify(next));
  }

  function finishMockExam({ saveLog }: { saveLog: boolean }) {
    if (saveLog && mockQuestions.length > 0 && Object.keys(mockAnswers).length > 0) {
      const log = buildMockResultLog(mockKind, mockRound, mockQuestions, mockAnswers);
      persistMockResultLogs([log, ...mockResultLogs].slice(0, 50));
    }

    setMockQuestions([]);
    setMockIndex(0);
    setSelectedChoice(null);
    setGuessedAnswer(false);
    setChecked(false);
    setMockAnswers({});
  }

  function chooseNext(nextPool = pool) {
    if (isMockMode) {
      if (mockIndex + 1 < mockQuestions.length) {
        setMockIndex((previous) => previous + 1);
        setSelectedChoice(null);
        setGuessedAnswer(false);
        setChecked(false);
      } else {
        finishMockExam({ saveLog: true });
        setViewMode('mockLogs');
      }
      return;
    }

    if (nextPool.length === 0) return;
    const candidates = nextPool.length === 1 ? nextPool : nextPool.filter((question) => question.id !== activeQuestion.id);
    setCurrent(pickRandom(candidates.length ? candidates : nextPool));
    setSelectedChoice(null);
    setGuessedAnswer(false);
    setChecked(false);
  }

  function toggleRound(round: number) {
    const nextRounds = selectedRounds.includes(round)
      ? selectedRounds.filter((item) => item !== round)
      : [...selectedRounds, round].sort();
    setSelectedRounds(nextRounds);

    const nextPool = allQuestions.filter((question) => {
      const matchesRound = nextRounds.includes(question.round);
      const matchesSubject = selectedSubject === '전체' || question.subject === selectedSubject;
      const matchesMode = matchesPracticeMode(question, practiceMode, history, wrongIds);
      return matchesRound && matchesSubject && matchesMode;
    });
    if (!isMockMode && !nextPool.some((question) => question.id === activeQuestion.id)) {
      chooseNext(nextPool);
    }
  }

  function changeSubject(subject: string) {
    setSelectedSubject(subject);
    const nextPool = allQuestions.filter((question) => {
      const matchesRound = selectedRounds.includes(question.round);
      const matchesSubject = subject === '전체' || question.subject === subject;
      const matchesMode = matchesPracticeMode(question, practiceMode, history, wrongIds);
      return matchesRound && matchesSubject && matchesMode;
    });
    if (!isMockMode && !nextPool.some((question) => question.id === activeQuestion.id)) {
      chooseNext(nextPool);
    }
  }

  function changePracticeMode(mode: PracticeMode) {
    setPracticeMode(mode);
    const nextPool = allQuestions.filter((question) => {
      const matchesRound = selectedRounds.includes(question.round);
      const matchesSubject = selectedSubject === '전체' || question.subject === selectedSubject;
      const matchesMode = matchesPracticeMode(question, mode, history, wrongIds);
      return matchesRound && matchesSubject && matchesMode;
    });
    if (!isMockMode && !nextPool.some((question) => question.id === activeQuestion.id)) {
      chooseNext(nextPool);
    }
  }

  function checkAnswer() {
    if (selectedChoice === null || checked) return;

    const previousHistory = history[activeQuestion.id];
    const guessedCorrect = isCorrect && guessedAnswer;
    const currentHistory = {
      attempts: (previousHistory?.attempts ?? 0) + 1,
      correct: (previousHistory?.correct ?? 0) + (isCorrect ? 1 : 0),
      wrong: (previousHistory?.wrong ?? 0) + (isCorrect ? 0 : 1),
      guessedCorrect: (previousHistory?.guessedCorrect ?? 0) + (guessedCorrect ? 1 : 0),
      streak: isCorrect && !guessedAnswer ? (previousHistory?.streak ?? 0) + 1 : 0,
      lastAnsweredAt: new Date().toISOString(),
      lastChoice: selectedChoice,
      lastWasGuess: guessedAnswer,
    };
    const nextHistory = {
      ...history,
      [activeQuestion.id]: currentHistory,
    };
    const needsReview = (currentHistory.wrong > 0 || currentHistory.guessedCorrect > 0) && currentHistory.streak < 2;
    const nextWrongIds = needsReview
      ? Array.from(new Set([...wrongIds, activeQuestion.id]))
      : wrongIds.filter((id) => id !== activeQuestion.id);

    persistWrongIds(nextWrongIds);
    persistHistory(nextHistory);
    if (isMockMode) {
      setMockAnswers((previous) => ({
        ...previous,
        [activeQuestion.id]: {
          selectedChoice,
          correct: isCorrect,
          guessed: guessedAnswer,
        },
      }));
    }
    setChecked(true);
    setResult((previous) => ({
      solved: previous.solved + 1,
      correct: previous.correct + (isCorrect ? 1 : 0),
      guessedCorrect: (previous.guessedCorrect ?? 0) + (guessedCorrect ? 1 : 0),
    }));
  }

  function resetSession() {
    setResult({ solved: 0, correct: 0 });
    setSelectedChoice(null);
    setGuessedAnswer(false);
    setChecked(false);
    setMockAnswers({});
  }

  function resetSavedSession() {
    setMockQuestions([]);
    setMockIndex(0);
    setMockAnswers({});
    setResult({ solved: 0, correct: 0 });
    setSelectedChoice(null);
    setGuessedAnswer(false);
    setChecked(false);
    setCurrent(pickRandom(pool.length ? pool : allQuestions));
    localStorage.removeItem(SESSION_KEY);
  }

  function startMockExam() {
    const questions =
      mockKind === 'round'
        ? allQuestions
            .filter((question) => question.round === mockRound)
            .sort((left, right) => left.number - right.number)
        : subjects
            .filter((subject) => subject !== '전체')
            .flatMap((subject) => {
              const candidates = allQuestions.filter(
                (question) => selectedRounds.includes(question.round) && question.subject === subject,
              );
              return shuffle(candidates).slice(0, 20);
            });

    if (!questions.length) return;
    setMockQuestions(mockKind === 'round' ? questions : shuffle(questions));
    setMockIndex(0);
    setMockAnswers({});
    setResult({ solved: 0, correct: 0 });
    setSelectedChoice(null);
    setGuessedAnswer(false);
    setChecked(false);
    setViewMode('quiz');
  }

  function stopMockExam() {
    finishMockExam({ saveLog: true });
    setViewMode('mockLogs');
  }

  function clearWrongNotes() {
    persistWrongIds([]);
    if (practiceMode !== 'all') {
      setPracticeMode('all');
    }
  }

  function clearLearningHistory() {
    persistHistory({});
    persistWrongIds([]);
    if (practiceMode !== 'all') {
      setPracticeMode('all');
    }
  }

  function clearMockResultLogs() {
    persistMockResultLogs([]);
  }

  function startReviewFromMockLog(log: MockResultLog) {
    const reviewQuestions = log.reviewQuestionIds
      .map((id) => questionById.get(id))
      .filter((question): question is Question => Boolean(question));
    if (!reviewQuestions.length) return;

    const rounds = Array.from(new Set(reviewQuestions.map((question) => question.round))).sort();
    persistWrongIds(Array.from(new Set([...wrongIds, ...log.reviewQuestionIds])));
    setSelectedRounds(rounds);
    setSelectedSubject('전체');
    setPracticeMode('review');
    setCurrent(reviewQuestions[0]);
    setSelectedChoice(null);
    setGuessedAnswer(false);
    setChecked(false);
    setViewMode('quiz');
  }

  function toggleSubjectStatsCollapsed() {
    const next = !subjectStatsCollapsed;
    setSubjectStatsCollapsed(next);
    localStorage.setItem(SUBJECT_STATS_COLLAPSED_KEY, JSON.stringify(next));
  }

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <div>
          <p className="eyebrow">CBT Practice</p>
          <h1>정보처리기사 랜덤문제</h1>
        </div>

        <section className="control-section">
          <h2>회차</h2>
          <div className="round-list">
            {exams.map((exam) => (
              <label key={exam.round} className="check-row">
                <input
                  type="checkbox"
                  checked={selectedRounds.includes(exam.round)}
                  onChange={() => toggleRound(exam.round)}
                />
                <span>{exam.round}회차</span>
              </label>
            ))}
          </div>
        </section>

        <section className="control-section">
          <h2>과목</h2>
          <select value={selectedSubject} onChange={(event) => changeSubject(event.target.value)}>
            {subjects.map((subject) => (
              <option key={subject} value={subject}>
                {subject}
              </option>
            ))}
          </select>
        </section>

        <section className="control-section">
          <h2>학습 모드</h2>
          <select value={practiceMode} onChange={(event) => changePracticeMode(event.target.value as PracticeMode)}>
            <option value="all">전체 랜덤</option>
            <option value="review">복습 필요</option>
            <option value="frequentWrong">많이 틀린 문제</option>
            <option value="recentWrong">최근 틀린 문제</option>
            <option value="guessedCorrect">찍어서 맞춘 문제</option>
            <option value="unseen">미풀이 문제</option>
          </select>
        </section>

        <section className="stats-grid">
          <div>
            <span>풀이</span>
            <strong>{result.solved}</strong>
          </div>
          <div>
            <span>정답률</span>
            <strong>{accuracy}%</strong>
          </div>
          <div>
            <span>복습노트</span>
            <strong>{wrongIds.length}</strong>
          </div>
          <div>
            <span>찍맞</span>
            <strong>{result.guessedCorrect ?? 0}</strong>
          </div>
        </section>

        <section className="mock-panel">
          <h2>실전 모의고사</h2>
          {isMockMode ? (
            <div className="mock-state">
              <span>
                {mockKind === 'round' ? `${mockRound}회차` : '균형 랜덤'} {mockIndex + 1}/{mockQuestions.length}
              </span>
              <button type="button" className="ghost-button" onClick={stopMockExam}>
                종료
              </button>
            </div>
          ) : (
            <div className="mock-start">
              <select value={mockKind} onChange={(event) => setMockKind(event.target.value as MockKind)}>
                <option value="round">회차 순서</option>
                <option value="balanced">균형 랜덤 100</option>
              </select>
              <select value={mockRound} onChange={(event) => setMockRound(Number(event.target.value))}>
                {exams.map((exam) => (
                  <option key={exam.round} value={exam.round}>
                    {exam.round}회차
                  </option>
                ))}
              </select>
              <button type="button" className="ghost-button" onClick={startMockExam}>
                시작
              </button>
            </div>
          )}
          <button type="button" className="ghost-button" onClick={() => setViewMode('mockLogs')}>
            모의고사 기록
          </button>
        </section>

        <section className="subject-panel">
          <div className="subject-panel-head">
            <button type="button" onClick={toggleSubjectStatsCollapsed}>
              과목별 누적 {subjectStatsCollapsed ? '펼치기' : '접기'}
            </button>
            {!subjectStatsCollapsed && weakSubject && (
              <span>
                우선: {weakSubject.subject}
                {weakSubject.accuracy !== null ? ` ${weakSubject.accuracy}%` : ''}
              </span>
            )}
          </div>
          {!subjectStatsCollapsed && (
            <div className="subject-stat-list">
              {subjectStats.map((stat) => {
                const status = subjectStatus(stat);
                return (
                  <div key={stat.subject} className="subject-stat-row">
                    <div>
                      <strong>{stat.subject}</strong>
                      <span>
                        {stat.attempted}회 풀이 · {stat.wrong}오답 · {stat.guessedCorrect}찍맞
                      </span>
                    </div>
                    <div className="subject-score">
                      <strong>{stat.accuracy === null ? '-' : `${stat.accuracy}%`}</strong>
                      <span className={`status ${status.tone}`}>{status.label}</span>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>

        <div className="sidebar-actions">
          <button type="button" className="ghost-button" onClick={resetSession}>
            세션 초기화
          </button>
          <button type="button" className="ghost-button" onClick={resetSavedSession}>
            저장 세션 초기화
          </button>
          <button type="button" className="ghost-button danger" onClick={clearWrongNotes}>
            복습노트 비우기
          </button>
          <button type="button" className="ghost-button danger" onClick={clearLearningHistory}>
            학습 기록 초기화
          </button>
        </div>
      </aside>

      <section className="quiz-area">
        {viewMode === 'mockLogs' ? (
          <article className="mock-log-panel">
            <div className="mock-log-head">
              <div>
                <span className="pill">실전 모의고사 기록</span>
                <h2>모의고사 점수 내역</h2>
              </div>
              <div className="mock-log-actions">
                <button type="button" className="secondary-button" onClick={() => setViewMode('quiz')}>
                  풀이로 돌아가기
                </button>
                <button type="button" className="secondary-button danger" onClick={clearMockResultLogs}>
                  기록 비우기
                </button>
              </div>
            </div>

            {mockResultLogs.length === 0 ? (
              <div className="empty-state compact">
                <h2>저장된 모의고사 기록이 없습니다.</h2>
                <p>실전 모의고사를 종료하면 점수 내역이 여기에 저장됩니다.</p>
              </div>
            ) : (
              <div className="mock-log-list">
                {mockResultLogs.map((log) => (
                  <section key={log.id} className="mock-log-card">
                    <div className="mock-log-summary">
                      <div>
                        <h3>{mockKindLabel(log.kind, log.round)}</h3>
                        <p>{formatDateTime(log.createdAt)}</p>
                      </div>
                      <div className="mock-score">
                        <strong>{log.score}점</strong>
                        <span className={`status ${log.passed ? 'safe' : 'danger'}`}>
                          {log.passed ? '합격권' : '보강 필요'}
                        </span>
                      </div>
                    </div>

                    <div className="mock-log-metrics">
                      <div>
                        <span>풀이</span>
                        <strong>
                          {log.solved}/{log.total}
                        </strong>
                      </div>
                      <div>
                        <span>정답</span>
                        <strong>{log.correct}</strong>
                      </div>
                      <div>
                        <span>찍맞</span>
                        <strong>{log.guessedCorrect}</strong>
                      </div>
                      <div>
                        <span>복습</span>
                        <strong>{log.reviewQuestionIds.length}</strong>
                      </div>
                    </div>

                    <div className="mock-subject-list">
                      {log.subjectStats.map((stat) => (
                        <div key={`${log.id}-${stat.subject}`} className="mock-subject-row">
                          <span>{stat.subject}</span>
                          <strong>
                            {stat.score}점 · {stat.correct}/{stat.total}
                          </strong>
                          <span className={`status ${stat.passedMinimum ? 'safe' : 'danger'}`}>
                            {stat.passedMinimum ? '40점 이상' : '과락'}
                          </span>
                        </div>
                      ))}
                    </div>

                    {log.reviewQuestionIds.length > 0 && (
                      <div className="mock-review-list">
                        {log.reviewQuestionIds.slice(0, 12).map((id) => {
                          const question = questionById.get(id);
                          const reason = log.reviewReasons[id];
                          return (
                            <span key={`${log.id}-${id}`} className="review-chip">
                              Q{question?.number ?? id} · {reviewReasonLabel(reason)}
                            </span>
                          );
                        })}
                        {log.reviewQuestionIds.length > 12 && (
                          <span className="review-chip muted">+{log.reviewQuestionIds.length - 12}</span>
                        )}
                      </div>
                    )}

                    <div className="mock-log-footer">
                      <button
                        type="button"
                        className="secondary-button"
                        disabled={log.reviewQuestionIds.length === 0}
                        onClick={() => startReviewFromMockLog(log)}
                      >
                        복습하기
                      </button>
                    </div>
                  </section>
                ))}
              </div>
            )}
          </article>
        ) : (
          <>
            <div className="quiz-topbar">
              <div>
                <span className="pill">
                  {isMockMode
                    ? `${mockKind === 'round' ? `${mockRound}회차 실전` : '균형 랜덤 100'} ${mockIndex + 1}/${mockQuestions.length}`
                    : activeQuestion.roundTitle}
                </span>
                <span className="pill muted">{activeQuestion.subject}</span>
                {activeQuestion.topic && activeQuestion.topic !== activeQuestion.subject && (
                  <span className="pill muted">{activeQuestion.topic}</span>
                )}
              </div>
              <span className="pool-count">현재 조건 {pool.length}문제</span>
            </div>

            {!isMockMode && pool.length === 0 ? (
              <div className="empty-state">
                <h2>조건에 맞는 문제가 없습니다.</h2>
                <p>회차를 선택하거나 오답만 풀기 조건을 해제하세요.</p>
              </div>
            ) : (
              <article className="question-panel">
                <div className="question-head">
                  <span className="question-number">Q{activeQuestion.number}</span>
                  <div className="question-body">
                    {renderQuestionText(activeQuestion.question)}
                    {history[activeQuestion.id] && (
                      <div className="history-strip">
                        <span className={`status ${reviewStatus(history[activeQuestion.id]).tone}`}>
                          {reviewStatus(history[activeQuestion.id]).label}
                        </span>
                        <span>{history[activeQuestion.id].attempts}회 풀이</span>
                        <span>{history[activeQuestion.id].wrong}오답</span>
                        <span>{history[activeQuestion.id].guessedCorrect ?? 0}찍맞</span>
                        <span>{history[activeQuestion.id].streak}연속 정답</span>
                      </div>
                    )}
                  </div>
                </div>

            {questionImageUrls.length > 0 && (
              <div className="question-image-list">
                {questionImageUrls.map((imageUrl, index) => (
                  <figure key={imageUrl} className="question-image">
                    <img
                      src={imageUrl}
                      alt={`${activeQuestion.round}회차 ${activeQuestion.number}번 문제 그림 ${index + 1}`}
                    />
                  </figure>
                ))}
              </div>
            )}

            <div className="choice-list">
              {activeQuestion.choices.map((choice, index) => {
                const choiceNumber = index + 1;
                const isSelected = selectedChoice === choiceNumber;
                const isAnswer = checked && activeQuestion.answer === choiceNumber;
                const isWrongPick = checked && isSelected && !isAnswer;
                const choiceImageUrl = resolveImage(getChoiceImagePath(activeQuestion, index));

                return (
                  <button
                    key={`${activeQuestion.id}-choice-${choiceNumber}`}
                    type="button"
                    className={[
                      'choice-button',
                      isSelected ? 'selected' : '',
                      isAnswer ? 'answer' : '',
                      isWrongPick ? 'wrong' : '',
                    ].join(' ')}
                    onClick={() => !checked && setSelectedChoice(choiceNumber)}
                  >
                    <span>{choiceNumber}</span>
                    <div className="choice-content">
                      <p>{choice}</p>
                      {choiceImageUrl && (
                        <img
                          className="choice-image"
                          src={choiceImageUrl}
                          alt={`${activeQuestion.round}회차 ${activeQuestion.number}번 ${choiceNumber}번 선지 그림`}
                        />
                      )}
                    </div>
                  </button>
                );
              })}
            </div>

            <label className="guess-row">
              <input
                type="checkbox"
                checked={guessedAnswer}
                disabled={checked}
                onChange={(event) => setGuessedAnswer(event.target.checked)}
              />
              <span>찍은 답으로 표시</span>
            </label>

            {checked && (
              <section className={isCorrect ? 'explanation correct' : 'explanation incorrect'}>
                <strong>
                  {isCorrect
                    ? guessedAnswer
                      ? '정답입니다. 찍어서 맞춘 문제로 복습 대상에 추가했습니다.'
                      : '정답입니다.'
                    : `오답입니다. 정답은 ${activeQuestion.answer}번입니다.`}
                </strong>
                <p>{activeQuestion.answerExplanation}</p>
                {activeQuestion.choiceExplanations && (
                  <ol>
                    {activeQuestion.choiceExplanations.map((explanation, index) => (
                      <li key={`${activeQuestion.id}-exp-${index}`}>{explanation}</li>
                    ))}
                  </ol>
                )}
                {activeQuestion.studyGuide && (
                  <div className="study-guide">
                    <div className="study-guide-head">
                      <strong>{activeQuestion.studyGuide.title}</strong>
                      <span>중요도 {activeQuestion.studyGuide.importance}</span>
                    </div>
                    <p>{activeQuestion.studyGuide.importanceReason}</p>
                    <p>{activeQuestion.studyGuide.conceptSummary}</p>
                    <div className="study-guide-grid">
                      <div>
                        <h3>암기 포인트</h3>
                        <ul>
                          {activeQuestion.studyGuide.memorizationPoints.map((point) => (
                            <li key={point}>{point}</li>
                          ))}
                        </ul>
                      </div>
                      <div>
                        <h3>출제 패턴</h3>
                        <ul>
                          {activeQuestion.studyGuide.examPatterns.map((pattern) => (
                            <li key={pattern}>{pattern}</li>
                          ))}
                        </ul>
                      </div>
                    </div>
                    <p className="memory-tip">{activeQuestion.studyGuide.memoryTip}</p>
                  </div>
                )}
              </section>
            )}

            <div className="quiz-actions">
              <button
                type="button"
                className="primary-button"
                disabled={selectedChoice === null || checked}
                onClick={checkAnswer}
              >
                정답 확인
              </button>
              <button type="button" className="secondary-button" onClick={() => chooseNext()}>
                {isMockMode ? (mockIndex + 1 < mockQuestions.length ? '다음 문제' : '모의고사 종료') : '랜덤 다음 문제'}
              </button>
            </div>
          </article>
            )}
          </>
        )}
      </section>
    </main>
  );
}

export default App;
