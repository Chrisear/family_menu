import hmac
import json
import os
import secrets
import warnings
from datetime import datetime, timezone
from functools import wraps
from io import BytesIO
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import Flask, abort, g, jsonify, request, send_from_directory, session
from PIL import Image, ImageOps, UnidentifiedImageError
from pillow_heif import register_heif_opener
from werkzeug.exceptions import HTTPException

from . import discovery, store
from .catalog import CUISINE_ALIASES, CUISINE_STYLES, canonical_cuisine, has_display_photo
from .food_groups import FOOD_CATEGORIES, FOOD_TYPES, food_types, search_food_groups
from .recommend import COURSE_COUNTS, recommend

SHANGHAI = ZoneInfo('Asia/Shanghai')
SLOTS = ('sat-lunch', 'sat-dinner', 'sun-lunch', 'sun-dinner')
MAX_PHOTO = 20 * 1024 * 1024
PHOTO_FORMATS = ('JPEG', 'PNG', 'WEBP', 'HEIF')
register_heif_opener(thumbnails=False, decode_threads=1)


def local_credentials(root):
    path = root / 'local-access.json'
    values = dict(secret=secrets.token_hex(32), admin='admin',
                  family=secrets.token_urlsafe(7))
    try:
        with path.open('x', encoding='utf-8') as file:
            json.dump(values, file, indent=2)
    except FileExistsError:
        return json.loads(path.read_text(encoding='utf-8'))
    return values


