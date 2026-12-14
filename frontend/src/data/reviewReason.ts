/**
 * Text for a `review_reasons` entry. The backend copies these verbatim from the
 * uncertainty lines of the flagged answer's verdicts (build_case_digest), so they
 * are already sentences in the answer's language and are shown as they come.
 */
export const reviewReasonText = (reason: string): string => reason;
