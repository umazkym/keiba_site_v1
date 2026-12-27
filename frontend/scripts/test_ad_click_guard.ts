import assert from 'node:assert/strict';

type GuardModule = typeof import('../lib/ad-click-guard');
type LoaderModule = typeof import('../lib/adsense-script');
type Listener = (event?: unknown) => void;

const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;
const START = Date.UTC(2026, 11, 27, 3, 0, 0);

const globals = globalThis as unknown as { window?: unknown; document?: unknown };
const realNow = Date.now;
let now = START;
Date.now = () => now;

const CHROME = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/161.0.0.0 Safari/537.36';
const HEADLESS_CHROME = CHROME.replace('Chrome/', 'HeadlessChrome/');
const GOOGLEBOT = CHROME.replace('Mozilla/5.0 (Windows NT 10.0; Win64; x64)', 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)');

type PageOptions = {
  storage?: Map<string, string>;
  storageBroken?: boolean;
  hash?: string;
  referrer?: string;
  navigationType?: 'navigate' | 'reload' | 'back_forward';
  /** Safari のように、開いた直後は新しい書き方の値が無いブラウザ。 */
  legacyNavigation?: boolean;
  userAgent?: string;
  webdriver?: boolean;
};

type FrameOptions = {
  id?: string;
  src?: string;
  inAdContainer?: boolean;
  anchor?: boolean;
  height?: number;
  /** Safari のように、枠の blur() では焦点が外れない。 */
  stickyFocus?: boolean;
};

// ページを1枚開いた状態を作る。広告の通信も DOM も作らず、焦点と表示の合図だけを再現する。
const openPage = ({
  storage = new Map(),
  storageBroken = false,
  hash = '',
  referrer = '',
  navigationType = 'navigate',
  legacyNavigation = false,
  userAgent = CHROME,
  webdriver = false,
}: PageOptions = {}) => {
  const listeners = new Map<string, Set<Listener>>();
  const on = (type: string, listener: Listener) => {
    listeners.set(type, (listeners.get(type) ?? new Set()).add(listener));
  };
  const off = (type: string, listener: Listener) => {
    listeners.get(type)?.delete(listener);
  };
  const emit = (type: string, event: unknown = {}) =>
    [...(listeners.get(type) ?? [])].forEach((listener) => listener(event));

  const scripts: Array<{ id: string }> = [];
  const page = {
    activeElement: null as unknown,
    visibilityState: 'visible',
    referrer,
    body: { style: { overflow: '' } },
    documentElement: { style: { overflow: '' } },
    addEventListener: on,
    removeEventListener: off,
    getElementById: (id: string) => scripts.find((script) => script.id === id) ?? null,
    querySelector: () => null,
    createElement: () => ({ id: '' }),
    head: { appendChild: (script: { id: string }) => scripts.push(script) },
  };
  const guardStorage = () => {
    if (storageBroken) throw new Error('storage is disabled');
    return storage;
  };
  const view: Record<string, unknown> = {
    localStorage: {
      getItem: (key: string) => guardStorage().get(key) ?? null,
      setItem: (key: string, value: string) => void guardStorage().set(key, value),
      removeItem: (key: string) => void guardStorage().delete(key),
    },
    location: { hash, origin: 'https://example.test' },
    navigator: { userAgent, webdriver },
    performance: {
      getEntriesByType: () => (legacyNavigation ? [] : [{ type: navigationType }]),
      navigation: { type: ['navigate', 'reload', 'back_forward'].indexOf(navigationType) },
    },
    focus: () => {
      page.activeElement = null;
    },
    innerWidth: 390,
    innerHeight: 844,
    getComputedStyle: () => ({ display: 'block', visibility: 'visible' }),
    setTimeout: (callback: Listener) => callback(),
    clearTimeout: () => undefined,
    requestAnimationFrame: () => 1,
    cancelAnimationFrame: () => undefined,
    addEventListener: on,
    removeEventListener: off,
  };
  globals.window = view;
  globals.document = page;

  // モジュールの中に「このページで1回だけ」の状態があるので、ページごとに読み直す。
  for (const name of ['../lib/ad-click-guard', '../lib/adsense-script']) delete require.cache[require.resolve(name)];
  const guard = require('../lib/ad-click-guard') as GuardModule;
  const loader = require('../lib/adsense-script') as LoaderModule;

  const focusFrame = ({ id = 'aswift_1', src = '', inAdContainer = false, anchor = false, height = 250, stickyFocus = false }: FrameOptions = {}) => {
    page.activeElement = {
      tagName: 'IFRAME',
      id,
      src,
      closest: (selector: string) => (selector === '[data-anchor-status]' ? anchor : inAdContainer) || null,
      getBoundingClientRect: () => ({ width: height && 300, height, top: 100, bottom: 100 + height, left: 0, right: 300 }),
      blur: () => {
        if (!stickyFocus) page.activeElement = null;
      },
    };
    emit('blur');
  };
  const leave = () => {
    page.visibilityState = 'hidden';
    emit('visibilitychange');
    emit('pagehide');
  };
  const comeBack = () => {
    page.visibilityState = 'visible';
    emit('visibilitychange');
    emit('pageshow', { persisted: false });
  };
  const restoreFromCache = () => emit('pageshow', { persisted: true });
  const pressPage = () => emit('pointerdown');

  const states: string[] = [];
  let blocked = 0;
  const watch = () =>
    guard.startAdClickWatch({ onState: (state) => states.push(state), onBlocked: () => (blocked += 1) });

  return { guard, loader, view, scripts, storage, focusFrame, leave, comeBack, restoreFromCache, pressPage, watch, states, blockedCount: () => blocked };
};

