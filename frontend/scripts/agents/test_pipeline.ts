import { WriteOrder, generateDraft } from './agent_writer';
import { promoteReviewedDraft, quarantineReviewedDraft, reviewDraft } from './agent_editor';
import { runPostWriterArticleFlow, runPreDraftArticleFlow } from './article_flow';
import fs from 'fs';
import path from 'path';
import matter from 'gray-matter';
import { isOrderInArticleScope, prioritizeOrderFiles } from './article_order_priority';
import { generateGradeRaceSearchRepair } from './gsc_seo_rewrite';
import {
  isGeminiCircuitOpen,
  loadGeminiCircuitState,
  recordGeminiFailure,
  recordGeminiSuccess,
} from './gemini_circuit_breaker';
import { GeminiFailureKind, shouldOpenGeminiCircuit } from './gemini_failure';
import {
  createOfficialFactFallbackDraft,
  validateOfficialFactFallbackOrder,
} from './official_fact_fallback';

// .env.local などを読み込む (dotenv等)
import * as dotenv from 'dotenv';
dotenv.config({ path: path.join(__dirname, '../../../.env') }); // Read workspace root .env

const MAX_ARTICLES_PER_RUN = Math.max(
  1,
  Number.parseInt(process.env.ARTICLE_PIPELINE_MAX_ARTICLES || '2', 10) || 2
);
const RESERVE_RACE_UPDATE_SLOT = (process.env.ARTICLE_PIPELINE_RESERVE_RACE_UPDATE_SLOT || 'true').toLowerCase() !== 'false';
const RESERVE_EVERGREEN_SLOT = (process.env.ARTICLE_PIPELINE_RESERVE_EVERGREEN_SLOT || 'true').toLowerCase() !== 'false';
const AGGRESSIVE_COVERAGE = (process.env.KEIBA_ARTICLE_COVERAGE_MODE || 'aggressive').toLowerCase() === 'aggressive';
const ARTICLE_SCOPE = (process.env.KEIBA_ARTICLE_SCOPE || '').trim().toLowerCase();
const GEMINI_CIRCUIT_STATE_PATH = (process.env.GEMINI_CIRCUIT_STATE_PATH || '').trim();

function recordExternalGeminiFailure(kind: GeminiFailureKind | undefined, reason: string): void {
  if (!GEMINI_CIRCUIT_STATE_PATH || !kind || !shouldOpenGeminiCircuit(kind)) return;
  const state = recordGeminiFailure(GEMINI_CIRCUIT_STATE_PATH, kind, reason);
  console.error(
    `[Pipeline] Geminiサーキット更新: kind=${kind}, failures=${state.consecutive_failures}, open_until=${state.open_until || '未開放'}`
  );
}

/**
 * 既存記事のtarget_keywordを全て取得する（重複チェック用）
 */
function getExistingArticleKeywords(): Set<string> {
  const articlesDir = path.join(__dirname, '..', '..', 'content', 'articles');
  const keywords = new Set<string>();

  if (!fs.existsSync(articlesDir)) return keywords;

  const files = fs.readdirSync(articlesDir).filter(f => f.endsWith('.md'));
  for (const file of files) {
    try {
      const content = fs.readFileSync(path.join(articlesDir, file), 'utf-8');
      const { data } = matter(content);
      if (data.target_keyword) {
        keywords.add(data.target_keyword);
      }
    } catch {
      // パースエラーは無視
    }
  }

  return keywords;
}

/**
 * 処理済みのwrite_orderをprocessedディレクトリに移動する
 */
function moveToProcessed(filePath: string): void {
  const processedDir = path.join(path.dirname(filePath), 'processed');
  fs.mkdirSync(processedDir, { recursive: true });
  const destPath = getUniqueDestination(processedDir, path.basename(filePath));
  fs.renameSync(filePath, destPath);
  console.log(`[Pipeline] write_order consumed: ${path.basename(filePath)} → processed/`);
}

