import re
import unicodedata
from collections import Counter
from datetime import timedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

from .finance_expense import EXPENSE_CATEGORIES, PLAIN_CATEGORIES

# What a tapped payment can become. Rent is never paid at a terminal.
PAYMENT_CATEGORIES = ('groceries',) + PLAIN_CATEGORIES
# The automation sometimes fires twice for one tap.
REPEAT_WINDOW = timedelta(seconds=60)
# One payment can be reported by the card tap, by Wallet's notification and by the bank's.
TWIN_WINDOW = timedelta(minutes=5)

CURRENCY_SIGNS = {
    'zł': 'PLN', 'zl': 'PLN', '₴': 'UAH', 'грн': 'UAH', 'us$': 'USD', '$': 'USD', '€': 'EUR',
    '£': 'GBP', 'kč': 'CZK', 'ft': 'HUF', 'lei': 'RON',
}


def parse_amount(text):
    """'24,50 zł' / 'PLN 1,234.50' / '1 234,5' -> (24.5, 'zł'): the number and whatever text was
    around it. 0.0 when there is no number."""
    text = unicodedata.normalize('NFKC', text or '').strip()
    match = re.search(r"\d[\d\s.,'’]*", text)
    if not match:
        return 0.0, text
    rest = (text[:match.start()] + ' ' + text[match.end():]).strip()
    number = re.sub(r"[\s'’]", '', match.group()).rstrip('.,')
    # A separator followed by one or two last digits is the decimal one; all others only group.
    decimal = re.search(r'[.,](\d{1,2})$', number)
    whole = re.sub(r'[.,]', '', number[:decimal.start()] if decimal else number)
    return float('%s.%s' % (whole, decimal.group(1) if decimal else '0')), rest


CURRENCY = r'(?:\b(?:PLN|UAH|USD|EUR|GBP|CZK|HUF|RON|CHF|SEK|NOK|DKK)\b|zł|zl\b|грн|₴|€|\$|£)'
NUMBER = r'[+\-−–]?\s?\d[\d\s.,]*'
# Money coming in, or a payment that did not go through.
NOT_SPENT = re.compile(r'incoming|refund|declined|rejected|insufficient|przychodz|wpływ|uznani|zwrot|odrzuc|odmow|'
                       r'зарахув|поверненн|відхил|недостатньо', re.I)


def parse_notice(text):
    """A payment notification as {'merchant', 'amount', 'card'} texts; None when it is not about
    money spent. Two shapes are known: Wallet's (the shop, then "PLN 5.00" on the next line) and
    a bank's sentence ("Debit card payment: Amount: -5.00 PLN, Card: Visa 360 ****", no shop)."""
    lines = [line.strip() for line in unicodedata.normalize('NFKC', text or '').splitlines() if line.strip()]
    if NOT_SPENT.search(' '.join(lines)):
        return None
    for index, line in enumerate(lines):
        match = re.search('%s\\s*%s|%s\\s*%s' % (CURRENCY, NUMBER, NUMBER, CURRENCY), line)
        if not match:
            continue
        amount = match.group().strip(' .,')
        if amount.startswith('+'):
            return None
        merchant = ''
        if not re.search(r'\w', line.replace(match.group(), '')) and index:
            merchant = lines[index - 1]
            if re.search(r'bank|^(?:wallet|apple pay)', merchant, re.I):  # only the sender's name
                merchant = ''
            # Wallet adds where it was: "Carrefour, Bydgoszcz, Kuyavian-Pomeranian".
            merchant = merchant.split(',')[0].strip()
        card = re.search(r'(?:card|karta|картка)\s*:\s*([^*,]+)', line, re.I)
        return {'merchant': merchant, 'amount': re.sub(r'[\-−–]\s?(?=\d)', '', amount),
                'card': card.group(1).strip() if card else ''}
    return None