const test = (name: string, run: () => void) => {
  now = START;
  try {
    run();
  } catch (error) {
    console.error(`NG: ${name}`);
    throw error;
  }
  console.log(`ok: ${name}`);
};

test('24時間で2回押すと止まり、7日で戻る', () => {
  const { guard } = openPage();
  assert.equal(guard.recordAdClick(now), 'counted');
  assert.equal(guard.isAdBlockedOnDevice(), false);
  now += 23 * HOUR;
  assert.equal(guard.recordAdClick(now), 'paused');
  assert.equal(guard.isAdBlockedOnDevice(), true);
  now += 7 * DAY - 1;
  assert.equal(guard.isAdBlockedOnDevice(), true);
  now += 1;
  assert.equal(guard.isAdBlockedOnDevice(), false);
});

test('1日1回ずつでも、7日で3回に達すると止まる', () => {
  const { guard } = openPage();
  assert.equal(guard.recordAdClick(now), 'counted');
  now += 2 * DAY;
  assert.equal(guard.recordAdClick(now), 'counted');
  now += 2 * DAY;
  assert.equal(guard.recordAdClick(now), 'paused');
});

test('週に2回までの読者は止めない', () => {
  const { guard } = openPage();
  for (let week = 0; week < 4; week += 1) {
    assert.equal(guard.recordAdClick(now), 'counted');
    now += 3.5 * DAY;
    assert.equal(guard.recordAdClick(now), 'counted');
    now += 3.5 * DAY;
  }
  assert.equal(guard.isAdBlockedOnDevice(), false);
});

test('保存した値が壊れている・時計がずれているときは止め続けない', () => {
  const { guard } = openPage({
    storage: new Map([
      ['uma:ad-click-log', '{broken'],
      ['uma:ad-pause-until', String(START + 365 * DAY)],
    ]),
  });
  assert.equal(guard.isAdBlockedOnDevice(), false);
  assert.equal(guard.recordAdClick(now), 'counted');
});

test('止まった端末では広告スクリプトも要求も作らない', () => {
  const free = openPage();
  assert.equal(free.loader.ensureAdsenseScript({ pageLevelEnabled: true }), true);
  assert.equal(free.scripts.length, 1);

  const stopped = openPage({ storage: new Map([['uma:ad-pause-until', String(START + DAY)]]) });
  assert.equal(stopped.loader.ensureAdsenseScript({ pageLevelEnabled: true }), false);
  assert.equal(stopped.scripts.length, 0);
  assert.equal('adsbygoogle' in stopped.view, false);
});

