from unittest import TestCase

from symbolchain.sc import AccountRestrictionFlags, TransactionType
from symbolchain.symbol.Network import Address

from puller.model.symbol.AccountRestriction import create_account_restriction_row
from tests.test.SymbolAccountRestrictionTestUtils import create_account_restriction_item, create_expected_restriction_row
from tests.test.SymbolTestConstants import RECIPIENT_ADDRESS, SIGNER_ADDRESS

REQUESTED_ADDRESS = bytes.fromhex(SIGNER_ADDRESS)
OBSERVED_HEIGHT = 12


class AccountRestrictionConversionTest(TestCase):
	def _assert_creates_row(self, item):
		# Arrange:
		expected = create_expected_restriction_row(REQUESTED_ADDRESS, item, OBSERVED_HEIGHT)

		# Act:
		row = create_account_restriction_row(item, REQUESTED_ADDRESS, OBSERVED_HEIGHT)

		# Assert:
		self.assertEqual(expected, row)

	def test_creates_address_restriction_row_preserving_value_case_and_order(self):
		self._assert_creates_row(create_account_restriction_item(REQUESTED_ADDRESS, [{
			'restrictionFlags': AccountRestrictionFlags.ADDRESS.value,
			'values': [RECIPIENT_ADDRESS.lower(), SIGNER_ADDRESS]
		}]))

	def test_creates_mosaic_restriction_row_preserving_value_case_and_order(self):
		self._assert_creates_row(create_account_restriction_item(REQUESTED_ADDRESS, [{
			'restrictionFlags': AccountRestrictionFlags.MOSAIC_ID.value,
			'values': ['72c0212e67a08bce', '0000000000000001']
		}]))

	def test_creates_operation_restriction_row_preserving_integer_value(self):
		# Arrange:
		flags = AccountRestrictionFlags.TRANSACTION_TYPE | AccountRestrictionFlags.OUTGOING | AccountRestrictionFlags.BLOCK

		self._assert_creates_row(create_account_restriction_item(REQUESTED_ADDRESS, [{
			'restrictionFlags': flags.value,
			'values': [TransactionType.TRANSFER.value]
		}]))

	def test_creates_row_with_mixed_directional_rules_preserving_rule_order(self):
		self._assert_creates_row(create_account_restriction_item(REQUESTED_ADDRESS, [
			{
				'restrictionFlags': (AccountRestrictionFlags.ADDRESS | AccountRestrictionFlags.OUTGOING | AccountRestrictionFlags.BLOCK).value,
				'values': [RECIPIENT_ADDRESS]
			},
			{
				'restrictionFlags': (AccountRestrictionFlags.MOSAIC_ID | AccountRestrictionFlags.BLOCK).value,
				'values': ['72C0212E67A08BCE']
			},
			{
				'restrictionFlags': (AccountRestrictionFlags.ADDRESS | AccountRestrictionFlags.BLOCK).value,
				'values': [RECIPIENT_ADDRESS]
			},
			{
				'restrictionFlags': (AccountRestrictionFlags.TRANSACTION_TYPE | AccountRestrictionFlags.OUTGOING).value,
				'values': [TransactionType.TRANSFER.value]
			}
		]))

	def test_creates_row_preserving_additive_fields_without_a_wrapper_id(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS, [{
			'restrictionFlags': (AccountRestrictionFlags.ADDRESS | AccountRestrictionFlags.OUTGOING).value,
			'values': [RECIPIENT_ADDRESS],
			'futureRuleField': ['rule']
		}], futureEntryField={'entry': True})
		item['futureWrapperField'] = {'wrapper': 4}

		self._assert_creates_row(item)

	def test_creates_row_when_version_differs_from_current_node_version(self):
		self._assert_creates_row(create_account_restriction_item(REQUESTED_ADDRESS, version=7))


