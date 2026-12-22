import { Metadata } from "next";
import Link from "next/link";
import { Breadcrumb } from "@/components/Breadcrumb";
import { AdUnit } from "@/components/AdUnit";
import { DataPageHead } from "@/components/DataPageHead";
import { LineIcon } from "@/components/LineIcon";
import { PhraseText } from "@/components/PhraseText";
import { RaceAnalysisFeatureVisual, raceAnalysisFeatures } from "@/components/RaceAnalysisValueGrid";
import { BreadcrumbSchema } from "@/components/StructuredData";
import { shouldSuppressAdsInDevelopment } from "@/lib/ad-config";
import { splitJaPhrases } from "@/lib/jp-phrase";

// 2026-12-20 に作り直した。影つきの箱に文を並べる形をやめ、目盛りの図と4つの視点の小図で見せる。
// 検証の話・的中率・成績のページへの案内は置かない（AI の精度につながる表示を出さない。利用者の指定）。
export const metadata: Metadata = {
  title: "AI偏差値とは｜見方と計算のしかた",
  description:
    "UMA-FREEのAI偏差値の見方。50がそのレースの平均で、出走馬どうしを比べるための数字です。計算のしかたと、数字に入っていないものを整理します。",
  robots: {
    index: true,
    follow: true,
  },
  openGraph: {
    title: "AI偏差値とは｜見方と計算のしかた",
    description:
      "UMA-FREEのAI偏差値の見方。50がそのレースの平均で、出走馬どうしを比べるための数字です。",
    url: "https://uma-free.com/about-ai",
    siteName: "UMA-FREE",
    locale: "ja_JP",
    type: "article",
  },
  alternates: {
    canonical: "https://uma-free.com/about-ai",
  },
};

// 計算の中身は backend/scripts/predictor.py のとおりに書く（2026-12-20 に読んで確かめた）。
// 使っているのは過去1年の走破タイムだけ。血統・騎手・斤量・馬体重などは入っていないので、入っているように書かない。
const steps = [
  { label: "くらべる", body: "過去1年の走破タイムを、同じ競馬場・芝ダート・距離の平均タイムとくらべます。" },
  { label: "重みをつける", body: "新しいレースほど重く見ます。半年前のレースの重みは、直近の半分です。" },
  { label: "偏差値にする", body: "出走馬どうしでくらべ、平均が50になるように直します。" },
];

const notCounted = ["騎手", "斤量", "馬体重", "枠順", "血統", "馬場状態", "当日の気配"];

const TICKS = [30, 40, 50, 60, 70, 80];

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white px-4 py-4 sm:px-6 sm:py-5">
      <h2 className="text-[18px] font-bold leading-snug text-slate-900 [overflow-wrap:anywhere] [word-break:keep-all] sm:text-[20px]"><PhraseText phrases={splitJaPhrases(title)} /></h2>
      {children}
    </section>
  );
}

/** 30〜80の目盛り。出走表の横棒と同じ範囲で、50の所に「レースの平均」を置く。 */
function ScoreScale() {
  return (
    <div
      role="img"
      aria-label="AI偏差値の目盛り。50がそのレースの平均で、右へ行くほど評価が高い"
      className="mt-4 px-2 pb-1"
    >
      <div className="relative h-3 rounded-full bg-slate-100">
        <div className="absolute inset-y-0 left-[40%] right-0 rounded-r-full bg-brand-600" />
        <div className="absolute inset-y-0 left-[70%] right-0 rounded-r-full bg-ai" />
        <span className="absolute -top-1.5 left-[40%] h-6 w-[3px] -translate-x-1/2 rounded-full bg-navy" />
      </div>
      <div className="relative mt-2.5 h-5 font-num text-[14px] font-semibold text-slate-500">
        {TICKS.map((tick) => (
          <span
            key={tick}
            className={`absolute -translate-x-1/2 whitespace-nowrap ${tick === 50 ? "text-navy" : ""}`}
            style={{ left: `${((tick - 30) / 50) * 100}%` }}
          >
            {tick}
          </span>
        ))}
      </div>
      <div className="relative h-6 text-[12.5px] font-bold">
        <span className="absolute left-[40%] -translate-x-1/2 whitespace-nowrap text-navy">レースの平均</span>
        <span className="absolute right-0 whitespace-nowrap text-ai-deep">評価が高い</span>
      </div>
    </div>
  );
}