test('#ads-off の端末は出さず、#ads-on で戻る', () => {
  const { storage, guard } = openPage({ hash: '#ads-off' });
  assert.equal(guard.isAdBlockedOnDevice(), true);
  assert.equal(guard.isDeviceSwitchSaved(), true);
  assert.equal(openPage({ storage }).guard.isAdBlockedOnDevice(), true);
  assert.equal(openPage({ storage, hash: '#ads-on' }).guard.isAdBlockedOnDevice(), false);
  assert.equal(openPage({ storage }).guard.isAdBlockedOnDevice(), false);
});

test('#ads-on は、繰り返しのクリックによる休みを消さない', () => {
  const storage = new Map([['uma:ad-pause-until', String(START + DAY)]]);
  assert.equal(openPage({ storage, hash: '#ads-on' }).guard.isAdBlockedOnDevice(), true);
});

test('保存できない端末でも落ちず、#ads-off はその表示の間だけ効く', () => {
  const plain = openPage({ storageBroken: true });
  assert.equal(plain.guard.isAdBlockedOnDevice(), false);
  assert.equal(plain.guard.recordAdClick(now), 'counted');
  const off = openPage({ storageBroken: true, hash: '#ads-off' });
  assert.equal(off.guard.isAdBlockedOnDevice(), true);
  assert.equal(off.guard.isDeviceSwitchSaved(), false);
});

test('広告を押して離れ、戻ってきたら1回。2回目で止まる', () => {
  const page = openPage();
  page.watch();
  page.focusFrame();
  page.leave();
  now += MINUTE;
  page.comeBack();
  assert.deepEqual(page.states, ['counted']);
  assert.equal(page.blockedCount(), 0);

  // 焦点が残っていないので、ただ離れて戻っても増えない。
  page.leave();
  page.comeBack();
  assert.deepEqual(page.states, ['counted']);

  page.focusFrame();
  page.leave();
  page.comeBack();
  assert.deepEqual(page.states, ['counted', 'paused']);
  assert.equal(page.blockedCount(), 1);
});

test('広告でない枠・見えていない枠は数えない', () => {
  const page = openPage();
  page.watch();
  for (const frame of [
    { id: 'player', src: 'https://www.youtube.com/embed/x' },
    { id: '', src: '' },
    { height: 0 },
  ]) {
    page.focusFrame(frame);
    page.leave();
    page.comeBack();
  }
  assert.deepEqual(page.states, []);
});

test('id の無い枠も、広告の入れ物の中か Google の広告のホストなら数える', () => {
  for (const frame of [
    { id: '', inAdContainer: true },
    { id: '', src: 'https://googleads.g.doubleclick.net/pagead/ads' },
  ]) {
    const page = openPage();
    page.watch();
    page.focusFrame(frame);
    page.leave();
    page.comeBack();
    assert.deepEqual(page.states, ['counted']);
  }
});

test('アンカー広告は、押してすぐ離れたときだけ数える', () => {
  const folded = openPage();
  folded.watch();
  folded.focusFrame({ anchor: true });
  now += 3_001;
  folded.leave();
  folded.comeBack();
  assert.deepEqual(folded.states, []);

  const clicked = openPage();
  clicked.watch();
  clicked.focusFrame({ anchor: true });
  now += 500;
  clicked.leave();
  clicked.comeBack();
  assert.deepEqual(clicked.states, ['counted']);
});

const leaveOnAd = () => {
  const page = openPage();
  page.watch();
  page.focusFrame();
  page.leave();
  assert.deepEqual(page.states, []);
  return page.storage;
};

test('同じタブで広告主へ行って戻ったときは、開き直したページで1回だけ伝える', () => {
  const storage = leaveOnAd();
  now += 5_000;
  const page = openPage({ storage, navigationType: 'back_forward' });
  // 広告の部品が先に関所を通っても、見張りが始まってから1回だけ届く。
  assert.equal(page.guard.isAdBlockedOnDevice(), false);
  const stop = page.watch();
  assert.deepEqual(page.states, ['counted']);
  stop();
  page.watch();
  assert.deepEqual(page.states, ['counted']);
});

test('全画面広告を閉じて次のページへ移っただけなら数えない', () => {
  const storage = leaveOnAd();
  now += 1_000;
  const page = openPage({ storage, referrer: 'https://example.test/races' });
  page.watch();
  assert.deepEqual(page.states, []);
  assert.equal(storage.has('uma:ad-click-pending'), false);
  assert.equal(storage.has('uma:ad-click-log'), false);
});

