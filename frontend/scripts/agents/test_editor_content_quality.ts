import { checkFixedValueHallucination, fitDescriptionToSeo, hasApprovedContentQuality, resolveReplacementOriginal, sanitizeGeneratedText } from './agent_editor';
import { SEO_RULES } from './seo_checker';

function assert(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message);
}

const approvedQuality = {
  answers_search_intent: true,
  has_verifiable_specific_value: true,
  states_applicable_conditions: true,
  states_as_of_or_update_status: true,
};

assert(hasApprovedContentQuality(approvedQuality), '4条件がboolean trueの短い事実記事はEditor承認候補になるべきです');
assert(!hasApprovedContentQuality(undefined), 'content_quality欠落は不合格にする必要があります');
assert(!hasApprovedContentQuality({ ...approvedQuality, answers_search_intent: false }), 'falseの品質項目は不合格にする必要があります');
assert(!hasApprovedContentQuality({ ...approvedQuality, has_verifiable_specific_value: 'true' }), '文字列trueは承認してはいけません');

const longGenericArticle = '一般論だけを繰り返す長い本文。'.repeat(400);
assert(longGenericArticle.length > 3000, '長文ケースを用意できていません');
assert(
  !hasApprovedContentQuality({
    answers_search_intent: false,
    has_verifiable_specific_value: false,
    states_applicable_conditions: false,
    states_as_of_or_update_status: false,
  }),
  '長い一般論をEditorが不合格と評価した場合、公開承認してはいけません',
);

const evidenceNumbers = new Set([35.3, 1200]);
assert(
  checkFixedValueHallucination('複勝率は42.1%です。', evidenceNumbers).hasHallucination,
  'Evidence Packにない数値の置換は拒否する必要があります',
);
assert(
  !checkFixedValueHallucination('複勝率は35.3%です。', evidenceNumbers).hasHallucination,
  'Evidence Packにある数値は拒否してはいけません',
);

// 2026-10-02 の記事回：original はリンク付きの下書きから引用され、本文は自動補正でリンクが外れていた
const linkedOriginal = '他の芝コース傾向、例えば[京都芝1800mの枠順傾向](/articles/2026-04-16-kyototurf1800m-waku-data)や[東京芝1400mの枠順データ](/articles/2026-10-02-tokyoturf-1400-m-waku-data)と比較しても、特定の中枠（3枠）や外寄り（7枠）で単勝回収率が150%以上まで跳ね上がる現象は福島芝1800m特有のポイントといえる。';
const unwrappedSentence = '他の芝コース傾向、例えば京都芝1800mの枠順傾向や東京芝1400mの枠順データと比較しても、特定の中枠（3枠）や外寄り（7枠）で単勝回収率が150%以上まで跳ね上がる現象は福島芝1800m特有のポイントといえる。';
const repairedBody = `## 枠ごとの傾向\n\n${unwrappedSentence}\n\n次の段落。\n`;
assert(
  resolveReplacementOriginal(repairedBody, linkedOriginal) === unwrappedSentence,
  'リンクが外れた本文には、リンクを外した original で照合する必要があります',
);
assert(
  resolveReplacementOriginal(repairedBody, '次の段落。') === '次の段落。',
  '完全一致する original はそのまま返す必要があります',
);
assert(
  resolveReplacementOriginal(repairedBody, '本文に無い文。') === null,
  '本文に無い original は見つからない扱いにする必要があります',
);
const allowedLinkBody = '詳しくは[今日のAI予想・出馬表](/races/today)で確認する。';
assert(
  resolveReplacementOriginal(allowedLinkBody, '詳しくは[今日のAI予想・出馬表](/races/today)で確認する。') !== null,
  '許可されたリンクを含む original は完全一致で照合できる必要があります',
);

