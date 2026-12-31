import logging
import re

from odoo import http
from odoo.http import request

from odoo.addons.family_tracker.controllers.phone_key import user_from_api_key

from ..models.finance_payment import parse_notice

_logger = logging.getLogger(__name__)


class FinancePaymentSyncController(http.Controller):
    """Apple Pay payments from the iPhone: the Shortcuts automation "When any card is tapped"
    posts what Wallet knows about the payment, with the same personal API key as the weigh-ins
    (so the key alone says who paid).

      POST /finance/payment  {"merchant": "Costa", "amount": "24,50 zł", "card": "Visa"}

    Payments made online do not fire that automation, but iOS still shows a notification about
    them; a second automation ("When I get a notification") posts its text instead:

      POST /finance/payment  {"from": "wallet", "title": "Bank Millennium",
                              "subtitle": "Carrefour, Bydgoszcz", "body": "PLN 9.99"}

    Reports of one payment from several places are merged. It only makes a draft (finance.payment): nothing counts as an expense until its owner
    confirms it in the app."""

    @http.route('/finance/payment', type='http', auth='public', methods=['POST'], csrf=False,
                save_session=False)
    def sync_payment(self, **form):
        uid = user_from_api_key()
        if not uid:
            return self._reply({'error': 'Invalid or missing API key.'}, 401)
        request.update_env(user=uid)

        try:
            payload = request.get_json_data()
        except ValueError:
            payload = form
        if not isinstance(payload, dict):
            payload = {}
        values = {key: str(payload.get(key) if payload.get(key) is not None else '').strip()
                  for key in ('merchant', 'amount', 'card', 'name', 'title', 'subtitle', 'body', 'from')}
        source = 'tap'
        sender = values.pop('from').lower()
        title, subtitle, body = (values.pop(key) for key in ('title', 'subtitle', 'body'))
        if title or subtitle or body:
            notice = parse_notice('\n'.join((title, subtitle, body)))
            if not notice:
                return self._reply({'status': 'skipped', 'reason': 'Not a payment.'})
            # Wallet's title is the bank: better than nothing as the card.
            values.update(notice, card=notice['card'] or (title if subtitle else ''))
            source = 'notice_%s' % (re.sub(r'[^a-z]', '', sender)[:20] or 'bank')
        if not any(values.values()):
            return self._reply({'error': 'Send JSON like {"merchant": "Costa", "amount": "24.50 PLN", '
                                         '"card": "Visa"}.'}, 400)
        payment, created = request.env['finance.payment']._receive(
            values['merchant'] or values['name'], values['amount'], values['card'], source)
        _logger.info('Apple Pay draft for user %s: %s (%s)', uid, payment.id, 'new' if created else 'repeat')
        return self._reply({
            'status': 'created' if created else 'exists', 'id': payment.id,
            'amount': payment.amount, 'currency': payment.currency_id.name,
        }, 201 if created else 200)

    @staticmethod
    def _reply(data, status=200):
        return request.make_json_response(data, status=status)
