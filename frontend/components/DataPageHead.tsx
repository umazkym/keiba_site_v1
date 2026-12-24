// 騎手・コースの一覧、データの見方の見出し（2026-09-25 段階5）。見出しと説明1文だけを置く。
// 上にあった「競馬データベース」の小さなラベルは 2026-12-20 に外した（データベースという入口をなくしたため）。
// 2026-09-26：アイコンの丸い面をやめ、紺のアイコンだけを大きく置く。
import type { ReactNode } from 'react';
import { LineIcon, type LineIconName } from '@/components/LineIcon';

export function DataPageHead({
    title,
    description,
    icon,
    className = '',
}: {
    title: ReactNode;
    description?: ReactNode;
    icon?: LineIconName;
    className?: string;
}) {
    return (
        <header className={className || undefined}>
            {/* アイコンは題名の横だけに置き、説明は下に幅いっぱいで出す */}
            <div className="flex items-center gap-3 sm:gap-4">
                {icon && (
                    <LineIcon name={icon} size={40} className="block h-10 w-10 shrink-0 text-navy sm:h-12 sm:w-12" />
                )}
                <h1 className="min-w-0 font-display text-[24px] font-bold leading-snug text-slate-900 [overflow-wrap:anywhere] sm:text-[32px]">
                    {title}
                </h1>
            </div>
            {description && (
                <p className="mt-2 max-w-3xl text-[14px] leading-relaxed text-slate-700 sm:text-[16px]">{description}</p>
            )}
        </header>
    );
}
