import Link from "next/link";
import { Fragment } from "react";

export type Crumb = { label: string; href?: string };

export function Breadcrumbs({ items }: { items: Crumb[] }) {
  return (
    <nav aria-label="Breadcrumb" className="min-w-0">
      <ol className="flex min-w-0 items-center gap-2 text-sm text-muted-foreground">
        {items.map((c, n) => (
          <Fragment key={n}>
            {n > 0 && (
              <li aria-hidden className="text-border">
                /
              </li>
            )}
            <li className="min-w-0 truncate last:font-medium last:text-foreground">
              {c.href ? (
                <Link href={c.href} className="rounded transition-colors hover:text-foreground">
                  {c.label}
                </Link>
              ) : (
                <span aria-current="page">{c.label}</span>
              )}
            </li>
          </Fragment>
        ))}
      </ol>
    </nav>
  );
}
