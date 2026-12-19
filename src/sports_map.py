"""Generated-channel sports geography shared by native clients.

Picker owns membership and playback. Public metadata may locate or describe an
existing game, but can never add a channel or supply a playback URL.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
from pathlib import Path
import re
import threading
import time
import unicodedata
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

DATA = Path(__file__).resolve().parents[1] / 'static' / 'sports-map'
REGIONS = json.loads((DATA / 'regions.json').read_text(encoding='utf-8'))
TEAMS = json.loads((DATA / 'teams.json').read_text(encoding='utf-8'))['teams']
VENUES = json.loads((DATA / 'venues.json').read_text(encoding='utf-8'))['venues']
REGION_IDS = {s['id'] for s in REGIONS}
FEEDS = {
    'NFL': ('football/nfl', ''), 'NCAA football': ('football/college-football', '&groups=80'),
    'NBA': ('basketball/nba', ''), 'WNBA': ('basketball/wnba', ''),
    'NCAA men': ('basketball/mens-college-basketball', ''),
    'NCAA women': ('basketball/womens-college-basketball', ''),
    'NHL': ('hockey/nhl', ''), 'MLB': ('baseball/mlb', ''),
    'MLS': ('soccer/usa.1', ''), 'NWSL': ('soccer/usa.nwsl', ''),
}
ET = ZoneInfo('America/New_York')
ID_RE = re.compile(r'm3u-picker-sports-[a-f0-9]{1,64}')


def normal(value):
    text = unicodedata.normalize('NFKD', str(value or '').replace('ᴸᶦᵛᵉ', '').replace('ᴺᵉʷ', ''))
    return re.sub(r'[^a-z0-9]+', ' ', text.encode('ascii', 'ignore').decode().lower()).strip()


def stamp(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace('Z', '+00:00'))
        return (parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, TypeError, OverflowError):
        return 0


def generated_channel(channel):
    try:
        number = int(channel.get('number', 0))
        return (channel.get('generated') is True and number > 0
                and str(channel.get('number')) == str(number)
                and channel.get('play_url') == f'/guide/play/sports/{number}'
                and ID_RE.fullmatch(str(channel.get('tvg_id', ''))) is not None)
    except (TypeError, ValueError):
        return False


def split_name(channel):
    league, _, body = str(channel.get('name', '')).partition('•')
    title, sep, feed = body.rpartition('—')
    return league.strip(), (title if sep else body).strip(), (feed if sep else channel.get('subtitle', '')).strip()


def sport_for(league):
    for pattern, sport in [(r'nfl|football', 'Football'), (r'\b(nhl|ahl|echl|sphl|fphl)\b|hockey', 'Hockey'),
                           (r'mlb|baseball', 'Baseball'), (r'nba|wnba|basketball', 'Basketball'),
                           (r'volleyball', 'Volleyball'), (r'pga|golf', 'Golf'),
                           (r'mls|nwsl|soccer', 'Soccer'), (r'track|athletics', 'Athletics')]:
        if re.search(pattern, normal(league)):
            return sport
    return 'Other'


def region_for(venue):
    address = venue.get('address') or {}
    country = normal(address.get('country'))
    canada = country in ('canada', 'ca', 'can')
    if country and not canada and country not in ('us', 'usa', 'united states', 'united states of america'):
        return 'INTL'
    for value in (address.get('state'), ','.join(str(address.get('city', '')).split(',')[1:]).strip()):
        for region in REGIONS:
            if region.get('auxiliary') or (country and (region.get('country') == 'CA') != canada):
                continue
            if value and normal(value) in (normal(region['id']), normal(region['name'])):
                return region['id']
    return 'IL' if str(venue.get('id')) == '10469' else '??'


ABBREVIATIONS = dict(zip(
    'N.C.|S.C.|N.J.|N.Y.|N.M.|N.D.|S.D.|W.Va.|Calif.|Fla.|Ore.|Pa.|Mass.|Mich.|Minn.|Ill.|Ind.|Tenn.|Tex.|Va.|Wash.|Wis.|Colo.|Ariz.|Nev.|Mo.|Ala.|Ark.|Conn.|Del.|Ga.|Kan.|Ky.|La.|Md.|Miss.|Okla.|Vt.'.split('|'),
    'NC SC NJ NY NM ND SD WV CA FL OR PA MA MI MN IL IN TN TX VA WA WI CO AZ NV MO AL AR CT DE GA KS KY LA MD MS OK VT'.split()))


def description_location(description):
    description = str(description or '')
    # Require a location clause, not a player's hometown or a venue mentioned
    # in passing. Exact, verified venue names also work without a state suffix.
    venue_matches = [v for v in VENUES if re.search(
        r'\b(?:from|(?:live\s+)?at|held\s+at)\s+(?:the\s+)?' + re.escape(v['name']) + r'\b',
        description, re.I)]
    if venue_matches and len({v['region'] for v in venue_matches}) == 1:
        venue = venue_matches[0]
        return dict(region=venue['region'], venue=venue['name'], city=venue['city'],
                    locationSource='Picker programme venue')
    clause = re.search(r'(?:^|[.\n•])\s*From\s+([^\n•]+)', description, re.I)
    if not clause:
        clause = re.search(r'\b(?:from|live\s+at|held\s+at)\s+([^\n•]+)', description, re.I)
        if clause and not re.search(r'\b(arena|stadium|field|park|gymnasium|course|country club|golf links|center|centre)\b', clause[1], re.I):
            clause = None
    if not clause:
        return None
    text = clause[1].strip()
    if re.search(r'\b(China|England|United Kingdom|Australia|Japan|France|Germany|Spain|(?<!New )Mexico|Scotland|Ireland)\b', text, re.I):
        return dict(region='INTL', venue=text, city='', locationSource='Picker programme venue')
    places = re.split(r'\bin\s+', text, flags=re.I)[-1]
    ascii_places = unicodedata.normalize('NFKD', places).encode('ascii', 'ignore').decode()
    canada = bool(re.search(r'\bCanada\b', text, re.I))
    for region in sorted(REGIONS, key=lambda s: -len(s['name'])):
        if region.get('auxiliary') or (canada and region.get('country') != 'CA'):
            continue
        if (re.search(r'(?:^|,|\bin)\s*' + re.escape(normal(region['name'])) + r'(?:[.,\s]|$)', ascii_places, re.I)
                or re.search(r',\s*' + region['id'] + r'(?:[.\s,]|$)', places)):
            return dict(region=region['id'], venue=text, city=places.split(',')[0].strip(), locationSource='Picker programme venue')
    if not canada:
        for abbreviation, region in ABBREVIATIONS.items():
            if ', ' + abbreviation in places:
                return dict(region=region, venue=text, city=places.split(',')[0].strip(), locationSource='Picker programme venue')
    return None


def home_candidate(league, title, description='', record=None, programme=None, meta=None, teams=TEAMS):
    league_key = normal(league)
    scope = 'ncaa' if re.search(r'\b(ncaa|college)\b', league_key) else next(
        (s for s in ('nhl', 'ahl', 'echl', 'sphl', 'fphl', 'nba') if re.search(r'\b' + s + r'\b', league_key)), '')
    pair = re.search(r'^(.+?)\s+(?:at|@|vs\.?|versus|v\.)\s+(.+?)$', title.split(':')[-1].strip(), re.I)
    if not scope and league_key in ('', 'sports', 'other') and pair:
        # Generic provider labels must not disable obvious matchups. Both teams
        # must identify the same single league; a city or one team is not enough.
        def scopes(name):
            name = re.sub(r'\s*\((home|away|h|a)\)', '', name, flags=re.I).strip().rstrip('.')
            return {t['scope'] for t in teams if normal(name) in
                    {normal(v) for v in [t['name'], *t.get('aliases', [])]}}
        shared = scopes(pair[1]) & scopes(pair[2])
        if len(shared) == 1:
            scope = shared.pop()
    if not scope:
        return None
    record, programme = record or {}, programme or {}
    explicit = (meta or {}).get('home', {}).get('name') or record.get('home_team_name') or programme.get('home_team_name')
    selection = 'explicit home team'
    if not explicit and pair:
        if re.search(r'\((home|h)\)', pair[1], re.I):
            explicit = pair[1]
        elif re.search(r'\((home|h)\)', pair[2], re.I):
            explicit = pair[2]
    if not explicit:
        marked = re.search(r'\bHome broadcast\s*[•:—-]\s*([^•\n]+)', description, re.I)
        if marked:
            explicit = marked[1].strip().rstrip('.')
    if not explicit and pair:
        explicit, selection = pair[2], 'second listed team'
    if not explicit:
        return None
    name = re.sub(r'\s*\((home|away|h|a)\)', '', str(explicit), flags=re.I).strip().rstrip('.')
    return dict(scope=scope, name=name, selection=selection)


def home_location(candidate, teams):
    if not candidate:
        return None
    matches = [t for t in teams if t['scope'] == candidate['scope'] and
               normal(candidate['name']) in {normal(v) for v in [t['name'], *t.get('aliases', [])]}]
    if not matches or len({t['region'] for t in matches}) != 1:
        return None
    team = matches[0]
    return dict(region=team['region'], venue=team['name'] + ' home region (fallback)', city=team.get('city', ''),
                locationSource='Home-team fallback · ' + candidate['selection'], locationInferred=True,
                locationHomeTeam=team['name'])


def compact_events(league, data):
    result = []
    for event in data.get('events', []):
        competition = (event.get('competitions') or [{}])[0]
        competitors = competition.get('competitors', [])
        def team(side):
            item = next((c for c in competitors if c.get('homeAway') == side), {})
            t = item.get('team') or {}
            return dict(name=t.get('displayName', ''), score=str(item.get('score', '')),
                        aliases=[t.get(k) for k in ('displayName', 'shortDisplayName', 'name') if t.get(k)])
        home, away = team('home'), team('away')
        if not home['name'] or not away['name']:
            continue
        result.append(dict(id=league + ':' + str(event.get('id')), league=league, date=event.get('date'),
                           name=event.get('shortName', ''), venue=competition.get('venue') or {}, home=home, away=away,
                           state=event.get('status', {}).get('type', {}).get('state'),
                           clock=event.get('status', {}).get('type', {}).get('shortDetail', '')))
    return result


def match_event(league, title, kickoff, events):
    text = ' ' + normal(title) + ' '
    def contains(team):
        return any(len(normal(a)) >= 4 and ' ' + normal(a) + ' ' in text for a in team.get('aliases', []))
    choices = [e for e in events if normal(e.get('league')) == normal(league) and contains(e['home'])
               and contains(e['away']) and (not kickoff or abs(stamp(e['date']) - kickoff) <= 14400)]
    return min(choices, key=lambda e: abs(stamp(e['date']) - kickoff), default=None)


EVENT_WINDOW_SUFFIX = '— Event window'


def _game_programme(channel, kickoff):
    """Prefer real guide entries closest to kickoff, then fall back to the current slot."""
    slots = [channel.get('now'), *channel.get('upcoming', []), channel.get('next')]
    candidates = []
    for programme in slots:
        if not programme:
            continue
        title = programme.get('title')
        if not title or title.startswith('Upcoming:') or title.endswith(EVENT_WINDOW_SUFFIX):
            continue
        candidates.append(programme)

    if not candidates:
        return channel.get('now') or {}
    if not kickoff:
        return candidates[0]
    return min(candidates, key=lambda entry: abs(stamp(entry.get('start')) - kickoff))


def _game_location(meta, description, record, candidate, teams):
    if meta:
        venue = meta['venue']
        region = region_for(venue)
        if region != '??':
            return dict(
                region=region,
                venue=venue.get('fullName', ''),
                city=venue.get('address', {}).get('city', ''),
                locationSource='Matched game venue',
            )

    # Event-window descriptions are synthetic. The matching generated row
    # retains the original EPG venue even after that programme leaves now/next.
    original_description = str((record.get('epg_programme') or {}).get('description') or '')
    return (
        description_location(description)
        or description_location(original_description)
        or home_location(candidate, teams)
        or {}
    )


def _game_status(channel, programme, meta, kickoff, now):
    """Live scores take priority over the guide's scheduled broadcast window."""
    state = (meta or {}).get('state')
    if state == 'in':
        return 'live', 'LIVE', meta['clock']
    current_title = str((channel.get('now') or {}).get('title', ''))
    if current_title.endswith(EVENT_WINDOW_SUFFIX) or state == 'post':
        return 'ended', 'EVENT WINDOW', 'Event ended'
    if kickoff <= now.timestamp() < stamp(programme.get('stop')):
        return 'on-air', 'ON AIR', 'On air'
    clock = 'Time not listed'
    if kickoff:
        clock = datetime.fromtimestamp(kickoff, ET).strftime('%I:%M %p %Z').lstrip('0')
    return 'upcoming', 'UPCOMING', clock


