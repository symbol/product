from copy import deepcopy

from psycopg2.extras import RealDictCursor
from symbolchain.sc import AccountRestrictionFlags
from symbolchain.symbol.Network import Address

from .SymbolTestConstants import RECIPIENT_ADDRESS

ACCOUNT_RESTRICTION_PATH_PREFIX = 'restrictions/account/'


def account_restriction_path(address):
	return f'{ACCOUNT_RESTRICTION_PATH_PREFIX}{Address(address)}'


def account_restriction_response(responses_by_address, path):
	address_text = path.removeprefix(ACCOUNT_RESTRICTION_PATH_PREFIX)
	response = responses_by_address.get(address_text, {
		'code': 'ResourceNotFound',
		'message': f'no resource exists with id {address_text}'
	})
	if isinstance(response, Exception):
		raise response

	return response


def create_account_restriction_item(address, restrictions=None, **entry_overrides):
	if restrictions is None:
		restrictions = [{'restrictionFlags': AccountRestrictionFlags.ADDRESS.value, 'values': [RECIPIENT_ADDRESS]}]

	return {
		'accountRestrictions': {
			'version': 1,
			'address': address.hex().upper(),
			'restrictions': restrictions,
			**entry_overrides
		}
	}


def create_expected_restriction_row(address, item, observed_height):
	return {
		'address': address,
		'restrictions': deepcopy(item['accountRestrictions']['restrictions']),
		'raw_payload': deepcopy(item),
		'updated_at_height': observed_height
	}


def fetch_account_restriction_rows(database):
	with database.connection.cursor(cursor_factory=RealDictCursor) as cursor:
		cursor.execute(
			'SELECT address, restrictions, raw_payload, updated_at_height '
			'FROM symbol_account_restrictions ORDER BY address')
		return [{**row, 'address': bytes(row['address'])} for row in cursor.fetchall()]
