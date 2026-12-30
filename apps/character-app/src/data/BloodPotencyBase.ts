/**
 * Blood Potency starting values that depend on nothing else, kept free of imports
 * so `Character.ts` can use them in a compatibility patch without an import cycle
 * (`PredatorType.ts` imports `Character.ts`).
 */

/** The Standard Ancilla card (AncillaModePicker) promises Blood Potency 2 and -1 Humanity (#626). */
export const STANDARD_ANCILLA_BASE_BLOOD_POTENCY = 2
export const STANDARD_ANCILLA_HUMANITY_CHANGE = -1

/** The starting Blood Potency a generation gives, before the predator type. */
export const generationBaseBloodPotency = (generation: number | undefined): number => {
    switch (generation) {
        case 16:
        case 15:
        case 14:
            return 0
        case 13:
        case 12:
            return 1
        case 11:
        case 10:
            return 2
        default:
            return 1
    }
}
