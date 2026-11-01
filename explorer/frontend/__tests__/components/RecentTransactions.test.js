import '@testing-library/jest-dom';
import { itVariant } from '../test-utils/variants';
import RecentTransactions from '@/app/components/RecentTransactions';
import { TRANSACTION_GROUP } from '@/app/constants';
import { TRANSACTION_TYPE } from '@/variant/transaction/transaction-types';
import { render, screen } from '@testing-library/react';
import TimeAgo from 'javascript-time-ago';
import en from 'javascript-time-ago/locale/en.json';

TimeAgo.addDefaultLocale(en);

jest.mock('next/router', () => ({
	useRouter: () => ({ locale: 'en' })
}));

describe('components/RecentTransactions', () => {
	const blockTime = 30;
	const baseTransaction = {
		signer: 'NBTESTADDRESS',
		sender: 'NBTESTADDRESS',
		hash: 'transaction-hash',
		timestamp: 123456,
		amount: 1000
	};

	const runUnconfirmedTest = (type, expectedStatusText, unexpectedStatusText) => {
		// Arrange:
		const data = [{ ...baseTransaction, type, group: TRANSACTION_GROUP.UNCONFIRMED }];

		// Act:
		render(<RecentTransactions data={data} blockTime={blockTime} />);

		// Assert:
		expect(screen.getByText(expectedStatusText)).toBeInTheDocument();
		if (unexpectedStatusText)
			expect(screen.queryByText(unexpectedStatusText)).not.toBeInTheDocument();
	};

	it('shows confirmation estimate for unconfirmed transfer transactions', () => {
		const expectedStatusText = `value_transactionConfirmationTime::value:${blockTime}`;

		runUnconfirmedTest(TRANSACTION_TYPE.TRANSFER, expectedStatusText, 'label_awaitingCosignatures');
	});

	itVariant('nem')('shows awaiting cosignatures label for unconfirmed multisig transactions', () => {
		runUnconfirmedTest(TRANSACTION_TYPE.MULTISIG, 'label_awaitingCosignatures', /value_transactionConfirmationTime/);
	});

	itVariant('nem')('shows no pending status for confirmed transactions', () => {
		// Arrange:
		const data = [{ ...baseTransaction, type: TRANSACTION_TYPE.MULTISIG, group: TRANSACTION_GROUP.CONFIRMED }];

		// Act:
		render(<RecentTransactions data={data} blockTime={blockTime} />);

		// Assert:
		expect(screen.queryByText(/value_transactionConfirmationTime/)).not.toBeInTheDocument();
		expect(screen.queryByText('label_awaitingCosignatures')).not.toBeInTheDocument();
	});

	itVariant('nem')('shows multisig account as sender for unconfirmed multisig transactions', () => {
		// Arrange:
		const data = [{
			...baseTransaction,
			type: TRANSACTION_TYPE.MULTISIG,
			group: TRANSACTION_GROUP.UNCONFIRMED,
			signer: 'NBCOSIGNATORY',
			sender: 'NBMULTISIG'
		}];

		// Act:
		render(<RecentTransactions data={data} blockTime={blockTime} />);

		// Assert:
		expect(screen.getByTitle(/NBMULTISIG/)).toBeInTheDocument();
		expect(screen.queryByTitle(/NBCOSIGNATORY/)).not.toBeInTheDocument();
	});
});