def _map_feed(channel, feed_name, programme, title, description):
    guide_entry = dict(
        title=programme.get('title', title),
        description=description[:2000],
        start=int(stamp(programme.get('start'))),
        stop=int(stamp(programme.get('stop'))),
        restart_url='',
        subtitle='',
    )
    return dict(
        id=channel['tvg_id'],
        number=int(channel['number']),
        name=feed_name or 'Generated feed',
        available=channel.get('available'),
        play_url=channel['play_url'],
        generated_id=channel['tvg_id'],
        is_sports=True,
        programmes=[guide_entry],
    )


def make_map(channels, generated=(), events=(), teams=TEAMS, now=None):
    """Group generated feeds by game, then sort games within each region."""
    now = datetime.now(timezone.utc) if now is None else now
    records = {int(row['assigned_number']): row for row in generated}
    regions = [dict(region, games=[]) for region in REGIONS]
    by_region = {region['id']: region for region in regions}
    groups = {}
    rows = [channel for channel in channels if generated_channel(channel)]
    for channel in rows:
        league, title, feed_name = split_name(channel)
        # A channel number may have been reassigned since this record was saved.
        stored = records.get(int(channel['number']), {})
        record = stored if stored.get('display_name') == channel.get('name') else {}
        kickoff = stamp(record.get('event_start'))
        programme = _game_programme(channel, kickoff)
        kickoff = kickoff or stamp(programme.get('start'))
        description = str(programme.get('description') or '')
        first_line = description.partition('\n')[0]
        if not re.search(r'\s(at|vs\.?|@)\s', title, re.I) and re.fullmatch(
            r'[^.:]{2,60}\s(at|vs\.?)\s[^.:]{2,60}', first_line
        ):
            title = first_line

        meta = match_event(league, title, kickoff, events)
        candidate = home_candidate(league, title, description, record, programme, meta, teams)
        location = _game_location(meta, description, record, candidate, teams)
        league_sport = sport_for(league)
        identity = normal(title.split(':')[-1])
        if league_sport == 'Golf' and location:
            identity = normal(location['venue'])
        key = meta['id'] if meta else f'{normal(league)}|{identity}|{kickoff}'

        if key not in groups:
            region = location.get('region', '??')
            sport = league_sport
            if sport == 'Other' and candidate:
                sport = sport_for(candidate['scope'])
            phase, label, clock = _game_status(channel, programme, meta, kickoff, now)
            score = ''
            if meta and meta.get('state') in ('in', 'post'):
                score = meta['away']['score'] + '–' + meta['home']['score']
            groups[key] = dict(
                id='picker-' + hashlib.sha256(key.encode()).hexdigest()[:24],
                title=title,
                name=(meta or {}).get('name') or title,
                league=league,
                sport=sport,
                region=region if region in by_region else '??',
                phase=phase,
                live=phase == 'live',
                clock=clock,
                kickoff=kickoff,
                statusLabel=label,
                score=score,
                venue=location.get('venue', 'Location not provided'),
                locationSource=location.get('locationSource', 'Needs venue metadata'),
                locationInferred=location.get('locationInferred', False),
                feeds=[],
            )
        groups[key]['feeds'].append(_map_feed(channel, feed_name, programme, title, description))

    for game in groups.values():
        game['feeds'].sort(key=lambda feed: feed['number'])
        by_region[game['region']]['games'].append(game)
    for region in regions:
        region['games'].sort(key=lambda game: (
            game['phase'] not in ('live', 'on-air'), game['kickoff'], game['title']
        ))
    return dict(
        source='picker-generated', states=regions, totalGames=len(groups), totalChannels=len(rows),
        updatedAt=now.isoformat(), refreshSeconds=30, metadataRefreshSeconds=1800,
    )


