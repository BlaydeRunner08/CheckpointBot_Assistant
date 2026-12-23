"""Read D2Checkpoint's public website data without executing its JavaScript."""
import fcntl
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen

SITE = os.environ.get('D2CHECKPOINT_URL', 'https://d2checkpoint.com/')
STATE = Path(os.environ.get('CHECKPOINT_STATE_DIR', '/var/lib/xbox-web-keyboard'))
MAX_AGE = 86400


class WebsiteChanged(ValueError):
    pass


def fetch(url, post=False):
    if urlsplit(url).scheme != 'https' or urlsplit(url).netloc != urlsplit(SITE).netloc:
        raise WebsiteChanged('Unexpected website source URL.')
    headers = {
        'User-Agent': 'XboxWebKeyboard/2.0 (personal checkpoint list reader)',
        'Accept': 'application/json' if post else '*/*',
    }
    if post:
        headers['Content-Length'] = '0'
    req = Request(url, method='POST' if post else 'GET', headers=headers)
    with urlopen(req, timeout=15) as response:
        if urlsplit(response.url).netloc != urlsplit(SITE).netloc:
            raise WebsiteChanged('Website redirected to an unexpected host.')
        data = response.read(2_000_001)
    if len(data) > 2_000_000:
        raise WebsiteChanged('Website response exceeded size limit.')
    return data.decode('utf-8')


class AppAsset(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        url = values.get('component-url', '')
        if tag == 'astro-island' and re.search(r'/app\.[^/]+\.js$', url):
            self.urls.append(url)


def parse_activities(script):
    # Read only literal metadata. Never eval downloaded JavaScript.
    quoted = r'"(?:\\.|[^"\\])*"'
    pattern = (r'"?(\d+)"?:\{name:(' + quoted + r'),difficultyTier:(\d+),'
               r'encounterList:(\[(?:' + quoted + r'(?:,)?)*\]),([^}]+)\}')
    result = {}
    for match in re.finditer(pattern, script):
        activity_hash, name, tier, encounters, tail = match.groups()
        order = re.search(r'displayOrder:([\d.eE+\-]+)', tail)
        image = re.search(r'imgDir:(' + quoted + r')', tail)
        image_dir = json.loads(image.group(1)) if image else ''
        # Only use artwork supplied by the checkpoint website itself.
        if image_dir and (urlsplit(image_dir).scheme != 'https'
                          or urlsplit(image_dir).netloc != urlsplit(SITE).netloc):
            image_dir = ''
        result[int(activity_hash)] = {
            'activity': json.loads(name),
            'difficulty': int(tier),
            'encounters': json.loads(encounters),
            'order': float(order.group(1)) if order else 99999,
            'image_dir': image_dir,
        }
    if len(result) < 3:
        raise WebsiteChanged('Cannot read activity metadata; the website may have changed.')
    return result


def decode_action(body):
    """Decode the plain array/object subset of Astro's flattened response."""
    values = json.loads(body)
    if not isinstance(values, list) or not values or len(values) > 20000:
        raise WebsiteChanged('Unexpected checkpoint response format.')
    def resolve(index, ancestors=()):
        if type(index) is not int or not 0 <= index < len(values) or index in ancestors:
            raise WebsiteChanged('Invalid checkpoint response reference.')
        if len(ancestors) > 20:
            raise WebsiteChanged('Checkpoint response is too deeply nested.')
        value = values[index]
        if isinstance(value, dict):
            return {k: resolve(v, ancestors + (index,)) for k, v in value.items()}
        if isinstance(value, list):
            return [resolve(v, ancestors + (index,)) for v in value]
        return value
    bots = resolve(0)
    if not isinstance(bots, list) or not all(isinstance(bot, dict) for bot in bots):
        raise WebsiteChanged('Expected a list of checkpoint bots.')
    return bots


def normalize(bots, activities):
    output = []
    for bot in bots:
        activity_hash = bot.get('activityHash')
        if type(activity_hash) is not int:
            raise WebsiteChanged('Missing activity hash.')
        if activity_hash == 0 or bot.get('premium') is True:
            continue
        activity = activities.get(activity_hash)
        if activity is None:
            raise WebsiteChanged('Unknown activity; keeping the previous list.')
        encounter = bot.get('encounter')
        name = bot.get('name')
        if (not isinstance(name, str) or not re.fullmatch(r'[^\r\n\t#]{1,60}#\d{4}', name)
                or not name.isascii()):
            raise WebsiteChanged('Invalid bot name in website response.')
        if type(encounter) is not int or not 0 <= encounter < len(activity['encounters']):
            raise WebsiteChanged('Unknown encounter; keeping the previous list.')
        tier = activity['difficulty']
        output.append({
            'name': name, 'activity': activity['activity'],
            'encounter': activity['encounters'][encounter],
            'difficulty': '' if tier == 0 else 'Standard' if tier == 1 else 'Master',
            'command': '/join ' + name, 'order': activity['order'] + encounter,
            'thumbnail': f"{activity['image_dir'].rstrip('/')}/{encounter}.webp" if activity.get('image_dir') else '',
        })
    return sorted(output, key=lambda row: (row['order'], row['name']))


def read_cache():
    try:
        result = json.loads((STATE / 'checkpoints.json').read_text())
    except (OSError, ValueError):
        result = {'checkpoints': [], 'fetched_at': None, 'last_attempt': None, 'error': None}
    timestamp = result.get('fetched_at')
    result['stale'] = bool(result.get('error')) or not timestamp or time.time() - timestamp > MAX_AGE
    result['source'] = SITE
    return result


def save_cache(result):
    fd, path = tempfile.mkstemp(prefix='checkpoints-', suffix='.tmp', dir=STATE)
    try:
        with os.fdopen(fd, 'w') as handle:
            json.dump(result, handle)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(path, STATE / 'checkpoints.json')
    finally:
        if os.path.exists(path):
            os.unlink(path)


def refresh():
    STATE.mkdir(parents=True, exist_ok=True)
    with (STATE / 'refresh.lock').open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('A checkpoint refresh is already running.')
        cache = read_cache()
        # Rate-limit button presses and concurrent daily/manual refreshes.
        if time.time() - (cache.get('last_attempt') or 0) < 60:
            return cache
        cache['last_attempt'] = int(time.time())
        try:
            page = fetch(SITE)
            parser = AppAsset()
            parser.feed(page)
            if len(parser.urls) != 1:
                raise WebsiteChanged('Cannot locate website checkpoint component.')
            script = fetch(urljoin(SITE, parser.urls[0]))
            if '.bots.getBotsFromDb(' not in script:
                raise WebsiteChanged('The website changed its checkpoint request.')
            activities = parse_activities(script)
            body = fetch(urljoin(SITE, '/_actions/bots.getBotsFromDb'), post=True)
            cache['checkpoints'] = normalize(decode_action(body), activities)
            cache['fetched_at'] = int(time.time())
            cache['error'] = None
        except Exception as error:
            cache['error'] = f'Refresh failed: {type(error).__name__}: {error}'[:350]
        save_cache(cache)
        return read_cache()


if __name__ == '__main__':
    result = refresh()
    print(f"Checkpoint refresh: {len(result['checkpoints'])} saved assignments.")
    if result.get('error'):
        print(result['error'])
        raise SystemExit(1)
