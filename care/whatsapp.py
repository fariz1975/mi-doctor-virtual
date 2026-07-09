import json
import mimetypes
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from django.conf import settings


def normalize_phone(phone):
    digits = ''.join(character for character in str(phone) if character.isdigit())
    country_code = getattr(settings, 'WHATSAPP_DEFAULT_COUNTRY_CODE', '593')
    if digits.startswith('00'):
        digits = digits[2:]
    if digits.startswith(country_code):
        return digits
    if digits.startswith('0'):
        return f'{country_code}{digits[1:]}'
    if len(digits) == 9:
        return f'{country_code}{digits}'
    return digits


def whatsapp_web_url(phone, message):
    return f'https://wa.me/{normalize_phone(phone)}?text={quote(message)}'


def send_whatsapp_text(phone, message):
    recipient = normalize_phone(phone)
    web_url = whatsapp_web_url(recipient, message)
    token = getattr(settings, 'WHATSAPP_CLOUD_TOKEN', '')
    phone_number_id = getattr(settings, 'WHATSAPP_PHONE_NUMBER_ID', '')
    api_version = getattr(settings, 'WHATSAPP_API_VERSION', 'v20.0')
    dry_run = getattr(settings, 'WHATSAPP_DRY_RUN', True)

    if dry_run or not token or not phone_number_id:
        return {
            'status': 'preparado',
            'provider': 'WhatsApp Web',
            'external_id': web_url,
            'error': '',
            'web_url': web_url,
        }

    payload = {
        'messaging_product': 'whatsapp',
        'recipient_type': 'individual',
        'to': recipient,
        'type': 'text',
        'text': {'preview_url': False, 'body': message},
    }
    request = Request(
        f'https://graph.facebook.com/{api_version}/{phone_number_id}/messages',
        data=json.dumps(payload).encode('utf-8'),
        headers={
            'Authorization': f'Bearer {token}',
            'Content-Type': 'application/json',
        },
        method='POST',
    )

    try:
        with urlopen(request, timeout=20) as response:
            body = json.loads(response.read().decode('utf-8'))
    except HTTPError as error:
        detail = error.read().decode('utf-8', errors='replace')
        return {
            'status': 'fallido',
            'provider': 'WhatsApp Cloud API',
            'external_id': '',
            'error': detail[:240],
            'web_url': web_url,
        }
    except (URLError, TimeoutError) as error:
        return {
            'status': 'fallido',
            'provider': 'WhatsApp Cloud API',
            'external_id': '',
            'error': str(error)[:240],
            'web_url': web_url,
        }

    message_id = ''
    if body.get('messages'):
        message_id = body['messages'][0].get('id', '')
    return {
        'status': 'enviado',
        'provider': 'WhatsApp Cloud API',
        'external_id': message_id,
        'error': '',
        'web_url': web_url,
    }


def download_whatsapp_media(media_id):
    token = getattr(settings, 'WHATSAPP_CLOUD_TOKEN', '')
    api_version = getattr(settings, 'WHATSAPP_API_VERSION', 'v20.0')
    if not token:
        raise ValueError('WhatsApp Cloud API no esta configurado.')
    metadata_request = Request(
        f'https://graph.facebook.com/{api_version}/{media_id}',
        headers={'Authorization': f'Bearer {token}'},
    )
    with urlopen(metadata_request, timeout=20) as response:
        metadata = json.loads(response.read().decode('utf-8'))
    media_url = metadata.get('url')
    if not media_url:
        raise ValueError('WhatsApp no devolvio la URL temporal del archivo.')
    media_request = Request(
        media_url,
        headers={'Authorization': f'Bearer {token}'},
    )
    with urlopen(media_request, timeout=30) as response:
        content_length = int(response.headers.get('Content-Length') or 0)
        if content_length > 10 * 1024 * 1024:
            raise ValueError('El archivo recibido supera 10 MB.')
        content = response.read(10 * 1024 * 1024 + 1)
        if len(content) > 10 * 1024 * 1024:
            raise ValueError('El archivo recibido supera 10 MB.')
        mime_type = metadata.get('mime_type') or response.headers.get_content_type()
    extension = mimetypes.guess_extension(mime_type or '') or ''
    extension = '.jpg' if extension == '.jpe' else extension
    safe_media_id = re.sub(r'[^A-Za-z0-9_-]', '', str(media_id))[:80]
    return {
        'content': content,
        'mime_type': mime_type or 'application/octet-stream',
        'filename': f'whatsapp-{safe_media_id}{extension}',
    }
