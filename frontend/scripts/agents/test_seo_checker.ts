import { checkSEO } from './seo_checker';

const testOnlyFiller = Array.from(
  { length: 120 },
  (_, i) => `これはテストのダミー文章であり、テスト番号は${i}です。`
).join('\n');

const validMarkdown = `---
title: "中山ダート1200m｜8枠複勝率26.8%が教える外枠偏重の買い方"
description: "8枠の複勝率26.8%は1枠の7.0%を19.8pt上回る。スタート直後の芝部分がもたらす外枠有利の構造と、脚質別の狙い目、評価を下げる条件をデータで整理する。直前の出馬表で確認したい順番と、買い目を広げすぎない判断軸も分かる実用メモです。"
keywords: ["中山ダート1200m", "枠順"]
target_keyword: "中山ダート1200m 枠順"
theme_cluster: "asset"
draft: true
---

中山ダート1200mを買うなら、まずは外枠から検討するのが基本だ。過去3年のデータで、8枠の複勝率26.8%に対し、1枠はわずか7.0%しかない。この約3.8倍という異常な格差は、スタート地点の芝部分の長さという物理的なコース構造に起因する。

## 1枠7.0%、8枠26.8%——枠番で回収率が3.8倍変わる理由

スタート直後、外枠の馬は内枠の馬よりも長く芝を走ることができる。芝はダートよりも加速がつきやすいため、外枠の馬が自然と前傾ラップを刻み、内枠の馬へプレッシャーをかける隊列になる。

| 枠番 | 勝率 | 連対率 | 複勝率 | 単勝回収率 |
| :--- | :--- | :--- | :--- | :--- |
| 1枠 | 2.5% | 4.8% | 7.0% | 35% |
| 8枠 | 8.2% | 15.6% | 26.8% | 98% |

さらにデータを見ると、逃げ馬の勝率が突出している。

- 逃げ馬勝率: 15.2%
- 先行馬勝率: 8.5%
- 差し馬勝率: 3.1%

これらのデータが示す通り、砂を被らずに先行できる外枠の馬が明確に有利なのだ。

## データが示す3つの買い目構築ルール

1. **8枠の先行馬は条件が合えば買い目に入れる。**
2. **1枠の逃げ馬は、テンの速さがメンバー中1位でなければ評価を下げる。**
3. **差し馬を狙うなら、外から被されない6〜7枠の中枠から選ぶ。**

${testOnlyFiller}

## このコースで確認したい判断材料

- 確認: 8枠の先行馬は複勝率26.8%で、脚質との組み合わせを見る。
- 相手候補: 6〜7枠の差し馬は展開が流れる時に候補へ残す。
- 慎重: 1枠の逃げ馬はテンの速さが足りるかを確認する。

このコースの最新レースは [今日のAI予想・出馬表](/races/today) で無料公開中。
`;

console.log("Testing SEOChecker...");
const result = checkSEO(validMarkdown);
console.log(result);
if (!result.passed) {
  process.exitCode = 1;
}

// 結果回顧には、レース前のAI偏差値・予想印を残さない
const recapMarkdown = validMarkdown.replace(
  'theme_cluster: "asset"',
  'theme_cluster: "asset"\nupdate_stage: "post_race"\nresult_confirmed: true'
);
const hasRecapError = (markdown: string) =>
  checkSEO(markdown).errors.some((error) => error.includes('結果回顧にレース前の評価'));
const recapCases: Array<[string, string, boolean]> = [
  ['AIの値がない回顧', recapMarkdown, false],
  ['表の見出しにAI偏差値がある回顧', recapMarkdown.replace('| 単勝回収率 |', '| AI偏差値 |'), true],
  ['印がある回顧', recapMarkdown.replace('| 1枠 |', '| ◎ 1枠 |'), true],
  ['AI偏差値がある回顧でない記事', validMarkdown.replace('| 単勝回収率 |', '| AI偏差値 |'), false],
];
for (const [label, markdown, expected] of recapCases) {
  if (hasRecapError(markdown) !== expected) {
    console.error(`NG: ${label}`);
    process.exitCode = 1;
  }
}
