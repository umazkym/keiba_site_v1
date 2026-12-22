import { getAllArticles, type Article } from './articles';
import { courseProfiles } from './growth-content';
import { venueSlugToName } from './race-url';

/**
 * 記事が扱うコース。記事の一覧の札と、重賞のページの「同じコースの重賞」に使う。
 *
 * コースの項目を持つ記事は少ないため、題名と冒頭の文から読み取る。
 * 決め手が足りない記事は null のままにする（推測で出さない）。
 */
export type ArticleCourse = {
  venue: string;
  courseType: '芝' | 'ダート' | '障害' | null;
  distance: number | null;
};

export type FullArticleCourse = ArticleCourse & {
  courseType: '芝' | 'ダート' | '障害';
  distance: number;
};

type CourseSource = Pick<
  Article,
  'slug' | 'title' | 'content' | 'category' | 'entityType' | 'entityKey' | 'scheduledVenue'
>;

const VENUES = [
  '札幌', '函館', '福島', '新潟', '東京', '中山', '中京', '京都', '阪神', '小倉',
  '大井', '川崎', '船橋', '浦和', '門別', '盛岡', '水沢', '金沢', '笠松', '名古屋',
  '園田', '姫路', '高知', '佐賀',
];

const COURSE_PATTERN = new RegExp(
  `(${VENUES.join('|')})(?:競馬場)?の?\\s*(芝|ダート|障害)(?:コース)?の?\\s*(\\d,?\\d{3}|\\d{3})\\s*(?:m|ｍ|メートル)`,
  'gu',
);

/** 本文の後ろほど、ほかのレース（前哨戦など）のコースが混ざる。冒頭だけを数える。 */
const LEAD_LENGTH = 3000;

const ENTITY_COURSE_TYPES: Record<string, FullArticleCourse['courseType']> = {
  turf: '芝',
  dirt: 'ダート',
  obstacle: '障害',
};

export function isFullArticleCourse(course: ArticleCourse | null | undefined): course is FullArticleCourse {
  return Boolean(course?.courseType && course.distance);
}

export function getArticleCourseLabel(course: ArticleCourse): string {
  return isFullArticleCourse(course)
    ? `${course.venue}${course.courseType}${course.distance}m`
    : course.venue;
}

/** 文の中のコースの書き方（会場・芝かダート・距離がそろった所）を、場所つきで返す。 */
export function matchCourses(text: string): Array<{ index: number; text: string; course: FullArticleCourse }> {
  return Array.from(text.matchAll(COURSE_PATTERN), (match) => ({
    index: match.index as number,
    text: match[0],
    course: {
      venue: match[1],
      courseType: match[2] as FullArticleCourse['courseType'],
      distance: Number(match[3].replace(',', '')),
    },
  }));
}

function findCourses(text: string): FullArticleCourse[] {
  return matchCourses(text).map(({ course }) => course);
}

function mostCommonCourse(courses: FullArticleCourse[]): { course: FullArticleCourse; count: number } | null {
  const counts = new Map<string, { course: FullArticleCourse; count: number }>();
  for (const course of courses) {
    const label = getArticleCourseLabel(course);
    const entry = counts.get(label);
    if (entry) entry.count += 1;
    else counts.set(label, { course, count: 1 });
  }
  return Array.from(counts.values()).sort((a, b) => b.count - a.count)[0] ?? null;
}

function courseFromEntityKey(entityKey: string | undefined): FullArticleCourse | null {
  const match = entityKey?.match(/^(.+)-(turf|dirt|obstacle)-(\d{3,4})m$/);
  const venue = match ? venueSlugToName(match[1]) : null;
  if (!match || !venue) return null;
  return { venue, courseType: ENTITY_COURSE_TYPES[match[2]], distance: Number(match[3]) };
}

export function readArticleCourse(article: CourseSource): ArticleCourse | null {
  const isRace = article.entityType === 'grade_race' || article.category === '重賞攻略';
  if (article.entityType === 'course') {
    const course = courseFromEntityKey(article.entityKey);
    if (course) return course;
  }

  const inTitle = mostCommonCourse(findCourses(article.title));
  if (inTitle) return inTitle.course;

  if (isRace) {
    const inLead = findCourses(article.content.slice(0, LEAD_LENGTH));
    const candidates = article.scheduledVenue
      ? inLead.filter((course) => course.venue === article.scheduledVenue)
      : inLead;
    const best = mostCommonCourse(candidates);
    if (best && best.count >= 2 && best.count > candidates.length / 2) return best.course;
    return null;
  }

  // 会場だけを扱う記事（全コースの案内など）は、会場の形だけを出す。
  if (article.category === '騎手分析') return null;
  const venues = VENUES.filter((venue) => article.title.includes(venue));
  return venues.length === 1 ? { venue: venues[0], courseType: null, distance: null } : null;
}

type CourseIndex = {
  bySlug: Map<string, ArticleCourse>;
  byGradeRace: Map<string, FullArticleCourse>;
};

let cachedIndex: CourseIndex | null = null;

function getCourseIndex(): CourseIndex {
  if (cachedIndex) return cachedIndex;
  const articles = getAllArticles();
  const bySlug = new Map<string, ArticleCourse>();
  const seriesCourses = new Map<string, FullArticleCourse[]>();
  for (const article of articles) {
    const course = readArticleCourse(article);
    if (!course) continue;
    bySlug.set(article.slug, course);
    if (article.entityType === 'grade_race' && article.entityKey && isFullArticleCourse(course)) {
      const list = seriesCourses.get(article.entityKey);
      if (list) list.push(course);
      else seriesCourses.set(article.entityKey, [course]);
    }
  }

  const byGradeRace = new Map<string, FullArticleCourse>();
  seriesCourses.forEach((courses, entityKey) => {
    const best = mostCommonCourse(courses);
    if (best && best.count > courses.length / 2) byGradeRace.set(entityKey, best.course);
  });

  // 冒頭で読み取れなかった記事は、同じ重賞のほかの記事のコースを使う（会場が違うときは使わない）。
  for (const article of articles) {
    if (bySlug.has(article.slug) || article.entityType !== 'grade_race' || !article.entityKey) continue;
    const course = byGradeRace.get(article.entityKey);
    if (course && (!article.scheduledVenue || article.scheduledVenue === course.venue)) {
      bySlug.set(article.slug, course);
    }
  }

  cachedIndex = { bySlug, byGradeRace };
  return cachedIndex;
}

export function getArticleCourse(slug: string): ArticleCourse | null {
  return getCourseIndex().bySlug.get(slug) ?? null;
}

export function getGradeRaceCourse(entityKey: string): FullArticleCourse | null {
  return getCourseIndex().byGradeRace.get(entityKey) ?? null;
}

/** 同じコース（会場・芝かダート・距離）で行う重賞の鍵。 */
export function getGradeRaceKeysOnCourse(course: ArticleCourse): string[] {
  const label = getArticleCourseLabel(course);
  return Array.from(getCourseIndex().byGradeRace)
    .filter(([, candidate]) => getArticleCourseLabel(candidate) === label)
    .map(([entityKey]) => entityKey);
}

let cachedKnownCourses: Set<string> | null = null;

/** ページがあると分かっているコース（コースの紹介がある所と、重賞で使う所）。 */
export function getKnownCourses(): Set<string> {
  if (!cachedKnownCourses) {
    cachedKnownCourses = new Set([
      ...courseProfiles.map((profile) => `${profile.venueName}${profile.courseName}`),
      ...Array.from(getCourseIndex().byGradeRace.values(), getArticleCourseLabel),
    ]);
  }
  return cachedKnownCourses;
}