def create_app(config=None):
    app = Flask(__name__, static_folder='web', static_url_path='/assets')
    app.config.from_mapping(ROOT=Path(os.environ.get('MENU_DATA_DIR', '.local')),
                            NOW=lambda: datetime.now(timezone.utc),
                            ADMIN_PASSWORD=os.environ.get('MENU_ADMIN_PASSWORD'),
                            FAMILY_CODE=os.environ.get('MENU_FAMILY_CODE'),
                            SECRET_KEY=os.environ.get('MENU_SECRET_KEY'),
                            SESSION_COOKIE_SAMESITE='Lax',
                            SESSION_COOKIE_SECURE=os.environ.get('MENU_HTTPS') == '1',
                            MAX_CONTENT_LENGTH=MAX_PHOTO + 256 * 1024)
    app.config.update(config or {})
    root = Path(app.config['ROOT']).resolve()
    app.config['ROOT'] = root
    store.init(root, app.config['NOW']().astimezone(SHANGHAI).date().isoformat())
    originals = root / 'originals'
    previews = root / 'uploads'
    thumbs = root / 'thumbnails'
    for folder in (originals, previews, thumbs):
        folder.mkdir(exist_ok=True)
    if not all(app.config[k] for k in ('SECRET_KEY', 'ADMIN_PASSWORD', 'FAMILY_CODE')):
        access = local_credentials(root)
        for key, field in (('SECRET_KEY', 'secret'), ('ADMIN_PASSWORD', 'admin'), ('FAMILY_CODE', 'family')):
            if not app.config[key]:
                app.config[key] = access[field]
    app.teardown_appcontext(store.close)
    db = store.db

    def local_now():
        if 'menu_now' not in g:
            g.menu_now = app.config['NOW']().astimezone(SHANGHAI)
        return g.menu_now

    def day():
        return local_now().date()

    def stamp():
        return local_now().isoformat()

    def payload():
        value = request.get_json(silent=True)
        return value if isinstance(value, dict) else {}

    def protected(admin=False):
        def decorate(function):
            @wraps(function)
            def wrapped(*args, **kwargs):
                if 'member' not in session:
                    abort(401, '请先进入家庭菜单')
                if admin and session.get('role') != 'admin':
                    abort(403, '此操作需要管理员身份')
                return function(*args, **kwargs)
            return wrapped
        return decorate

    def current_week(value):
        week = store.week_start(day())
        if value != week:
            abort(409, '已进入新的一周，请刷新页面后再选择')
        return week

    def get_recipe(recipe_id):
        row = db().execute('SELECT payload FROM recipes WHERE id=?', (recipe_id,)).fetchone()
        if not row:
            abort(404, '没有找到这道菜')
        return json.loads(row[0])

    def plan_for(week):
        return [dict(row) for row in db().execute(
            'SELECT plan.*, records.id AS record FROM plan LEFT JOIN records ON records.item=plan.id '
            'WHERE plan.week=? ORDER BY plan.id', (week,))]

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith('/api/'):
            return jsonify(error=error.description), error.code
        return error

    @app.after_request
    def private_api(response):
        if request.path.startswith('/api/'):
            response.headers['Cache-Control'] = 'private, no-store'
        return response

    @app.get('/')
    def home():
        return app.send_static_file('index.html')

    @app.get('/api/health')
    def health():
        db().execute('SELECT 1 FROM recipes LIMIT 1').fetchone()
        return {'status': 'ok', 'instance': app.config.get('INSTANCE')}

    @app.get('/api/session')
    def identity():
        return {'user': ({'name': session['name'], 'role': session['role']} if 'member' in session else None),
                'day': day().isoformat(), 'week': store.week_start(day()), 'cuisines': list(CUISINE_ALIASES),
                'cuisine_styles': list(CUISINE_STYLES),
                'food_categories': [{'id': key, 'label': label} for key, label in FOOD_CATEGORIES.items()],
                'food_types': {category: [{'id': key, 'label': label} for key, (label, _) in options.items()]
                               for category, options in FOOD_TYPES.items()}}

    @app.post('/api/login')
    def login():
        data = payload()
        role = data.get('role')
        code = data.get('code', '')
        if role not in ('admin', 'member') or not isinstance(code, str):
            abort(400, '请选择进入方式')
        key = 'ADMIN_PASSWORD' if role == 'admin' else 'FAMILY_CODE'
        expected = app.config[key].encode()
        if not (hmac.compare_digest(code.encode(), expected) or hmac.compare_digest(code.strip().encode(), expected)):
            label = '掌勺人' if role == 'admin' else '家人'
            abort(401, f'{label}口令不正确。请确认进入方式，再复制对应的完整口令。')
        name = '掌勺人' if role == 'admin' else str(data.get('name', '')).strip()
        if not 1 <= len(name) <= 24:
            abort(400, '昵称需要 1 到 24 个字')
        with db() as connection:
            connection.execute('INSERT OR IGNORE INTO members(name,role) VALUES (?,?)', (name, role))
            member = connection.execute('SELECT id FROM members WHERE name=? AND role=?', (name, role)).fetchone()[0]
        session.clear()
        session.update(member=member, name=name, role=role)
        return identity()

    @app.post('/api/logout')
    def logout():
        session.clear()
        return identity()

    @app.get('/api/recipes')
    @protected()
    def search():
        terms = request.args.get('q', '')[:120].casefold().split()
        only_made = request.args.get('made') == '1'
        max_time = request.args.get('minutes', type=int)
        difficulty = request.args.get('difficulty')
        category, separator, food_type = request.args.get('category', '').strip().partition(':')
        if ((category and category not in FOOD_CATEGORIES) or
                (separator and food_type not in FOOD_TYPES.get(category, {}))):
            abort(400, '没有这个食材分类，请重新选择')
        cuisine_filter = request.args.get('cuisine', '').strip()
        requested_cuisine = canonical_cuisine(cuisine_filter)
        if cuisine_filter and not requested_cuisine:
            abort(400, '没有这个菜系，请重新选择')
        results = []
        for recipe in store.details(store.recipe_map()).values():
            if not has_display_photo(recipe):
                continue
            cuisine = recipe.get('cuisine')
            if requested_cuisine and cuisine != requested_cuisine:
                continue
            if category and category not in search_food_groups(recipe):
                continue
            if food_type and food_type not in food_types(recipe, category):
                continue
            fields = [recipe['name'], recipe['method'], recipe['main'], *recipe['aliases'], *recipe['tastes'],
                      *(item['name'] for item in recipe['ingredients'])]
            if terms and 'fish' in food_types(recipe, 'seafood'):
                if recipe['method'] in {'红烧', '清蒸'}:
                    fields.append(recipe['method'] + '鱼')
                if recipe['main'] == '田鱼':
                    fields.append('鲤鱼')
            if cuisine:
                fields.extend((cuisine, *CUISINE_ALIASES.get(cuisine, ())))
            if recipe.get('menu_source'):
                fields.append(recipe['menu_source']['name'])
            searchable = ' '.join(fields).casefold()
            if not all(word in searchable for word in terms):
                continue
            if only_made and not recipe.get('made'):
                continue
            if max_time and (not recipe['minutes'] or recipe['minutes'] > max_time):
                continue
            if difficulty and recipe['difficulty'] != difficulty:
                continue
            results.append(recipe)
        return jsonify(results)

    @app.patch('/api/recipes/<recipe_id>')
    @protected(admin=True)
    def review_recipe(recipe_id):
        data = payload()
        recipe = get_recipe(recipe_id)
        ingredients = data.get('ingredients')
        if (not isinstance(ingredients, list) or not 1 <= len(ingredients) <= 60 or
                any(not isinstance(item, str) or not item.strip() or len(item) > 80 for item in ingredients)):
            abort(400, '请逐行填写已核对的食材名称')
        fields = {}
        for name, label in (('main', '主食材'), ('method', '做法')):
            value = data.get(name)
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= 40:
                abort(400, f'请填写{label}')
            fields[name] = value.strip()
        tastes = data.get('tastes')
        if not isinstance(tastes, list) or any(not isinstance(taste, str) for taste in tastes):
            abort(400, '口味需要使用文字标签')
        previous = {item['name']: item for item in recipe['ingredients']}
        fields['ingredients'] = [previous.get(name, dict(name=name, amount=None, unit='按原菜谱'))
                                 for name in dict.fromkeys(item.strip() for item in ingredients)]
        fields['tastes'] = list(dict.fromkeys(taste.strip()[:40] for taste in tastes[:10] if taste.strip()))
        if 'cuisine' in data:
            name = data['cuisine']
            if not isinstance(name, str) or (name and not canonical_cuisine(name)):
                abort(400, '请选择有效菜系')
            fields['cuisine'] = canonical_cuisine(name) if name else ''
        if recipe.get('main') != fields['main']:
            recipe.pop('food_groups', None)
        recipe.update(fields, complete=True)
        with db() as connection:
            connection.execute('UPDATE recipes SET payload=? WHERE id=?', (json.dumps(recipe, ensure_ascii=False), recipe_id))
            connection.execute('DELETE FROM daily WHERE day=?', (day().isoformat(),))
        return recipe

    @app.get('/api/today')
    @app.post('/api/today')
    @protected()
    def today():
        current = day()
        day_key = current.isoformat()
        notice = ''
        with db() as connection:
            connection.execute('BEGIN IMMEDIATE')
            recipes = store.details(store.recipe_map())
            row = connection.execute('SELECT variant, result FROM daily WHERE day=?', (day_key,)).fetchone()
            result = json.loads(row['result']) if row else []
            cached_visible = row and all(has_display_photo(recipes[item['id']]) for item in result)
            if not cached_visible or request.method == 'POST':
                variant = row['variant'] + 1 if row else 0
                proposed, reserves_week = recommend(current, variant, recipes)
                if cached_visible and (len(proposed) < sum(COURSE_COUNTS.values()) or not reserves_week):
                    notice = '本周剩余菜品不足以再换一组四菜一汤，保留今天的菜单。'
                else:
                    result = proposed
                    connection.execute('INSERT OR REPLACE INTO daily VALUES (?,?,?)',
                                       (day_key, variant, json.dumps(result)))
                    connection.executemany('INSERT OR IGNORE INTO daily_seen VALUES (?,?)',
                                           ((day_key, item['id']) for item in result))
        counts = {course: sum(item['course'] == course for item in result) for course in COURSE_COUNTS}
        missing = {course: quantity - counts[course] for course, quantity in COURSE_COUNTS.items()
                   if counts[course] < quantity}
        return {'day': day_key, 'recipes': [{**recipes[item['id']], 'course': item['course'], 'reasons': item['reasons']}
                                            for item in result], 'missing': missing, 'notice': notice}

    @app.get('/api/discover')
    @protected()
    def discover():
        query = request.args.get('q', '').strip()[:100]
        if not query:
            abort(400, '请输入菜名或食材')
        try:
            return {'recipes': [recipe for recipe in discovery.search(query) if has_display_photo(recipe)]}
        except discovery.Unavailable:
            abort(503, '联网菜谱暂时不可用，可以继续搜索家庭菜谱')

    @app.post('/api/discover')
    @protected()
    def save_discovery():
        data = payload()
        week = current_week(data.get('week'))
        try:
            recipe = discovery.lookup(data.get('id'))
        except discovery.Unavailable:
            abort(503, '暂时无法读取这道菜，请稍后重试')
        if not recipe:
            abort(404, '没有找到外部菜谱')
        with db() as connection:
            connection.execute('INSERT OR IGNORE INTO recipes VALUES (?,?)',
                               (recipe['id'], json.dumps(recipe, ensure_ascii=False)))
            connection.execute('INSERT OR IGNORE INTO wishes VALUES (?,?,?,?)',
                               (week, recipe['id'], session['member'], stamp()))
        return recipe

    @app.get('/api/week')
    @protected()
    def week_view():
        current = store.week_start(day())
        week = store.parse_week(request.args.get('week', current))
        if not week or week > current:
            abort(400, '周起始日期无效')
        recipes = store.details(store.recipe_map())
        plans = plan_for(week)
        wishes = {}
        for row in db().execute('SELECT wishes.recipe, wishes.member, members.name FROM wishes '
                                'JOIN members ON members.id=wishes.member WHERE week=? ORDER BY added, members.id', (week,)):
            entry = wishes.setdefault(row['recipe'], dict(recipe=recipes[row['recipe']], members=[], mine=False, votes=0))
            entry['members'].append(row['name'])
            entry['votes'] += 1
            entry['mine'] |= row['member'] == session['member']
        weeks = [row[0] for row in db().execute('SELECT week FROM wishes UNION SELECT week FROM plan ORDER BY week DESC')]
        return {'week': week, 'current': current, 'history': [item for item in weeks if item < current],
                'wishes': sorted(wishes.values(), key=lambda item: -item['votes']),
                'plan': [{**item, 'detail': recipes[item['recipe']]} for item in plans],
                'shopping': store.shopping(week, plans, recipes)}

    @app.route('/api/wishes/<recipe_id>', methods=['PUT', 'DELETE'])
    @protected()
    def wish(recipe_id):
        week = current_week(payload().get('week'))
        get_recipe(recipe_id)
        keys = (week, recipe_id, session['member'])
        with db() as connection:
            if request.method == 'PUT':
                connection.execute('INSERT OR IGNORE INTO wishes VALUES (?,?,?,?)', (*keys, stamp()))
            else:
                connection.execute('DELETE FROM wishes WHERE week=? AND recipe=? AND member=?', keys)
        return {'selected': request.method == 'PUT'}

    def servings(data):
        count = data.get('servings')
        if type(count) is not int or not 1 <= count <= 30:
            abort(400, '份数应为 1 到 30 的整数')
        return count

    @app.post('/api/plan')
    @protected(admin=True)
    def plan():
        data = payload()
        week = current_week(data.get('week'))
        slot = data.get('slot')
        if slot not in SLOTS:
            abort(400, '请选择周末餐次')
        recipe = get_recipe(data.get('recipe_id'))
        count = servings(data)
        with db() as connection:
            connection.execute('INSERT OR IGNORE INTO plan(week,slot,recipe,servings) VALUES (?,?,?,?)',
                               (week, slot, recipe['id'], count))
            item = connection.execute('SELECT id FROM plan WHERE week=? AND slot=? AND recipe=?',
                                      (week, slot, recipe['id'])).fetchone()[0]
        return {'id': item}

    @app.route('/api/plan/<int:item>', methods=['PATCH', 'DELETE'])
    @protected(admin=True)
    def edit_plan(item):
        with db() as connection:
            connection.execute('BEGIN IMMEDIATE')
            row = connection.execute('SELECT plan.*, records.id AS record FROM plan LEFT JOIN records '
                                     'ON records.item=plan.id WHERE plan.id=?', (item,)).fetchone()
            if not row:
                abort(404, '没有找到这项安排')
            if row['record'] or row['week'] != store.week_start(day()):
                abort(409, '这项安排已完成制作或归档')
            if request.method == 'DELETE':
                connection.execute('DELETE FROM plan WHERE id=?', (item,))
            else:
                data = payload()
                slot = data.get('slot')
                if slot not in SLOTS:
                    abort(400, '请选择周末餐次')
                duplicate = connection.execute('SELECT id FROM plan WHERE week=? AND slot=? AND recipe=? AND id<>?',
                                               (row['week'], slot, row['recipe'], item)).fetchone()
                if duplicate:
                    abort(409, '这个餐次已经安排了这道菜')
                connection.execute('UPDATE plan SET slot=?,servings=? WHERE id=?', (slot, servings(data), item))
        return {'ok': True}

    @app.post('/api/plan/<int:item>/cook')
    @protected(admin=True)
    def cook(item):
        note = str(payload().get('note', '')).strip()[:1500]
        with db() as connection:
            connection.execute('BEGIN IMMEDIATE')
            row = connection.execute('SELECT * FROM plan WHERE id=?', (item,)).fetchone()
            if not row:
                abort(404, '没有找到这项安排')
            record = connection.execute('SELECT id FROM records WHERE item=?', (item,)).fetchone()
            if record:
                return {'id': record[0]}
            if row['week'] != store.week_start(day()):
                abort(409, '这项安排已归档')
            cursor = connection.execute('INSERT INTO records(item,recipe,cooked,note) VALUES (?,?,?,?)',
                                        (item, row['recipe'], stamp(), note))
            connection.execute('DELETE FROM daily WHERE day=?', (day().isoformat(),))
        return {'id': cursor.lastrowid}

    @app.put('/api/shopping')
    @protected(admin=True)
    def check_shopping():
        data = payload()
        week = current_week(data.get('week'))
        checked, key = data.get('checked'), data.get('key')
        if type(checked) is not bool or not isinstance(key, str):
            abort(400, '采购项无效')
        if not any(item['key'] == key for item in store.shopping(week, plan_for(week), store.recipe_map())):
            abort(404, '采购项已变化，请刷新')
        with db() as connection:
            if checked:
                connection.execute('INSERT OR IGNORE INTO checks VALUES (?,?)', (week, key))
            else:
                connection.execute('DELETE FROM checks WHERE week=? AND item=?', (week, key))
        return {'ok': True}

    def record_exists(record):
        if not db().execute('SELECT 1 FROM records WHERE id=?', (record,)).fetchone():
            abort(404, '没有找到这次制作')

    @app.get('/api/records')
    @protected()
    def memories():
        query = 'SELECT * FROM records'
        recipe = request.args.get('recipe')
        where, values = (' WHERE recipe=?', (recipe,)) if recipe else ('', ())
        recipes = store.recipe_map()
        results = []
        for row in db().execute(query + where + ' ORDER BY cooked DESC,id DESC', values):
            record = dict(row)
            record['detail'] = recipes[row['recipe']]
            record['photos'] = [dict(id=p[0], thumb=f'/api/photos/{p[0]}/thumb', full=f'/api/photos/{p[0]}/full')
                                for p in db().execute('SELECT id FROM photos WHERE record=? ORDER BY rowid', (row['id'],))]
            record['ratings'] = [dict(r) for r in db().execute(
                'SELECT members.name, ratings.stars FROM ratings JOIN members ON members.id=ratings.member WHERE record=?',
                (row['id'],))]
            results.append(record)
        return jsonify(results)

    @app.put('/api/records/<int:record>/rating')
    @protected()
    def rating(record):
        record_exists(record)
        stars = payload().get('stars')
        if type(stars) is not int or not 1 <= stars <= 5:
            abort(400, '评价需要 1 到 5 星')
        with db() as connection:
            connection.execute('INSERT OR REPLACE INTO ratings VALUES (?,?,?)', (record, session['member'], stars))
        return {'ok': True}

    @app.post('/api/records/<int:record>/photos')
    @protected(admin=True)
    def photo_upload(record):
        record_exists(record)
        photo = request.files.get('photo')
        if not photo:
            abort(400, '请选择一张照片')
        raw = photo.read(MAX_PHOTO + 1)
        if len(raw) > MAX_PHOTO:
            abort(413, '单张图片请控制在 20 MB 内')
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('error', Image.DecompressionBombWarning)
                with Image.open(BytesIO(raw), formats=PHOTO_FORMATS) as picture:
                    if picture.width * picture.height > 40_000_000:
                        abort(400, '照片尺寸太大，请缩小后上传')
                    image = ImageOps.exif_transpose(picture).convert('RGB')
                    image.info.clear()
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError, Image.DecompressionBombWarning):
            abort(400, '请上传可读取的 JPEG、PNG、WebP 或 HEIC 照片')
        photo_id = secrets.token_hex(16)
        original = originals / photo_id
        full, thumb = previews / (photo_id + '.jpg'), thumbs / (photo_id + '.jpg')
        try:
            original.write_bytes(raw)
            image.save(full, quality=92)
            image.thumbnail((720, 720))
            image.save(thumb, quality=84)
            with db() as connection:
                connection.execute('INSERT INTO photos VALUES (?,?)', (photo_id, record))
        except Exception:
            original.unlink(missing_ok=True)
            full.unlink(missing_ok=True)
            thumb.unlink(missing_ok=True)
            raise
        return {'id': photo_id}, 201

    @app.get('/api/photos/<photo>/<kind>')
    @protected()
    def display_photo(photo, kind):
        if kind not in ('thumb', 'full') or not db().execute('SELECT 1 FROM photos WHERE id=?', (photo,)).fetchone():
            abort(404)
        return send_from_directory(thumbs if kind == 'thumb' else previews, photo + '.jpg')

    @app.delete('/api/photos/<photo>')
    @protected(admin=True)
    def delete_photo(photo):
        with db() as connection:
            result = connection.execute('DELETE FROM photos WHERE id=?', (photo,))
        if result.rowcount:
            (originals / photo).unlink(missing_ok=True)
            for folder in (previews, thumbs):
                (folder / (photo + '.jpg')).unlink(missing_ok=True)
        return {'ok': True}

    @app.route('/api/settings', methods=['GET', 'PUT'])
    @protected(admin=True)
    def preferences():
        if request.method == 'PUT':
            data = payload()

            def clean(items):
                if not isinstance(items, list) or any(not isinstance(word, str) for word in items):
                    abort(400, '请使用文字标签')
                return list(dict.fromkeys(word.strip()[:40] for word in items[:80] if word.strip()))

            season_data = data.get('seasons', {})
            if not isinstance(season_data, dict):
                abort(400, '月份设置无效')
            values = {'excluded': clean(data.get('excluded', [])), 'preferences': clean(data.get('preferences', [])),
                      'seasons': {**store.DEFAULT_SEASONS, **{k: clean(v) for k, v in season_data.items()
                                                            if k in store.DEFAULT_SEASONS}}}
            with db() as connection:
                connection.executemany('INSERT OR REPLACE INTO settings VALUES (?,?)',
                                       ((k, json.dumps(v, ensure_ascii=False)) for k, v in values.items()))
                connection.execute('DELETE FROM daily WHERE day=?', (day().isoformat(),))
        return store.settings()

    return app
