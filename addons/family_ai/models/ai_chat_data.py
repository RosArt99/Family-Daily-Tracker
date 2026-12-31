import unicodedata
from datetime import timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import UserError

# What `read_data` may read: everything the family keeps in the app. Nothing technical is here
# (accounts, passwords, API keys, settings), nor the chats themselves.
READABLE = {
    'groceries.product': 'catalog of every product ever bought, nutrition per 100 g',
    'groceries.product.category': 'product categories',
    'groceries.stock_entry': 'one row per bought pack: when bought, in stock or consumed',
    'groceries.shopping_item': 'shopping list, bought items too',
    'groceries.shopping_section': 'store sections of the shopping list',
    'gym.profile': 'body data, daily goals and weight plan of each person',
    'gym.meal_log': 'food diary, one row per thing eaten',
    'gym.recipe': 'saved home dishes; nutrition of the whole dish (divide by servings for one)',
    'gym.recipe.category': 'categories of saved dishes',
    'gym.recipe.ingredient': 'ingredients of the saved dishes',
    'gym.restaurant': 'restaurants with a known menu',
    'gym.restaurant.item': 'restaurant dishes with nutrition per portion',
    'gym.workout': 'gym visits (one per day and person)',
    'gym.strength_log': 'exercises done, one row per exercise and day',
    'gym.strength_set': 'sets of those exercises: kg x reps',
    'gym.exercise': 'known exercises',
    'gym.weight_log': 'weigh-ins',
    'finance.income': 'income',
    'finance.bill': 'grocery receipts (total = food + household + personal care)',
    'finance.expense': 'other expenses',
    'finance.housing': 'rent and utilities; `period` is the month paid for',
    'finance.budget': 'monthly limits',
    'finance.saving': 'money put into / taken out of savings',
    'finance.plan': 'trips and big purchases being saved for',
    'finance.plan.line': 'budget items of those plans',
    'finance.store': 'stores',
    'finance.payment': 'Apple Pay payments; state new = waits to be confirmed',
    'finance.fx.rate': 'exchange rates, in UAH per unit',
    'finance.crypto.asset': 'coins and their price now',
    'finance.crypto.price': 'daily coin prices',
    'finance.crypto.lot': 'coin purchases',
    'finance.crypto.sale': 'coin sales',
    'family.ai.message': 'tips and reports the assistant has sent',
}
# Of these only the name can be seen, through a field that points to them.
NAME_ONLY = ('res.users', 'res.currency', 'uom.uom')
HIDDEN_FIELDS = {'id', 'display_name', 'create_uid', 'create_date', 'write_uid', 'write_date',
                 '__last_update', 'company_id', 'company_currency_id'}
HIDDEN_TYPES = ('binary', 'html', 'one2many', 'json', 'properties', 'properties_definition', 'reference')
OPERATORS = ['=', '!=', '<', '<=', '>', '>=', 'ilike', 'not ilike', 'in', 'not in']
MAX_ROWS = 200
MAX_WEIGHT_JUMP = 5     # kg between two weigh-ins before the assistant asks again

MEALS = ['breakfast', 'lunch', 'dinner', 'snack']
TRAINING = ['legs', 'upper', 'back', 'cardio', 'abs', 'full_body']
SPENDING = ['groceries', 'personal_care', 'subscriptions', 'restaurants', 'clothes', 'car', 'other']
DAY = {'type': 'string', 'description': 'YYYY-MM-DD'}
PERSON = {'type': 'string', 'enum': ['me', 'partner']}


def _object(properties, required=()):
    return {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}