export default function AboutAiPage() {
  const shouldRenderAds = !shouldSuppressAdsInDevelopment;

  return (
    <>
      <BreadcrumbSchema
        items={[
          { name: "ホーム", url: "https://uma-free.com" },
          { name: "AI偏差値について", url: "https://uma-free.com/about-ai" },
        ]}
      />
      <Breadcrumb />
      <main className="mx-auto flex w-full max-w-[840px] flex-col gap-3 px-1 pb-8 pt-2 sm:gap-4 sm:px-4 sm:pb-14">
        <DataPageHead
          title="AI偏差値について"
          description="同じレースの出走馬どうしを比べるための数字です。"
          className="mt-0"
        />

        <Panel title="50が、そのレースの平均">
          <ScoreScale />
          <p className="mt-2 text-[14px] leading-[1.8] text-slate-700 sm:text-[15px]">
            比べられるのは同じレースの中だけです。別のレースの60と60は、同じ強さを表しません。
          </p>
        </Panel>

        <Panel title="レースごとに見られる4つの視点">
          <ul className="mt-3 grid gap-x-8 sm:grid-cols-2">
            {raceAnalysisFeatures.map((feature) => (
              <li key={feature.key} className="flex items-center gap-4 border-t border-slate-200 py-3 first:border-t-0 sm:[&:nth-child(2)]:border-t-0">
                <span className="flex h-[30px] w-[74px] shrink-0 items-center"><RaceAnalysisFeatureVisual type={feature.visual} /></span>
                <span className="min-w-0">
                  <span className="block text-[15px] font-bold text-slate-900">{feature.title}</span>
                  <span className="mt-0.5 block text-[13px] text-slate-600 [overflow-wrap:anywhere] [word-break:keep-all]"><PhraseText phrases={splitJaPhrases(feature.description)} /></span>
                </span>
              </li>
            ))}
          </ul>
          <Link prefetch={false} href="/races/today" className="ui-btn ui-btn--primary mt-3">
            今日のレースで見る
            <LineIcon name="arrowR" size={18} className="block shrink-0" />
          </Link>
        </Panel>

        {shouldRenderAds && <AdUnit slot="8529703346" placement="inline" />}

        <Panel title="計算のしかた">
          <ol className="mt-2 divide-y divide-slate-200">
            {steps.map((step, index) => (
              <li key={step.label} className="flex gap-3.5 py-2.5">
                <span className="w-4 shrink-0 font-num text-[18px] font-semibold leading-[1.4] text-brand-700" aria-hidden="true">{index + 1}</span>
                <div className="min-w-0 sm:grid sm:flex-1 sm:grid-cols-[140px_minmax(0,1fr)] sm:gap-4">
                  <h3 className="text-[14.5px] font-bold text-slate-900 sm:text-[15px]">{step.label}</h3>
                  <p className="mt-0.5 text-[13.5px] leading-[1.7] text-slate-700 sm:mt-0 sm:text-[15px]">{step.body}</p>
                </div>
              </li>
            ))}
          </ol>
          <p className="mt-1.5 border-t border-slate-200 pt-3 text-[13.5px] leading-[1.7] text-slate-700 sm:text-[15px]">
            過去1年に平地で走ったことがない馬と、新馬戦・障害戦には、AI偏差値がつきません。
          </p>
        </Panel>

        <Panel title="この数字に入っていないもの">
          <ul className="mt-3 flex flex-wrap gap-2">
            {notCounted.map((item) => (
              <li key={item} className="inline-flex h-8 items-center rounded-lg bg-slate-100 px-3 text-[14px] font-bold text-slate-700">{item}</li>
            ))}
          </ul>
          <p className="mt-3 text-[14px] leading-[1.8] text-slate-700 sm:text-[15px]">
            騎手の成績と、同じ条件での成績は、出走表の馬の行を開くと見られます。{""}
            AI偏差値は結果を保証するものではなく、対戦成績や展開予測と合わせて見る参考の数字です。
          </p>
        </Panel>

        {shouldRenderAds && <AdUnit slot="1489598374" placement="inline" />}

        <nav aria-label="関連するページ" className="divide-y divide-slate-200 overflow-hidden rounded-xl border border-slate-200 bg-white">
          {[
            { href: "/keiba-data", label: "データの見方" },
            { href: "/articles", label: "データ分析記事" },
            { href: "/about", label: "運営者情報" },
          ].map((link) => (
            <Link key={link.href} prefetch={false} href={link.href} className="flex min-h-12 items-center px-4 text-[14.5px] font-bold text-slate-900 transition-colors duration-150 hover:bg-slate-50 sm:px-6">
              <span className="flex-1">{link.label}</span>
              <LineIcon name="chevR" size={18} className="block shrink-0 text-slate-400" />
            </Link>
          ))}
        </nav>
      </main>
    </>
  );
}
