import type { Metadata } from "next";
import Link from "next/link";
import { Breadcrumb } from "@/components/Breadcrumb";
import { FaqItem } from "@/components/FaqItem";
import { BreadcrumbSchema } from "@/components/StructuredData";

export const metadata: Metadata = {
  title: "馬体重増減の見方｜±10kg以上で評価を変える条件",
  description:
    "競馬の馬体重増減を、±4kg、±10kg、休み明け、3歳馬の成長分に分けて解説。直前に評価を下げる条件と例外を整理します。",
  robots: { index: true, follow: true },
  alternates: {
    canonical: "/keiba-data/horse-weight",
  },
};

const weightRows = [
  { range: "±0〜4kg", read: "誤差の範囲として扱うことが多い", action: "能力順を大きく変えない" },
  { range: "±6〜8kg", read: "状態変化の可能性を確認する幅", action: "人気馬なら少し慎重に見る" },
  { range: "±10kg以上", read: "調整過程や体調の変化を疑う幅", action: "軸評価を下げるか、相手までにする" },
  { range: "休み明けの増加", read: "成長分・回復分の可能性がある", action: "調教、年齢、過去の好走体重を合わせる" },
];

// よくある質問（画面の一覧と構造化データで同じ文を使う）
const FAQ_ITEMS = [
  {
    question: "馬体重が10kg以上増えていたら評価を下げるべきですか？",
    answer: "必ず評価を下げる必要はありません。休み明け、3歳馬の成長分、過去の好走体重への回帰なら評価を下げすぎない方がよい場合があります。",
  },
  {
    question: "馬体重はいつ予想に入れますか？",
    answer: "基本の能力評価を作ったあと、直前の状態確認として使います。評価を上げる理由よりも、人気馬のリスク確認として使うと判断しやすくなります。",
  },
];

export default function HorseWeightPage() {
  const faqSchema = {
    "@context": "https://schema.org",
    "@type": "FAQPage",
    mainEntity: FAQ_ITEMS.map((item) => ({
      "@type": "Question",
      name: item.question,
      acceptedAnswer: {
        "@type": "Answer",
        text: item.answer,
      },
    })),
  };

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(faqSchema) }} />
      <BreadcrumbSchema
        items={[
          { name: "ホーム", url: "https://uma-free.com" },
          { name: "データの見方", url: "https://uma-free.com/keiba-data" },
          { name: "馬体重増減", url: "https://uma-free.com/keiba-data/horse-weight" },
        ]}
      />
      <Breadcrumb />
      <article className="mx-auto w-full max-w-[840px] px-1 pb-10 pt-2 sm:px-4 sm:pb-14">
        <header>
          <h1 className="font-display text-[24px] font-bold leading-snug text-slate-900 sm:text-[32px]">
            馬体重増減の見方
          </h1>
          <p className="mt-1.5 text-[14px] leading-[1.8] text-slate-700 sm:text-[15px]">
            パドック発表直後に大きな増減を見て慌てる必要はありません。
            大事なのは、その増減が疲労なのか、成長なのか、それともベスト体重への回帰なのかを切り分けることです。
          </p>
        </header>

        <section className="mt-5 sm:mt-7">
          <h2 className="text-[18px] font-bold text-slate-900 sm:text-[21px]">増減幅ごとの見方</h2>
          <div className="mt-2 overflow-hidden rounded-xl border border-slate-200 bg-white sm:mt-3">
            {weightRows.map((row) => (
              <div key={row.range} className="grid gap-0.5 border-b border-slate-200 px-4 py-3 sm:gap-2 last:border-b-0 sm:grid-cols-[110px_1fr_1.2fr]">
                <div className="text-[17px] font-bold text-navy">{row.range}</div>
                <div className="text-sm font-bold text-slate-700">{row.read}</div>
                <div className="text-[14px] leading-[1.75] text-slate-700">{row.action}</div>
              </div>
            ))}
          </div>
        </section>

        <section className="mt-3 divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white px-4 sm:mt-4 md:grid md:grid-cols-3 md:divide-x md:divide-y-0 md:px-0">
          <div className="py-3.5 md:p-5">
            <h3 className="text-[16px] font-bold text-slate-900">減りすぎ</h3>
            <p className="mt-1 text-[14px] leading-[1.75] text-slate-700">
              連戦続きで大幅に絞れている馬は、消耗や輸送疲れが疑われます。人気馬でも中心には据えづらく、相手候補に留めるのが無難です。
            </p>
          </div>
          <div className="py-3.5 md:p-5">
            <h3 className="text-[16px] font-bold text-slate-900">増えすぎ</h3>
            <p className="mt-1 text-[14px] leading-[1.75] text-slate-700">
              太め残りと成長増は意味が違います。休み明けで追い切りの動きが良ければ、体重増だけを理由に評価を下げすぎるのは早計です。
            </p>
          </div>
          <div className="py-3.5 md:p-5">
            <h3 className="text-[16px] font-bold text-slate-900">好走体重への戻り</h3>
            <p className="mt-1 text-[14px] leading-[1.75] text-slate-700">
              前走で絞れすぎて力を出せなかった馬が、過去の好走時と同じ水準まで増量して出走してくるケースです。これは復調のサインと捉え、再評価するチャンスになります。
            </p>
          </div>
        </section>

        <section className="mt-5 sm:mt-7">
          <h2 className="text-[18px] font-bold text-slate-900 sm:text-[21px]">予想に入れる順番</h2>
          <ol className="mt-2 divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white px-4 text-[14px] leading-[1.75] text-slate-700 sm:mt-3 sm:px-5 sm:text-[15px]">
            <li className="py-3">
              <strong className="block text-slate-900">1. 能力評価を先に作る。</strong>
              馬体重は最終判断を決める材料ではなく、リスクを測る材料です。
            </li>
            <li className="py-3">
              <strong className="block text-slate-900">2. 上位人気馬の増減に注目する。</strong>
              1〜3番人気で±10kg以上の変動があれば、過信は禁物です。
            </li>
            <li className="py-3">
              <strong className="block text-slate-900">3. 例外パターンを見落とさない。</strong>
              3歳馬の成長期、長期休養明けの回復増、ベスト体重への回帰は、増減の数字だけでは測れません。
            </li>
          </ol>
        </section>

        {/* 構造化データ（FAQPage）と同じ質問を、画面にも閉じた一覧で出す。ホームのよくある質問と同じ形（2026-09-26） */}
        <section aria-labelledby="page-faq-heading" className="mt-5 rounded-xl border border-slate-200 bg-white px-4 py-3.5 sm:mt-7 md:p-6">
          <h2 id="page-faq-heading" className="text-[18px] font-bold text-slate-900">よくある質問</h2>
          <div className="mt-1 flex flex-col">
            {FAQ_ITEMS.map((item) => (
              <FaqItem key={item.question} question={item.question}>{item.answer}</FaqItem>
            ))}
          </div>
        </section>

        <section className="mt-5 sm:mt-7" aria-label="関連するページ">
          <div className="flex flex-wrap gap-2">
            <Link prefetch={false} href="/articles/2025-11-11-weight-change-impact-analysis" className="ui-btn ui-btn--secondary">
              馬体重±10kgの記事
            </Link>
            <Link prefetch={false} href="/keiba-data/track-condition" className="ui-btn ui-btn--secondary">
              馬場状態
            </Link>
            <Link prefetch={false} href="/races/today" className="ui-btn ui-btn--primary">
              今日のレースを見る
            </Link>
          </div>
        </section>
      </article>
    </>
  );
}
