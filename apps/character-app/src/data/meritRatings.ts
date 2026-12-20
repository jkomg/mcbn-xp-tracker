/**
 * The highest rating each merit, background and flaw can have, from the
 * creator's own lists (the top of its `cost`). Loresheet splits use it so a
 * player can't put four dots in Cell, a one-dot merit, or six in Contacts
 * (#479). Names the lists don't have (Domain, say) may go up to five.
 */
import { advancedMeritsAndFlaws } from "./MeritsAndFlawsAdvanced"
import { essentialMeritsAndFlaws } from "./MeritsAndFlawsEssentials"

export const DEFAULT_MAX_RATING = 5

const maxRatings = new Map<string, number>()
const minRatings = new Map<string, number>()
for (const category of [...essentialMeritsAndFlaws, ...advancedMeritsAndFlaws]) {
    for (const item of [...category.merits, ...category.flaws]) {
        const top = Math.max(0, ...item.cost)
        maxRatings.set(item.name, Math.max(maxRatings.get(item.name) ?? 0, top))
        const positive = item.cost.filter((c) => c > 0)
        if (positive.length > 0) {
            const bottom = Math.min(...positive)
            minRatings.set(item.name, Math.min(minRatings.get(item.name) ?? bottom, bottom))
        }
    }
}

export const maxRating = (name: string): number => maxRatings.get(name) ?? DEFAULT_MAX_RATING

/**
 * The lowest rating a merit or background can have once taken (Spare Plates
 * starts at two dots). Names the lists don't have start at one.
 */
export const minRating = (name: string): number => minRatings.get(name) ?? 1
