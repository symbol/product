from decimal import Decimal
from unittest import TestCase

from symbolchain.sc import AccountRestrictionFlags as RestrictionFlags

from rest.model.symbol.format import format_account_restriction_type, format_amount, str_or_none, to_hex, to_hex_or_none


class SymbolFormatTest(TestCase):
	def test_can_format_hex(self):
		# Act + Assert:
		self.assertEqual('0A0B', to_hex(bytes.fromhex('0a0b')))

	def test_can_format_optional_hex(self):
		# Act + Assert:
		self.assertEqual('0A0B', to_hex_or_none(bytes.fromhex('0a0b')))
		self.assertIsNone(to_hex_or_none(None))

	def test_can_format_optional_string(self):
		# Act + Assert:
		self.assertEqual('123', str_or_none(123))
		self.assertIsNone(str_or_none(None))

	def test_can_format_amount_with_explicit_divisibility(self):
		# Act + Assert:
		self.assertEqual(1.234567, format_amount(Decimal('1234567'), 6))

	def test_formats_labels_for_all_account_state_restriction_flags(self):
		# Arrange:
		cases = (
			(RestrictionFlags.ADDRESS, 'Allow Incoming Address'),
			(RestrictionFlags.ADDRESS | RestrictionFlags.BLOCK, 'Block Incoming Address'),
			(RestrictionFlags.ADDRESS | RestrictionFlags.OUTGOING, 'Allow Outgoing Address'),
			(RestrictionFlags.ADDRESS | RestrictionFlags.OUTGOING | RestrictionFlags.BLOCK, 'Block Outgoing Address'),
			(RestrictionFlags.MOSAIC_ID, 'Allow Incoming Mosaic'),
			(RestrictionFlags.MOSAIC_ID | RestrictionFlags.BLOCK, 'Block Incoming Mosaic'),
			(RestrictionFlags.TRANSACTION_TYPE | RestrictionFlags.OUTGOING, 'Allow Outgoing Operation'),
			(RestrictionFlags.TRANSACTION_TYPE | RestrictionFlags.OUTGOING | RestrictionFlags.BLOCK, 'Block Outgoing Operation')
		)
		for flags, expected in cases:
			with self.subTest(flags=flags):
				# Act:
				result = format_account_restriction_type(flags.value)

				# Assert:
				self.assertEqual(expected, result)
