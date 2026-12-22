import { getArticleArchiveGroupForArticle, getGradeRaceArticleArchiveGroups } from './article-archives';
import { getArticleCourse, getArticleCourseLabel, getKnownCourses, matchCourses } from './article-course';
import type { ArticleMeta } from './articles';
import { getGradeRaceHubPathByName, getGradeRaceNames } from './grade-race-content';
import { getGradeRaceEntity } from './grade-race-entities';
import { jockeyProfiles } from './growth-content';
import { getCourseDataPath } from './race-url';

/**
 * 記事の本文に出てくる重賞・コース・騎手の名前を、そのページへのリンクにする。
 *
 * - 段落と箇条書きの中だけ。見出し・表・元からあるリンク・FAQ の問いには付けない。
 * - 同じ行き先は1記事に1回だけ、1つの段落に2つまで。本文がリンクだらけにならないようにする。
 * - 記事自身の重賞・コース・騎手には付けない。
 * - 行き先のページがあると分かっている名前だけを使う。
 */
type LinkTerm = { text: string; href: string };

const MAX_LINKS_PER_ARTICLE = 10;
const MAX_LINKS_PER_BLOCK = 2;

const BLOCK_TAGS = new Set(['p', 'li']);
const SKIPPED_TAGS = new Set(['a', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'table', 'summary', 'code', 'pre', 'button']);

// 「中京日経賞」の中の「日経賞」や「関東オークス」の中の「オークス」を拾わない。「第70回有馬記念」の「回」だけは許す。
const JOINED_BEFORE = /[\p{Script=Han}ァ-ヺーｦ-ﾟA-Za-zＡ-Ｚａ-ｚ々]$/u;
const COUNTER_BEFORE = /\d回$/;
const KATAKANA_OR_LATIN_END = /[ァ-ヺーA-Za-zＡ-Ｚａ-ｚ]$/u;
const KATAKANA_OR_LATIN_START = /^[ァ-ヺーA-Za-zＡ-Ｚａ-ｚ]/u;

let cachedTerms: { terms: Map<string, string>; pattern: RegExp } | null = null;

