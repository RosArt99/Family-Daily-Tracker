from odoo.http import request

API_KEY_SCOPE = 'family_scale'


def user_from_api_key():
    """The user whose personal API key (`Authorization: Bearer <key>` or `X-Api-Key`) is on the
    request, or None. Shared by everything an iPhone Shortcut posts: weigh-ins, gym visits and
    Apple Pay payments. The key's scope only opens those endpoints, not Odoo itself."""
    headers = request.httprequest.headers
    auth = headers.get('Authorization', '')
    key = auth[7:].strip() if auth.lower().startswith('bearer ') else headers.get('X-Api-Key', '').strip()
    return (key and request.env['res.users.apikeys']._check_credentials(scope=API_KEY_SCOPE, key=key)) or None