def _assert_rejects_response(test_case, item, expected_message):
	# Act:
	with test_case.assertRaises(ValueError) as exception_context:
		create_account_restriction_row(item, REQUESTED_ADDRESS, OBSERVED_HEIGHT)

	# Assert:
	test_case.assertEqual(expected_message, str(exception_context.exception))


class AccountRestrictionResponseValidationTest(TestCase):
	def test_rejects_response_that_is_not_a_dict(self):
		_assert_rejects_response(self, [], 'Malformed Symbol account restriction response')

	def test_rejects_missing_account_restrictions_entry(self):
		_assert_rejects_response(self, {}, 'Malformed Symbol account restriction response')

	def test_rejects_account_restrictions_entry_that_is_not_a_dict(self):
		_assert_rejects_response(self, {'accountRestrictions': []}, 'Malformed Symbol account restriction response')

	def test_rejects_missing_version(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS)
		del item['accountRestrictions']['version']

		_assert_rejects_response(self, item, 'Invalid Symbol account restriction version')

	def test_rejects_version_that_is_not_an_exact_integer(self):
		for version in (True, '1'):
			with self.subTest(version=version):
				# Arrange:
				item = create_account_restriction_item(REQUESTED_ADDRESS, version=version)

				_assert_rejects_response(self, item, 'Invalid Symbol account restriction version')

	def test_rejects_malformed_entry_address(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS)
		item['accountRestrictions']['address'] = 'ZZ' * Address.SIZE

		_assert_rejects_response(self, item, 'Invalid Symbol account restriction address')

	def test_rejects_address_that_differs_from_requested_address(self):
		# Arrange:
		item = create_account_restriction_item(bytes.fromhex(RECIPIENT_ADDRESS))

		_assert_rejects_response(self, item, 'Symbol account restriction address does not match requested address')

	def test_rejects_missing_restrictions(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS)
		del item['accountRestrictions']['restrictions']

		_assert_rejects_response(self, item, 'Invalid Symbol account restriction restrictions')

	def test_rejects_restrictions_that_are_not_a_list(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS, {})

		_assert_rejects_response(self, item, 'Invalid Symbol account restriction restrictions')

	def test_rejects_empty_restrictions(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS, [])

		_assert_rejects_response(self, item, 'Invalid Symbol account restriction restrictions')


