// 記事の一覧の絵を決める（サーバー側だけ。記事のファイルを読む）。2026-12-22
// 前は全部の記事に使い回しの写真を当てており、一覧に同じような馬の写真が並んで中身が分からなかった。
// 記事の中身が一目で分かる札を先に選ぶ：
//   1. 騎手の記事 → 名前の札
//   2. 会場（と芝ダート・距離）が読める記事 → コースの形の札
//   3. どちらも読めない記事（入門・海外・ばんえいなど）だけ → 写真
import { getArticleCourse } from '@/lib/article-course';
import { pickArticlePhotos, type ArticlePhoto, type ArticleThumb } from '@/lib/article-visual';
import { COURSE_SHAPES } from '@/lib/course-shapes';

type ThumbSource = {
    slug: string;
    title: string;
    category: string;
    eyecatch?: string;
    date: string;
};

// 「川田将雅騎手」「C.ルメール騎手」の名前の部分。「芝1800m騎手データ」は直前が m なので当たらない。
const NAME = '(?:[A-Z][.．])?((?:[\\p{Script=Han}々]{2,5}|[\\p{Script=Han}々]{1,3}[ぁ-ん]{2,4}|[ァ-ヴー]{2,8}))';
const NAME_BEFORE_KISHU = new RegExp(`${NAME}騎手`, 'u');
// 「武豊の得意コース」「ルメール得意コース」
const NAME_BEFORE_FAVORITE = new RegExp(`^${NAME}の?得意コース`, 'u');
// 「選ぶべき騎手」「狙いたい騎手」など、名前でない言葉
const NOT_A_NAME = /(?:べき|たい|する|した|れる|ける|める|せる|った|ない|いい|よい|しい|から|まで|との|での|への)$/;
// 「中山芝1800m…」「[京都芝2000m]…」のように、コースで始まる題名
const STARTS_WITH_COURSE = /^[【[]?[\p{Script=Han}]{2,3}(?:芝|ダート|ダ\d|障害)/u;

function readJockeyName(article: ThumbSource): string | null {
    if (article.category !== '騎手分析') return null;
    const match = article.title.match(NAME_BEFORE_KISHU) ?? article.title.match(NAME_BEFORE_FAVORITE);
    return match && !NOT_A_NAME.test(match[1]) ? match[1] : null;
}

function pickArticleCard(article: ThumbSource): ArticleThumb | null {
    const course = getArticleCourse(article.slug);
    const drawable = course && COURSE_SHAPES[course.venue] ? course : null;
    // コースで始まる題名はコースの記事（騎手の名前が後ろに出ていても、コースの札にする）
    const jockey = drawable && STARTS_WITH_COURSE.test(article.title) ? null : readJockeyName(article);
    if (jockey) return { kind: 'jockey', name: jockey };
    if (drawable) return { kind: 'course', venue: drawable.venue, courseType: drawable.courseType, distance: drawable.distance };
    return null;
}

// 一覧に並べる記事の絵を、上から順に決める。写真どうしの重なりは、写真を使う記事の中だけで避ける。
export function pickArticleThumbs(articles: ThumbSource[]): ArticleThumb[] {
    const cards = articles.map(pickArticleCard);
    const photos: ArticlePhoto[] = pickArticlePhotos(articles.filter((_, index) => !cards[index]));
    let used = 0;
    return cards.map((card) => card ?? photos[used++]);
}