ACTION_TOOLS = [
    {
        'name': 'home_dishes',
        'description': 'The family\'s saved dishes with nutrition per serving and, for each, which ingredients are in '
                       'stock and which are missing. Use it for "what can we cook".',
        'input_schema': _object({
            'search': {'type': 'string', 'description': 'Optional: words from the name, alternatives separated by "|".'},
        }),
    },
    {
        'name': 'find_food',
        'description': 'Find what can be written into the food diary: products, saved home dishes and restaurant '
                       'dishes, with the `food` reference log_meal needs. Products in stock come first, then what the person eats most.',
        'input_schema': _object({
            'person': PERSON,
            'search': {'type': 'string', 'description': 'Words to look for in the name; alternatives separated by "|". '
                       'Names are mostly Polish, some English or Russian, so give all of them: '
                       '"twaróg chudy|cottage cheese|творог".'},
        }, ['person', 'search']),
    },
    {
        'name': 'log_meal',
        'description': 'Write one eaten food into the diary. Give `food` (from find_food) with `grams` (or `servings` '
                       'for home and restaurant dishes), or `custom` for something the app does not know.',
        'input_schema': _object({
            'person': PERSON,
            'meal': {'type': 'string', 'enum': MEALS},
            'date': DAY,
            'food': {'type': 'string', 'description': 'e.g. "product:12"'},
            'grams': {'type': 'number'},
            'servings': {'type': 'number'},
            'custom': _object({
                'name': {'type': 'string'}, 'calories': {'type': 'number'}, 'protein': {'type': 'number'},
                'carbs': {'type': 'number'}, 'fat': {'type': 'number'},
            }, ['name', 'calories', 'protein', 'carbs', 'fat']),
        }, ['person', 'meal', 'date']),
    },
    {
        'name': 'use_packs',
        'description': 'Move packs of a product from In Stock to Consumed: finished, eaten or thrown away. '
                       'The packs bought first go first. Works for food and household products.',
        'input_schema': _object({
            'product': {'type': 'string', 'description': 'e.g. "product:12", from find_food or stock_products.'},
            'packs': {'type': 'integer', 'minimum': 1},
            'date': DAY,
        }, ['product', 'packs', 'date']),
    },
    {
        'name': 'log_gym',
        'description': 'Mark that the user was at the gym on a day; optionally add the kinds of training and the '
                       'exercises done. Only for the user themselves.',
        'input_schema': _object({
            'date': DAY,
            'kinds': {'type': 'array', 'items': {'type': 'string', 'enum': TRAINING},
                      'description': '"upper" is chest, shoulders and arms.'},
            'exercises': {'type': 'array', 'items': _object({
                'name': {'type': 'string', 'description': 'As in gym.exercise.'},
                'is_new': {'type': 'boolean', 'description': 'true to create an exercise that is not there yet.'},
                'sets': {'type': 'array', 'minItems': 1, 'items': _object({
                    'weight': {'type': 'number', 'description': 'kg, 0 for bodyweight'},
                    'reps': {'type': 'integer'}}, ['weight', 'reps'])},
            }, ['name', 'sets'])},
        }, ['date']),
    },
    {
        'name': 'log_weight',
        'description': 'Write down a weigh-in of the user themselves.',
        'input_schema': _object({
            'weight_kg': {'type': 'number'}, 'date': DAY,
            'confirmed': {'type': 'boolean', 'description': 'true only after the user confirmed a surprising number.'},
        }, ['weight_kg', 'date']),
    },
    {
        'name': 'log_expense',
        'description': 'Add an expense paid by the user. Rent and utilities are not possible here.',
        'input_schema': _object({
            'category': {'type': 'string', 'enum': SPENDING},
            'title': {'type': 'string', 'description': 'The shop or what it was, e.g. "Netflix".'},
            'amount': {'type': 'number'},
            'currency': {'type': 'string', 'enum': ['PLN', 'EUR', 'USD', 'UAH']},
            'date': DAY,
        }, ['category', 'title', 'amount', 'currency', 'date']),
    },
]

READ_TOOL = """Read any data of the app, for questions the other tools do not cover. Returns rows, or with `group_by` / `totals` numbers added up by the database (use that for every "how much / how many / average").
Filters are all joined with AND. A field that points to another table can be followed with a dot in filters and fields ("store_id.name", "exercise_id.name"); group_by takes the field itself and shows the name. For user_id the value may be "me" or "partner". Dates are YYYY-MM-DD.
Tables and their fields ("->" points to a table, "*" can only be shown, not filtered or added up):
"""


