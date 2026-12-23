/**
 * @template T
 * @typedef {object} Page
 * @property {T[]} data - The items of the page.
 * @property {number} pageNumber - The page number.
 */

/**
 * @template T
 * @template P
 * @typedef {object} CursorPage
 * @property {T[]} data - The items of the page.
 * @property {P|null} nextPageParams - The parameters for the next page, null when there is no next page.
 */

export {};
