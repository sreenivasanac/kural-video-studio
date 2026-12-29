import { ArrowUpRight } from "lucide-react";

export function Credit({ title, by, href, site, level = 2 }: {
  title: string;
  by: string;
  href: string | null;
  site: string;
  level?: 1 | 2;
}) {
  const Heading = level === 1 ? "h1" : "h2";
  return (
    <div className="credit">
      <div>
        <Heading>{title}</Heading>
        {by && <p>{by}</p>}
      </div>
      {href && (
        <a className="lnk" href={href} target="_blank" rel="noopener noreferrer">
          Watch on {site} <ArrowUpRight size={15} aria-hidden />
        </a>
      )}
    </div>
  );
}
