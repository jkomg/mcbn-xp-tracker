/**
 * In Memoriam is not offered to players for now.
 *
 * It stays implemented: drafts and approved characters that already use it must
 * still open, score and review correctly, so this hides the choice rather than
 * removing the steps behind it. The server refuses to submit a new In Memoriam
 * draft too; keep IN_MEMORIAM_OPEN in apps/web/app/cc_access.py in step.
 */
export const IN_MEMORIAM_OPEN = false

export const isAncillaModeOpen = (id: "standard" | "in_memoriam") =>
    id === "standard" || IN_MEMORIAM_OPEN