function escapeRegExp(value: string): string {
  return value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

type RaceGroup = Pick<ReturnType<typeof getGradeRaceArticleArchiveGroups>[number], 'key' | 'title'>;

// 「東京優駿（日本ダービー）」のような題名は、別名でないとまとめのページに当たらない。
function getGroupHubPath(group: RaceGroup): string | null {
  return [group.title, ...(getGradeRaceEntity(group.key)?.aliases ?? [])]
    .map(getGradeRaceHubPathByName)
    .find((path) => path !== null) ?? null;
}

function gradeRaceTerms(): LinkTerm[] {
  return getGradeRaceArticleArchiveGroups()
    .filter((group) => group.articleCount > 0)
    .flatMap((group) => {
      const href = getGroupHubPath(group) ?? group.href;
      const hubSlug = href.startsWith('/grade-races/') ? href.slice('/grade-races/'.length) : '';
      const names = [
        group.title,
        ...(getGradeRaceEntity(group.key)?.aliases ?? []),
        ...(hubSlug ? getGradeRaceNames(hubSlug) : []),
      ];
      return names.filter((name) => name.length >= 3).map((text) => ({ text, href }));
    });
}

function jockeyTerms(): LinkTerm[] {
  return jockeyProfiles.flatMap((jockey) => {
    const href = `/jockeys/${jockey.slug}`;
    // 外国の騎手は、記事では名字だけ（ルメール）で書くことが多い。
    const names = jockey.name.includes('・') ? [jockey.name, jockey.name.split('・').at(-1) as string] : [jockey.name];
    return names.map((text) => ({ text, href }));
  });
}

function getTerms() {
  if (cachedTerms) return cachedTerms;
  const terms = new Map<string, string>();
  const ambiguous = new Set<string>();
  for (const { text, href } of [...gradeRaceTerms(), ...jockeyTerms()]) {
    const current = terms.get(text);
    if (current && current !== href) ambiguous.add(text);
    else terms.set(text, href);
  }
  ambiguous.forEach((text) => terms.delete(text));
  const names = Array.from(terms.keys()).sort((a, b) => b.length - a.length);
  cachedTerms = { terms, pattern: new RegExp(names.map(escapeRegExp).join('|'), 'gu') };
  return cachedTerms;
}

function isWholeName(text: string, start: number, name: string): boolean {
  const before = text.slice(0, start);
  const after = text.slice(start + name.length);
  if (JOINED_BEFORE.test(before) && !COUNTER_BEFORE.test(before) && !/G[123]$/.test(before)) return false;
  // 盛岡の「マイルチャンピオンシップ南部杯」は、京都のマイルCSとは別のレース。
  if (after.startsWith('南部杯')) return false;
  return !(KATAKANA_OR_LATIN_END.test(name) && KATAKANA_OR_LATIN_START.test(after));
}

// 「阪神の芝1600m〜2400m」「京都・阪神の芝2000m」は、1つのコースの話ではない。
function isCourseRange(text: string, start: number, end: number): boolean {
  return /^\s*[〜～~]/.test(text.slice(end)) || /\p{Script=Han}{2}[・、／/]$/u.test(text.slice(0, start));
}

type Found = { start: number; end: number; href: string };

function findTargets(text: string): Found[] {
  const { terms, pattern } = getTerms();
  const found: Found[] = [];
  for (const { index, text: matched, course } of matchCourses(text)) {
    if (!getKnownCourses().has(getArticleCourseLabel(course))) continue;
    if (isCourseRange(text, index, index + matched.length)) continue;
    const href = getCourseDataPath(course.venue, course.courseType, course.distance);
    if (href) found.push({ start: index, end: index + matched.length, href });
  }
  for (const match of text.matchAll(pattern)) {
    const start = match.index as number;
    if (!isWholeName(text, start, match[0])) continue;
    // 「武豊町」のような、人の名前でない続き方は避ける。
    if (/^[町市]/.test(text.slice(start + match[0].length))) continue;
    found.push({ start, end: start + match[0].length, href: terms.get(match[0]) as string });
  }
  return found.sort((a, b) => a.start - b.start);
}

function getOwnPaths(article: ArticleMeta): string[] {
  const group = getArticleArchiveGroupForArticle(article);
  const course = getArticleCourse(article.slug);
  return [
    group?.href,
    group?.profileHref,
    group ? getGroupHubPath(group) : null,
    article.entityPath,
    article.canonicalPath,
    course ? getCourseDataPath(course.venue, course.courseType, course.distance) : null,
  ].filter((path): path is string => Boolean(path));
}

export function linkArticleEntities(html: string, article: ArticleMeta): string {
  const used = new Set(getOwnPaths(article));
  for (const match of html.matchAll(/<a\s[^>]*href="([^"#?]+)/g)) used.add(match[1]);

  let linkCount = 0;
  let blockLinkCount = 0;
  let skippedDepth = 0;
  let blockDepth = 0;

  return html.split(/(<[^>]+>)/).map((part) => {
    const tag = part.match(/^<(\/?)([a-z][a-z0-9]*)/i);
    if (tag) {
      const name = tag[2].toLowerCase();
      const step = tag[1] ? -1 : 1;
      if (SKIPPED_TAGS.has(name)) skippedDepth = Math.max(0, skippedDepth + step);
      if (BLOCK_TAGS.has(name)) {
        blockDepth = Math.max(0, blockDepth + step);
        blockLinkCount = 0;
      }
      return part;
    }
    if (!part.trim() || part.startsWith('<') || skippedDepth > 0 || blockDepth === 0) return part;

    let result = '';
    let cursor = 0;
    for (const target of findTargets(part)) {
      if (linkCount >= MAX_LINKS_PER_ARTICLE || blockLinkCount >= MAX_LINKS_PER_BLOCK) break;
      if (target.start < cursor || used.has(target.href)) continue;
      used.add(target.href);
      linkCount += 1;
      blockLinkCount += 1;
      result += `${part.slice(cursor, target.start)}<a class="article-ref" href="${target.href}">${part.slice(target.start, target.end)}</a>`;
      cursor = target.end;
    }
    return result + part.slice(cursor);
  }).join('');
}
