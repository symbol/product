/**
 * @typedef {object} MosaicInfo
 * @property {string} id - The mosaic id.
 * @property {string} name - The first linked namespace name, or the mosaic id when the mosaic has no name.
 * @property {string} creator - The mosaic creator address.
 * @property {number} divisibility - The mosaic divisibility.
 * @property {number} supply - The mosaic supply after applying divisibility.
 * @property {number} registrationHeight - The height at which the mosaic was registered.
 * @property {string|null} registrationTimestamp - The mosaic registration timestamp.
 * @property {number|null} namespaceExpirationHeight - The mosaic expiration height, null for an unlimited mosaic.
 * @property {boolean} isUnlimitedDuration - Whether the mosaic has unlimited duration.
 * @property {boolean} isSupplyMutable - Whether the mosaic supply can change.
 * @property {boolean} isTransferable - Whether the mosaic is transferable.
 * @property {boolean} isRestrictable - Whether mosaic restrictions can be applied to the mosaic.
 * @property {boolean} isRevokable - Whether the creator can revoke the mosaic from holders.
 */

/**
 * @typedef {MosaicInfo & {
 *   namespaceName: string|null,
 *   rootNamespaceName: string|null,
 *   namespaceRegistrationHeight: number,
 *   description: null,
 *   levy: null
 * }} MosaicDetail
 * @property {string|null} namespaceName - The first linked alias name, or null when the mosaic has no alias.
 * @property {string|null} rootNamespaceName - The root of the namespace name.
 * @property {number} namespaceRegistrationHeight - The mosaic registration height, where the expiry progress starts.
 * @property {null} description - Null because Symbol mosaics have no description.
 * @property {null} levy - Null because Symbol mosaics have no levy.
 */

export {};
