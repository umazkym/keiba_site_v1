/**
 * 同じ端末が短い間に何度も広告を押したら、その端末では広告を「読み込まない」ための見張り。
 *
 * - AdSense は「同じ人の複数回のクリック」を無効なトラフィックとして扱い、アカウントごと
 *   広告配信を止める（2026-09 と 2026-12 の2回）。どの端末かは教えてもらえないので、
 *   こちらで先に止める。
 * - 出ている広告を隠すのは規約違反（display:none など）。必ず「最初から読み込まない」で止める。
 *   関所は `ensureAdsenseScript`（lib/adsense-script.ts）の1か所だけ。
 * - 保存するのは時刻だけで、この端末の外へは送らない。
 * - 画面には何も知らせない（「押すと広告が消える」と伝わると、押す理由になるため）。
 * - ページを順に集める自動ブラウザにも読み込まない（人ではない広告の要求を増やさないため）。
 *
 * 広告の中（別サイトの iframe）のクリックは直接は見えない。「広告の iframe に焦点がある
 * まま、ページが隠れた・離れた」を1回と数える近似で、取りこぼしも数えすぎもある。
 */

const LOG_KEY = 'uma:ad-click-log';
const PENDING_KEY = 'uma:ad-click-pending';
/** 広告に触れた時刻（まだクリックとは決まっていない仮の印）。 */
const FOCUS_KEY = 'uma:ad-focus';
const PAUSE_KEY = 'uma:ad-pause-until';
const DEVICE_OFF_KEY = 'uma:ad-device-off';

const DAY_MS = 24 * 60 * 60 * 1000;
/** 24時間で2回、または7日で3回に達したら、最後のクリックから7日間止める。 */
export const AD_CLICK_LIMITS = {
  perDay: 2,
  perWeek: 3,
  weekMs: 7 * DAY_MS,
  pauseMs: 7 * DAY_MS,
} as const;

/** 全画面広告を「閉じる」と次のページへ移る。その移動とみなす時間。 */
const CLOSE_NAVIGATION_MS = 30_000;
/** アンカー広告は、たたんだあとも焦点が残る。押してすぐ離れたときだけ数える。 */
const ANCHOR_LEAVE_MS = 3_000;

const AD_FRAME_ID = /^(aswift_|google_ads_)/;
const AD_FRAME_HOST = /(^|\.)(doubleclick\.net|googlesyndication\.com|googleadservices\.com|adtrafficquality\.google)$/;
const AD_CONTAINER_SELECTOR =
  'ins.adsbygoogle, ins.adsbygoogle-noablate, .google-auto-placed, .fc-monetization-dialog-container';
const ANCHOR_SELECTOR = '[data-anchor-status]';

export type AdClickGuardState = 'counted' | 'paused';
export type AdDeviceSwitch = 'off' | 'on';

/** 保存できない端末でも、この表示の間だけは印を効かせる。 */
let deviceOffInMemory = false;
let startPendingSettled = false;
/** ページを開いた時点で確定したクリック。見張りが始まってから1回だけ伝える。 */
let startState: AdClickGuardState | null = null;

const read = (key: string): string | null => {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
};

const write = (key: string, value: string | null): boolean => {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
    return true;
  } catch {
    return false;
  }
};

const readClickLog = (now: number): number[] => {
  try {
    const parsed: unknown = JSON.parse(read(LOG_KEY) || '[]');
    if (!Array.isArray(parsed)) return [];
    return parsed.filter(
      (time): time is number =>
        typeof time === 'number' && time <= now && time > now - AD_CLICK_LIMITS.weekMs,
    );
  } catch {
    return [];
  }
};

/** クリックを1回記録し、上限に達したらこの端末を休ませる。 */
export const recordAdClick = (at: number): AdClickGuardState => {
  const log = [...readClickLog(at), at];
  write(LOG_KEY, JSON.stringify(log));

  const inOneDay = log.filter((time) => time > at - DAY_MS).length;
  if (inOneDay < AD_CLICK_LIMITS.perDay && log.length < AD_CLICK_LIMITS.perWeek) return 'counted';

  write(PAUSE_KEY, String(at + AD_CLICK_LIMITS.pauseMs));
  return 'paused';
};