def words(name):
    """'ŻABKA Z1234, McDonald's' -> ['zabka', 'z1234', 'mcdonalds']: how names are compared."""
    text = (name or '').lower().replace('ł', 'l').replace("'", '').replace('’', '')
    text = ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))
    return re.findall(r'[^\W_]+', text)


def without_codes(name):
    """'Zabka Ze258 k.2' -> 'Zabka': leaves out branch codes, i.e. words with at least as many
    digits as letters ("Foodex24" stays). A name made only of such words is kept whole."""
    parts = (name or '').split()
    kept = [p for p in parts
            if not re.search(r'\d', p) or sum(c.isalpha() for c in p) > sum(c.isdigit() for c in p)]
    return ' '.join(kept or parts)


def merchant_key(name):
    """One key for every branch of a shop, however its name is spelled ("ŻABKA Z1234")."""
    return ' '.join(words(without_codes(name)))


def nice_name(name):
    """The terminal's name as a person would write it: 'BIEDRONKA 1234' -> 'Biedronka'."""
    text = without_codes(name).strip(' ,.-*')
    return text.title() if text.isupper() and len(text) > 4 else text


class FinancePayment(models.Model):
    """An Apple Pay payment the phone reported, waiting for its owner to say what it was. Only
    then does it become a real expense (finance.expense, or finance.bill for groceries), so
    drafts are never part of the statistics."""
    _name = 'finance.payment'
    _description = 'Payment to confirm'
    _order = 'paid_at desc, id desc'

    user_id = fields.Many2one('res.users', string='Paid by', required=True, index=True, ondelete='cascade',
                              default=lambda self: self.env.user)
    paid_at = fields.Datetime(required=True, default=fields.Datetime.now)
    merchant = fields.Char()
    merchant_key = fields.Char(index=True)
    card = fields.Char()
    amount_text = fields.Char(help='The amount exactly as the phone sent it.')
    amount = fields.Monetary(currency_field='currency_id')
    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self.env.company.currency_id)
    # The phone sent something we are not sure we read right: the card shows it as it came.
    check_amount = fields.Boolean()
    # Who reported it so far, e.g. "tap,notice_wallet": each reporter tells about a payment once.
    sources = fields.Char()
    category = fields.Selection(
        [(key, EXPENSE_CATEGORIES[key][0]) for key in PAYMENT_CATEGORIES], help='A guess until confirmed.')
    state = fields.Selection(
        [('new', 'To confirm'), ('done', 'Added'), ('ignored', 'Not an expense')],
        default='new', required=True, index=True)
    expense_id = fields.Many2one('finance.expense', ondelete='set null')
    bill_id = fields.Many2one('finance.bill', ondelete='set null')

    # ------------------------------------------------------------------ from the phone

    @api.model
    def _read_amount(self, text):
        """(amount, currency, unsure) from the phone's text."""
        base = self.env.company.currency_id
        amount, rest = parse_amount(text)
        code = CURRENCY_SIGNS.get(rest.lower().strip(' .'))
        if not code and re.fullmatch(r'[A-Za-z]{3}', rest):
            code = rest.upper()
        currency = self.env['res.currency'].with_context(active_test=False).search(
            [('name', '=', code)], limit=1) if code else base
        if currency and not currency.active:
            # Paid abroad for the first time: the entry windows only offer active currencies.
            currency.sudo().active = True
        return amount, currency or base, bool(rest and not (code and currency))

    @api.model
    def _receive(self, merchant, amount_text, card, source='tap'):
        """Store one payment of the current user. Returns (payment, is it new)."""
        # Reports of one payment arrive within a second of each other. Touching the same row makes
        # the later request fail and be retried by Odoo, so that it sees the earlier one.
        self.env.cr.execute('UPDATE res_users SET write_date = write_date WHERE id = %s', [self.env.uid])
        merchant, amount_text, card = ((text or '')[:120] for text in (merchant, amount_text, card))
        amount, currency, unsure = self._read_amount(amount_text)
        now = fields.Datetime.now()
        key = merchant_key(merchant)
        recent = self.search([('user_id', '=', self.env.uid), ('paid_at', '>=', now - TWIN_WINDOW)], order='id')
        for payment in recent:
            told = (payment.sources or '').split(',')
            if source in told:
                if (payment.paid_at >= now - REPEAT_WINDOW
                        and (amount, currency) == (payment.amount, payment.currency_id)
                        and merchant in ('', payment.merchant or '')):
                    return payment, False
            elif not amount or not payment.amount or (amount, currency) == (payment.amount, payment.currency_id):
                if key and payment.merchant_key and words(key)[0] != words(payment.merchant_key)[0]:
                    continue  # another shop, by chance the same price
                payment._add_report(merchant, card, amount, currency, amount_text, unsure, source)
                return payment, False
        payment = self.create({
            'user_id': self.env.uid, 'paid_at': now, 'merchant': merchant, 'merchant_key': key,
            'card': card, 'amount_text': amount_text, 'amount': amount, 'currency_id': currency.id,
            'check_amount': unsure, 'category': self._known_category(key), 'sources': source,
        })
        payment._after_received()
        return payment, True

    def _add_report(self, merchant, card, amount, currency, amount_text, unsure, source):
        """The same payment reported once more: take from it only what was missing."""
        self.ensure_one()
        vals = {'sources': '%s,%s' % (self.sources, source)}
        if self.state == 'new':
            if not self.amount and amount:
                vals.update(amount=amount, currency_id=currency.id, amount_text=amount_text, check_amount=unsure)
            if not self.card and card:
                vals['card'] = card
            if not self.merchant and merchant:
                key = merchant_key(merchant)
                vals.update(merchant=merchant, merchant_key=key, category=self._known_category(key))
        self.write(vals)
        if {'merchant', 'amount'} & set(vals):
            self._after_received()

    def _after_received(self):
        """Hook: the assistant guesses the category of an unknown shop and sends the push."""

    # ------------------------------------------------------------------ what is already known

    @api.model
    def _known_names(self, key):
        """The stores and expense titles you already use that are part of this merchant's name
        ("Mr D.I.Y" in "mr diy krakow"): [(name, category, how often used)], best match first."""
        parts = key.split()
        spans = {''.join(parts[i:j]) for i in range(len(parts)) for j in range(i + 1, len(parts) + 1)}
        found = []
        for row in self.env['finance.bill'].sudo().read_group([('store_id', '!=', False)], ['store_id'], ['store_id']):
            found.append((row['store_id'][1], 'groceries', row['store_id_count']))
        for row in self.env['finance.expense'].sudo().read_group(
                [('title', '!=', False)], ['title'], ['title', 'category'], lazy=False):
            found.append((row['title'], row['category'], row['__count']))
        matches = [(len(''.join(words(name))), name, category, count) for name, category, count in found
                   if len(''.join(words(name))) >= 3 and ''.join(words(name)) in spans]
        matches.sort(key=lambda m: (-m[0], -m[3]))
        return [(name, category, count) for _size, name, category, count in matches]

    @api.model
    def _known_category(self, key):
        """What this merchant was last time, else what you usually file that name under."""
        if not key:
            return False
        # Both of you teach it: the category is not private, only the draft is.
        last = self.sudo().search([('merchant_key', '=', key), ('state', '=', 'done')], limit=1)
        if last:
            return last.category
        names = self._known_names(key)
        if not names:
            return False
        longest = len(''.join(words(names[0][0])))
        votes = Counter()
        for name, category, count in names:
            if len(''.join(words(name))) == longest:
                votes[category] += count
        return votes.most_common(1)[0][0]

    def _title(self):
        """The name to save: the one you already use for this place, else a tidy merchant name."""
        self.ensure_one()
        for name, category, _count in self._known_names(self.merchant_key or ''):
            if category == self.category:
                return name
        return nice_name(self.merchant)

    def _local_date(self):
        self.ensure_one()
        tz = self.user_id.tz or 'Europe/Warsaw'
        return fields.Datetime.context_timestamp(self.with_context(tz=tz), self.paid_at).date()

    # ------------------------------------------------------------------ the confirm screen

    @api.model
    def _waiting_count(self):
        return self.search_count([('user_id', '=', self.env.uid), ('state', '=', 'new')])

    def _already_entered(self):
        """True when you seem to have typed this payment in by hand as well."""
        self.ensure_one()
        if not self.amount:
            return False
        same = [('user_id', '=', self.user_id.id), ('date', '=', self._local_date()),
                ('currency_id', '=', self.currency_id.id)]
        taken = self.sudo().search([('user_id', '=', self.user_id.id), ('state', '=', 'done')])
        return bool(
            self.env['finance.expense'].search_count(
                same + [('amount', '=', self.amount), ('id', 'not in', taken.expense_id.ids)])
            or self.env['finance.bill'].search_count(
                same + [('total_amount', '=', self.amount), ('id', 'not in', taken.bill_id.ids)]))

    @api.model
    def get_waiting(self):
        """Your payments to confirm, newest first, and the categories to choose from."""
        overview = self.env['finance.overview']
        payments = self.search([('user_id', '=', self.env.uid), ('state', '=', 'new')])
        return {
            'categories': [{'key': key, 'label': overview._category_label(key), 'icon': EXPENSE_CATEGORIES[key][1]}
                           for key in PAYMENT_CATEGORIES],
            'payments': [{
                'id': payment.id,
                'merchant': nice_name(payment.merchant) or _('Unknown place'),
                'paid_at': fields.Datetime.to_string(payment.paid_at),
                'card': payment.card or '',
                'amount': payment.amount,
                'amount_text': payment.amount_text or '',
                'check_amount': payment.check_amount,
                'currency': overview._currency_info(payment.currency_id),
                'category': payment.category or '',
                'already_entered': payment._already_entered(),
            } for payment in payments],
        }

    def confirm(self, category, amount=None):
        """Turn the draft into a real expense. Returns which record it became."""
        self.ensure_one()
        # A double tap must not make two expenses.
        self.env.cr.execute('SELECT state FROM finance_payment WHERE id = %s FOR UPDATE', [self.id])
        self.invalidate_recordset(['state'])
        if self.state != 'new':
            raise UserError(_('This payment has already been handled.'))
        if category not in PAYMENT_CATEGORIES:
            raise UserError(_('Choose a category.'))
        amount = round(float(amount or self.amount or 0.0), 2)
        if amount <= 0:
            raise UserError(_('Enter the amount.'))
        self.write({'category': category, 'amount': amount})
        title = self._title()
        vals = {
            'date': self._local_date(), 'user_id': self.user_id.id, 'currency_id': self.currency_id.id,
            'notes': 'Apple Pay' + (', %s' % self.card if self.card else ''),
        }
        if category == 'groceries':
            Store = self.env['finance.store']
            store = Store.search([('name', '=ilike', title)], limit=1) if title else Store
            if title and not store:
                store = Store.create({'name': title})
            record = self.env['finance.bill'].create({**vals, 'total_amount': amount, 'store_id': store.id})
            self.write({'state': 'done', 'bill_id': record.id})
        else:
            record = self.env['finance.expense'].create(
                {**vals, 'amount': amount, 'category': category, 'title': title or False})
            self.write({'state': 'done', 'expense_id': record.id})
        return {'kind': 'bill' if category == 'groceries' else category, 'id': record.id}

    def ignore(self):
        self.filtered(lambda p: p.state == 'new').state = 'ignored'

    def restore(self):
        self.filtered(lambda p: p.state == 'ignored').state = 'new'
