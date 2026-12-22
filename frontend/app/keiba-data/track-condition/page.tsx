import type { Metadata } from "next";
import Link from "next/link";
import { Breadcrumb } from "@/components/Breadcrumb";
import { FaqItem } from "@/components/FaqItem";
import { BreadcrumbSchema } from "@/components/StructuredData";

export const metadata: Metadata = {
  title: "馬場状態とは？良・稍重・重・不良の違いと予想への使い方",
  description:
    "JRAの馬場状態である良・稍重・重・不良の違いを、時計、脚質、枠順、道悪適性の観点から整理。競馬予想で評価を変える順番を解説します。",
  robots: { index: true, follow: true },
  alternates: {
    canonical: "/keiba-data/track-condition",
  },
};

const conditionRows = [
  { name: "良", point: "最も乾いた標準状態", read: "スピード、瞬発力、上がり性能を素直に評価しやすい。" },
  { name: "稍重", point: "少し水分を含む状態", read: "良馬場の能力順を基本にしつつ、パワー型や先行力を少し上げる。" },
  { name: "重", point: "時計がかかりやすい状態", read: "良馬場の高速決着実績だけでは足りない。道悪実績を確認する。" },
  { name: "不良", point: "水分が多く、適性差が出やすい状態", read: "馬場巧者、パワー型、前走凡走馬の巻き返しを検討する。" },
];

// よくある質問（画面の一覧と構造化データで同じ文を使う）
const FAQ_ITEMS = [
  {
    question: "稍重は何と読みますか？",
    answer: "稍重は「ややおも」と読みます。良馬場より水分を含みますが、重馬場ほど大きく悪化していない状態です。",
  },
  {
    question: "重馬場ではどんな馬を評価しますか？",
    answer: "過去に重・不良馬場で好走した馬、時計のかかる条件に強い馬、前で運べるパワー型を確認します。ただしコースや当日のペースで変わります。",
  },
];

export default function TrackConditionPage() {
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
          { name: "馬場状態", url: "https://uma-free.com/keiba-data/track-condition" },
        ]}
      />
      <Breadcrumb />
      <article className="mx-auto w-full max-w-[840px] px-1 pb-10 pt-2 sm:px-4 sm:pb-14">
        <header>
          <h1 className="font-display text-[24px] font-bold leading-snug text-slate-900 sm:text-[32px]">
            馬場状態とは？良・稍重・重・不良の違い
          </h1>
          <p className="mt-1.5 text-[14px] leading-[1.8] text-slate-700 sm:text-[15px]">
            馬場状態が変われば、当然ながら「走れる馬」も変わります。良馬場の能力序列をそのまま信じるのか、それとも道悪適性を重く見るのか。馬場の特性を理解することで、人気馬の信頼度や人気薄の見直し材料を整理しやすくなります。
          </p>
        </header>

        <section className="mt-5 sm:mt-7">
          <h2 className="text-[18px] font-bold text-slate-900 sm:text-[21px]">4つの馬場状態の見方</h2>
          <div className="mt-2 overflow-hidden rounded-xl border border-slate-200 bg-white sm:mt-3">
            {conditionRows.map((row) => (
              <div key={row.name} className="grid gap-0.5 border-b border-slate-200 px-4 py-3 sm:gap-2 last:border-b-0 sm:grid-cols-[80px_1fr_1.6fr]">
                <div className="text-[17px] font-bold text-navy">{row.name}</div>
                <div className="text-sm font-bold text-slate-700">{row.point}</div>
                <div className="text-[14px] leading-[1.75] text-slate-700">{row.read}</div>
              </div>
            ))}
          </div>
        </section>

        <section className="mt-3 divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white px-4 sm:mt-4 md:grid md:grid-cols-3 md:divide-x md:divide-y-0 md:px-0">
          <div className="py-3.5 md:p-5">
            <h3 className="text-[16px] font-bold text-slate-900">時計を見る</h3>
            <p className="mt-1 text-[14px] leading-[1.75] text-slate-700">
              高速決着で好走した馬が、時計のかかる馬場でも同じ力を出せるとは限りません。道悪で大きく着順を落とした経験がないかは必ず見ておきたいポイントです。
            </p>
          </div>
          <div className="py-3.5 md:p-5">
            <h3 className="text-[16px] font-bold text-slate-900">脚質を見る</h3>
            <p className="mt-1 text-[14px] leading-[1.75] text-slate-700">
              道悪で前が粘るか差しが届くかは、含水率やコース形態で変わります。同日の他レースで前後どちらが有利かを掴んでから対象レースに臨むのが定石です。
            </p>
          </div>
          <div className="py-3.5 md:p-5">
            <h3 className="text-[16px] font-bold text-slate-900">実績を見る</h3>
            <p className="mt-1 text-[14px] leading-[1.75] text-slate-700">
              過去に重・不良で馬券圏内に入った実績は、道悪適性の裏付けとして強い材料です。逆に初めての道悪で人気を集めている馬は、過信を避けたいところです。
            </p>
          </div>
        </section>

        <section className="mt-5 sm:mt-7">
          <h2 className="text-[18px] font-bold text-slate-900 sm:text-[21px]">予想に使う順番</h2>
          <ol className="mt-2 divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white px-4 text-[14px] leading-[1.75] text-slate-700 sm:mt-3 sm:px-5 sm:text-[15px]">
            <li className="py-3">
              <strong className="block text-slate-900">1. 能力順を土台にする。</strong>
              AI偏差値と近走の着差・上がりから基本の序列を作ります。
            </li>
            <li className="py-3">
              <strong className="block text-slate-900">2. 馬場で序列を動かす。</strong>
              道悪経験がない人気馬を1段下げ、重馬場巧者を相手候補に加える、といった補正を入れます。
            </li>
            <li className="py-3">
              <strong className="block text-slate-900">3. 当日のレース傾向で裏を取る。</strong>
              同じ競馬場のここまでの結果で、内前残りか外差し有利かを確かめてから最終判断に入ります。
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
            <Link prefetch={false} href="/keiba-data/horse-weight" className="ui-btn ui-btn--secondary">
              馬体重の増減
            </Link>
            <Link prefetch={false} href="/courses" className="ui-btn ui-btn--secondary">
              コースの成績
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
