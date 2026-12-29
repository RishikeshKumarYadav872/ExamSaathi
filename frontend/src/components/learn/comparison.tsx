import { type OpenSource, Points } from "@/components/learn/sources";
import { Badge } from "@/components/ui/badge";
import type { Aspect, Material } from "@/lib/api";

const RELATIONS = {
  same: "They say the same",
  different: "They say different things",
  conflict: "They contradict each other",
} as const;

export function Comparison({
  aspects,
  documents,
  onOpen,
}: {
  aspects: Aspect[];
  documents: Material["documents"];
  onOpen: OpenSource;
}) {
  const names = new Map(documents.map(({ id, display_name: name }) => [id, name]));
  return aspects.map(({ aspect, relation, documents: columns }, index) => (
    <section key={index} className="space-y-3 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-heading text-lg font-semibold break-words">{aspect}</h2>
        {relation && (
          <Badge variant={relation === "conflict" ? "destructive" : "secondary"}>
            {RELATIONS[relation]}
          </Badge>
        )}
      </div>
      <div className="grid gap-4 text-sm sm:grid-cols-2">
        {columns.map(({ document_id: id, points }) => (
          <div key={id} className="min-w-0 space-y-2">
            <h3 className="font-medium break-words">{names.get(id)}</h3>
            {points.length > 0 ? (
              <Points points={points} onOpen={onOpen} />
            ) : (
              <p className="text-muted-foreground">
                Nothing found in the pages we compared. It can still be somewhere else.
              </p>
            )}
          </div>
        ))}
      </div>
    </section>
  ));
}
