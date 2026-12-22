# Article Quality Gate

## Overview

このSOPは、UMA-FREEの記事生成・記事編集・記事公開パイプラインを変更するときに、検索流入、AdSense審査、読者信頼、データ正確性を同時に守るための確認手順です。

## Parameters

- **article_task** (required): 記事生成、記事編集、品質監査、パイプライン修正などの作業内容。
- **affected_files** (optional): 変更対象ファイル。
- **publication_risk** (optional, default: "auto"): `low`、`medium`、`high`、`auto` のいずれか。

Constraints for parameter acquisition:

- You MUST treat changes to Writer, Editor, SEO Checker, Publisher, article workflow, or published Markdown as medium or high risk.
- You MUST infer affected files with local search when not supplied.
- You MUST NOT publish or un-draft articles unless the user explicitly asks because publication state affects live SEO and monetization.

## Steps

### 1. Determine the article surface

作業が記事本文、生成ロジック、topic planner、quality checker、publisher、GitHub Actionsのどこに関わるか確認します。

**Constraints:**

- You MUST inspect relevant files under `frontend/scripts/agents/`, `backend/scripts/agents/`, `.github/workflows/keiba-article-pipeline.yml`, or `frontend/content/articles/`.
- You MUST check whether the task affects `grade_race_preview`, `race_update`, `course_venue`, `jockey_profile`, or `beginner_guide`.
- You MUST reject legacy `news_context` orders before Writer execution and reclassify them into a horse-racing-specific article type.
- You MUST NOT treat all article types the same because external research, evidence needs, and seasonal freshness differ.

### 2. Preserve evidence discipline

本文に出す数値と主張の根拠を確認します。

**Constraints:**

- You MUST require DB, prediction data, or explicit Evidence Pack for win rate, place rate, return rate, sample count, AI score, frame data, leg type data, and jockey metrics.
- You MUST use Tavily or web research only for topic discovery and independent verification of official facts. External media titles, URLs, summaries, recommendations, and comments MUST NOT enter Writer input.
- You MUST limit WriterEvidence origins to `official` and `uma_free`, with `facts`, `metrics`, and `as_of` explicitly separated.
- You MUST preserve verified internal `key_metrics` in both legacy `label/value` form and multi-column table form. Multi-column rows keep their original scalar column names and values, while provenance, source URLs, media names, and production metadata are removed before Writer execution.
- You MUST reject articles containing external media names, column names, quote-like attribution, third-party recommendations/comments, production meta language, or off-topic analogies.
- You MUST preserve freshness checks for date-specific news and race context.
- You MUST NOT allow the LLM to invent missing prediction values, race results, odds, rankings, or threshold claims because this directly damages trust and search quality.
- 公式資料への本文リンクを追加する場合は、本文の主張との対応を実際に確認し、`official_reference_reviewed_at` と完全一致する `verified_official_references` を保存する。一般媒体への依存禁止を解除する用途には使わない。監査は許可されたJRA/NARのHTTPS URLだけを例外扱いする。

### 3. Preserve tone and policy guardrails

競馬メディアとして自然で控えめな文体を維持します。

**Constraints:**

- You MUST keep banned and discouraged expressions aligned with `AGENTS.md`, `docs/content/reference_data_summary.md`, and tone checker code.
- You MUST avoid strong betting, certainty, sensational, and finance-like expressions in generated text.
- You MUST keep article endings from falling into generic summary or sales-like instruction.
- You MUST NOT add phrases such as strong guarantees, aggressive exclusion labels, or invented AI-score thresholds because they can harm AdSense review and reader trust.

### 4. Preserve anti-cannibalization and seasonal routing

検索カニバリと季節外れ記事を防ぎます。

**Constraints:**

- You MUST preserve one-run one-race topic limits unless the user explicitly changes the strategy.
- You MUST check `posted_history.json`, existing Markdown, pending write orders, and topic history when changing planner behavior.
- You MUST keep local reference data from `docs/content/reference_data_summary.md` as the primary maintainable source for evergreen planner inputs.
- You MUST create new articles only for graded races while `KEIBA_ARTICLE_SCOPE` is `"grade_race"` in `.github/workflows/keiba-article-pipeline.yml` (user decision, 2026-12-20). Orders outside the scope stay in `data/write_orders` untouched and MUST NOT be deleted; rewrites of existing articles still run. Setting the variable to `""` restores course, jockey, beginner, and statistics articles.
- You MUST NOT generate result-review framing for future races because it creates misleading content before the event is held.

### 5. Validate the pipeline surface

変更に応じて機械検査を実行します。

**Constraints:**

