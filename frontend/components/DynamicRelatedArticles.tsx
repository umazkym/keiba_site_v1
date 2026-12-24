// レース画面のいちばん下の「関連する分析記事」。
// 記事は全部で約490本あるので、選ぶところまでサーバーで済ませ、選んだ3本だけをブラウザに送る（2026-12-22。
// 以前は全記事の一覧をブラウザに送り、そこで選んでいた）。1ページ＝1レースなので、選び直しは要らない。
import { RelatedArticleList } from '@/components/ArticleParts';
import { getArticleCourse } from '@/lib/article-course';
import { pickArticleThumbs } from '@/lib/article-thumbs';
import { getRaceArticleMeta } from '@/lib/articles';
import { splitJaPhrases } from '@/lib/jp-phrase';

interface DynamicRelatedArticlesProps {
    venueName: string;
    courseType: string | null;
    distance: number | null;
    count?: number;
}

// 記事の slug に入っている競馬場のローマ字
const VENUE_ROMAJI: Record<string, string> = {
    '東京': 'tokyo', '中山': 'nakayama', '京都': 'kyoto', '阪神': 'hanshin',
    '中京': 'chukyo', '札幌': 'sapporo', '函館': 'hakodate', '福島': 'fukushima',
    '新潟': 'niigata', '小倉': 'kokura',
    // 地方競馬
    '大井': 'ohi', '川崎': 'kawasaki', '船橋': 'funabashi', '浦和': 'urawa',
    '門別': 'mombetsu', '盛岡': 'morioka', '水沢': 'mizusawa', '金沢': 'kanazawa',
    '笠松': 'kasamatsu', '名古屋': 'nagoya', '園田': 'sonoda', '姫路': 'himeji',
    '高知': 'kochi', '佐賀': 'saga',
};

function pickRelatedArticles({ venueName, courseType, distance, count }: Required<DynamicRelatedArticlesProps>) {
    const venueEn = VENUE_ROMAJI[venueName] ?? '';
    const distanceStr = distance != null ? String(distance) : '';
    const surface = courseType?.includes('芝') ? '芝' : courseType?.includes('ダ') ? 'ダート' : null;
    const courseEn = surface === '芝' ? 'turf' : surface === 'ダート' ? 'dirt' : '';

    return getRaceArticleMeta()
        .map((article) => {
            let score = 0;
            const slug = article.slug.toLowerCase();
            const title = article.title;

            // 同じコース（競馬場・芝ダート・距離が全部同じ）の記事をいちばん上に
            const course = getArticleCourse(article.slug);
            if (course && surface && course.venue === venueName && course.courseType === surface && course.distance === distance) score += 4;

            // 競馬場の一致
            if (venueName && title.includes(venueName)) score += 3;
            if (venueEn && slug.includes(venueEn)) score += 3;

            // 距離の一致
            if (distanceStr && (title.includes(distanceStr) || slug.includes(distanceStr))) score += 2;

            // 芝・ダートの一致
            if (courseType && title.includes(courseType)) score += 1;
            if (courseEn && slug.includes(courseEn)) score += 1;

            if (article.category === 'データ分析' || article.category === 'コース分析') score += 0.5;

            return { article, score };
        })
        // 競馬場か距離が合う記事だけにする（関係の薄い記事や入門記事が並ばないように）
        .filter(({ score }) => score >= 2)
        // 点の高い順、同じ点なら新しい順
        .sort((a, b) => b.score - a.score || (a.article.date < b.article.date ? 1 : -1))
        .slice(0, count)
        .map(({ article }) => article);
}

export function DynamicRelatedArticles({ venueName, courseType, distance, count = 3 }: DynamicRelatedArticlesProps) {
    const relatedArticles = pickRelatedArticles({ venueName, courseType, distance, count });
    if (relatedArticles.length === 0) {
        return null;
    }

    const thumbs = pickArticleThumbs(relatedArticles);
    return (
        <div className="my-3 sm:my-6">
            <RelatedArticleList
                headingId="race-related-articles-heading"
                title="関連する分析記事"
                items={relatedArticles.map((article, index) => ({
                    slug: article.slug,
                    title: article.title,
                    titlePhrases: splitJaPhrases(article.title),
                    category: article.category,
                    date: article.date,
                    thumb: thumbs[index],
                }))}
            />
        </div>
    );
}