def _plain(text):
    """Lowercase without accents: 'Twaróg' -> 'twarog'."""
    text = unicodedata.normalize('NFKD', (text or '').lower().replace('ł', 'l'))
    return ''.join(c for c in text if not unicodedata.combining(c))


class FamilyAiChatData(models.Model):
    """What the assistant can look up anywhere in the app, and what it can write down for you."""
    _inherit = 'family.ai.chat'

    def _tools(self):
        return super()._tools() + [self._read_tool()] + ACTION_TOOLS

    def _handlers(self):
        return {**super()._handlers(),
                'read_data': self._tool_read_data, 'home_dishes': self._tool_home_dishes, 'find_food': self._tool_find_food,
                'log_meal': self._tool_log_meal, 'use_packs': self._tool_use_packs, 'log_gym': self._tool_log_gym,
                'log_weight': self._tool_log_weight, 'log_expense': self._tool_log_expense}

    # ------------------------------------------------------------------ reading anything

    @api.model
    def _readable_fields(self, model):
        return {name: field for name, field in self.env[model]._fields.items()
                if name not in HIDDEN_FIELDS and field.type not in HIDDEN_TYPES
                and (not field.relational or field.comodel_name in READABLE or field.comodel_name in NAME_ONLY)}

    @api.model
    def _read_tool(self):
        lines = []
        for model, about in READABLE.items():
            parts = []
            for name, field in self._readable_fields(model).items():
                kind = ''
                if field.relational:
                    kind = ' ->%s' % field.comodel_name
                elif field.type == 'selection' and isinstance(field.selection, list):
                    kind = ' [%s]' % '|'.join(str(key) for key, _label in field.selection)
                elif field.type in ('date', 'datetime', 'boolean'):
                    kind = ' (%s)' % field.type
                parts.append(name + ('' if field.store else '*') + kind)
            lines.append('%s - %s: %s' % (model, about, ', '.join(parts)))
        names = {'type': 'array', 'items': {'type': 'string'}}
        return {
            'name': 'read_data',
            'description': READ_TOOL + '\n'.join(lines),
            'input_schema': _object({
                'table': {'type': 'string', 'enum': list(READABLE)},
                'filters': {'type': 'array', 'items': _object({
                    'field': {'type': 'string'}, 'op': {'type': 'string', 'enum': OPERATORS},
                    'value': {'description': 'Text, number, true/false, or a list for in / not in.'},
                }, ['field', 'op', 'value'])},
                'fields': {**names, 'description': 'What to show of each row.'},
                'order': {'type': 'string', 'description': 'e.g. "date desc"'},
                'limit': {'type': 'integer', 'minimum': 1, 'maximum': MAX_ROWS},
                'group_by': {**names, 'description': 'e.g. ["category"], ["date:month"], ["user_id"]'},
                'totals': {**names, 'description': 'e.g. ["amount_base:sum", "weight:avg"]; sum, avg, min or max. '
                           'The number of rows is always given.'},
            }, ['table']),
        }

    @api.model
    def _check_path(self, model, path, stored=True):
        """Refuse any field that is not on the list, also at the end of a dotted path."""
        steps = path.split('.')
        for index, step in enumerate(steps):
            if model in NAME_ONLY:
                if step != 'name' or index != len(steps) - 1:
                    raise UserError('Only the name can be read there: %s' % path)
                return
            field = self._readable_fields(model).get(step)
            if step == 'id' and index == len(steps) - 1:
                return
            if not field:
                raise UserError('There is no field "%s" in %s.' % (step, model))
            if stored and not field.store:
                raise UserError('"%s" can only be shown, not used to filter, group or add up.' % path)
            if index < len(steps) - 1:
                if not field.relational:
                    raise UserError('"%s" does not point to another table.' % step)
                model = field.comodel_name

    def _show(self, value, field=None):
        if isinstance(value, models.BaseModel):
            return ', '.join(value.mapped('display_name')) or '-'
        if field is not None and field.type == 'datetime' and value:
            tz = pytz.timezone(self.user_id.tz or 'UTC')
            return pytz.utc.localize(value).astimezone(tz).strftime('%Y-%m-%d %H:%M')
        if isinstance(value, bool):
            return ('yes' if value else 'no') if field is None or field.type == 'boolean' else '-'
        if isinstance(value, float):
            return '%g' % round(value, 2) if abs(value) < 100000 else '%.2f' % value
        if isinstance(value, tuple):        # (id, name) of a group
            return str(value[1])
        return '-' if value in (None, '') else str(value)

    def _tool_read_data(self, table, filters=(), fields=(), order=None, limit=50, group_by=(), totals=()):
        if table not in READABLE:
            raise UserError('Unknown table %s.' % table)
        # Read as superuser (each of you may see everything), but only what is on the list above.
        Model = self.env[table].sudo().with_context(
            lang='en_US', tz=self.user_id.tz or 'UTC', active_test=False)
        limit = max(1, min(int(limit or 50), MAX_ROWS))
        domain = []
        for condition in filters or ():
            path, operator, value = condition['field'], condition['op'], condition['value']
            self._check_path(table, path)
            if operator not in OPERATORS:
                raise UserError('Unknown operator %s.' % operator)
            if path.split('.')[-1] == 'user_id':
                people = {'me': self.user_id.id, 'partner': self._partner().id}
                value = [people.get(v, v) for v in value] if isinstance(value, list) else people.get(value, value)
            domain.append((path, operator, value))
        order = ', '.join(part.strip() for part in (order or '').replace('"', '').split(',') if part.strip())

        if group_by or totals:
            for group in group_by:
                self._check_path(table, group.split(':')[0])
            specs = []
            for total in totals:
                name, _colon, function = total.partition(':')
                self._check_path(table, name)
                if '.' in name or function not in ('sum', 'avg', 'min', 'max'):
                    raise UserError('Totals look like "amount:sum" (sum, avg, min, max).')
                specs.append('%s_%s:%s(%s)' % (name, function, function, name))
            if any('.' in group for group in group_by):
                raise UserError('Group by the field itself, e.g. "store_id": its name is shown.')
            rows = Model.read_group(domain, specs, list(group_by), lazy=False)
            if order:
                # "total_base desc" / "total_base:sum desc" / "rows desc" / a group itself.
                name, _space, direction = order.partition(' ')
                keys = {'rows': '__count', **{group: group for group in group_by}}
                for spec in specs:
                    alias = spec.split(':')[0]
                    keys.update({alias: alias, alias.rpartition('_')[0]: alias, ':'.join(alias.rsplit('_', 1)): alias})
                if name not in keys:
                    raise UserError('Order must be one of: %s.' % ', '.join(keys))
                rows.sort(key=lambda row: (bool(row[keys[name]]), row[keys[name]] or 0), reverse=direction == 'desc')
            out = ['(%.0f groups, the first %d shown)' % (len(rows), limit)] if len(rows) > limit else []
            for row in rows[:limit]:
                parts = ['%s=%s' % (group, self._show(row[group])) for group in group_by]
                parts += ['%s=%s' % (spec.split(':')[0], self._show(row[spec.split(':')[0]])) for spec in specs]
                out.append(' | '.join(parts + ['rows=%s' % row['__count']]))
            return '\n'.join(out) or 'Nothing found.'

        for part in filter(None, order.split(', ')):
            self._check_path(table, part.split()[0])
            if '.' in part or part.split()[1:] not in ([], ['asc'], ['desc']):
                raise UserError('Order looks like "date desc".')
        available = self._readable_fields(table)
        shown = list(fields) or list(available)[:12]
        for path in shown:
            self._check_path(table, path, stored=False)
        records = Model.search(domain, order=order or None, limit=limit)
        count = Model.search_count(domain) if len(records) == limit else len(records)
        out = ['%d rows%s: %s' % (count, ' (first %d shown)' % limit if count > limit else '', ' | '.join(shown))]
        for record in records:
            cells = []
            for path in shown:
                *way, last = path.split('.')
                target = record[way[0]] if way else record
                for step in way[1:]:
                    target = target[step]
                target = target[:1]
                cells.append(self._show(target[last], target._fields[last]) if target else '-')
            out.append(' | '.join(cells))
        return '\n'.join(out)

    # ------------------------------------------------------------------ writing things down

    def _day(self, date):
        """The day to write to; a wrong year or month is more likely than a real one far away."""
        day = fields.Date.to_date(date)
        today = fields.Date.context_today(self.with_user(self.user_id))
        if not today - timedelta(days=60) <= day <= today:
            raise UserError('The date must be within the last 60 days, today is %s.' % today)
        return day

    def _tool_home_dishes(self, search=''):
        wanted = [_plain(part).split() for part in (search or '').split('|') if part.strip()]

        def products(dish, seen=()):
            # A dish can be made of other dishes (crepes + a filling).
            found = self.env['groceries.product'].sudo()
            for line in dish.ingredient_ids:
                found |= line.product_id
                if line.sub_recipe_id and line.sub_recipe_id not in seen:
                    found |= products(line.sub_recipe_id, (*seen, dish))
            return found

        rows = []
        for dish in self.env['gym.recipe'].sudo().search([]):
            if wanted and not any(all(word in _plain(dish.name) for word in words) for words in wanted):
                continue
            needed, per = products(dish), dish._per_serving()
            stocked = needed.filtered(lambda p: p.stock_quantity > 0)
            missing = needed - stocked
            rows.append((len(missing), dish.name, '%s | serving %.0f g: %.0f kcal, protein %.0f | in stock %d of %d%s' % (
                dish.name, dish._serving_weight(), per['calories'], per['protein'], len(stocked), len(needed),
                ' | missing: %s' % ', '.join(missing.mapped('name')) if missing else ' - everything is there')))
        if not rows:
            return 'No saved dish matches.'
        rows.sort()
        return ('Fewest missing first. "Missing" means that exact product: another brand or kind of it may be in stock '
                '(check with stock_products), and water, salt or spices may simply not be tracked.\n'
                + '\n'.join(row[-1] for row in rows))

    def _tool_find_food(self, person, search):
        user = self._person(person)
        wanted = [_plain(part).split() for part in search.split('|') if part.strip()]
        if not wanted:
            raise UserError('Give at least one word.')
        Meal = self.env['gym.meal_log'].sudo()
        found = []
        for kind, model, field in (('product', 'groceries.product', 'product_id'),
                                   ('dish', 'gym.recipe', 'recipe_id'),
                                   ('restaurant', 'gym.restaurant.item', 'menu_item_id')):
            eaten = {row[field][0]: row['__count'] for row in Meal.read_group(
                [('user_id', '=', user.id), (field, '!=', False)], [], [field], lazy=False)}
            for item in self.env[model].sudo().search([]):
                name = _plain(item.name)
                if not any(all(word in name for word in words) for words in wanted):
                    continue
                if kind == 'product':
                    per = (item.energy_kcal_100g, item.proteins_100g, item.carbohydrates_100g, item.fat_100g)
                    unit = 'per 100 g'
                    if not any(per):
                        unit = 'NO NUTRITION KNOWN, per 100 g'
                    packs = len(item.stock_entry_ids.filtered(lambda e: e.state == 'in_stock'))
                    extra = 'IN STOCK: %d packs' % packs if packs else 'not in stock'
                elif kind == 'dish':
                    values = item._per_100g()
                    per = (values['calories'], values['protein'], values['carbs'], values['fat'])
                    unit, extra = 'per 100 g', 'home dish, one serving is %.0f g' % item._serving_weight()
                else:
                    per = (item.calories, item.proteins, item.carbs, item.fat)
                    unit, extra = 'per portion', item.restaurant_id.name
                times = eaten.get(item.id, 0)
                found.append((not extra.startswith('IN STOCK'), -times, item.name or '', '%s:%d | %s | %s: %.0f kcal, protein %.1f, carbs %.1f, fat %.1f | %s | eaten %d times before' % (
                    kind, item.id, item.name, unit, *per, extra, times)))
        if not found:
            return 'Nothing matches. Try other words (Polish, English, shorter).'
        found.sort()
        more = '\n(%d more: use more exact words)' % (len(found) - 20) if len(found) > 20 else ''
        return '\n'.join(row[-1] for row in found[:20]) + more

    def _tool_log_meal(self, person, meal, date, food=None, grams=None, servings=None, custom=None):
        user, day = self._person(person), self._day(date)
        if meal not in MEALS:
            raise UserError('Unknown meal %s.' % meal)
        Meal = self.env['gym.meal_log'].with_user(self.user_id)
        if bool(food) == bool(custom):
            raise UserError('Give either `food` or `custom`.')
        if food:
            kind, _colon, number = food.partition(':')
            if not number.isdigit():
                raise UserError('`food` must be a reference from find_food.')
            if kind == 'product':
                if not grams:
                    raise UserError('Ask how many grams it was.')
                entry_id = Meal.log_product(int(number), meal, day, grams, user_id=user.id)
            elif kind == 'dish':
                entry_id = Meal.log_recipe(int(number), meal, day, servings=servings, grams=grams, user_id=user.id)
            elif kind == 'restaurant':
                item = self.env['gym.restaurant.item'].browse(int(number)).exists()
                if grams and not servings and item.serving_g:
                    servings = grams / item.serving_g
                entry_id = Meal.log_menu_item(int(number), meal, day, servings, user_id=user.id)
            else:
                raise UserError('`food` must be a reference from find_food.')
            entry = Meal.browse(entry_id)
        else:
            if min(custom['calories'], custom['protein'], custom['carbs'], custom['fat']) < 0:
                raise UserError('Nutrition cannot be negative.')
            entry = Meal.create({
                'user_id': user.id, 'date': day, 'meal_type': meal, 'name': custom['name'],
                'quantity_g': grams or 0.0, 'calories': custom['calories'], 'proteins': custom['protein'],
                'carbs': custom['carbs'], 'fat': custom['fat'],
            })
        entry.flush_recordset()
        return 'Saved for %s, %s, %s: %s, %.0f g, %.0f kcal, protein %.0f g, carbs %.0f g, fat %.0f g.\nThe day now: %s' % (
            user.name.split(' ')[0], day, meal, entry.name, entry.quantity_g, entry.calories, entry.proteins,
            entry.carbs, entry.fat, self._tool_nutrition(person, str(day), str(day)).split('\n  - ')[0])

    def _tool_use_packs(self, product, packs, date):
        day = self._day(date)
        kind, _colon, number = product.partition(':')
        item = self.env['groceries.product'].browse(int(number)).exists() if kind == 'product' and number.isdigit() else None
        if not item:
            raise UserError('`product` must be a reference like "product:12".')
        Entry = self.env['groceries.stock_entry'].with_user(self.user_id)
        in_stock = [('product_id', '=', item.id), ('state', '=', 'in_stock')]
        entries = Entry.search(in_stock, order='purchase_date, id', limit=packs)
        if packs < 1 or len(entries) < packs:
            raise UserError('Nothing was changed: %d packs of %s are in stock.' % (len(entries), item.name))
        entries.write({'state': 'consumed', 'consumed_date': day})
        return 'Moved to Consumed: %s, %d pack(s). Still in stock: %d.%s' % (
            item.name, packs, Entry.search_count(in_stock),
            ' Re-Stock is on for it, so it went back on the shopping list.' if item.auto_restock else '')

    def _tool_log_gym(self, date, kinds=(), exercises=()):
        day = self._day(date)
        Workout = self.env['gym.workout'].with_user(self.user_id)
        Log = self.env['gym.strength_log'].with_user(self.user_id)
        mine = [('user_id', '=', self.user_id.id), ('date', '=', day)]
        workout = Workout.search(mine, limit=1)
        saved = [] if workout else ['the visit']
        if not workout:
            workout = Workout.create({'date': day, 'workout_type': 'other'})
        for kind in kinds:
            if kind not in TRAINING:
                raise UserError('Unknown kind of training %s.' % kind)
            if kind not in workout.day_types():
                Workout.toggle_type(day, kind)
                saved.append('training: %s' % kind)
        catalog = {_plain(exercise.name): exercise for exercise in self.env['gym.exercise'].search([])}
        for item in exercises:
            values = {'date': day, 'sets': item['sets']}
            exercise = catalog.get(_plain(item['name'].strip()))
            if exercise:
                values['exercise_id'] = exercise.id
            elif item.get('is_new'):
                values.update(new_name=item['name'],
                              metric='strength' if any(s['weight'] for s in item['sets']) else 'reps')
            else:
                raise UserError('Nothing was saved: no exercise "%s". Known ones: %s. Use one of them, or is_new if '
                                'the user really means another.' % (
                                    item['name'], ', '.join(e.name for e in catalog.values())))
            entry = Log.browse(Log.save_exercise(values))
            saved.append('exercise: %s %s' % (entry.exercise_id.name, entry.summary))
        if not saved:
            return 'Nothing new to save: the visit on %s was already recorded.' % day
        return 'Saved just now for %s: %s.' % (day, '; '.join(saved))

    def _tool_log_weight(self, weight_kg, date, confirmed=False):
        day = self._day(date)
        if not 30 <= weight_kg <= 250:
            raise UserError('%s kg does not look like a body weight.' % weight_kg)
        Log = self.env['gym.weight_log'].with_user(self.user_id)
        before = Log.search([('user_id', '=', self.user_id.id)], limit=1)
        if before and abs(before.weight - weight_kg) > MAX_WEIGHT_JUMP and not confirmed:
            raise UserError('Not saved: the last weigh-in was %.1f kg on %s, so %.1f kg may be misheard. Ask the user '
                            'whether it is right.' % (before.weight, before.date, weight_kg))
        Log.create({'weight': weight_kg, 'date': day})
        return 'Saved: %.1f kg on %s.%s' % (
            weight_kg, day, ' The weigh-in before: %.1f kg on %s.' % (before.weight, before.date) if before else '')

    def _tool_log_expense(self, category, title, amount, currency, date):
        day = self._day(date)
        if category not in SPENDING:
            raise UserError('Unknown category %s.' % category)
        if amount <= 0:
            raise UserError('The amount must be positive.')
        money = self.env['res.currency'].sudo().with_context(active_test=False).search([('name', '=', currency)], limit=1)
        if not money:
            raise UserError('Unknown currency %s.' % currency)
        if not money.active:
            money.active = True
        me = self.env(user=self.user_id)
        values = {'date': day, 'currency_id': money.id}
        title = title.strip()
        if category == 'groceries':
            Store = me['finance.store']
            store = Store.search([('name', '=ilike', title)], limit=1) if title else Store
            if title and not store:
                store = Store.create({'name': title})
            record = me['finance.bill'].create({**values, 'total_amount': amount, 'store_id': store.id})
            base = record.total_base
        else:
            record = me['finance.expense'].create({**values, 'amount': amount, 'category': category, 'title': title or False})
            base = record.amount_base
        out = 'Saved on %s: %s, %s, %.2f %s' % (day, category, title or '-', amount, currency)
        if record.is_foreign:
            out += ' (%.2f %s)' % (base, record.company_currency_id.name)
        if me['finance.payment'].search_count([
                ('user_id', '=', self.user_id.id), ('state', '=', 'new'), ('amount', '=', amount),
                ('currency_id', '=', money.id)]):
            out += ('. WARNING: an Apple Pay payment of the same amount waits in Finance -> Payments to confirm. '
                    'If it is the same purchase, the user should press "Not an expense" there, or it counts twice.')
        return out