- 2026-09-21のユーザー指示により、最低3,000字の生成・増補・承認条件は廃止する。検索意図への回答、確認可能な固有価値、適用条件、確認時点をEditorの構造化レビューで確認し、欠落・false・文字列のtrueを承認条件として扱わない。モデルの評価は事実の決定的な検証ではないため、既存Evidence Packの数値検証と禁止表現の検査を維持する。
- 本文の空・破損検出の短文ガードと、内容の充足判定を分離する。表、FAQ、見出し数、説明の長さを全記事一律の品質指標にしない。確認済み公式事実だけの定型記事は専用の完全一致検証を通し、通常Editorを迂回する汎用経路へ拡張しない。
- You MUST run Python syntax checks for changed backend article scripts.
- You SHOULD run targeted backend unit tests such as `test_news_topic_planner.py` or `test_editorial_evergreen_planner.py` when planner behavior changes.
- You SHOULD run `npm run article:validate-links` and `npm run article:audit-quality` from `frontend/` when article Markdown or article validation logic changes.
- You SHOULD run `npm run article:test-independence` when planner, Writer, Editor, SEO Checker, Publisher, or evidence sanitization changes.
- Evidence sanitization tests MUST cover a verified multi-column row that produces `evidence_rows > 0` and an external-source-only row that remains rejected.
- You MUST keep numeric-table heuristics in `article_flow.ts` aligned with `article_quality_audit.js`. A verified popularity/ranking table MUST NOT be rejected only because its rate columns follow the natural row order, while an unsorted over-smoothed table must remain covered by a rejection test.
- You SHOULD run `npx tsc --noEmit` when TypeScript agent scripts or article rendering types change.

### 5.1 Stop repeated Gemini billing failures without losing orders

Geminiが課金残高枯渇、APIキー無効、クォータ枯渇を返した場合は、同じWriteOrderを消費し続けず、共有の回路遮断状態を保存します。復旧後は既存の優先順位規則に従い、古い高優先WriteOrderから再実行します。

**Constraints:**

- You MUST classify billing depletion before generic HTTP 429 handling and MUST NOT retry it as a transient rate limit.
- You MUST retain the top-level WriteOrder when Writer or Editor fails before approval; a failed external call must not silently mark the order as processed.
- You MUST persist only failure kind, timestamps, counters, and a redacted message. API keys, OAuth values, prompts, article bodies, and provider responses MUST NOT enter the circuit state or workflow summary.
- You MUST skip external AI calls while the circuit is open and restore the state in later workflow runs.
- You MUST run `npm run article:test-gemini-circuit` after changing failure classification, cooldowns, or workflow circuit handling.

### 6. Gate grade-race URLs and race bridges

重賞記事では共有レジストリの`entity_key`と`season_year`を使い、同一年度の記事を更新します。Writerが本文へ個別レースCTAを直接埋め込むことは禁止し、Publisherだけが軽量プレビューAPIの一意一致、正確なrace IDとURL、予測1頭以上、年度一致を確認して`race_bridge_eligible=true`を保存できます。適格性は実験状態と分離し、表示は本番リリースゲートを通過した`off / split / on`だけで制御します。

**Constraints:**

- You MUST keep `race_bridge_enabled=false` when the race, venue, year, URL, or prediction data is missing or ambiguous.
- You MUST resolve a scheduled grade race by an exact shared-registry alias first, then use the versioned deterministic `auto-{circuit}-{hash}` key only for JRA/NAR schedule records because free text must not create identities.
- You MUST keep a deterministic `entity_key` immutable across season and venue changes, and add future presentation metadata without replacing that internal key because key replacement can create a second same-season article.
- You MUST leave `entity_path`、`canonical_path`、seasonal public slug empty for a deterministic identity until an `entity_archive_slug` is curated because an internal key must not create a nonexistent archive URL.
- You MUST use the same `due_grade_race_milestones` decision in registry audit and Planner because a low-demand local race outside its publication lead window must not stop the whole article workflow.
- You MUST order grade-race write orders so that the first pre-race article for a race without any published stage outranks every staged update and result review, because searches happen before the race; when post-race reviews had top priority, the three daily news slots were consumed by reviews and updates, every local grade article on 2026-09-22〜25 first appeared as a next-day review, and article search clicks fell to about one tenth of July.
- You MUST order first pre-race articles (priority 120) by race date when the race is within 7 days (nearest first, then score), and place first articles for races 8 or more days away after them by score, because score alone (grade and distance) let distant G1/JpnI/G2 first articles outrank a local grade race on its eve; on 2026-09-22〜10-02 no local grade race reached the top three on any of 11 days (`topic_candidate_sort_key`, 2026-10-02).
- You MUST NOT create a first-article candidate for a grade other than G1/JpnI until the race is within 3 days (`initial_article_waits_for_entries`), and you MUST leave the waiting races in `issues`, because distant first articles filled all three daily slots and staged updates (confirmed draw, race-day morning) never got a slot; the daily order limit MUST NOT change (2026-10-02).
- You MUST NOT create a result-review candidate for a race that never had a pre-race article, and you MUST leave the skip in `issues`, because an article that first appears after the race is not read from search.
- You MUST keep examining candidates until the number of orders that passed the gates (confirmed frame numbers, confirmed results, evidence, grade-race key) reaches the per-run limit, because a candidate stopped at a gate must not consume an order slot; the limit itself MUST NOT change.
- You MUST resolve a race name in `find_race_demand` by exact alias first and then by the longest contained alias, because a first-match substring search turned 「マイルチャンピオンシップ南部杯」 into 「マイルチャンピオンシップ」 and shifted its race date, grade, and stage.
- You MUST check the planner's grade-race ordering against the `issues` before changing priorities: `D-16未公開警告` now appears only for G1/JpnI, and other grades appear in the 「初回を待つ重賞」 line until D-3.
- You MUST treat a safely derived schedule identity as a warning, not a publication error. Only registry corruption or an unresolved race whose publication milestone is due may fail the workflow.
- You MUST render no bridge DOM, loading state, placeholder, or reserved space while the gate is false.
- You MUST NOT infer a race from article title text in the browser or fall back to another race or `/races/today` because an incorrect destination breaks search intent and attribution.
- You MUST preserve the verified exact race link during a temporary API failure, but hide unverified prediction values.
- You MUST use a dry-run inventory before adding metadata to existing articles and leave ambiguous articles unchanged.
- You MUST keep `race_bridge_enabled=false` in article metadata and require the build-time monetization release gate plus a non-empty reminder ID before changing `NEXT_PUBLIC_ARTICLE_RACE_BRIDGE_MODE` from `off`, because eligibility collection must not silently activate the experiment.
- You MUST protect existing URLs with at least one Search Console click or 100 impressions in the last 28 days; migrations require a direct, loop-free 301 and a self-canonical destination.