test('離れたまま戻らず、あとで開き直したときも数える', () => {
  const storage = leaveOnAd();
  now += 2 * HOUR;
  const page = openPage({ storage, referrer: 'https://www.google.com/' });
  page.watch();
  assert.deepEqual(page.states, ['counted']);
});

test('読み直しなら、開き方の値が遅れるブラウザでも印を捨てる', () => {
  const storage = leaveOnAd();
  now += 1_000;
  const page = openPage({ storage, navigationType: 'reload', legacyNavigation: true });
  page.watch();
  assert.deepEqual(page.states, []);
  assert.equal(storage.has('uma:ad-click-pending'), false);
});

test('枠の blur() で焦点が外れないブラウザでも、1回の操作は1回だけ数える', () => {
  const page = openPage();
  page.watch();
  page.focusFrame({ stickyFocus: true });
  page.leave();
  page.comeBack();
  page.leave();
  page.comeBack();
  assert.deepEqual(page.states, ['counted']);

  // 止めたあとの読み直しで離れても、印は付かない。
  page.focusFrame({ stickyFocus: true });
  page.leave();
  page.comeBack();
  page.focusFrame({ stickyFocus: true });
  page.leave();
  assert.deepEqual(page.states, ['counted', 'paused']);
  assert.equal(page.blockedCount(), 1);
  assert.equal(page.storage.has('uma:ad-click-pending'), false);
});

// Safari では、広告が同じタブのまま移ると、離れる瞬間の書き込みが残らない。
const touchAdOnly = () => {
  const page = openPage();
  page.watch();
  page.focusFrame({ stickyFocus: true });
  return page;
};

test('離れる瞬間の印が残らなくても、「戻る」で来たら1回数える', () => {
  const { storage } = touchAdOnly();
  now += 5_000;
  const page = openPage({ storage, navigationType: 'back_forward', legacyNavigation: true });
  page.watch();
  assert.deepEqual(page.states, ['counted']);
  assert.equal(storage.has('uma:ad-focus'), false);
});

test('広告に触れただけで、次のページ・読み直しへ進んだときは数えない', () => {
  for (const navigationType of ['navigate', 'reload'] as const) {
    const { storage } = touchAdOnly();
    now += 5_000;
    const page = openPage({ storage, navigationType, referrer: 'https://example.test/races' });
    page.watch();
    assert.deepEqual(page.states, []);
    assert.equal(storage.has('uma:ad-focus'), false);
    assert.equal(storage.has('uma:ad-click-log'), false);
  }
});

test('広告に触れたあとサイトを操作したら、「戻る」で来ても数えない', () => {
  const before = touchAdOnly();
  before.pressPage();
  const page = openPage({ storage: before.storage, navigationType: 'back_forward' });
  page.watch();
  assert.deepEqual(page.states, []);
});

test('「戻る」で離れる前の画面がそのまま出てきたときも1回数える', () => {
  const page = touchAdOnly();
  page.restoreFromCache();
  assert.deepEqual(page.states, ['counted']);
  page.restoreFromCache();
  assert.deepEqual(page.states, ['counted']);
});

test('自動ブラウザには広告を読み込まない', () => {
  for (const options of [{ userAgent: HEADLESS_CHROME }, { webdriver: true }]) {
    const page = openPage(options);
    assert.equal(page.guard.isAdBlockedOnDevice(), true);
    assert.equal(page.loader.ensureAdsenseScript({ pageLevelEnabled: true }), false);
    assert.equal(page.scripts.length, 0);
  }
});

test('ふつうのブラウザと Google のロボットには、今までどおり読み込む', () => {
  for (const options of [{}, { userAgent: GOOGLEBOT }, { userAgent: GOOGLEBOT, webdriver: true }]) {
    const page = openPage(options);
    assert.equal(page.guard.isAdBlockedOnDevice(), false);
    assert.equal(page.loader.ensureAdsenseScript({ pageLevelEnabled: true }), true);
    assert.equal(page.scripts.length, 1);
  }
});

test('見張りを止めたあとは何も数えない', () => {
  const page = openPage();
  page.watch()();
  page.focusFrame();
  page.leave();
  page.comeBack();
  assert.deepEqual(page.states, []);
});

Date.now = realNow;
console.log('Ad click guard tests passed.');
