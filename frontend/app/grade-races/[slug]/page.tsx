import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Breadcrumb } from "@/components/Breadcrumb";
import { CourseGlyph } from "@/components/CourseGlyph";
import { EntityArticleSection } from "@/components/EntityArticleSection";
import { LineIcon } from "@/components/LineIcon";
import { GradeBadge } from "@/components/RaceParts";
import { RaceSeriesPanel } from "@/components/RaceSeriesPanel";
import { BreadcrumbSchema } from "@/components/StructuredData";
import { getGradeRaceProfile, type GradeRaceProfile } from "@/lib/grade-race-content";
import { getGradeRaceHub, type GradeRaceHub } from "@/lib/grade-race-hub";
import { formatRaceDateLabel } from "@/lib/race-display";
import { getCourseDataPath } from "@/lib/race-url";

type Props = {
  params: { slug: string };
};

// 今週の重賞（1時間）も読むので、ページも1時間で作り直す。
export const revalidate = 3600;
export const dynamicParams = true;

export function generateStaticParams() {
  // 勝ち馬の集計は初回アクセス時に生成し、以後は取り置きを使う。
  return [];
}

const SECTION_CLASS = "mt-4 rounded-[14px] bg-white p-4 ring-1 ring-inset ring-slate-200 sm:p-6";
const HEADING_CLASS = "font-display text-[19px] font-bold leading-snug text-slate-900 sm:text-[21px]";

function getCourseType(race: GradeRaceProfile): string {
  return race.course.replace(/\d+m$/, "");
}

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const race = getGradeRaceProfile(params.slug);
  if (!race) {
    return {
      title: "重賞",
      robots: { index: false, follow: true },
    };
  }

  const { raceDate } = await getGradeRaceHub(race);
  return {
    title: `${race.name} ${raceDate.slice(0, 4)}｜過去の勝ち馬とコース・出走表`,
    description: `${race.name}（${race.grade}・${race.venue}${race.course}）の過去の勝ち馬、コースの特徴、見るポイントをまとめています。出走表とAI偏差値、レース前後の記事へもここから進めます。`,
    alternates: {
      canonical: `/grade-races/${race.slug}`,
    },
  };
}

type SeasonRow = { key: string; icon: "race" | "flag" | "book"; label: string; note: string; href: string };

function getSeasonRows(hub: GradeRaceHub): SeasonRow[] {
  const rows: SeasonRow[] = [];
  if (hub.race) {
    rows.push({
      key: "race",
      icon: hub.race.finished ? "flag" : "race",
      label: hub.race.finished ? "レースの結果" : "出走表とAI偏差値",
      note: `${formatRaceDateLabel(hub.race.date)} ${hub.race.venueName}${hub.race.raceNumber}R`,
      href: hub.race.url,
    });
  }
  if (hub.preArticle) {
    rows.push({
      key: "pre",
      icon: "book",
      label: "レース前の記事",
      note: hub.preArticle.title,
      href: `/articles/${hub.preArticle.slug}`,
    });
  }
  if (hub.postArticle) {
    rows.push({
      key: "post",
      icon: "book",
      label: "レース後の記事",
      note: hub.postArticle.title,
      href: `/articles/${hub.postArticle.slug}`,
    });
  }
  return rows;
}

