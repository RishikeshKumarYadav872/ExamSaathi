import { usePolled } from "@/components/app/use-polled";
import { listDocuments, type StudyDocument } from "@/lib/api";
import { isRunning } from "@/lib/study";

const isChanging = (documents: StudyDocument[]) => documents.some(isRunning);

/** The student's documents. Asks again while one of them is still being processed. */
export function useDocuments() {
  const { data: documents, error, reload } = usePolled(listDocuments, isChanging);
  return { documents, error, reload };
}