function moveToFailed(filePath: string, reason: string): void {
  const failedDir = path.join(path.dirname(filePath), 'failed');
  fs.mkdirSync(failedDir, { recursive: true });
  const destPath = getUniqueDestination(failedDir, path.basename(filePath));
  fs.renameSync(filePath, destPath);
  console.error(`[Pipeline] write_order failed: ${path.basename(filePath)} → failed/ (${reason})`);
}

function getUniqueDestination(directory: string, fileName: string): string {
  const destPath = path.join(directory, fileName);
  if (!fs.existsSync(destPath)) return destPath;

  const parsed = path.parse(fileName);
  return path.join(directory, `${parsed.name}_${Date.now()}${parsed.ext}`);
}

async function runPipeline() {
  console.log("=== UMA-FREE 記事生成パイプライン テスト開始 ===");

  let geminiCircuitBlocked = false;
  if (GEMINI_CIRCUIT_STATE_PATH) {
    const circuitState = loadGeminiCircuitState(GEMINI_CIRCUIT_STATE_PATH);
    if (isGeminiCircuitOpen(circuitState)) {
      geminiCircuitBlocked = true;
      console.warn(`[Pipeline] Gemini記事生成サーキットが停止中です。公式日程だけで作れる重賞記事を確認します: ${circuitState.open_until}`);
    }
  }

  // 最新の write_orders/{YYYYMMDD_HHmmss}.json を取得する
  const ordersDir = path.join(__dirname, '..', '..', '..', 'data', 'write_orders');
  if (!fs.existsSync(ordersDir)) {
    console.error(`指示書ディレクトリが存在しません: ${ordersDir}`);
    return;
  }
  
  // processedディレクトリ内のファイルを除外（トップレベルのJSONファイルのみ対象）
  const filesList = fs.readdirSync(ordersDir).filter(f => f.endsWith('.json'));
  if (filesList.length === 0) {
    console.error(`指示書JSONが見つかりません: ${ordersDir}`);
    return;
  }

  // priority順にソートするための配列を作成
  const loadedOrders = filesList.map(f => {
    try {
      const content = fs.readFileSync(path.join(ordersDir, f), 'utf-8');
      const order = JSON.parse(content);
      return { file: f, order, priority: order.priority || 0 };
    } catch {
      return { file: f, order: null, priority: 0 };
    }
  });

  // 重賞以外の持ち越しは処理せず、消さずにそのまま残す（印を外せば次の回から再開できる）。
  const heldOrders = loadedOrders.filter(item => !isOrderInArticleScope(item.order, ARTICLE_SCOPE));
  if (heldOrders.length > 0) {
    console.log(
      `[Pipeline] 重賞以外の注文 ${heldOrders.length}件は処理せず残します（KEIBA_ARTICLE_SCOPE=${ARTICLE_SCOPE}）: `
      + heldOrders.map(item => item.file).join(', ')
    );
  }
  const heldFiles = new Set(heldOrders.map(item => item.file));

  const sortedFiles = prioritizeOrderFiles(loadedOrders.filter(item => !heldFiles.has(item.file)).sort((a, b) => b.priority - a.priority || a.file.localeCompare(b.file)), {
    maxArticles: MAX_ARTICLES_PER_RUN,
    reserveRaceUpdateSlot: RESERVE_RACE_UPDATE_SLOT,
    reserveEvergreenSlot: RESERVE_EVERGREEN_SLOT,
    aggressiveCoverage: AGGRESSIVE_COVERAGE,
  });

  const files = sortedFiles.map(item => item.file);

  // 既存記事のキーワードを取得（重複チェック用）
  const existingKeywords = getExistingArticleKeywords();
  const seenKeywords = new Set(existingKeywords);
  console.log(`[Pipeline] 既存記事のキーワード数: ${existingKeywords.size}`);
  
  // 最古のwrite_orderから順に処理（未消費のものを優先）
  let attemptedCount = 0;
  let approvedCount = 0;
  let rejectedStreak = 0; // 連続却下数カウンター
  let stoppedForGeminiLimit = false;
  for (const file of files) {
    const orderPath = path.join(ordersDir, file);
    
    let order: WriteOrder;
    try {
      order = JSON.parse(fs.readFileSync(orderPath, 'utf-8'));
    } catch {
      console.warn(`[Pipeline] 無効なJSONファイルをスキップ: ${file}`);
      moveToFailed(orderPath, 'invalid JSON');
      continue;
    }

    // 既存記事との重複チェック
    const isGradeRaceSearchRepair = order.operation === 'grade_race_search_repair';
    if (!isGradeRaceSearchRepair && seenKeywords.has(order.target_keyword)) {
      console.log(`[Pipeline] 重複スキップ（既存記事または同一実行内で処理済み）: ${order.target_keyword}`);
      moveToProcessed(orderPath);
      continue;
    }

    console.log(`[Input] Loading real order from: ${file}`);
    console.log(`[Input] target_keyword: ${order.target_keyword}`);

    if (isGradeRaceSearchRepair) {
      const reportPath = String(order.reference_data?.gsc_repair_report_path || '').trim();
      const targetSlug = String(order.rewrite_target_slug || '').trim();
      if (!reportPath || !targetSlug) {
        moveToFailed(orderPath, '重賞検索救済にreport pathまたはtarget slugがありません');
        continue;
      }
      attemptedCount++;
      try {
        await generateGradeRaceSearchRepair(reportPath, targetSlug);
        approvedCount++;
        rejectedStreak = 0;
        moveToProcessed(orderPath);
      } catch (error) {
        moveToFailed(
          orderPath,
          `重賞検索救済に失敗: ${error instanceof Error ? error.message.slice(0, 180) : String(error).slice(0, 180)}`,
        );
      }
      if (attemptedCount >= MAX_ARTICLES_PER_RUN) break;
      continue;
    }

    // LLMまたは検索が停止していても、確認済み公式日程だけの初回重賞記事は生成する。
    // それ以外のOrderは移動せず、次回の通常パイプラインまでトップレベルに保持する。
    const fallbackGate = validateOfficialFactFallbackOrder(order);
    if (fallbackGate.passed && (geminiCircuitBlocked || !process.env.GEMINI_API_KEY)) {
      attemptedCount++;
      try {
        const fallbackPath = createOfficialFactFallbackDraft(order);
        const finalArticleFlow = runPostWriterArticleFlow(order, fallbackPath);
        console.log(finalArticleFlow.log);
        if (finalArticleFlow.status === 'REJECTED') {
          quarantineReviewedDraft(fallbackPath, finalArticleFlow.log);
          throw new Error(`公式事実品質ゲート後の検査に失敗: ${finalArticleFlow.log.slice(0, 160)}`);
        }
        const approvedPath = promoteReviewedDraft(fallbackPath);
        console.log(`[Pipeline] LLMなし公式事実記事を承認キューへ移動: ${approvedPath}`);
        approvedCount++;
        rejectedStreak = 0;
        moveToProcessed(orderPath);
      } catch (error) {
        // 公式事実が不足したOrderを失敗扱いで消さず、日程訂正・次回再試行へ残す。
        console.error(`[Pipeline] 公式事実定型記事を保留: ${error instanceof Error ? error.message : String(error)}`);
      }
      if (attemptedCount >= MAX_ARTICLES_PER_RUN) break;
      continue;
    }

    if (geminiCircuitBlocked || !process.env.GEMINI_API_KEY) {
      console.warn(`[Pipeline] LLM停止中のためOrderを保持: ${file} (${fallbackGate.errors.join(' / ') || '通常生成が必要'})`);
      stoppedForGeminiLimit = true;
      // 通常Orderが先頭でも、後続の公式事実fallback対象を探す。Orderは移動しない。
      continue;
    }

    const preDraftFlow = await runPreDraftArticleFlow(order);
    console.log(preDraftFlow.log);
    if (preDraftFlow.status === 'REJECTED') {
      moveToFailed(orderPath, `article flow rejected before draft: ${preDraftFlow.log.slice(0, 160)}`);
      if (attemptedCount >= MAX_ARTICLES_PER_RUN) break;
      continue;
    }
    if (preDraftFlow.state.research_sources.length > 0) {
      order.research_sources = preDraftFlow.state.research_sources;
      const existingEvidence = order.reference_data.writer_evidence || { facts: [], metrics: [], as_of: '' };
      const officialFacts = preDraftFlow.state.research_sources.flatMap(source =>
        source.source_type === 'official'
          ? source.allowed_claims.map(text => ({ text, origin: 'official' as const }))
          : []
      );
      order.reference_data.writer_evidence = {
        facts: [...(existingEvidence.facts || []), ...officialFacts].slice(0, 8),
        metrics: existingEvidence.metrics || [],
        as_of: new Date().toISOString(),
      };
      console.log(`[ArticleFlow] research_sources attached: ${order.research_sources.length}`);
    }

    // 本文内の内部リンク候補をWriterへ渡す。
    // ここで渡したスラッグ以外へのリンクは seo_checker が実在チェックで弾く。
    // 追加のLLM呼び出しは発生せず、pre-draftフローで算出済みの結果をそのまま使う。
    if (preDraftFlow.state.related_articles.length > 0) {
      order.related_articles = preDraftFlow.state.related_articles.map(article => ({
        title: article.title,
        slug: article.slug,
      }));
      console.log(`[ArticleFlow] related_articles attached: ${order.related_articles.length}`);
    }

    attemptedCount++;
    seenKeywords.add(order.target_keyword);

    // 1. Writer: 記事ドラフトの生成
    console.log("\n[Step 1] Writer Agent is generating the draft...");
    const writerResult = await generateDraft(order);
    
    if (!writerResult.success || !writerResult.filePath) {
      console.error("記事の生成に失敗しました:", writerResult.error);
      if (writerResult.apiKeyInvalid) {
        recordExternalGeminiFailure(writerResult.failureKind, writerResult.error || 'API key invalid');
        console.error("\n[CRITICAL ERROR] GEMINI_API_KEY が無効、または漏洩判定されています。");
        console.error("安全のため、現在の write_order は未消費（トップレベル）のまま残し、パイプラインを即座に緊急停止します。");
        console.error("Google AI Studioで新しいAPIキーを再生成し、環境変数 GEMINI_API_KEY を設定し直してください。\n");
        process.exit(1);
      }
      if (writerResult.retryable || (writerResult.failureKind && shouldOpenGeminiCircuit(writerResult.failureKind))) {
        recordExternalGeminiFailure(writerResult.failureKind, writerResult.error || 'Gemini external failure');
        console.error("[Pipeline] Geminiの外部制限（クォータ・課金・レート制限等）により停止します。write_orderは未消費のまま残します。");
        stoppedForGeminiLimit = true;
        break;
      }
      moveToFailed(orderPath, writerResult.error || 'writer failed');
      if (attemptedCount >= MAX_ARTICLES_PER_RUN) break;
      continue;
    }

    const postWriterFlow = runPostWriterArticleFlow(order, writerResult.filePath);
    console.log(postWriterFlow.log);
    if (postWriterFlow.status === 'REJECTED') {
      console.warn('[Pipeline] Writer後の機械チェック違反をEditorへ渡し、1回の修正機会を与えます。');
    }

    // 2. Editor & Checker: 完成した記事の検閲と自動修正
    console.log("\n[Step 2] Editor Agent is reviewing the draft...", writerResult.filePath);
    const reviewResult = await reviewDraft(writerResult.filePath, {
      machineIssues: postWriterFlow.criticalIssues.map(issue => `[${issue.node}] ${issue.message}`),
      outputMode: 'staged',
    });
    
    console.log(`\n=== 判定結果: ${reviewResult.status} ===`);
    console.log(reviewResult.log);
    
    if (reviewResult.apiKeyInvalid) {
      recordExternalGeminiFailure(reviewResult.failureKind, reviewResult.log || 'API key invalid');
      console.error("\n[CRITICAL ERROR] レビュー中に GEMINI_API_KEY が無効化、または漏洩判定されました。");
      console.error("安全のため、今回の write_order は未消費のまま残し、パイプラインを即座に緊急停止します。");
      console.error("Google AI Studioで新しいAPIキーを再生成し、環境変数 GEMINI_API_KEY を設定し直してください。\n");
      process.exit(1);
    }

    if (reviewResult.retryable || (reviewResult.failureKind && shouldOpenGeminiCircuit(reviewResult.failureKind))) {
      recordExternalGeminiFailure(reviewResult.failureKind, reviewResult.log || 'Gemini external failure');
      console.error("[Pipeline] Geminiの外部制限（クォータ・課金・レート制限等）によりレビューを停止します。write_orderは未消費のまま残します。");
      stoppedForGeminiLimit = true;
      break;
    } else if (reviewResult.status === 'REJECTED') {
      rejectedStreak++;
      if (reviewResult.newDraftPath) {
        console.log(`修正版のファイルが生成されました: ${reviewResult.newDraftPath}`);
      }
      const rejectReason = reviewResult.newDraftPath
        ? `editor rejected: ${path.basename(reviewResult.newDraftPath)}`
        : `editor rejected: ${reviewResult.log.slice(0, 120)}`;
      moveToFailed(orderPath, rejectReason);

      if (rejectedStreak >= 3) {
        console.error(`\n[CRITICAL ERROR] 3回連続で記事が却下（REJECTED）されました。`);
        console.error("記事品質に系統的な問題が生じている可能性があるため、パイプラインを即座に緊急停止します。\n");
        process.exit(1);
      }

      if (attemptedCount >= MAX_ARTICLES_PER_RUN) break;
      continue;
    } else if (reviewResult.status === 'APPROVED') {
      if (!reviewResult.newDraftPath) {
        moveToFailed(orderPath, 'editor approved without a staged draft path');
        if (attemptedCount >= MAX_ARTICLES_PER_RUN) break;
        continue;
      }
      const finalArticleFlow = runPostWriterArticleFlow(order, reviewResult.newDraftPath);
      console.log(finalArticleFlow.log);
      if (finalArticleFlow.status === 'REJECTED') {
        const rejectedPath = quarantineReviewedDraft(reviewResult.newDraftPath, finalArticleFlow.log);
        rejectedStreak++;
        moveToFailed(orderPath, `final article flow rejected: ${path.basename(rejectedPath)}`);
        if (rejectedStreak >= 3) {
          throw new Error('3回連続で最終記事フローに却下されました。品質問題を確認してください。');
        }
        if (attemptedCount >= MAX_ARTICLES_PER_RUN) break;
        continue;
      }
      const approvedPath = promoteReviewedDraft(reviewResult.newDraftPath);
      console.log(`最終品質ゲートに合格し、承認済みキューに移動しました: ${approvedPath}`);
      approvedCount++;
      rejectedStreak = 0; // 合格時に連続却下カウンターをリセット
      if (GEMINI_CIRCUIT_STATE_PATH) recordGeminiSuccess(GEMINI_CIRCUIT_STATE_PATH);
    }

    // 承認まで進んだwrite_orderのみ消費済みに移動する。
    moveToProcessed(orderPath);
    if (attemptedCount >= MAX_ARTICLES_PER_RUN) break; // 1日最大3記事まで生成
  }

  if (attemptedCount === 0) {
    console.log("[Pipeline] 処理対象のwrite_orderがありませんでした。");
  }

  if (attemptedCount > 0 && approvedCount === 0 && stoppedForGeminiLimit) {
    throw new Error(`Geminiの外部制限で記事生成を保留しました。未処理WriteOrderは次回実行用キャッシュへ保持されます。課金/クォータ復旧後に古い高優先注文から再実行してください。attempted=${attemptedCount}`);
  }

  if (attemptedCount > 0 && approvedCount === 0) {
    throw new Error(`記事生成は実行されましたが、承認済み記事が0件でした。pending/revised/failedのログを確認してください。attempted=${attemptedCount}`);
  }
}

// 実行
runPipeline().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
