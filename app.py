"""LAN web keyboard for an existing Linux USB HID keyboard gadget."""
import errno
import os
import re
from pathlib import Path
import secrets
import select
import threading
import time

from flask import Flask, jsonify, render_template, request
import checkpoints

app = Flask(__name__, template_folder=str(Path(__file__).resolve().parent / 'templates'))
app.config['MAX_CONTENT_LENGTH'] = 8192
TOKEN = secrets.token_urlsafe(32)
DEVICE = '/dev/hidg0'
LOCK = threading.Lock()
KEYS = {'enter': 40, 'escape': 41, 'backspace': 42, 'tab': 43,
        'space': 44, 'right': 79, 'left': 80, 'down': 81, 'up': 82}


def encode_text(text):
    """US keyboard layout; normalize common phone punctuation before validating."""
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    text = text.translate(str.maketrans({'‘': "'", '’': "'", '“': '"',
                                       '”': '"', '–': '-', '—': '-',
                                       '\u00a0': ' ', '…': '...'}))
    plain = "1234567890-=[]\\;'`,./"
    codes = [30,31,32,33,34,35,36,37,38,39,45,46,47,48,49,51,52,53,54,55,56]
    shifted = '!@#$%^&*()_+{}|:"~<>?'
    mapping = {char: (0, code) for char, code in zip(plain, codes)}
    mapping.update({char: (2, code) for char, code in zip(shifted, codes)})
    mapping.update({' ': (0,44), '\n': (0,40), '\t': (0,43)})
    reports = []
    for char in text:
        if 'a' <= char <= 'z':
            reports.append((0, ord(char) - ord('a') + 4))
        elif 'A' <= char <= 'Z':
            reports.append((2, ord(char) - ord('A') + 4))
        elif char in mapping:
            reports.append(mapping[char])
        else:
            raise ValueError(f'Unsupported character: {char!r}. Use English letters and punctuation.')
    if len(reports) > 500:
        raise ValueError('Send at most 500 characters at a time.')
    return reports


def usb_state():
    try:
        controllers = list(Path('/sys/class/udc').glob('*/state'))
        return controllers[0].read_text().strip() if controllers else 'unavailable'
    except OSError:
        return 'unavailable'


def write_report(fd, report, deadline):
    while True:
        try:
            if os.write(fd, report) != 8:
                raise OSError('Incomplete USB keyboard report')
            return
        except BlockingIOError:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError('USB host is not accepting keystrokes.')
            select.select([], [fd], [], min(remaining, 0.1))
        except OSError as error:
            if error.errno == errno.EINTR:
                continue
            raise


def send_reports(reports, delay=0, open_chat=False):
    if not LOCK.acquire(blocking=False):
        raise RuntimeError('Already sending. Wait for the current message to finish.')
    fd = None
    sent = 0
    try:
        if usb_state() != 'configured':
            raise OSError('USB keyboard is not connected to an active host.')
        fd = os.open(DEVICE, os.O_WRONLY | os.O_NONBLOCK)
        time.sleep(delay)
        sequence = [(0, KEYS['enter'])] + reports if open_chat else reports
        for index, (modifier, key) in enumerate(sequence):
            write_report(fd, bytes([modifier, 0, key, 0, 0, 0, 0, 0]), time.monotonic() + 2)
            time.sleep(0.025)
            write_report(fd, bytes(8), time.monotonic() + 2)
            sent += 1
            time.sleep(0.025)
            if open_chat and index == 0:
                time.sleep(0.7)
        return sent
    except (OSError, TimeoutError) as error:
        raise OSError(f'{error} Completed {sent} key presses; check the target before resending.') from error
    finally:
        if fd is not None:
            try:
                write_report(fd, bytes(8), time.monotonic() + 0.2)
            except (OSError, TimeoutError):
                pass
            os.close(fd)
        LOCK.release()


