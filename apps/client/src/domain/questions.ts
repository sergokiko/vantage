/** The question a job is waiting on. Each panel answers one kind, so it asks for that kind. */
import type { InputRequest, Job } from './model';

export type QuestionKind = InputRequest['kind'];
export type Question<K extends QuestionKind> = Extract<InputRequest, { kind: K }>;

export function pendingQuestion<K extends QuestionKind>(
  job: Job | null | undefined,
  kind: K,
): Question<K> | null {
  const asked = job?.status === 'awaiting_input' ? job.pendingInput : null;
  return asked?.kind === kind ? (asked as Question<K>) : null;
}