def fetch_json(url):
    with urlopen(Request(url, headers={'Accept': 'application/json', 'User-Agent': 'M3U-Picker-SportsMap/1'}), timeout=8) as response:
        data = response.read(8 * 1024 * 1024 + 1)
        if len(data) > 8 * 1024 * 1024:
            raise ValueError('Sports metadata too large')
        return json.loads(data)


class DailyMapCache:
    """Persist the prepared daily map; revalidate live data off request threads.

    A scan is visible on the next 30-second refresh. Daily rollover also forces
    revalidation, while the last good map remains usable during a slow rebuild.
    """
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.loading = False
        self.worker = None
        self.cached = None
        self.at = 0
        self.day = ''
        self.last_attempt = 0
        self.failed = False
        try:
            saved = json.loads(self.path.read_text(encoding='utf-8'))
            payload = saved['payload']
            if (saved['version'] == 1 and payload['source'] == 'picker-generated'
                    and {r['id'] for r in payload['states']} == REGION_IDS):
                self.cached, self.at, self.day = payload, float(saved['at']), saved['day']
        except (OSError, ValueError, TypeError, KeyError):
            pass

    def snapshot(self, build):
        now = time.time()
        day = datetime.fromtimestamp(now, ET).date().isoformat()
        with self.lock:
            stale = self.cached is None or day != self.day or now - self.at >= 30
            if stale and not self.loading and now - self.last_attempt >= 5:
                self.loading, self.last_attempt = True, now
                self.worker = threading.Thread(target=self.refresh, args=(build,), daemon=True,
                                               name='sports-map-daily-cache')
                self.worker.start()
            payload = dict(self.cached) if self.cached is not None else dict(
                source='picker-generated', states=[dict(r, games=[]) for r in REGIONS],
                totalGames=0, totalChannels=0, updatedAt='', refreshSeconds=30,
                metadataRefreshSeconds=1800, metadataLoading=False, metadataStale=False)
            payload.update(cacheLoading=self.loading, cacheStale=stale,
                           cacheRefreshFailed=self.failed, cacheDay=self.day)
            return payload

    def refresh(self, build):
        try:
            payload = build()
            now = time.time()
            day = datetime.fromtimestamp(now, ET).date().isoformat()
            with self.lock:
                self.cached, self.at, self.day, self.failed = payload, now, day, False
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.path.with_suffix('.tmp')
                temporary.write_text(json.dumps(dict(version=1, at=now, day=day, payload=payload)), encoding='utf-8')
                temporary.replace(self.path)
            except OSError:
                logging.getLogger(__name__).warning('Could not persist the prepared sports map')
        except Exception:
            with self.lock:
                self.failed = True
            logging.getLogger(__name__).warning('Sports map refresh failed; retaining the last good map')
        finally:
            with self.lock:
                self.loading = False


