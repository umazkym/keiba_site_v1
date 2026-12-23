// バックエンドが入れ替わる間の 503 で、レースのページが 500 にならないことを確かめる。
// 2026-12-23 まで、next.config.mjs の env に入れた「ビルド中」の印が本番のコードにも書き込まれ、
// 本番でも読み直しが 0 回になっていた。ビルドのたびに動かす（package.json の build）。
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const ts = require("typescript");

const root = path.resolve(__dirname, "..");
const BUILD_PHASE = "phase-production-build";
const BUILD_KEYS = ["NEXT_PHASE", "IS_NEXT_PRODUCTION_BUILD"];

function loadApi() {
  const filename = path.join(root, "lib/api.ts");
  const compiled = ts.transpileModule(fs.readFileSync(filename, "utf8"), {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022,
      esModuleInterop: true,
    },
    fileName: filename,
  }).outputText;
  const stubs = {
    "./race-cache-policy": { getRaceCachePolicy: () => ({ revalidate: 60 }) },
    "./api-base": {
      getApiBaseUrl: () => "http://backend.test",
      getPublicApiBaseUrl: () => "http://backend.test",
    },
    "./data-directory": {},
  };
  const module = { exports: {} };
  Function("require", "module", "exports", compiled)(
    (request) => {
      assert.ok(request in stubs, `想定していない読み込み: ${request}`);
      return stubs[request];
    },
    module,
    module.exports,
  );
  return module.exports;
}

const race = { venue_name: "大井", race_type: "NAR", race: { race_id: "test" }, race_numbers: [1] };
const reply = (status) => () =>
  new Response(JSON.stringify(status === 200 ? race : { detail: "x" }), {
    status,
    headers: { "content-type": "application/json" },
  });
const cut = () => {
  throw new TypeError("fetch failed");
};

// 返事をしないまま、時間切れで切られるまで待たせる。
const hang = (init) =>
  new Promise((_, reject) => {
    init.signal.addEventListener("abort", () => reject(init.signal.reason));
  });

async function callDetail(replies) {
  const original = {
    fetch: global.fetch,
    setTimeout: global.setTimeout,
    warn: console.warn,
    error: console.error,
  };
  let calls = 0;
  global.fetch = async (_url, init) => replies[Math.min(calls++, replies.length - 1)](init);
  // 20秒の時間切れや読み直しの待ちを、実際には待たない。
  global.setTimeout = (run, ms, ...args) => original.setTimeout(run, Math.min(ms, 20), ...args);
  console.warn = () => {};
  console.error = () => {};
  try {
    const value = await loadApi().getRaceDetailPrediction("2026-12-23", "ohi", 1, {
      throwOnError: true,
    });
    return { calls, value };
  } catch (error) {
    return { calls, error };
  } finally {
    global.fetch = original.fetch;
    global.setTimeout = original.setTimeout;
    console.warn = original.warn;
    console.error = original.error;
  }
}

async function main() {
  const { default: nextConfig } = await import(
    pathToFileURL(path.join(root, "next.config.mjs")).href
  );
  const saved = Object.fromEntries(BUILD_KEYS.map((key) => [key, process.env[key]]));
  const clear = () => BUILD_KEYS.forEach((key) => delete process.env[key]);

  try {
    clear();
    const built = nextConfig(BUILD_PHASE);
    for (const key of BUILD_KEYS) {
      assert.ok(
        !(key in (built.env ?? {})),
        `next.config.mjs の env に ${key} を入れないこと（本番のコードに書き込まれる）`,
      );
    }

    // 上の nextConfig() が、ビルドの処理の環境変数に「ビルド中」の印を入れている。
    const building = await callDetail([reply(503), reply(200)]);
    assert.equal(building.calls, 1, "ビルド中は読み直さないこと");

    clear();
    const recovered = await callDetail([reply(503), reply(200)]);
    assert.equal(recovered.error, undefined, "503 が1回だけなら、ページを失敗にしないこと");
    assert.equal(recovered.calls, 2);
    assert.equal(recovered.value.race.race_id, "test");

    const reconnected = await callDetail([cut, reply(200)]);
    assert.equal(reconnected.error, undefined, "接続が1回切れただけなら、ページを失敗にしないこと");

    const down = await callDetail([reply(503)]);
    assert.ok(down.error, "ずっと 503 のときは、失敗として伝えること");
    assert.equal(down.calls, 2, "読み直しは1回までにすること");

    const silent = await callDetail([hang, reply(200)]);
    assert.ok(silent.error, "返事が来ないときは、時間切れで失敗として伝えること");
    assert.equal(silent.calls, 1, "時間切れのあとは読み直さないこと（ページが長く固まるため）");

    const missing = await callDetail([reply(404)]);
    assert.equal(missing.calls, 1, "404 は読み直さないこと");
  } finally {
    clear();
    for (const [key, value] of Object.entries(saved)) {
      if (value !== undefined) process.env[key] = value;
    }
  }
  console.log("api retry checks: passed");
}

main().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
