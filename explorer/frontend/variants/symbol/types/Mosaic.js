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

export {};
