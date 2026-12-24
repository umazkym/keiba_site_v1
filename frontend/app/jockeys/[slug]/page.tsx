import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Breadcrumb } from "@/components/Breadcrumb";
import { BreadcrumbSchema } from "@/components/StructuredData";
import { EntityArticleSection } from "@/components/EntityArticleSection";
import { getArticlesByJockeyEntity } from "@/lib/articles";
import { getJockeyProfile, jockeyProfiles } from "@/lib/growth-content";

type Props = {
  params: { slug: string };
};

export function generateStaticParams() {
  return jockeyProfiles.map((profile) => ({ slug: profile.slug }));
}

export function generateMetadata({ params }: Props): Metadata {
  const profile = getJockeyProfile(params.slug);
  if (!profile) {
    return { title: "騎手データが見つかりません" };
  }

  return {
    title: profile.searchTitle,
    description: profile.metaDescription,
    alternates: {
      canonical: `/jockeys/${profile.slug}`,
    },
  };
}

export default function JockeyPage({ params }: Props) {
  const profile = getJockeyProfile(params.slug);
  if (!profile) notFound();
  const shortName = profile.searchTitle.split("の")[0];
  const jockeyArticles = getArticlesByJockeyEntity(
    profile.slug,
    [profile.name, shortName].filter(Boolean),
    10,
  );

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "ProfilePage",
    name: profile.searchTitle,
    description: profile.metaDescription,
    url: `https://uma-free.com/jockeys/${profile.slug}`,
    mainEntity: {
      "@type": "Person",
      name: profile.name,
      jobTitle: "Jockey",
    },
  };

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      <BreadcrumbSchema
        items={[
          { name: "ホーム", url: "https://uma-free.com" },
          { name: "騎手別データ", url: "https://uma-free.com/jockeys" },
          { name: profile.name, url: `https://uma-free.com/jockeys/${profile.slug}` },
        ]}
      />
      <Breadcrumb />
      <article className="page-col pb-2 pt-2 sm:pb-16 sm:pt-4">
        <header className="rounded-xl bg-white p-3 ring-1 ring-inset ring-slate-200 sm:p-6">
          <p className="text-[14px] font-bold text-slate-500">騎手のデータ</p>
          <h1 className="mt-2 font-display text-[24px] font-bold leading-snug text-slate-900 sm:text-[32px]">
            {profile.searchTitle}
          </h1>
          <p className="mt-4 text-[16px] leading-relaxed text-slate-700 sm:text-base sm:leading-loose">{profile.lead}</p>
        </header>

        <section className="mt-8 rounded-xl bg-white p-3 ring-1 ring-inset ring-slate-200 sm:p-6">
          <h2 className="font-display text-[20px] font-bold text-slate-900">騎乗傾向</h2>
          <p className="mt-3 text-sm leading-relaxed text-slate-700 sm:leading-loose">{profile.summary}</p>
        </section>

        <section className="mt-8 grid gap-4 md:grid-cols-2">
          <div className="rounded-xl bg-white p-3 ring-1 ring-inset ring-slate-200 sm:p-6">
            <h2 className="font-display text-[20px] font-bold text-slate-900">評価を上げたい条件</h2>
            <ul className="mt-4 space-y-2 text-sm leading-relaxed text-slate-600">
              {profile.strengths.map((strength) => (
                <li key={strength} className="border-b border-slate-100 pb-2 last:border-b-0">{strength}</li>
              ))}
            </ul>
          </div>
          <div className="rounded-xl bg-white p-3 ring-1 ring-inset ring-slate-200 sm:p-6">
            <h2 className="font-display text-[20px] font-bold text-slate-900">評価を下げたい条件</h2>
            <ul className="mt-4 space-y-2 text-sm leading-relaxed text-slate-600">
              {profile.checkpoints.map((checkpoint) => (
                <li key={checkpoint} className="border-b border-slate-100 pb-2 last:border-b-0">{checkpoint}</li>
              ))}
            </ul>
          </div>
        </section>

        <section className="mt-8 grid gap-4 md:grid-cols-2">
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 sm:p-4">
            <h2 className="font-display text-[20px] font-bold text-slate-900">関連コース</h2>
            <div className="mt-4 flex flex-wrap gap-2">
              {profile.courseLinks.map((link) => (
                <Link prefetch={false} key={link.href} href={link.href} className="rounded-full bg-white px-4 py-2 text-sm font-bold text-slate-700 hover:text-primary">
                  {link.label}
                </Link>
              ))}
            </div>
          </div>
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 sm:p-4">
            <h2 className="font-display text-[20px] font-bold text-slate-900">関連記事</h2>
            <div className="mt-4 flex flex-wrap gap-2">
              {profile.relatedArticles.map((link) => (
                <Link prefetch={false} key={link.href} href={link.href} className="rounded-full bg-white px-4 py-2 text-sm font-bold text-slate-700 hover:text-primary">
                  {link.label}
                </Link>
              ))}
            </div>
          </div>
        </section>

        <EntityArticleSection
          title={`${profile.name}の記事`}
          articles={jockeyArticles}
          archiveHref={`/articles/jockeys/${profile.slug}`}
          archiveLabel="記事アーカイブ"
        />

        <section className="mt-8 rounded-xl bg-white p-3 ring-1 ring-inset ring-slate-200 sm:p-6">
          {/* 見出しの下の説明文はやめた（2026-09-26） */}
          <h2 className="font-display text-[20px] font-bold text-slate-900">当日のレースに活かす</h2>
          <Link prefetch={false} href="/races/today" className="ui-btn ui-btn--primary mt-4 w-full sm:w-auto">
            今日の騎乗レースを確認する
          </Link>
        </section>
      </article>
    </>
  );
}