const isPaused = (now: number): boolean => {
  const until = Number(read(PAUSE_KEY));
  // 端末の時計がずれていても、決めた期間より長くは止めない。
  return until > now && until <= now + AD_CLICK_LIMITS.pauseMs;
};

/**
 * 運営者・家族の端末用の印。`/#ads-off` を一度開くとその端末では広告を読み込まない。
 * `/#ads-on` で戻す（クリックの繰り返しによる休みは消さない）。
 */
export const applyDeviceSwitchFromHash = (): AdDeviceSwitch | null => {
  const hash = typeof window === 'undefined' ? '' : window.location?.hash;
  if (hash === '#ads-off') {
    deviceOffInMemory = true;
    write(DEVICE_OFF_KEY, '1');
    return 'off';
  }
  if (hash === '#ads-on') {
    deviceOffInMemory = false;
    write(DEVICE_OFF_KEY, null);
    return 'on';
  }
  return null;
};

/** 印が保存できているか（ブラウザの設定で保存できない端末がある）。 */
export const isDeviceSwitchSaved = (): boolean => read(DEVICE_OFF_KEY) === '1';

/** 前のページで広告に焦点があるまま離れた印を、クリックとして確定する。 */
const settlePendingClick = (): AdClickGuardState | null => {
  const at = Number(read(PENDING_KEY));
  if (!at) return null;
  write(PENDING_KEY, null);
  return at <= Date.now() ? recordAdClick(at) : null;
};

/** このページの開き方。Safari は開いた直後だけ新しい書き方の値が無いので、古い書き方で補う。 */
const getOpenedBy = (): string | undefined => {
  const entry = window.performance?.getEntriesByType?.('navigation')[0] as
    | PerformanceNavigationTiming
    | undefined;
  return entry?.type ?? ['navigate', 'reload', 'back_forward'][window.performance?.navigation?.type ?? -1];
};

/**
 * 広告が同じタブのまま広告主のページへ移ると、Safari では離れる瞬間の書き込みが残らない。
 * 仮の印が残っていて「戻る」で来たときだけ、クリックの印に格上げする。
 */
const promoteFocusMark = (cameBack: boolean) => {
  const touchedAt = read(FOCUS_KEY);
  if (!touchedAt) return;
  write(FOCUS_KEY, null);
  if (cameBack && !read(PENDING_KEY)) write(PENDING_KEY, touchedAt);
};

/**
 * 全画面広告を「閉じる」と、広告に焦点が残ったまま次のページへ移る。
 * サイトの中の移動・読み直しの直後なら、クリックではないので印を捨てる。
 */
const settlePendingAtStart = () => {
  if (startPendingSettled) return;
  startPendingSettled = true;

  const openedBy = getOpenedBy();
  promoteFocusMark(openedBy === 'back_forward');

  const at = Number(read(PENDING_KEY));
  if (!at) return;

  const cameFromThisSite =
    openedBy === 'reload' ||
    (openedBy === 'navigate' && document.referrer.startsWith(`${window.location.origin}/`));
  if (cameFromThisSite && Date.now() - at < CLOSE_NAVIGATION_MS) {
    write(PENDING_KEY, null);
    return;
  }
  startState = settlePendingClick();
};

/**
 * 自分から「自動」と名乗るブラウザか。名乗らない物は見分けられない。
 * Google のロボットは広告の審査で広告コードを見に来るので、今までどおり通す。
 */
const isAutomatedBrowser = (): boolean => {
  const { webdriver = false, userAgent = '' } = window.navigator ?? {};
  return (webdriver || userAgent.includes('HeadlessChrome')) && !userAgent.includes('Google');
};

/** この端末では広告を読み込まないか。広告スクリプトを入れる前に必ず見る。 */
export const isAdBlockedOnDevice = (): boolean => {
  if (typeof window === 'undefined') return false;
  applyDeviceSwitchFromHash();
  settlePendingAtStart();
  return isAutomatedBrowser() || deviceOffInMemory || isDeviceSwitchSaved() || isPaused(Date.now());
};

const isAdFrame = (element: Element | null): element is HTMLIFrameElement => {
  if (!element || element.tagName !== 'IFRAME') return false;
  if (AD_FRAME_ID.test(element.id) || element.closest(AD_CONTAINER_SELECTOR)) return true;
  try {
    return AD_FRAME_HOST.test(new URL((element as HTMLIFrameElement).src).hostname);
  } catch {
    return false;
  }
};