class AccountRestrictionRuleValidationTest(TestCase):
	def _assert_rejects_value(self, flags, value, expected_message):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS, [{'restrictionFlags': flags.value, 'values': [value]}])

		_assert_rejects_response(self, item, expected_message)

	def test_rejects_rule_that_is_not_a_dict(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS, ['rule'])

		_assert_rejects_response(self, item, 'Invalid Symbol account restriction rule')

	def test_rejects_rule_flags_that_are_not_exact_integers(self):
		for flags in (True, '1'):
			with self.subTest(flags=flags):
				# Arrange:
				item = create_account_restriction_item(REQUESTED_ADDRESS, [{'restrictionFlags': flags, 'values': [RECIPIENT_ADDRESS]}])

				_assert_rejects_response(self, item, 'Invalid Symbol account restriction restrictionFlags')

	def test_rejects_unsupported_integer_flags(self):
		for flags in (
			0,
			(AccountRestrictionFlags.ADDRESS | AccountRestrictionFlags.MOSAIC_ID).value,
			(AccountRestrictionFlags.MOSAIC_ID | AccountRestrictionFlags.OUTGOING).value,
			0xFFFF
		):
			with self.subTest(flags=flags):
				# Arrange:
				item = create_account_restriction_item(REQUESTED_ADDRESS, [{'restrictionFlags': flags, 'values': [RECIPIENT_ADDRESS]}])

				_assert_rejects_response(self, item, 'Invalid Symbol account restriction restrictionFlags')

	def test_rejects_allow_and_block_rules_for_same_directional_slot(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS, [
			{'restrictionFlags': AccountRestrictionFlags.ADDRESS.value, 'values': [RECIPIENT_ADDRESS]},
			{'restrictionFlags': (AccountRestrictionFlags.ADDRESS | AccountRestrictionFlags.BLOCK).value, 'values': [SIGNER_ADDRESS]}
		])

		_assert_rejects_response(self, item, 'Duplicate Symbol account restriction directional flags')

	def test_rejects_missing_values(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS, [{'restrictionFlags': AccountRestrictionFlags.ADDRESS.value}])

		_assert_rejects_response(self, item, 'Invalid Symbol account restriction values')

	def test_rejects_values_that_are_not_a_list(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS, [{
			'restrictionFlags': AccountRestrictionFlags.ADDRESS.value,
			'values': RECIPIENT_ADDRESS
		}])

		_assert_rejects_response(self, item, 'Invalid Symbol account restriction values')

	def test_rejects_empty_values(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS, [{'restrictionFlags': AccountRestrictionFlags.ADDRESS.value, 'values': []}])

		_assert_rejects_response(self, item, 'Invalid Symbol account restriction values')

	def test_rejects_duplicate_values(self):
		# Arrange:
		item = create_account_restriction_item(REQUESTED_ADDRESS, [{
			'restrictionFlags': AccountRestrictionFlags.ADDRESS.value,
			'values': [RECIPIENT_ADDRESS, RECIPIENT_ADDRESS]
		}])

		_assert_rejects_response(self, item, 'Duplicate Symbol account restriction values')

	def test_rejects_duplicate_values_with_different_hex_case(self):
		for flags, value in ((AccountRestrictionFlags.ADDRESS, RECIPIENT_ADDRESS), (AccountRestrictionFlags.MOSAIC_ID, '72C0212E67A08BCE')):
			with self.subTest(flags=flags):
				# Arrange:
				item = create_account_restriction_item(REQUESTED_ADDRESS, [{'restrictionFlags': flags.value, 'values': [value, value.lower()]}])

				_assert_rejects_response(self, item, 'Duplicate Symbol account restriction values')

	def test_rejects_address_value_that_is_not_decoded_address_hex(self):
		for value in (RECIPIENT_ADDRESS[:-2], 'GG' + RECIPIENT_ADDRESS[2:]):
			with self.subTest(value=value):
				self._assert_rejects_value(AccountRestrictionFlags.ADDRESS, value, 'Invalid Symbol account restriction address value')

	def test_rejects_alias_shaped_address_value(self):
		self._assert_rejects_value(
			AccountRestrictionFlags.ADDRESS, '99' + RECIPIENT_ADDRESS[2:], 'Alias Symbol account restriction address value is unresolved')

	def test_rejects_mosaic_value_that_is_not_16_character_hex(self):
		for value in (1, '72C0212E67A08BC', 'G2C0212E67A08BCE'):
			with self.subTest(value=value):
				self._assert_rejects_value(AccountRestrictionFlags.MOSAIC_ID, value, 'Invalid Symbol account restriction mosaic value')

	def test_rejects_alias_shaped_mosaic_value(self):
		self._assert_rejects_value(
			AccountRestrictionFlags.MOSAIC_ID, 'E74B99BA41F4AFEE', 'Alias Symbol account restriction mosaic value is unresolved')

	def test_rejects_operation_value_that_is_not_an_exact_integer(self):
		for value in (True, str(TransactionType.TRANSFER.value), float(TransactionType.TRANSFER.value)):
			with self.subTest(value=value):
				self._assert_rejects_value(
					AccountRestrictionFlags.TRANSACTION_TYPE | AccountRestrictionFlags.OUTGOING,
					value,
					'Invalid Symbol account restriction operation value')

	def test_rejects_unrecognized_operation_type(self):
		self._assert_rejects_value(
			AccountRestrictionFlags.TRANSACTION_TYPE | AccountRestrictionFlags.OUTGOING,
			0xFFFF,
			'Invalid Symbol account restriction operation value')