@app.after_request
def headers(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response


@app.get('/')
def index():
    return render_template('index.html', token=TOKEN)


@app.get('/api/status')
def status():
    state = usb_state()
    return jsonify(connected=state == 'configured', state=state, busy=LOCK.locked())


@app.post('/api/send')
def send():
    supplied = request.headers.get('X-Keyboard-Token', '')
    if not secrets.compare_digest(supplied.encode('utf-8'), TOKEN.encode('ascii')):
        return jsonify(error='Refresh this page and try again.'), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Expected a JSON object.'), 400
    try:
        delay = data.get('delay', 0)
        if type(delay) is not int or delay not in (0, 5):
            raise ValueError('Delay must be 0 or 5 seconds.')
        if 'key' in data:
            key = data['key']
            if not isinstance(key, str) or key not in KEYS:
                raise ValueError('Unknown key.')
            reports = [(0, KEYS[key])]
        else:
            text = data.get('text')
            if not isinstance(text, str) or len(text) > 500:
                raise ValueError('Provide text of up to 500 characters.')
            reports = encode_text(text)
            enter = data.get('enter', False)
            if type(enter) is not bool:
                raise ValueError('Enter must be true or false.')
            if enter:
                reports.append((0, KEYS['enter']))
            if not reports:
                raise ValueError('Type some text first.')
        count = send_reports(reports, delay)
        return jsonify(message=f'Sent {count} key presses to USB.')
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except RuntimeError as error:
        return jsonify(error=str(error)), 409
    except (OSError, TimeoutError) as error:
        return jsonify(error=str(error)), 503


@app.get('/api/checkpoints')
def checkpoint_list():
    return jsonify(checkpoints.read_cache())


@app.post('/api/chat')
def send_chat():
    supplied = request.headers.get('X-Keyboard-Token', '')
    if not secrets.compare_digest(supplied.encode('utf-8'), TOKEN.encode('ascii')):
        return jsonify(error='Refresh this page and try again.'), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Expected a JSON object.'), 400
    try:
        text = data.get('text')
        if not isinstance(text, str) or len(text) > 500:
            raise ValueError('Enter a message of up to 500 characters.')
        # Pasted line breaks become spaces: one chat message, one submission.
        text = re.sub(r'[\r\n\t]+', ' ', text).strip()
        if not text:
            raise ValueError('Type a message first.')
        reports = encode_text(text) + [(0, KEYS['enter'])]
        send_reports(reports, open_chat=True)
        return jsonify(message='Message sent.')
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except RuntimeError as error:
        return jsonify(error=str(error)), 409
    except (OSError, TimeoutError) as error:
        return jsonify(error=str(error)), 503


@app.post('/api/join')
def join_checkpoint():
    supplied = request.headers.get('X-Keyboard-Token', '')
    if not secrets.compare_digest(supplied.encode('utf-8'), TOKEN.encode('ascii')):
        return jsonify(error='Refresh this page and try again.'), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(error='Expected a JSON object.'), 400
    try:
        text = data.get('text')
        if not isinstance(text, str) or not re.fullmatch(r'/join [^\r\n\t#]{1,60}#\d{4}', text):
            raise ValueError('Expected one /join command with a Bungie name and four-digit code.')
        delay = data.get('delay', 0)
        if type(delay) is not int or delay not in (0, 5):
            raise ValueError('Delay must be 0 or 5 seconds.')
        # Validate the whole command before opening chat or sending any keys.
        reports = encode_text(text) + [(0, KEYS['enter'])]
        count = send_reports(reports, delay, open_chat=True)
        return jsonify(message='Join command sent.')
    except ValueError as error:
        return jsonify(error=str(error)), 400
    except RuntimeError as error:
        return jsonify(error=str(error)), 409
    except (OSError, TimeoutError) as error:
        return jsonify(error=str(error)), 503


@app.post('/api/checkpoints/refresh')
def checkpoint_refresh():
    supplied = request.headers.get('X-Keyboard-Token', '')
    if not secrets.compare_digest(supplied.encode('utf-8'), TOKEN.encode('ascii')):
        return jsonify(error='Refresh this page and try again.'), 403
    try:
        result = checkpoints.refresh()
        return jsonify(result), 502 if result.get('error') else 200
    except RuntimeError as error:
        return jsonify(error=str(error)), 409
    except OSError:
        return jsonify(error='Cannot write checkpoint cache. Re-run the installer.'), 503


if __name__ == '__main__':
    from waitress import serve
    serve(app, host='0.0.0.0', port=8080, threads=4)