export default async function GradeRaceDetailPage({ params }: Props) {
  const race = getGradeRaceProfile(params.slug);
  if (!race) notFound();

  const hub = await getGradeRaceHub(race);
  const seasonRows = getSeasonRows(hub);
  const courseType = getCourseType(race);
  const courseLabel = `${race.venue} ${race.course}`;
  const coursePath = getCourseDataPath(race.venue, courseType, Number(race.course.match(/\d+/)?.[0]));

  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "SportsEvent",
    name: race.name,
    startDate: hub.raceDate,
    location: {
      "@type": "Place",
      name: `${race.venue}競馬場`,
    },
    description: race.summary,
    eventStatus: "https://schema.org/EventScheduled",
    url: `https://uma-free.com/grade-races/${race.slug}`,
    organizer: {
      "@type": "Organization",
      name: "日本中央競馬会",
      url: "https://www.jra.go.jp",
    },
  };

  return (
    <>
      <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }} />
      <BreadcrumbSchema
        items={[
          { name: "ホーム", url: "https://uma-free.com" },
          { name: "重賞", url: "https://uma-free.com/grade-races" },
          { name: race.name, url: `https://uma-free.com/grade-races/${race.slug}` },
        ]}
      />
      <Breadcrumb />
      <article className="mx-auto max-w-5xl px-0 pb-12 pt-4 sm:px-4 sm:pb-16">
        <header className="rounded-[16px] bg-white p-4 ring-1 ring-inset ring-slate-200 sm:p-8">
          <div className="flex items-start gap-3 sm:gap-5">
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] font-bold text-slate-500">
                <GradeBadge grade={race.grade} size="s" />
                <span>{formatRaceDateLabel(hub.raceDate, { year: true })}</span>
              </p>
              <h1 className="mt-1 font-display text-[24px] font-bold leading-snug text-slate-900 sm:text-[34px]">{race.name}</h1>
              <p className="mt-1 text-[13.5px] font-bold leading-snug text-slate-600">
                <span className="mr-3 inline-block">{courseLabel}</span>
                <span className="inline-block">{race.qualification}</span>
              </p>
            </div>
            <CourseGlyph venue={race.venue} width={76} activeCourseType={courseType} className="mt-1 shrink-0" />
          </div>
          <p className="mt-3 max-w-3xl text-[14px] leading-[1.75] text-slate-700 sm:text-base">{race.summary}</p>
        </header>

        {seasonRows.length > 0 ? (
          <section className={SECTION_CLASS}>
            <h2 className={HEADING_CLASS}>{hub.seasonLabel}のレースと記事</h2>
            <ul className="mt-2 divide-y divide-slate-200">
              {seasonRows.map((row) => (
                <li key={row.key}>
                  <Link
                    prefetch={false}
                    href={row.href}
                    className="flex min-h-12 items-center gap-3 py-2 transition-colors duration-150 hover:bg-slate-50"
                  >
                    <LineIcon name={row.icon} size={20} className="block shrink-0 text-brand-700" />
                    <span className="min-w-0 flex-1">
                      <span className="block text-[14.5px] font-bold leading-snug text-slate-900">{row.label}</span>
                      <span className="mt-0.5 line-clamp-2 text-[12.5px] leading-[1.5] text-slate-500">{row.note}</span>
                    </span>
                    <LineIcon name="chevR" size={16} className="block shrink-0 text-slate-500" />
                  </Link>
                </li>
              ))}
            </ul>
          </section>
        ) : null}

        <RaceSeriesPanel winners={hub.winners} venue={race.venue} course={race.course} />

        <section className={SECTION_CLASS}>
          <h2 className={HEADING_CLASS}>見るポイント</h2>
          <ul className="mt-2.5 space-y-2 text-[14px] leading-[1.7] text-slate-700 sm:text-[15px]">
            {race.focusPoints.map((point) => (
              <li key={point} className="flex gap-2.5">
                <span className="mt-[0.7em] h-1.5 w-1.5 shrink-0 rounded-full bg-brand-300" aria-hidden="true" />
                <span className="min-w-0 [text-wrap:pretty]">{point}</span>
              </li>
            ))}
          </ul>
        </section>

        {coursePath || hub.sameCourseRaces.length > 0 ? (
          <section className={SECTION_CLASS}>
            <h2 className={HEADING_CLASS}>{courseLabel}</h2>
            {coursePath ? (
              <Link
                prefetch={false}
                href={coursePath}
                className="mt-2 flex min-h-12 items-center gap-3 py-2 transition-colors duration-150 hover:bg-slate-50"
              >
                <LineIcon name="bars" size={20} className="block shrink-0 text-brand-700" />
                <span className="min-w-0 flex-1 text-[14.5px] font-bold leading-snug text-slate-900">このコースの成績を見る</span>
                <LineIcon name="chevR" size={16} className="block shrink-0 text-slate-500" />
              </Link>
            ) : null}
            {hub.sameCourseRaces.length > 0 ? (
              <>
                <h3 className="mt-2 text-[13px] font-bold text-slate-500">同じコースの重賞</h3>
                <ul className="mt-2 flex flex-wrap gap-2">
                  {hub.sameCourseRaces.map((item) => (
                    <li key={item.key}>
                      <Link
                        prefetch={false}
                        href={item.href}
                        className="inline-flex min-h-10 items-center rounded-full bg-slate-50 px-4 text-[13.5px] font-bold text-slate-700 ring-1 ring-inset ring-slate-200 transition-colors duration-150 hover:bg-slate-100"
                      >
                        {item.name}
                      </Link>
                    </li>
                  ))}
                </ul>
              </>
            ) : null}
          </section>
        ) : null}

        <EntityArticleSection
          title={`${race.name}のほかの記事`}
          articles={hub.otherArticles}
          spacingClass="mt-4"
        />
      </article>
    </>
  );
}
