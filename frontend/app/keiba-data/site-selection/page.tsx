import type { Metadata } from "next";
import Link from "next/link";
import { Breadcrumb } from "@/components/Breadcrumb";
import { DataPageHead } from "@/components/DataPageHead";
import { BreadcrumbSchema } from "@/components/StructuredData";

export const metadata: Metadata = {
  title: "競馬予想サイトの選び方｜無料で見るべきポイント",
  description:
    "競馬予想サイトを選ぶときに見るべきポイントを整理。無料範囲、指数の根拠、地方競馬対応、使いやすさ、登録要否を比べます。",
  robots: { index: true, follow: true },
  alternates: {
    canonical: "/keiba-data/site-selection",
  },
};

// 「成績の出し方」の項目は 2026-12-20 に外した（成績のページを閉じたため。自分のサイトが満たさない基準を勧めない）
const criteria = [
  {
    title: "無料で見られる範囲",
    body: "登録する前に、どこまで見られるかを確かめます。基本データと指数が無料で見られないと、自分に合うか判断できません。",
  },
  {
    title: "指数の根拠",
    body: "印だけのサイトより、枠順・脚質・馬場・騎手の何を見ているかが分かるサイトの方が使いこなしやすくなります。",
  },
  {
    title: "地方競馬への対応",
    body: "地方競馬も見る人は、開催場の数、データの更新時間、レースの抜けの有無を見ます。",
  },
  {
    title: "使いやすさ",
    body: "発走の10分前に、スマホで出走表からコースの傾向まですぐ見られるかどうかで、実際に使うかが決まります。",
  },
  {
    title: "注意書き",
    body: "「的中保証」をうたうサイトからは距離を置くのが無難です。参考情報だと書いてあるかを見ます。",
  },
];

const ownFacts = [
  "中央・地方の全レースを、登録なしで見られます。",
  "AI偏差値・対戦成績・展開予測・馬番の傾向をレースごとに出しています。",
  "分析は参考情報で、投票をすすめるものではありません。",
];

export default function SiteSelectionPage() {
  return (
    <>
      <BreadcrumbSchema
        items={[
          { name: "ホーム", url: "https://uma-free.com" },
          { name: "データの見方", url: "https://uma-free.com/keiba-data" },
          { name: "サイトの選び方", url: "https://uma-free.com/keiba-data/site-selection" },
        ]}
      />
      <Breadcrumb />
      <article className="mx-auto flex w-full max-w-[840px] flex-col gap-3 px-1 pb-10 pt-2 sm:gap-4 sm:px-4 sm:pb-14">
        <DataPageHead
          title="競馬予想サイトの選び方"
          description="登録する前に何を見られるか、指数に根拠があるかを先に確かめると、使い始めてからの食い違いが減ります。"
          className="mt-0"
        />

        <ol className="divide-y divide-slate-200 overflow-hidden rounded-xl border border-slate-200 bg-white px-4 sm:px-6">
          {criteria.map((item, index) => (
            <li key={item.title} className="flex gap-3.5 py-3.5 sm:gap-5 sm:py-5">
              <span className="w-5 shrink-0 font-num text-[20px] font-semibold leading-[1.4] text-brand-700 sm:text-[24px]" aria-hidden="true">{index + 1}</span>
              <div className="min-w-0">
                <h2 className="text-[16px] font-bold leading-[1.5] text-slate-900 sm:text-[18px]">{item.title}</h2>
                <p className="mt-0.5 text-[14px] leading-[1.75] text-slate-700 sm:text-[15px]">{item.body}</p>
              </div>
            </li>
          ))}
        </ol>

        <section className="rounded-xl border border-slate-200 bg-white px-4 py-4 sm:px-6 sm:py-5">
          <h2 className="text-[18px] font-bold text-slate-900 sm:text-[20px]">UMA-FREEの場合</h2>
          <ul className="mt-2 space-y-1.5 text-[14px] leading-[1.75] text-slate-700 sm:text-[15px]">
            {ownFacts.map((fact) => (
              <li key={fact} className="flex gap-2.5">
                <span className="mt-[0.75em] h-1.5 w-1.5 shrink-0 rounded-full bg-slate-400" aria-hidden="true" />
                {fact}
              </li>
            ))}
          </ul>
          <div className="mt-4 flex flex-wrap gap-2">
            <Link prefetch={false} href="/races/today" className="ui-btn ui-btn--primary">今日のレースを見る</Link>
            <Link prefetch={false} href="/keiba-data" className="ui-btn ui-btn--secondary">データの見方へ</Link>
          </div>
        </section>
      </article>
    </>
  );
}
