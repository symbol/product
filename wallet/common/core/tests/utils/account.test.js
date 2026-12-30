import { getAccountWithoutPrivateKey, walletAccountFromPublicAccount } from '../../src/utils/account';

describe('AccountUtils', () => {
	describe('getAccountWithoutPrivateKey()', () => {
		it('returns the object that excludes the privateKey property', () => {
			// Arrange:
			const account = {
				id: '1',
				name: 'Account 1',
				privateKey: 'private-key-1'
			};
			const expectedResult = {
				id: '1',
				name: 'Account 1'
			};

			// Act:
			const result = getAccountWithoutPrivateKey(account);

			// Assert:
			expect(result).toStrictEqual(expectedResult);
		});
	});

	describe('walletAccountFromPublicAccount()', () => {
		it('returns the wallet account with the name and without the private key', () => {
			// Arrange:
			const publicAccount = {
				address: 'address-1',
				publicKey: 'public-key-1',
				networkIdentifier: 'testnet',
				accountType: 'mnemonic',
				index: 1
			};
			const account = { ...publicAccount, privateKey: 'private-key-1' };
			const expectedResult = { ...publicAccount, name: 'Account 1' };

			// Act:
			const result = walletAccountFromPublicAccount(account, 'Account 1');

			// Assert:
			expect(result).toStrictEqual(expectedResult);
		});
	});
});
