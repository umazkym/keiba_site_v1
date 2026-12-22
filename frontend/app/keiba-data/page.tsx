import type { Metadata } from 'next';
import Link from 'next/link';
import { Breadcrumb } from '@/components/Breadcrumb';
import { DataPageHead } from '@/components/DataPageHead';
import { LineIcon, type LineIconName } from '@/components/LineIcon';
import { PhraseText } from '@/components/PhraseText';
import { BreadcrumbSchema } from '@/components/StructuredData';
import { splitJaPhrases } from '@/lib/jp-phrase';

// 「競馬データベース」の入口だったページ。2026-12-20 に、データの読み方の目次へ作りかえた（利用者の指定）。
// 騎手・コースの成績へは、出走表・記事・重賞のまとめ・フッターから行く。
export const metadata: Metadata = {
    title: 'データの見方｜AI偏差値・馬場状態・馬体重',
    description: 'レース前に見るAI偏差値、馬場状態、馬体重の増減について、数字の読み方をまとめています。',
    robots: { index: true, follow: true },
    alternates: { canonical: '/keiba-data' },
};

const GUIDES: Array<{ href: string; icon: LineIconName; title: string; description: string }> = [
    { href: '/about-ai', icon: 'gauge', title: 'AI偏差値', description: '50がそのレースの平均。計算のしかたと、数字に入っていないもの' },
    { href: '/keiba-data/track-condition', icon: 'flag', title: '馬場状態', description: '良・稍重・重・不良の違いと、評価を動かす順番' },
    { href: '/keiba-data/horse-weight', icon: 'bars', title: '馬体重の増減', description: '±10kg以上で見直す条件と、増えてもよい場合' },
    { href: '/keiba-data/site-selection', icon: 'list', title: '競馬予想サイトの選び方', description: '無料の範囲・指数の根拠・使いやすさの比べ方' },
];

export default function KeibaDataPage() {
    return (
        <>
            <BreadcrumbSchema
                items={[
                    { name: 'ホーム', url: 'https://uma-free.com' },
                    { name: 'データの見方', url: 'https://uma-free.com/keiba-data' },
                ]}
            />
            <Breadcrumb />
            <main id="top" className="mx-auto w-full max-w-[760px] px-1 pb-10 pt-2 sm:px-4 sm:pb-14">
                <DataPageHead title="データの見方" description="レース前に見る数字の読み方です。" className="mt-0" />
                <ul className="mt-3 divide-y divide-slate-200 overflow-hidden rounded-xl border border-slate-200 bg-white sm:mt-5">
                    {GUIDES.map((guide) => (
                        <li key={guide.href}>
                            <Link
                                href={guide.href}
                                prefetch={false}
                                className="flex min-h-16 items-center gap-3.5 px-4 py-3 transition-colors duration-150 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-600 sm:gap-4 sm:px-5 sm:py-4"
                            >
                                <LineIcon name={guide.icon} size={30} className="block shrink-0 text-navy" />
                                <span className="min-w-0 flex-1">
                                    <span className="block text-[15.5px] font-bold text-slate-900 [overflow-wrap:anywhere] [word-break:keep-all] sm:text-[17px]"><PhraseText phrases={splitJaPhrases(guide.title)} /></span>
                                    <span className="mt-0.5 block text-[13px] leading-[1.6] text-slate-600 sm:text-[14px]">{guide.description}</span>
                                </span>
                                <LineIcon name="chevR" size={18} className="block shrink-0 text-slate-400" />
                            </Link>
                        </li>
                    ))}
                </ul>
            </main>
        </>
    );
}
