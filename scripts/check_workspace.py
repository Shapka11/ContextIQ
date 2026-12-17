"""Integration smoke test against a running development server, using two test accounts."""
import json
import secrets
import sys
import urllib.error
import urllib.request

base = sys.argv[1] + '/api'


def request(path, token='', body=None, expected=200):
    req = urllib.request.Request(base + path, json.dumps(body).encode() if body is not None else None,
                                 {'Content-Type': 'application/json'})
    if token:
        req.add_header('Authorization', 'Bearer ' + token)
    try:
        response = urllib.request.urlopen(req, timeout=30)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        assert response.status == expected, (path, response.status, response.read()[:300])
        return json.load(response) if expected == 200 else None


def credentials():
    return dict(email=secrets.token_hex(10) + '@example.invalid', password=secrets.token_urlsafe(24))


owner = credentials()
first = request('/accounts/register', body=owner)['token']
second = request('/accounts/register', body=credentials())['token']
request('/accounts/register', body=owner, expected=409)
request('/accounts/login', body={**owner, 'password': 'badpassword'}, expected=401)
pid = request('/products', first, dict(name='Наушники'))['id']
request('/products', first, dict(name='Наушники'), 409)
assert request('/products', second) == []
history = '/products/' + pid + '/reviews'
save = '/reviews/text?productId=' + pid
request(history, second, expected=404)
request(save, second, dict(text='проверка'), 404)
request('/products', expected=401)
result = request(save, first, dict(text='Звук отличный, батарея держит долго, но микрофон ужасный.'))
assert result['sentiment'] == 'mixed', result
assert len(result['aspects']) == 3 and abs(sum(result['emotionScores'].values()) - 1) < .001
request('/accounts/logout', first, {}, 204)
request(history, first, expected=401)
again = request('/accounts/login', body=owner)['token']
assert request(history, again)[0]['result'] == result
assert request('/products', again)[0]['count'] == 1
for token in [again, second]:
    request('/accounts/logout', token, {}, 204)
print('OK: sign-up, validation, folder isolation, model, persistence, logout and login')
