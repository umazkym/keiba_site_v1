import Link from "next/link";
import type { ReactNode } from "react";

type InfoPageShellProps = {
  /** 日本語の短い区分だけ。英語の大文字ラベルは置かない（DESIGN.md） */
  eyebrow?: string;
  title: string;
  description: ReactNode;
  updated?: string;
  children: ReactNode;
  maxWidth?: "normal" | "wide";
};

type InfoSectionProps = {
  title: string;
  children: ReactNode;
  tone?: "default" | "soft" | "notice" | "warning";
};

type InfoDefinitionItem = {
  label: string;
  value: ReactNode;
};

type InfoCardLinkProps = {
  href: string;
  title: string;
  description: string;
};

export function InfoPageShell({
  eyebrow,
  title,
  description,
  updated,
  children,
  maxWidth = "normal",
}: InfoPageShellProps) {
  const widthClass = maxWidth === "wide" ? "page-col" : "page-col page-col-text";

  return (
    <div className={`${widthClass} pb-8 pt-2 sm:pb-12`}>
      <header className="relative overflow-hidden rounded-xl border border-slate-200 bg-white p-3 sm:p-6">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
          <div className="min-w-0">
            {eyebrow && <p className="mb-1 text-xs font-bold text-slate-500">{eyebrow}</p>}
            <h1 className="text-[20px] font-bold leading-snug text-slate-900 sm:text-[32px]">
              {title}
            </h1>
            <div className="mt-2 max-w-3xl text-sm leading-relaxed text-slate-700 sm:text-[16px]">
              {description}
            </div>
          </div>
          {updated && (
            <p className="shrink-0 self-start whitespace-nowrap text-xs text-slate-500 sm:self-auto">
              {updated}
            </p>
          )}
        </div>
      </header>

      <div className="mt-3 space-y-3 sm:mt-4 sm:space-y-4">{children}</div>
    </div>
  );
}

export function InfoSection({ title, children, tone = "default" }: InfoSectionProps) {
  const toneClass = {
    default: "border-slate-200 bg-white",
    soft: "border-slate-200 bg-slate-50",
    notice: "border-slate-200 bg-slate-50",
    warning: "border-slate-200 bg-slate-50",
  }[tone];

  return (
    <section className={`rounded-xl border p-3 sm:p-6 ${toneClass}`}>
      <h2 className="text-[18px] font-bold leading-snug text-slate-900 sm:text-xl">{title}</h2>
      <div className="mt-3 space-y-3 text-sm leading-relaxed text-slate-700 sm:text-[16px]">{children}</div>
    </section>
  );
}

export function InfoDefinitionList({ items }: { items: InfoDefinitionItem[] }) {
  return (
    <dl className="divide-y divide-slate-100 rounded-xl border border-slate-200 bg-white">
      {items.map((item) => (
        <div key={item.label} className="grid gap-1 p-3 sm:grid-cols-[180px_minmax(0,1fr)] sm:gap-4 sm:p-4">
          <dt className="text-sm font-bold text-slate-900">{item.label}</dt>
          <dd className="text-sm leading-relaxed text-slate-700 sm:text-[16px]">{item.value}</dd>
        </div>
      ))}
    </dl>
  );
}

export function InfoCallout({
  children,
  tone = "notice",
}: {
  children: ReactNode;
  tone?: "notice" | "warning" | "danger";
}) {
  const toneClass = {
    notice: "border-slate-200 bg-slate-50 text-slate-900",
    warning: "border-slate-200 bg-slate-50 text-slate-900",
    danger: "border-goal bg-white text-slate-900",
  }[tone];

  return <div className={`rounded-xl border p-3 text-sm leading-relaxed sm:p-4 ${toneClass}`}>{children}</div>;
}

export function InfoCardLink({ href, title, description }: InfoCardLinkProps) {
  return (
    <Link
      prefetch={false}
      href={href}
      className="group block rounded-xl border border-slate-200 bg-white p-3 transition-colors duration-150 hover:border-brand-300 hover:bg-slate-50 sm:p-4"
    >
      <h3 className="text-[16px] font-bold text-slate-900 group-hover:text-brand-700 sm:text-base">{title}</h3>
      <p className="mt-1 text-[14px] leading-relaxed text-slate-600">{description}</p>
    </Link>
  );
}

export function PolicySection({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-3 sm:p-6">
      <h2 className="border-b border-slate-200 pb-2 text-[18px] font-bold leading-snug text-slate-900 sm:text-lg">{title}</h2>
      <div className="mt-3 space-y-3 text-sm leading-relaxed text-slate-700 sm:text-[16px]">{children}</div>
    </section>
  );
}