TEAM_ROUTES = {
    'ncaa': (
        'football/college-football',
        'basketball/mens-college-basketball',
        'hockey/mens-college-hockey',
    ),
    'nhl': ('hockey/nhl',),
}


EXTRA_TEAM_ALIASES = {'Ole Miss Rebels': 'Mississippi', 'Pittsburgh Panthers': 'Pitt'}


def _team_aliases(team):
    fields = ('displayName', 'location', 'shortDisplayName', 'abbreviation')
    aliases = [team.get(field, '') for field in fields]
    extra = EXTRA_TEAM_ALIASES.get(team.get('displayName'))
    if extra:
        aliases.append(extra)
    return aliases


def _lookup_key(candidate):
    return candidate['scope'] + ':' + normal(candidate['name'])


def _lookup_due(candidate, teams, lookups):
    if home_location(candidate, TEAMS + teams):
        return False
    return time.time() - lookups.get(_lookup_key(candidate), 0) >= 3600


class MetadataCache:
    """No request-thread network waits. Failed enrichment retains last good data."""

    def __init__(self, path, fetch=fetch_json):
        self.path, self.fetch = Path(path), fetch
        self.lock, self.loading = threading.Lock(), False
        self.cached = dict(at=0, leagues=[], events=[], teams=[], lookups={})
        try:
            saved = json.loads(self.path.read_text(encoding='utf-8'))
            if isinstance(saved.get('events'), list) and isinstance(saved.get('teams'), list):
                self.cached.update(saved)
        except (OSError, ValueError, TypeError):
            pass

    def snapshot(self, channels):
        needed = {split_name(channel)[0] for channel in channels if generated_channel(channel)} & FEEDS.keys()
        candidates = []
        for channel in channels:
            if not generated_channel(channel):
                continue
            league, title, _ = split_name(channel)
            programme = channel.get('now') or {}
            candidate = home_candidate(league, title, programme.get('description', ''))
            if candidate:
                candidates.append(candidate)
        with self.lock:
            result = dict(self.cached)
            expired = time.time() - self.cached['at'] >= 1800
            due = expired or not needed <= set(self.cached['leagues'])
            missing = any(
                _lookup_due(candidate, self.cached['teams'], self.cached['lookups'])
                for candidate in candidates
            )
            if not self.loading and (due or missing):
                self.loading = True
                threading.Thread(
                    target=self.refresh, args=(needed, candidates), daemon=True, name='sports-map-metadata',
                ).start()
            result['loading'] = self.loading
        return result

    def _fetch_scoreboard(self, job):
        league, day = job
        route, query = FEEDS[league]
        try:
            data = self.fetch(
                f'https://site.api.espn.com/apis/site/v2/sports/{route}/scoreboard'
                f'?dates={day}&limit=1000{query}'
            )
            if not isinstance(data.get('events'), list):
                return league, None
            return league, compact_events(league, data)
        except (OSError, ValueError, TypeError, KeyError):
            return league, None

    def _refresh_events(self, needed, local, previous):
        dates = [(local - timedelta(days=1)).strftime('%Y%m%d'), local.strftime('%Y%m%d')]
        jobs = [(league, day) for league in sorted(needed) for day in dates]
        with ThreadPoolExecutor(max_workers=3) as pool:
            replies = list(pool.map(self._fetch_scoreboard, jobs))

        # A failed date must not erase yesterday's still-running games.
        failed = {league for league, rows in replies if rows is None}
        succeeded = needed - failed
        events = {event['id']: event for event in previous if event['league'] not in succeeded}
        for league, rows in replies:
            if league in succeeded:
                for event in rows:
                    events[event['id']] = event
        return list(events.values()), bool(failed)

    def _lookup_team(self, candidate, route, local, catalogues):
        if route not in catalogues:
            catalogues[route] = self.fetch(
                f'https://site.api.espn.com/apis/site/v2/sports/{route}/teams?limit=1000'
            )
        rows = catalogues[route]['sports'][0]['leagues'][0]['teams']
        name = normal(candidate['name'])
        matches = [
            row['team'] for row in rows
            if name in {normal(alias) for alias in _team_aliases(row['team'])}
        ]
        if len(matches) != 1 or not re.fullmatch(r'\d+', str(matches[0]['id'])):
            return None

        team = matches[0]
        family, league = route.split('/')
        season = local.year
        if family == 'football' and local.month < 3:
            season -= 1
        elif family != 'football' and local.month >= 8:
            season += 1
        url = (
            f'https://sports.core.api.espn.com/v2/sports/{family}/leagues/{league}'
            f'/seasons/{season}/teams/{team["id"]}?lang=en&region=us'
        )
        detail = self.fetch(url)
        region = region_for(detail.get('venue') or {})
        if region == '??':
            return None
        return dict(
            scope=candidate['scope'], name=team['displayName'],
            aliases=_team_aliases(team), region=region, source=url,
        )

    def _refresh_teams(self, candidates, local, old):
        teams = list(old['teams'])
        lookups = dict(old['lookups'])
        catalogues = {}
        for candidate in candidates:
            if not _lookup_due(candidate, teams, lookups):
                continue
            for route in TEAM_ROUTES.get(candidate['scope'], ()):
                try:
                    team = self._lookup_team(candidate, route, local, catalogues)
                except (OSError, ValueError, TypeError, KeyError, IndexError):
                    continue
                if team:
                    teams.append(team)
                    break
            # Throttle failed lookups as well as successful ones.
            lookups[_lookup_key(candidate)] = time.time()
        return teams, lookups

    def refresh(self, needed, candidates):
        try:
            with self.lock:
                old = dict(self.cached)
            local = datetime.now(ET)
            events, stale = self._refresh_events(needed, local, old['events'])
            teams, lookups = self._refresh_teams(candidates, local, old)
            cached = dict(
                at=time.time(), leagues=sorted(needed), events=events,
                teams=teams, lookups=lookups, stale=stale,
            )
            with self.lock:
                self.cached = cached
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                temporary = self.path.with_suffix('.tmp')
                temporary.write_text(json.dumps(cached), encoding='utf-8')
                temporary.replace(self.path)
            except OSError:
                pass
        finally:
            with self.lock:
                self.loading = False
