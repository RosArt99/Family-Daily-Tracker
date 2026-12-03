import json
import logging
from datetime import datetime

import pytz

from odoo import _, api, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MEDIA_TYPES = ('image/jpeg', 'image/png', 'image/webp', 'image/gif')

ORDER_SCHEMA = {
    'type': 'object',
    'properties': {
        'is_order': {'type': 'boolean', 'description': 'The picture is an exchange order / trade detail screen.'},
        'base': {'type': 'string', 'description': 'Coin bought, e.g. BTC (left side of the pair BTC/USDT).'},
        'quote': {'type': 'string', 'description': 'Coin paid with, e.g. USDT or USDC (right side of the pair).'},
        'side': {'type': 'string', 'enum': ['buy', 'sell', 'unknown']},
        'order_type': {'type': 'string', 'enum': ['market', 'limit', 'other']},
        'status_filled': {'type': 'boolean', 'description': 'The order is (fully or partly) filled.'},
        'order_no': {'type': 'string'},
        'filled_amount': {'type': 'number', 'description': 'Amount actually filled (the "Filled" number), in the coin.'},
        'avg_price': {'type': 'number', 'description': 'Average fill price in the quote currency.'},
        'fee': {'type': 'number'},
        'fee_currency': {'type': 'string', 'description': 'Currency of the fee, e.g. BTC or USDT.'},
        'total': {'type': 'number', 'description': 'Total paid in the quote currency.'},
        'time': {'type': 'string', 'description': 'When it was filled ("Time Updated", else "Time Created"), '
                                                  'exactly as shown, as YYYY-MM-DD HH:MM:SS.'},
    },
    'required': ['is_order', 'base', 'quote', 'side', 'order_type', 'status_filled', 'order_no',
                 'filled_amount', 'avg_price', 'fee', 'fee_currency', 'total', 'time'],
    'additionalProperties': False,
}

PROMPT = """Read this screenshot of a crypto exchange order (usually Binance "order details").
Copy the numbers exactly as written: remove thousands separators ("1,282.00" -> 1282.00), keep every decimal.
If a value is not on the screen, use 0 (numbers) or "" (text). If it is not an order screen, set is_order to false."""


class FinanceCryptoLot(models.Model):
    _inherit = 'finance.crypto.lot'

    @api.model
    def add_from_screenshots(self, images):
        """`images`: [{data: base64, type: 'image/jpeg'}]. Each screenshot of a filled buy order
        becomes a purchase; an order already recorded (same Order No.) is skipped. Returns what
        happened to each picture and the refreshed portfolio."""
        if not self.check_access_rights('create', raise_exception=False):
            raise UserError(_('Only the portfolio owner can add purchases.'))
        if not self.env['family.ai']._is_configured():
            raise UserError(_('The assistant is not set up (no ANTHROPIC_API_KEY on the server).'))
        Asset = self.env['finance.crypto.asset']
        tz = pytz.timezone(self.env.user.tz or 'Europe/Warsaw')
        results = []
        for index, image in enumerate(images or [], start=1):
            label = _('Screenshot %s', index)
            media = image.get('type') or 'image/jpeg'
            data = image.get('data') or ''
            if media not in MEDIA_TYPES or len(data) * 3 / 4 > MAX_IMAGE_BYTES:
                results.append({'ok': False, 'label': label, 'message': _('not a picture, or too big')})
                continue
            text = self.env['family.ai']._ask(
                PROMPT, system='You read exchange order screenshots into JSON. Reply only with the JSON.',
                max_tokens=3000, effort='medium', schema=ORDER_SCHEMA, images=[(media, data)])
            try:
                order = json.loads(text or '')
            except ValueError:
                results.append({'ok': False, 'label': label, 'message': _('could not read it')})
                continue
            message = self._check_order(order, Asset)
            if message:
                results.append({'ok': False, 'label': label, 'message': message})
                continue
            asset = Asset.search([('symbol', '=', order['base'].upper())], limit=1)
            order_no = (order.get('order_no') or '').strip()
            if order_no and self.search_count([('order_no', '=', order_no)]):
                results.append({'ok': False, 'label': '%s %s' % (order['filled_amount'], asset.symbol),
                                'message': _('already in the list (order %s)', order_no)})
                continue
            try:
                local = datetime.strptime(order['time'].strip()[:19], '%Y-%m-%d %H:%M:%S')
                when = tz.localize(local).astimezone(pytz.utc).replace(tzinfo=None)
            except ValueError:
                when = datetime.utcnow()
            fee_currency = (order.get('fee_currency') or '').upper()
            quote = (order.get('quote') or '').upper()
            self.create({
                'asset_id': asset.id,
                'date': when,
                'quantity': order['filled_amount'],
                'price_usd': order['avg_price'],
                'fee': order.get('fee') or 0.0,
                'fee_in': 'coin' if fee_currency == asset.symbol or not fee_currency else 'usd',
                'total_usd': order.get('total') or 0.0,
                'quote': quote if quote in ('USDT', 'USDC') else 'USD',
                'order_type': order['order_type'] if order['order_type'] in ('market', 'limit') else 'market',
                'order_no': order_no or False,
                'exchange': 'Binance',
                'notes': _('Added from a screenshot'),
            })
            results.append({'ok': True, 'label': '%s %s @ $%s' % (order['filled_amount'], asset.symbol, order['avg_price']),
                             'message': _('added')})
        return {'results': results, 'portfolio': self.get_portfolio()}

    @api.model
    def _check_order(self, order, Asset):
        """Why this picture cannot become a purchase, or None when it can."""
        if not order.get('is_order'):
            return _('this is not an order screenshot')
        if order.get('side') != 'buy':
            return _('only buy orders are recorded (this is a sell)') if order.get('side') == 'sell' \
                else _('could not see whether it is a buy')
        if not order.get('status_filled'):
            return _('the order is not filled')
        symbol = (order.get('base') or '').upper()
        if not Asset.search_count([('symbol', '=', symbol)]):
            return _('%s is not one of your coins', symbol or '?')
        if not order.get('filled_amount') or order['filled_amount'] <= 0 or not order.get('avg_price') or order['avg_price'] <= 0:
            return _('could not read the amount or the price')
        return None
