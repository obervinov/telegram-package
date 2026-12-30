"""
Behaviour of the module when the connection to the Telegram API is lost. No Vault and no network needed.
"""
from unittest.mock import MagicMock

import pytest
import requests
from telebot.apihelper import ApiTelegramException
from telegram import telegram as module
from telegram.constants import REQUEST_ATTEMPTS
from telegram.exceptions import FailedToCreateInstance

TEMPLATE = {'alias': 'any', 'kwargs': {}}
RESET = requests.exceptions.ConnectionError('Max retries exceeded with url: /bot123456:ABC-DEF_1/getUpdates')
TIMEOUT = requests.exceptions.ReadTimeout('Read timed out')


def api_error(description):
    """The error telebot raises for a 400 response"""
    return ApiTelegramException('method', None, {'error_code': 400, 'description': f'Bad Request: {description}'})


@pytest.fixture(name="log")
def fixture_log(monkeypatch):
    """Replaces the logger and the pauses between attempts"""
    log = MagicMock()
    monkeypatch.setattr(module, 'log', log)
    monkeypatch.setattr(module.time, 'sleep', MagicMock())
    return log


@pytest.fixture(name="client")
def fixture_client(log):
    """Returns telegram client with a mocked telebot instance"""
    _ = log
    client = module.TelegramBot.__new__(module.TelegramBot)
    client.telegram_bot = MagicMock()
    client.messages = MagicMock()
    return client


def test_token_is_masked_in_exception_handler(log):
    """The token from the request URL must not reach the logs"""
    with pytest.raises(FailedToCreateInstance):
        module.ExceptionHandler().handle(RESET)
    assert 'ABC-DEF_1' not in str(log.mock_calls)
    assert '/bot***/getUpdates' in str(log.mock_calls)


def test_token_is_masked_in_retry(client, log):
    """The same for the message about the next attempt"""
    client.telegram_bot.delete_message.side_effect = [RESET, True]
    client.delete_message(chat_id='1', message_id=2)
    assert 'ABC-DEF_1' not in str(log.mock_calls)
    assert 'bot***' in str(log.mock_calls)


@pytest.mark.parametrize('error', [RESET, TIMEOUT])
def test_edit_is_repeated(client, error):
    """Editing survives a single network error"""
    client.telegram_bot.edit_message_text.side_effect = [error, 'edited']
    assert client.send_styled_message(chat_id='1', messages_template=TEMPLATE, editable_message_id=2) == 'edited'
    assert client.telegram_bot.edit_message_text.call_count == 2


def test_edit_attempts_are_limited(client):
    """The error is raised when the network does not recover"""
    client.telegram_bot.edit_message_text.side_effect = RESET
    with pytest.raises(requests.exceptions.ConnectionError):
        client.send_styled_message(chat_id='1', messages_template=TEMPLATE, editable_message_id=2)
    assert client.telegram_bot.edit_message_text.call_count == REQUEST_ATTEMPTS


def test_api_error_is_not_repeated(client):
    """An answer from Telegram is not a network error"""
    client.telegram_bot.edit_message_text.side_effect = api_error('message to edit not found')
    with pytest.raises(ApiTelegramException):
        client.send_styled_message(chat_id='1', messages_template=TEMPLATE, editable_message_id=2)
    assert client.telegram_bot.edit_message_text.call_count == 1


def test_new_message_is_not_repeated(client):
    """Repeating could send a duplicate to the user"""
    client.telegram_bot.send_message.side_effect = RESET
    with pytest.raises(requests.exceptions.ConnectionError):
        client.send_styled_message(chat_id='1', messages_template=TEMPLATE)
    assert client.telegram_bot.send_message.call_count == 1


def test_delete_with_lost_response(client):
    """The first attempt deleted the message, so the second one does not find it"""
    client.telegram_bot.delete_message.side_effect = [RESET, api_error('message to delete not found')]
    client.delete_message(chat_id='1', message_id=2)
    assert client.telegram_bot.delete_message.call_count == 2


def test_delete_of_missing_message_is_an_error(client):
    """Without a network error the behaviour is the same as before"""
    client.telegram_bot.delete_message.side_effect = api_error('message to delete not found')
    with pytest.raises(ApiTelegramException):
        client.delete_message(chat_id='1', message_id=2)