/** 閉じた広告に焦点だけ残ることがあるので、いま見えている枠だけを対象にする。 */
const isOnScreen = (element: Element): boolean => {
  const rect = element.getBoundingClientRect();
  const style = window.getComputedStyle(element);
  return (
    rect.width > 0 &&
    rect.height > 0 &&
    rect.bottom > 0 &&
    rect.right > 0 &&
    rect.top < window.innerHeight &&
    rect.left < window.innerWidth &&
    style.display !== 'none' &&
    style.visibility !== 'hidden'
  );
};

const getFocusedAdFrame = (): HTMLIFrameElement | null => {
  const active = document.activeElement;
  return isAdFrame(active) && isOnScreen(active) ? active : null;
};

type AdClickWatchOptions = {
  /** 数えたとき・止めたとき。端末の区別がつく情報は渡さない。 */
  onState: (state: AdClickGuardState) => void;
  /** 止めると決まったあと、広告を読み込み済みのページに戻ってきたとき。 */
  onBlocked: () => void;
};

/** 広告のクリックらしい動きを見張る。戻り値で止める。 */
export const startAdClickWatch = ({ onState, onBlocked }: AdClickWatchOptions): (() => void) => {
  let focusedFrame: Element | null = null;
  let focusedAt = 0;
  let hasLeft = false;
  let isStopped = false;

  const rememberFocus = () => {
    // blur の時点では、まだ焦点が iframe に移っていないブラウザがある。
    window.setTimeout(() => {
      const frame = getFocusedAdFrame();
      if (!frame || frame === focusedFrame) return;
      focusedFrame = frame;
      focusedAt = Date.now();
      write(FOCUS_KEY, String(focusedAt));
    }, 0);
  };

  // 焦点が広告に残ったままだと、次に離れたときも数えてしまう。Safari は blur() だけでは外れない。
  const releaseAdFocus = () => {
    const active = document.activeElement;
    if (isAdFrame(active)) {
      active.blur();
      window.focus();
    }
    focusedFrame = null;
    if (read(FOCUS_KEY)) write(FOCUS_KEY, null);
  };

  const handleLeave = () => {
    if (hasLeft || isStopped) return;
    hasLeft = true;
    // ここまで来られたら、仮の印ではなく下の判定で決める。
    if (read(FOCUS_KEY)) write(FOCUS_KEY, null);

    const frame = getFocusedAdFrame();
    if (!frame) return;

    const now = Date.now();
    const isOldAnchorFocus =
      frame === focusedFrame && now - focusedAt > ANCHOR_LEAVE_MS && Boolean(frame.closest(ANCHOR_SELECTOR));
    if (!isOldAnchorFocus) write(PENDING_KEY, String(now));
  };

  const handleReturn = () => {
    if (!hasLeft || isStopped) return;
    hasLeft = false;

    const state = settlePendingClick();
    releaseAdFocus();

    if (state) onState(state);
    if (isAdBlockedOnDevice()) {
      // このあとの読み直しで離れる分は数えない。
      isStopped = true;
      onBlocked();
    }
  };

  const handlePageShow = (event: PageTransitionEvent) => {
    // 「戻る」で、離れる前の画面がそのまま出てきたとき。
    if (event.persisted) {
      promoteFocusMark(true);
      hasLeft = true;
    }
    handleReturn();
  };

  const handleVisibility = () => {
    if (document.visibilityState === 'hidden') handleLeave();
    else handleReturn();
  };

  window.addEventListener('blur', rememberFocus);
  window.addEventListener('pagehide', handleLeave);
  window.addEventListener('pageshow', handlePageShow);
  document.addEventListener('visibilitychange', handleVisibility);
  // 広告の中の操作はここには届かない。届いたら、広告からサイトの操作に戻ったということ。
  document.addEventListener('pointerdown', releaseAdFocus, true);

  settlePendingAtStart();
  if (startState) {
    onState(startState);
    startState = null;
  }

  return () => {
    window.removeEventListener('blur', rememberFocus);
    window.removeEventListener('pagehide', handleLeave);
    window.removeEventListener('pageshow', handlePageShow);
    document.removeEventListener('visibilitychange', handleVisibility);
    document.removeEventListener('pointerdown', releaseAdFocus, true);
  };
};
