import { getRelatedArticles } from '@/lib/articles';
import { pickArticleThumbs } from '@/lib/article-thumbs';
import { RelatedArticleList } from '@/components/ArticleParts';
import { splitJaPhrases } from '@/lib/jp-phrase';

interface RelatedArticlesProps {
  currentSlug: string;
  count?: number;
}

// 記事の本文の後に置く「次に読む分析」。絵は一覧と同じ規則（lib/article-thumbs.ts）。
export function RelatedArticles({ currentSlug, count = 3 }: RelatedArticlesProps) {
  const relatedArticles = getRelatedArticles(currentSlug, count);
  if (relatedArticles.length === 0) {
    return null;
  }

  const thumbs = pickArticleThumbs(relatedArticles);
  return (
    <RelatedArticleList
      headingId="related-articles-heading"
      items={relatedArticles.map((article, index) => ({
        slug: article.slug,
        title: article.title,
        titlePhrases: splitJaPhrases(article.title),
        category: article.category,
        date: article.date,
        thumb: thumbs[index],
      }))}
    />
  );
}
