import json
import logging
from datetime import datetime

import pytz

from odoo import _, api, fields, models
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

    # ------------------------------------------------------------------ reading one picture

    @api.model
    def _read_order(self, image):
        """(order dict, None) or (None, why not) for one screenshot {data, type}."""
        media = image.get('type') or 'image/jpeg'
        data = image.get('data') or ''
        if media not in MEDIA_TYPES or len(data) * 3 / 4 > MAX_IMAGE_BYTES:
            return None, _('not a picture, or too big')
        text = self.env['family.ai']._ask(
            PROMPT, system='You read exchange order screenshots into JSON. Reply only with the JSON.',
            max_tokens=3000, effort='medium', schema=ORDER_SCHEMA, images=[(media, data)])
        try:
            order = json.loads(text or '')
        except ValueError:
            return None, _('could not read it')
        return order, None

    @api.model
    def _order_time(self, order):
        """The screenshot's local time (the phone's, i.e. the user's time zone) as naive UTC."""
        tz = pytz.timezone(self.env.user.tz or 'Europe/Warsaw')
        try:
            local = datetime.strptime((order.get('time') or '').strip()[:19], '%Y-%m-%d %H:%M:%S')
            return tz.localize(local).astimezone(pytz.utc).replace(tzinfo=None)
        except ValueError:
            return datetime.utcnow()

    @api.model
    def _order_values(self, order, asset):
        """Fields shared by a purchase and a sale, from what was read."""
        fee_currency = (order.get('fee_currency') or '').upper()
        quote = (order.get('quote') or '').upper()
        return {
            'date': self._order_time(order),
            'quantity': order['filled_amount'],
            'price_usd': order['avg_price'],
            'fee': order.get('fee') or 0.0,
            'fee_in': 'coin' if fee_currency == asset.symbol else 'usd',
            'total_usd': order.get('total') or 0.0,
            'quote': quote if quote in ('USDT', 'USDC') else 'USD',
            'order_type': order['order_type'] if order['order_type'] in ('market', 'limit') else 'market',
            'order_no': (order.get('order_no') or '').strip() or False,
            'notes': _('Added from a screenshot'),
        }

    @api.model
    def read_order_screenshot(self, image):
        """For the Sell / Add window: the fields read from one screenshot, to check and save."""
        if not self.env['family.ai']._is_configured():
            raise UserError(_('The assistant is not set up (no ANTHROPIC_API_KEY on the server).'))
        order, error = self._read_order(image)
        if error:
            return {'ok': False, 'message': error}
        if not order.get('is_order'):
            return {'ok': False, 'message': _('this is not an order screenshot')}
        asset = self.env['finance.crypto.asset'].search([('symbol', '=', (order.get('base') or '').upper())], limit=1)
        if not asset:
            return {'ok': False, 'message': _('%s is not one of your coins', order.get('base') or '?')}
        vals = self._order_values(order, asset)
        return {
            'ok': True, 'side': order.get('side'), 'asset_id': asset.id, 'symbol': asset.symbol,
            'date': fields.Datetime.to_string(vals['date']), 'quantity': vals['quantity'],
            'price': vals['price_usd'], 'fee': vals['fee'], 'fee_in': vals['fee_in'], 'total': vals['total_usd'],
            'quote': vals['quote'], 'order_type': vals['order_type'], 'order_no': vals['order_no'] or '',
        }

    @api.model
    def _lot_for_sale(self, asset, quantity):
        """The purchase a sale was made from: you sell exactly what one purchase brought (its
        ordered amount, or what arrived after the fee, or what is left of it)."""
        lots = self.search([('asset_id', '=', asset.id), ('closed', '=', False)])

        def same(a, b):
            return abs(a - b) <= max(1e-8, abs(b) * 1e-6)

        matches = lots.filtered(lambda l: same(quantity, l.quantity) or same(quantity, l.net_quantity)
                                or same(quantity, l.remaining_quantity))
        return matches if len(matches) == 1 else matches[:0], len(matches)

    # ------------------------------------------------------------------ many pictures at once

    @api.model
    def add_from_screenshots(self, images):
        """`images`: [{data: base64, type: 'image/jpeg'}]. A filled buy becomes a purchase; a filled
        sell is recorded on the purchase it was made from (matched by amount). Orders already
        recorded (same Order No.) are skipped. Returns what happened to each picture and the
        refreshed portfolio."""
        if not self.check_access_rights('create', raise_exception=False):
            raise UserError(_('Only the portfolio owner can add purchases.'))
        if not self.env['family.ai']._is_configured():
            raise UserError(_('The assistant is not set up (no ANTHROPIC_API_KEY on the server).'))
        Asset = self.env['finance.crypto.asset']
        Sale = self.env['finance.crypto.sale']
        results = []
        for index, image in enumerate(images or [], start=1):
            label = _('Screenshot %s', index)
            order, error = self._read_order(image)
            message = error or self._check_order(order, Asset)
            if message:
                results.append({'ok': False, 'label': label, 'message': message})
                continue
            asset = Asset.search([('symbol', '=', order['base'].upper())], limit=1)
            vals = self._order_values(order, asset)
            what = '%s %s @ $%s' % (order['filled_amount'], asset.symbol, order['avg_price'])
            order_no = vals['order_no']
            if order['side'] == 'buy':
                if order_no and self.search_count([('order_no', '=', order_no)]):
                    results.append({'ok': False, 'label': what, 'message': _('already in the list (order %s)', order_no)})
                    continue
                self.create(dict(vals, asset_id=asset.id, exchange='Binance'))
                results.append({'ok': True, 'label': what, 'message': _('purchase added')})
                continue
            # a sale
            if order_no and Sale.search_count([('order_no', '=', order_no)]):
                results.append({'ok': False, 'label': what, 'message': _('this sale is already recorded (order %s)', order_no)})
                continue
            lot, count = self._lot_for_sale(asset, order['filled_amount'])
            if not lot:
                results.append({'ok': False, 'label': what, 'message': _(
                    'no single purchase of exactly this amount (%s found) - use "Sell" on the purchase', count)})
                continue
            sale = Sale.create(dict(vals, lot_id=lot.id))
            results.append({'ok': True, 'label': what, 'message': _(
                'sale recorded on the %s purchase: %s$%.2f (%+.1f%%)',
                fields.Date.to_string(lot.date.date()), '+' if sale.realized_usd >= 0 else '-',
                abs(sale.realized_usd), (sale.realized_usd / sale.cost_basis_usd * 100.0) if sale.cost_basis_usd else 0.0)})
        return {'results': results, 'portfolio': self.get_portfolio()}

    @api.model
    def _check_order(self, order, Asset):
        """Why this picture cannot be recorded, or None when it can."""
        if not order.get('is_order'):
            return _('this is not an order screenshot')
        if order.get('side') not in ('buy', 'sell'):
            return _('could not see whether it is a buy or a sell')
        if not order.get('status_filled'):
            return _('the order is not filled')
        symbol = (order.get('base') or '').upper()
        if not Asset.search_count([('symbol', '=', symbol)]):
            return _('%s is not one of your coins', symbol or '?')
        if not order.get('filled_amount') or order['filled_amount'] <= 0 or not order.get('avg_price') or order['avg_price'] <= 0:
            return _('could not read the amount or the price')
        return None
