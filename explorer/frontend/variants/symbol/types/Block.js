/** @typedef {import('@/app/types/Block').BlockInfo} BlockInfo */
/** @typedef {import('@/app/types/Block').BlockListItem} BlockListItem */

/**
 * @typedef {object} BlockPageParams
 * @property {number} fromHeight - The height the next page starts from.
 */

/**
 * A block list item with the statement count and the harvesting reward.
 * @typedef {BlockListItem & {
 *   statementCount: number,
 *   blockReward: number
 * }} SymbolBlockListItem
 */

/**
 * @typedef {object} StateHash
 * @property {string} name - The state hash name.
 * @property {string} hash - The state hash value.
 * @property {boolean} isChanged - Whether the hash changed since the previous block, always true for the first block.
 */

/**
 * A block info with the root hashes of the transactions and statements, the state hash and the hashes that form it.
 * @typedef {BlockInfo & {
 *   transactionsHash: string,
 *   receiptsHash: string,
 *   stateHash: string,
 *   stateHashes: StateHash[]
 * }} SymbolBlockInfo
 */

export {};
