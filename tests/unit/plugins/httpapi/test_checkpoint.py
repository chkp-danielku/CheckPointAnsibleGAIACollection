# GNU General Public License v3.0+ (see COPYING or https://www.gnu.org/licenses/gpl-3.0.txt)

from __future__ import absolute_import, division, print_function
__metaclass__ = type

import io
import json

import pytest

from ansible.errors import AnsibleConnectionFailure
from ansible.module_utils.connection import ConnectionError
from ansible.plugins.loader import httpapi_loader


class FakeResponse(object):
    def getcode(self):
        return 200


class FakeConnection(object):
    _url = 'https://mgmt'

    def __init__(self, response_body=b'{"sid": "abc"}'):
        self._auth = None
        self.requests = []
        self.response_body = response_body

    def queue_message(self, *args, **kwargs):
        pass

    def send(self, path, data, **kwargs):
        self.requests.append((path, json.loads(data)))
        return FakeResponse(), io.BytesIO(self.response_body)


def login(options, username='admin', password='secret', connection=None):
    connection = connection or FakeConnection()
    plugin = httpapi_loader.get('check_point.gaia.checkpoint', connection)
    plugin.set_options(direct=options)
    plugin.login(username, password)
    return connection


def test_proxy_login_with_password_sends_domain():
    connection = login({'mgmt_proxy_enabled': True, 'domain': 'Alpha'})
    assert connection.requests == [
        ('/web_api/login', {'user': 'admin', 'password': 'secret', 'domain': 'Alpha'})]
    assert connection._auth == {'X-chkp-sid': 'abc'}


def test_proxy_login_with_api_key_takes_precedence():
    connection = login({'mgmt_proxy_enabled': True, 'domain': 'Alpha', 'api_key': 'KEY'})
    assert connection.requests == [('/web_api/login', {'api-key': 'KEY', 'domain': 'Alpha'})]


def test_options_are_read_from_checkpoint_inventory_variables():
    connection = FakeConnection()
    plugin = httpapi_loader.get('check_point.gaia.checkpoint', connection)
    plugin.set_options(var_options={
        'ansible_checkpoint_mgmt_proxy_enabled': True,
        'ansible_checkpoint_domain': 'Alpha',
        'ansible_checkpoint_api_key': 'KEY',
    })
    plugin.login(None, None)
    assert connection.requests == [('/web_api/login', {'api-key': 'KEY', 'domain': 'Alpha'})]


def test_proxy_login_without_domain():
    connection = login({'mgmt_proxy_enabled': True, 'api_key': 'KEY'}, None, None)
    assert connection.requests == [('/web_api/login', {'api-key': 'KEY'})]


def test_proxy_login_without_credentials_fails():
    with pytest.raises(AnsibleConnectionFailure, match='API key or username/password'):
        login({'mgmt_proxy_enabled': True}, None, None)


def test_direct_login_ignores_domain_and_api_key():
    connection = login({'mgmt_proxy_enabled': False, 'domain': 'Alpha', 'api_key': 'KEY'})
    assert connection.requests == [('/gaia_api/login', {'user': 'admin', 'password': 'secret'})]


def test_direct_login_without_credentials_fails():
    with pytest.raises(AnsibleConnectionFailure, match='Username and password'):
        login({'mgmt_proxy_enabled': False}, None, None)


def test_login_response_without_sid_raises_connection_error():
    connection = FakeConnection(response_body=b'{"code": "err_login_failed"}')
    with pytest.raises(ConnectionError, match='without token info'):
        login({'mgmt_proxy_enabled': True}, connection=connection)


def send_request(options, response_body):
    connection = FakeConnection(response_body=response_body)
    plugin = httpapi_loader.get('check_point.gaia.checkpoint', connection)
    plugin.set_options(direct=options)
    return connection, plugin.send_request('/gaia_api/v1.8/show-banner', {'name': 'x'})


def test_proxy_send_request_unwraps_gaia_api_reply():
    body = b'{"command-name": "v1.8/show-banner", "response-message": {"enabled": true}}'
    connection, result = send_request({'mgmt_proxy_enabled': True, 'cptarget': 'gw1'}, body)
    assert connection.requests == [('/web_api/gaia-api/v1.8/show-banner', {'name': 'x', 'target': 'gw1'})]
    assert result == (200, {'enabled': True})


def test_direct_send_request_returns_reply_unchanged():
    body = b'{"response-message": {"enabled": true}}'
    connection, result = send_request({'mgmt_proxy_enabled': False, 'cptarget': 'gw1'}, body)
    assert connection.requests == [('/gaia_api/v1.8/show-banner', {'name': 'x'})]
    assert result == (200, {'response-message': {'enabled': True}})
