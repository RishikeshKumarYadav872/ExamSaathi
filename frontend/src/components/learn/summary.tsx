import { type OpenSource, Points } from "@/components/learn/sources";
import type { MaterialSection } from "@/lib/api";
import { itemsOf, pagesOf } from "@/lib/study";

export function Summary({ sections, onOpen }: { sections: MaterialSection[]; onOpen: OpenSource }) {
  return sections.map((section, index) => {
    const pages = pagesOf(section.first_page, section.last_page);
    const points = itemsOf([section], "point");
    return (
      <section key={index} className="space-y-3">
        {sections.length > 1 || section.title ? (
          <h2 className="font-heading text-lg font-semibold break-words">
            {section.title ?? pages}
            {section.title && (
              <span className="ml-2 font-sans text-sm font-normal text-muted-foreground">
                {pages}
              </span>
            )}
          </h2>
        ) : null}
        {points.length > 0 ? (
          <Points points={points} onOpen={onOpen} />
        ) : (
          <p className="text-sm text-muted-foreground">
            We found nothing here that we could support with an exact quote.
          </p>
        )}
      </section>
    );
  });
}