### 7. Gate GSC-assisted rewrites

Search Consoleは既存記事の検索意図と改善優先度の判断にだけ使い、記事の事実根拠には使いません。週次監査と手動改稿は通常の記事生成枠から分離します。

**Constraints:**

- You MUST keep grade-race creation and same-season staged updates driven by the race calendar even when GSC has zero or missing data.
- You MUST exclude grade-race articles from normal GSC rewrites from 21 days before through 3 days after the scheduled race and leave factual updates to `update_stage`.
- As a narrow exception, the 16:45 JST pipeline MAY create at most one `grade_race_search_repair` order when the daily GSC monitor proves an 80% impression drop or a 30-position decline for one exact current-season representative URL. This repair is limited to D-21 through D0, or D+1 through D+3 only after confirmed `post_race` data, and MUST observe a separate 48-hour cooldown.
- You MUST NOT show AI偏差値, 予想印, or 先行指標 in a `post_race` or `result_review` article, or place them next to confirmed finishing positions, because the owner decided on 2026-12-22 not to compare past predictions with results. A generic link to the race card is allowed.
- You MUST NOT rewrite a prior-season grade-race article into the current-season version because current-season creation uses a new year-qualified URL.
- You MUST require one exact published candidate slug and a 28-day cooldown before a GSC rewrite.
- You MUST use GSC queries only to infer search intent. Raw queries and GSC metrics MUST NOT enter WriterEvidence or support factual claims because Search Console is not evidence for racing facts.
- You MUST limit a GSC rewrite to title, description, keywords, lead text, and existing H2 labels.
- You MUST keep `grade_race_search_repair` on the same URL, entity, season, race date, and `update_stage`; it MUST NOT add a new article or advance factual stages.
- You MUST reject the rewrite before file mutation if number tokens, tables, H2 bodies, links, canonical, publication date, entity metadata, `update_stage`, ad metadata, or verified race-bridge metadata change.
- You MUST publish only the existing `rewrite_target_slug` file and MUST NOT generate a new slug, article file, redirect, or canonical because the rewrite must preserve the indexed URL exactly.
- You MUST consult `docs/content/gsc_weekly_seo_operations.md` before diagnosing GSC authentication or cost because it records the completed external setup and the applicable free-tier conditions.
- You MUST treat the recorded external setup as completed unless a current workflow or API response proves that access or configuration was removed; do not request unnecessary owner permission or service-account keys.

## Source references

- `AGENTS.md`
- `docs/content/article_creation_flow.md`
- `docs/content/gsc_weekly_seo_operations.md`
- `docs/content/reference_data_summary.md`
- `docs/system-documentation/13_記事生成AIトーンマナー定義書.md`
- `docs/system-documentation/14_自動記事生成システム全体仕様書.md`
- `.github/workflows/keiba-article-pipeline.yml`
- `.github/workflows/keiba-gsc-seo.yml`

## Examples

### Example Input

```text
article_task: SEO Checkerに禁止語を追加する
```

### Example Output

```text
確認:
- Writer/Editor/SEO Checkerの禁止語が矛盾しない
- validate-linksとarticle品質監査を実行
- 公開状態の変更は行わない
```

## Troubleshooting

### 品質監査が既存記事で大量に警告を出す

今回変更で新しく悪化したものと既存の残課題を分けて報告します。既存記事を一括修正する場合は、検索流入やcanonicalの影響があるため別作業として扱います。

### 外部媒体依存が既存記事へ残っている

`npm run article:remediate-independence` で対象を確認し、記事単位で意味を保てる場合のみ `npm run article:remediate-independence:apply` を実行します。媒体依存が主題そのものの場合は、単純置換せず公式事実・UMA-FREE掲載データで全面改稿するか、関連性の高い記事へ統合して301転送します。
