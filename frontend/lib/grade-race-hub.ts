import { cache } from 'react';
import { getRaceSeriesData, getWeeklyGradeRaces } from './api';
import { getGradeRaceArticleArchiveSections } from './article-archives';
import { getGradeRaceKeysOnCourse } from './article-course';
import { getArticlesByGradeRaceEntity, type ArticleMeta } from './articles';
import {
    getGradeRaceHubPathByName,
    getGradeRaceNames,
    type GradeRaceProfile,
} from './grade-race-content';
import { findGradeRaceEntityByName, normalizeGradeRaceText } from './grade-race-entities';
import { getJstTodayString, getRaceDetailPath } from './race-url';
import type { SeriesRace } from './types';

const WINNER_LIMIT = 10;
const ARTICLE_LIMIT = 10;

export type GradeRaceHubRace = {
    date: string;
    venueName: string;
    raceNumber: number;
    url: string;
    finished: boolean;
};

export type GradeRaceHub = {
    /** 次に行う日。終わっていれば直近に行った日 */
    raceDate: string;
    /** 見出しの「今年」。年が変わったあとは「2026年」のように年で書く */
    seasonLabel: string;
    race: GradeRaceHubRace | null;
    preArticle: ArticleMeta | null;
    postArticle: ArticleMeta | null;
    otherArticles: ArticleMeta[];
    winners: SeriesRace[];
    sameCourseRaces: { key: string; name: string; href: string }[];
};

function stripRaceDecoration(name: string): string {
    return name
        .normalize('NFKC')
        .replace(/第\d+回/g, '')
        .replace(/\(?(?:Jpn|J・G|G)\s*[1-3I]+\)?\s*$/i, '')
        .trim();
}

/**
 * 名前の一部が同じだけの別のレースを落とす（天皇賞の春と秋・マイルCS と南部杯 など）。
 * 会場では絞らない（宝塚記念の京都開催・マイルCS の阪神開催も同じレースのため）。
 */
function isSameGradeRace(item: SeriesRace, race: GradeRaceProfile, names: string[]): boolean {
    const name = stripRaceDecoration(item.race_name);
    const entity = findGradeRaceEntityByName(name);
    if (entity) return entity.entity_key === race.slug;

    const normalized = normalizeGradeRaceText(name);
    const distance = race.course.match(/\d+/)?.[0];
    return names.some((candidate) => normalized.endsWith(normalizeGradeRaceText(candidate)))
        && Boolean(distance && item.course_label.includes(distance));
}

async function getHistory(race: GradeRaceProfile): Promise<SeriesRace[]> {
    const names = getGradeRaceNames(race.slug);
    const queries = [...new Map(names.map((name) => [normalizeGradeRaceText(name), name])).values()];
    const results = await Promise.all(queries.map((name) => getRaceSeriesData(name)));
    const byId = new Map<string, SeriesRace>();
    for (const result of results) {
        for (const item of result?.history ?? []) {
            if (isSameGradeRace(item, race, names)) byId.set(item.race_id, item);
        }
    }
    return [...byId.values()].sort((a, b) => b.race_date.localeCompare(a.race_date));
}

function isPostRaceArticle(article: ArticleMeta): boolean {
    return /post_race|result/.test(`${article.racePhase ?? ''} ${article.updateStage ?? ''}`)
        || article.title.includes('回顧');
}

function getArticleYear(article: ArticleMeta): string {
    return article.seasonYear || article.title.match(/20\d{2}/)?.[0] || article.date.slice(0, 4);
}

function getArticles(race: GradeRaceProfile): ArticleMeta[] {
    const names = getGradeRaceNames(race.slug);
    const normalizedNames = names.map(normalizeGradeRaceText);
    return getArticlesByGradeRaceEntity(race.slug, names, 40).filter((article) => {
        const key = article.raceEntityKey || (article.entityType === 'grade_race' ? article.entityKey : '');
        if (key) return key === race.slug;
        const title = normalizeGradeRaceText(article.title);
        return normalizedNames.some((name) => title.includes(name));
    });
}

function getSameCourseRaces(race: GradeRaceProfile): GradeRaceHub['sameCourseRaces'] {
    const course = race.course.match(/^(芝|ダート|障害)(\d+)m$/);
    if (!course) return [];
    const keys = new Set(getGradeRaceKeysOnCourse({
        venue: race.venue,
        courseType: course[1] as '芝' | 'ダート' | '障害',
        distance: Number(course[2]),
    }));
    return getGradeRaceArticleArchiveSections()
        .flatMap((section) => section.groups)
        .filter((group) => group.key !== race.slug)
        .filter((group) => keys.has(group.key)
            || (group.badges.includes(race.venue) && group.badges.includes(race.course)))
        .map((group) => ({
            key: group.key,
            name: group.title,
            href: group.profileHref.startsWith('/grade-races/') ? group.profileHref : group.href,
        }));
}

/** 重賞のまとめページに出す物を1か所で集める。 */
export const getGradeRaceHub = cache(async (race: GradeRaceProfile): Promise<GradeRaceHub> => {
    const [history, weekly] = await Promise.all([getHistory(race), getWeeklyGradeRaces()]);
    const hubPath = `/grade-races/${race.slug}`;
    const upcoming = weekly.find((item) => getGradeRaceHubPathByName(item.race_name) === hubPath);

    const raceDate = [race.date, upcoming?.race_date, history[0]?.race_date]
        .filter((date): date is string => Boolean(date))
        .sort()
        .at(-1) as string;
    const year = raceDate.slice(0, 4);
    const held = history.find((item) => item.race_date.startsWith(year));

    let current: GradeRaceHubRace | null = null;
    if (held?.url && held.race_number) {
        current = {
            date: held.race_date,
            venueName: held.venue_name,
            raceNumber: held.race_number,
            url: held.url,
            finished: Boolean(held.winner_name),
        };
    } else if (upcoming?.race_date.startsWith(year)) {
        current = {
            date: upcoming.race_date,
            venueName: upcoming.venue_name,
            raceNumber: upcoming.race_number,
            url: getRaceDetailPath(upcoming.race_date, upcoming.venue_name, upcoming.race_number),
            finished: false,
        };
    }

    const articles = getArticles(race);
    const seasonArticles = articles.filter((article) => getArticleYear(article) === year);
    const preArticle = seasonArticles.find((article) => !isPostRaceArticle(article)) ?? null;
    const postArticle = seasonArticles.find(isPostRaceArticle) ?? null;

    return {
        raceDate,
        seasonLabel: year === getJstTodayString().slice(0, 4) ? '今年' : `${year}年`,
        race: current,
        preArticle,
        postArticle,
        otherArticles: articles
            .filter((article) => article !== preArticle && article !== postArticle)
            .slice(0, ARTICLE_LIMIT),
        winners: history.filter((item) => item.winner_name).slice(0, WINNER_LIMIT),
        sameCourseRaces: getSameCourseRaces(race),
    };
});
