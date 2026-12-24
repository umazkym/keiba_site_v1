import type { Metadata } from "next";
import Link from "next/link";
import { Breadcrumb } from "@/components/Breadcrumb";
import { CourseGlyph } from "@/components/CourseGlyph";
import { DataPageHead } from "@/components/DataPageHead";
import { PhraseText } from "@/components/PhraseText";
import { BreadcrumbSchema } from "@/components/StructuredData";
import { GradeRaceRow } from "@/components/WeeklyGradeRaces";
import { getWeeklyGradeRaces } from "@/lib/api";
import { getGradeRaceArticleArchiveSections } from "@/lib/article-archives";
import { gradeRaceProfiles } from "@/lib/grade-race-content";
import { splitJaPhrases } from "@/lib/jp-phrase";
import { getSurfaceKey } from "@/lib/race-display";

export const revalidate = 3600;

export const metadata: Metadata = {
  title: "重賞レースの一覧｜近日の重賞と過去の勝ち馬・記事",
  description:
    "近日の重賞の出走表と、日本ダービーや有馬記念など主なG1の過去の勝ち馬・コース、重賞ごとの記事をまとめています。",
  alternates: {
    canonical: "/grade-races",
  },
};

const SECTION_CLASS = "mt-4 rounded-xl bg-white p-3 ring-1 ring-inset ring-slate-200 sm:mt-6 sm:p-6";
const HEADING_CLASS = "font-display text-[18px] font-bold leading-snug text-slate-900 sm:text-[20px]";

export default async function GradeRacesPage() {
  const weeklyRaces = (await getWeeklyGradeRaces()).sort((a, b) => (
    a.race_date.localeCompare(b.race_date)
    || a.venue_name.localeCompare(b.venue_name)
    || a.race_number - b.race_number
  ));
  const profiles = [...gradeRaceProfiles].sort((a, b) => a.date.localeCompare(b.date));
  const sections = getGradeRaceArticleArchiveSections()
    .map((section) => ({ ...section, groups: section.groups.filter((group) => group.articleCount > 0) }))
    .filter((section) => section.groups.length > 0);

  return (
    <>
      <BreadcrumbSchema
        items={[
          { name: "ホーム", url: "https://uma-free.com" },
          { name: "重賞", url: "https://uma-free.com/grade-races" },
        ]}
      />
      <Breadcrumb />
      <div className="page-col pb-12 sm:pb-16">
        <DataPageHead title="重賞" icon="trophy" />

        {weeklyRaces.length > 0 ? (
          <section className={SECTION_CLASS}>
            <h2 className={HEADING_CLASS}>近日の重賞</h2>
            <div className="mt-1">
              {weeklyRaces.map((race) => (
                <GradeRaceRow key={race.race_id} race={race} />
              ))}
            </div>
          </section>
        ) : null}

        <section className={SECTION_CLASS}>
          <h2 className={HEADING_CLASS}>主なG1の勝ち馬とコース</h2>
          <ul className="mt-3 grid grid-cols-2 gap-2 sm:gap-3 lg:grid-cols-4">
            {profiles.map((race) => (
              <li key={race.slug}>
                <Link
                  prefetch={false}
                  href={`/grade-races/${race.slug}`}
                  className="flex h-full flex-col rounded-lg bg-night p-3 text-white max-[359px]:px-2"
                >
                  {/* 図の高さは場ごとに違うので、同じ高さの箱に入れて名前の位置をそろえる */}
                  <span className="flex h-14 items-center">
                    <CourseGlyph
                      venue={race.venue}
                      width={72}
                      night
                      activeCourseType={getSurfaceKey(race.course) === "dirt" ? "ダート" : "芝"}
                    />
                  </span>
                  <span className="mt-2 block text-[14px] font-bold leading-snug [overflow-wrap:anywhere] [word-break:keep-all] max-[359px]:text-[12px]">
                    <PhraseText phrases={splitJaPhrases(race.name)} />
                  </span>
                  <span className="mt-1 block text-[12px] text-night-sub">{race.venue} {race.course}</span>
                </Link>
              </li>
            ))}
          </ul>
        </section>

        <section className={SECTION_CLASS}>
          <h2 className={HEADING_CLASS}>重賞ごとの記事</h2>
          {sections.map((section) => (
            <div key={section.id} className="mt-3">
              <h3 className="text-[14px] font-bold text-slate-500">{section.title}</h3>
              <ul className="mt-2 flex flex-wrap gap-2">
                {section.groups.map((group) => (
                  <li key={group.key} className="min-w-0">
                    <Link
                      prefetch={false}
                      href={group.profileHref.startsWith("/grade-races/") ? group.profileHref : group.href}
                      className="inline-flex min-h-10 items-center rounded-full bg-slate-50 px-3 py-1 text-[14px] font-bold leading-snug text-slate-700 ring-1 ring-inset ring-slate-200 transition-colors duration-150 hover:bg-slate-100"
                    >
                      {group.title}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </section>
      </div>
    </>
  );
}
