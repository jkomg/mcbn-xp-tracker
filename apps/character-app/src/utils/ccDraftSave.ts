import type { Character } from "~/data/Character"
import { cc, type ApiError } from "~/utils/api"

/**
 * localStorage key holding the id of the CC draft the browser's character
 * belongs to. CreatorPage writes it after the first autosave. The character's
 * own `id` field is never a draft id; anything that needs "the draft this
 * character is saved in" must read this key.
 *
 * The value is shared with drafts already in players' browsers: do not rename.
 */
export const CC_DRAFT_ID_KEY = "cc-draft-id"

export const readStoredDraftId = (): string => {
    // An unreadable ID is not evidence that the character has never been
    // saved. Let the caller keep the local draft and show the storage error.
    return localStorage.getItem(CC_DRAFT_ID_KEY) ?? ""
}

export type SavedDraft = { draftId: string; created: boolean }

/**
 * The stored draft is already with the Storytellers or approved, so it is not
 * the player's to overwrite from here. Raised before any write is attempted.
 */
export class DraftNotEditableError extends Error {
    readonly status: string

    constructor(status: string) {
        super(
            status === "approved"
                ? "The saved copy of this character has already been approved, so it was not overwritten. Your character is still in this browser."
                : "The saved copy of this character is with the Storytellers for review, so it was not overwritten. Your character is still in this browser."
        )
        this.name = "DraftNotEditableError"
        this.status = status
    }
}

/**
 * The server refused the write because the stored draft's status changed after
 * it was read (409), typically a submission landing in between. Nothing was
 * written; the browser's character is untouched.
 */
export class DraftStatusChangedError extends Error {
    constructor() {
        super(
            "The saved copy of this character changed while it was being saved (it may have just been submitted for review), so it was not overwritten. Your character is still in this browser."
        )
        this.name = "DraftStatusChangedError"
    }
}

/**
 * Save the browser's character to the player's CC drafts, the way
 * CreatorPage's autosave would, and resolve only once the server has
 * acknowledged the write.
 *
 *  - A stored draft id whose draft is still `draft` or `revision_requested`
 *    is updated in place (PUT).
 *    The PUT names the status just read as `expected_status`, and the server
 *    applies it only if the draft still has that status. If a submission landed
 *    after the read, the server answers 409, nothing is written, and this throws
 *    DraftStatusChangedError.
 *  - A stored draft that is `submitted` or `approved` is left alone and this
 *    throws DraftNotEditableError. The server accepts an unconditioned PUT to a
 *    submitted draft (STs edit during review), so the client has to refuse:
 *    writing here would replace what the STs are reviewing.
 *  - A stored id the server no longer has (404), or no stored id, creates a
 *    new draft (POST).
 *  - Any other failure (403 creation closed, 401, 5xx, offline, unreadable
 *    storage) is rethrown. A failed preflight prevents writes; a failed write
 *    leaves its remote outcome uncertain. Neither clears the browser's data.
 *
 * Nothing in the browser is changed here. Starting the next character is the
 * caller's job, and only after this resolves.
 */
export const saveCharacterAsDraft = async (
    character: Character,
    characterName: string,
    storedId = readStoredDraftId()
): Promise<SavedDraft> => {
    const payload = {
        character_name: characterName,
        character_data: { ...character, name: characterName }
    }

    if (storedId) {
        let status: string | null = null
        try {
            status = (await cc.getDraft(storedId)).status
        } catch (error) {
            if ((error as ApiError).status !== 404) throw error
        }

        if (status === "draft" || status === "revision_requested") {
            try {
                await cc.saveDraft(storedId, { ...payload, expected_status: status })
            } catch (error) {
                if ((error as ApiError).status === 409) throw new DraftStatusChangedError()
                throw error
            }
            return { draftId: storedId, created: false }
        }
        if (status !== null) {
            throw new DraftNotEditableError(status)
        }
    }

    const draft = await cc.createDraft(payload)
    return { draftId: draft.id, created: true }
}
