from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """The app speaks English, Russian and Ukrainian: activate the two extra languages and load
    their translations (Odoo's own and the family modules') so the Home flags can switch to them."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    langs = env['res.lang']
    for code in ('ru_RU', 'uk_UA'):
        langs |= env['res.lang']._activate_lang(code)
    env['base.language.install'].create({'lang_ids': [(6, 0, langs.ids)], 'overwrite': True}).lang_install()