// 禁止語の置きかえで言葉が壊れないこと（「絶対値」→「条件が合えば値」のような壊れを防ぐ）
const replacementCases: ReadonlyArray<readonly [string, string]> = [
  ['スピードの絶対値が問われる。', 'スピードの水準が問われる。'],
  ['スタミナの絶対量が必要だ。', 'スタミナの総量が必要だ。'],
  ['勝利の絶対数が多い。', '勝利の数が多い。'],
  ['持ち時計を絶対視しない。', '持ち時計を過信しない。'],
  ['内枠が絶対有利とは限らない。', '内枠が有利とは限らない。'],
  ['絶対に外せない特徴がある。', '外せない特徴がある。'],
  ['絶対的な能力を持つ。', '高い能力を持つ。'],
  ['絶対的なスタミナが要る。', '豊富なスタミナが要る。'],
  ['絶対的な不利ではない。', 'はっきりした不利ではない。'],
  ['絶望的な距離ロスになる。', '厳しい距離ロスになる。'],
  ['壊滅的な回収率だった。', '大きく落ち込んだ回収率だった。'],
  ['速い上がりを叩き出す馬が多い。', '速い上がりを記録する馬が多い。'],
  ['好時計を叩き出した。', '好時計を記録した。'],
  ['払戻は投資額とほぼ同じ。', '払戻は購入額とほぼ同じ。'],
  ['どう買えば良いですか。', 'どう組み立てれば良いですか。'],
  ['先行馬だけを買えば良いわけではない。', '先行馬だけを選べば良いわけではない。'],
  ['圧倒的1番人気と目される。', '断然の1番人気と目される。'],
  ['よくある疑問を解消します。', 'よくある疑問に答えます。'],
  ['距離の不安を解消した。', '距離の不安をなくした。'],
  ['不安が解消した。', '不安がなくなった。'],
  ['出走取消しとなった。', '出走取消となった。'],
  ['好走が期待できる。', '好走が見込める。'],
  ['先手を取る可能性が非常に高い。', '先手を取る可能性が高い。'],
  ['砂を被るリスクが極めて高い。', '砂を被るリスクが高い。'],
  ['高い確率で先行する。', '高い割合で先行する。'],
  ['上位に来ることは間違いない。', '上位に来る可能性が高い。'],
  ['鉄板の軸ではない。', '有力な軸ではない。'],
];
for (const [source, expected] of replacementCases) {
  const once = sanitizeGeneratedText(source);
  assert(once === expected, `「${source}」は「${expected}」になる必要があります（実際: 「${once}」）`);
  assert(sanitizeGeneratedText(once) === once, `「${source}」の置きかえは2回当てても同じである必要があります`);
}

// どの禁止語も、置きかえたあとに禁止語が残らず、もう一度当てても変わらないこと
for (const banned of SEO_RULES.hard_banned_strings) {
  const once = sanitizeGeneratedText(`このコースは${banned}と考える。`);
  const left = SEO_RULES.hard_banned_strings.filter((word) => (word === '買うな' ? /買うな(?!ら)/.test(once) : once.includes(word)));
  assert(left.length === 0, `「${banned}」の置きかえのあとに禁止語が残っています: ${left.join('、')}（「${once}」）`);
  assert(sanitizeGeneratedText(once) === once, `「${banned}」の置きかえは2回当てても同じである必要があります（「${once}」→「${sanitizeGeneratedText(once)}」）`);
}

// 短い説明文に文を足すとき、「。。」にならないこと
for (const short of ['阪神芝2000mの脚質別の勝率・複勝率データを比較する。', '阪神芝2000mの脚質別の勝率・複勝率データを比較する', '']) {
  const fitted = fitDescriptionToSeo(short, { target_keyword: '阪神芝2000m 脚質' });
  assert(!fitted.includes('。。') && !fitted.startsWith('。'), `説明文の句点が重なっています: ${fitted}`);
  assert(fitted.startsWith(short.replace(/。$/, '')), `元の説明文が残っていません: ${fitted}`);
}
