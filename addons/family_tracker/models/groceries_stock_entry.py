from odoo import api, fields, models


class GroceriesStockEntry(models.Model):
    _name = 'groceries.stock_entry'
    _inherit = ['mail.thread']
    _description = 'Groceries Stock Entry'
    _order = 'purchase_date desc, id desc'

    product_id = fields.Many2one(
        'groceries.product', string='Product', required=True, ondelete='cascade', tracking=True)
    user_id = fields.Many2one(
        'res.users', string='Added By', default=lambda self: self.env.user, required=True)

    # Lifecycle: scanned as "need to buy" -> scanned in store at checkout -> scanned
    # before throwing the empty pack away (or manually marked as finished).
    state = fields.Selection([
        ('to_buy', 'To Buy'),
        ('in_stock', 'In Stock'),
        ('consumed', 'Consumed / Discarded'),
    ], string='Status', default='to_buy', required=True, index=True, tracking=True,
        group_expand='_read_group_state')

    quantity = fields.Float(string='Quantity', default=1.0)
    uom_id = fields.Many2one('uom.uom', string='Unit of Measure')
    product_image = fields.Image(related='product_id.image', string='Photo', readonly=True)
    # Cheap read-only echoes of the product's own badges, so the (custom-rendered) list view
    # can show them without a second round trip per row.
    is_essential = fields.Boolean(related='product_id.is_essential', readonly=True)
    nutriscore_grade = fields.Selection(related='product_id.nutriscore_grade', readonly=True)
    auto_restock = fields.Boolean(related='product_id.auto_restock', readonly=True)
    is_food = fields.Boolean(related='product_id.is_food', readonly=True, store=True)

    # Set when a "to buy" entry gets bought (ticked on the Shopping List or scanned at checkout),
    # so the list can show "bought today" and take a tick back.
    bought_from_list = fields.Boolean(copy=False, readonly=True)

    purchase_date = fields.Date(string='Purchase Date')
    expiration_date = fields.Date(string='Expiration Date')
    consumed_date = fields.Date(string='Consumed / Discarded Date')

    # Who moved the pack and at what second, stamped by _stamp_move whichever way it was moved.
    bought_on = fields.Datetime(string='Bought At', readonly=True, copy=False)
    bought_by_id = fields.Many2one('res.users', string='Bought By', readonly=True, copy=False)
    consumed_on = fields.Datetime(string='Consumed At', readonly=True, copy=False)
    consumed_by_id = fields.Many2one('res.users', string='Consumed By', readonly=True, copy=False)
    # The same two for the status the pack has now: what the lists sort by and whose avatar they show.
    state_on = fields.Datetime(string='In This Status Since', compute='_compute_state_move', store=True, index=True)
    state_by_id = fields.Many2one('res.users', string='Moved Here By', compute='_compute_state_move', store=True)

    @api.depends('state', 'user_id', 'bought_on', 'bought_by_id', 'consumed_on', 'consumed_by_id')
    def _compute_state_move(self):
        for entry in self:
            if entry.state == 'consumed':
                entry.state_on, entry.state_by_id = entry.consumed_on, entry.consumed_by_id
            elif entry.state == 'in_stock':
                entry.state_on, entry.state_by_id = entry.bought_on, entry.bought_by_id
            else:
                entry.state_on, entry.state_by_id = entry.create_date or fields.Datetime.now(), entry.user_id

    @api.model
    def _read_group_state(self, states, domain, order):
        # Kanban columns otherwise come out alphabetically by value (consumed, in_stock,
        # to_buy) and empty ones are hidden; always show the whole lifecycle left to right -
        # UNLESS the domain itself already narrows things to one state (the per-category
        # Kanban opened from the Shopping List & Stock landing page), in which case forcing
        # the other two empty columns back in would defeat the point of having categories.
        only = self._domain_single_state(domain)
        return [only] if only else [key for key, _label in self._fields['state'].selection]

    @api.model
    def _domain_single_state(self, domain):
        for leaf in domain or []:
            if isinstance(leaf, (list, tuple)) and len(leaf) == 3 and leaf[0] == 'state':
                operator, value = leaf[1], leaf[2]
                if operator == '=' and isinstance(value, str):
                    return value
                if operator == 'in' and isinstance(value, (list, tuple)) and len(value) == 1:
                    return value[0]
        return None

    @api.model_create_multi
    def create(self, vals_list):
        entries = super().create(vals_list)
        entries._stamp_move()
        return entries

    def _stamp_move(self):
        """Record who has just put these packs into their current status, and when. Moving a pack
        back forgets the step that is undone; the purchase stays when a Consumed one returns to stock."""
        now, uid = fields.Datetime.now(), self.env.uid
        for state, entries in self.grouped('state').items():
            if state == 'consumed':
                entries.write({'consumed_on': now, 'consumed_by_id': uid})
            elif state == 'in_stock':
                entries.write({'consumed_on': False, 'consumed_by_id': False, 'consumed_date': False})
                entries.filtered(lambda e: not e.bought_on).write(
                    {'bought_on': now, 'bought_by_id': uid})
            else:
                entries.write({'consumed_on': False, 'consumed_by_id': False, 'consumed_date': False,
                               'bought_on': False, 'bought_by_id': False, 'purchase_date': False})

    def write(self, vals):
        moved = self.filtered(lambda e: e.state != vals['state']) if vals.get('state') else self.browse()
        was_listed = self.browse()
        if vals.get('state') == 'in_stock':
            was_listed = self.filtered(lambda e: e.state == 'to_buy')
        elif vals.get('state') == 'to_buy':
            vals = dict(vals, bought_from_list=False)
        res = super().write(vals)
        if was_listed:
            super(GroceriesStockEntry, was_listed).write({'bought_from_list': True})
        if moved:
            moved._stamp_move()
        # Dragging a kanban card only writes `state`; keep the dates the buttons/scanner set.
        today = fields.Date.context_today(self)
        if vals.get('state') == 'in_stock':
            self.filtered(lambda e: not e.purchase_date).purchase_date = today
        elif vals.get('state') == 'consumed':
            self.filtered(lambda e: not e.consumed_date).consumed_date = today
            # Re-Stock (product.auto_restock): every pack consumed for such a product puts a
            # fresh one straight back on the shopping list. Catches every path that leads
            # here - the button, a kanban drag, the list's bulk action and the scanner -
            # since they all end up writing state='consumed' through this same method.
            to_restock = self.filtered(lambda e: e.product_id.auto_restock)
            if to_restock:
                self.create([{'product_id': e.product_id.id, 'state': 'to_buy'} for e in to_restock])
        return res

    @api.onchange('product_id')
    def _onchange_product_id(self):
        for entry in self:
            if entry.product_id.default_uom_id:
                entry.uom_id = entry.product_id.default_uom_id

    def action_open_product(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.product_id.display_name,
            'res_model': 'groceries.product',
            'res_id': self.product_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def action_mark_purchased(self):
        self.write({'state': 'in_stock', 'purchase_date': fields.Date.context_today(self)})

    def action_mark_consumed(self):
        self.write({'state': 'consumed', 'consumed_date': fields.Date.context_today(self)})

    def action_toggle_product_restock(self):
        # Exposed here (not just on the product form) so the Re-Stock toggle can live right on
        # the Shopping List & Stock cards, without leaving to open the product.
        self.mapped('product_id').action_toggle_restock()

    def action_buy_product_again(self):
        # "Buy Again" on a Consumed card: one tap, one fresh To Buy entry for that product -
        # the manual, on-demand equivalent of what Re-Stock does automatically.
        self.mapped('product_id').action_add_to_shopping_list()
