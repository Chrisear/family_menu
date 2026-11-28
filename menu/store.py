import json
import sqlite3
from datetime import date, timedelta

from flask import current_app, g

from .catalog import PREVIOUS_RECIPE_CUISINES, PREVIOUS_RECIPE_NAMES, load_catalog

SCHEMA = '''
CREATE TABLE IF NOT EXISTS members (id INTEGER PRIMARY KEY, name TEXT NOT NULL, role TEXT NOT NULL, UNIQUE(name, role));
CREATE TABLE IF NOT EXISTS recipes (id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS wishes (
    week TEXT NOT NULL, recipe TEXT NOT NULL REFERENCES recipes(id),
    member INTEGER NOT NULL REFERENCES members(id), added TEXT NOT NULL, PRIMARY KEY(week, recipe, member));
CREATE TABLE IF NOT EXISTS plan (
    id INTEGER PRIMARY KEY, week TEXT NOT NULL, slot TEXT NOT NULL, recipe TEXT NOT NULL REFERENCES recipes(id),
    servings INTEGER NOT NULL, UNIQUE(week, slot, recipe));
CREATE TABLE IF NOT EXISTS records (
    id INTEGER PRIMARY KEY, item INTEGER UNIQUE REFERENCES plan(id), recipe TEXT NOT NULL REFERENCES recipes(id),
    cooked TEXT NOT NULL, note TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS photos (id TEXT PRIMARY KEY, record INTEGER NOT NULL REFERENCES records(id));
CREATE TABLE IF NOT EXISTS ratings (record INTEGER REFERENCES records(id), member INTEGER REFERENCES members(id),
    stars INTEGER NOT NULL, PRIMARY KEY(record, member));
CREATE TABLE IF NOT EXISTS checks (week TEXT, item TEXT, PRIMARY KEY(week, item));
CREATE TABLE IF NOT EXISTS daily (day TEXT PRIMARY KEY, variant INTEGER NOT NULL, result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS daily_seen (
    day TEXT NOT NULL, recipe TEXT NOT NULL REFERENCES recipes(id), PRIMARY KEY(day, recipe));
'''


def connect(root):
    connection = sqlite3.connect(root / 'menu.sqlite3', timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


def init(root, current_day=None):
    root.mkdir(parents=True, exist_ok=True)
    with connect(root) as connection:
        connection.execute('PRAGMA journal_mode = WAL')
        connection.executescript(SCHEMA)
        catalog = load_catalog()
        changed = connection.executemany('INSERT OR IGNORE INTO recipes VALUES (?,?)',
                                         ((r['id'], json.dumps(r, ensure_ascii=False)) for r in catalog)).rowcount
        for recipe in catalog:
            imported_id = f"mealdb-{recipe['provider_id']}" if recipe.get('provider_id') else recipe['id']
            if previous_name := PREVIOUS_RECIPE_NAMES.get(recipe['id']):
                connection.execute(
                    "UPDATE recipes SET payload=json_set(payload,'$.name',?) "
                    "WHERE id=? AND json_extract(payload,'$.name')=?",
                    (recipe['name'], recipe['id'], previous_name),
                )
            if recipe.get('cuisine'):
                previous_cuisine = PREVIOUS_RECIPE_CUISINES.get(recipe['id'])
                changed += connection.execute(
                    "UPDATE recipes SET payload=json_set(payload,'$.cuisine',?) "
                    "WHERE id IN (?,?) AND (json_extract(payload,'$.cuisine') IS NULL "
                    "OR json_extract(payload,'$.cuisine')=?)",
                    (recipe['cuisine'], recipe['id'], imported_id, previous_cuisine),
                ).rowcount
            if recipe.get('reference'):
                reference = json.dumps(recipe['reference'], ensure_ascii=False)
                connection.execute(
                    "UPDATE recipes SET payload=json_set(payload,'$.reference',json(?)) "
                    "WHERE id IN (?,?) AND json_extract(payload,'$.reference') IS NOT json(?) "
                    "AND (id=? OR json_extract(payload,'$.reference.image') IS NULL "
                    "OR json_extract(payload,'$.reference.image')=?)",
                    (reference, recipe['id'], imported_id, reference, recipe['id'], recipe['reference']['image']),
                )
        if connection.execute('PRAGMA user_version').fetchone()[0] < 2:
            connection.execute("""
                INSERT OR IGNORE INTO daily_seen(day, recipe)
                SELECT d.day, r.id FROM daily d, json_each(d.result) item
                JOIN recipes r ON r.id = json_extract(item.value, '$.id')
            """)
            connection.execute("""
                DELETE FROM daily WHERE json_extract(result, '$[0].course') IS NULL
            """)
            connection.execute('PRAGMA user_version = 2')
        if changed and current_day:
            connection.execute('DELETE FROM daily WHERE day=?', (current_day,))
    connection.close()


def db():
    if 'db' not in g:
        g.db = connect(current_app.config['ROOT'])
    return g.db


def close(_error=None):
    connection = g.pop('db', None)
    if connection is not None:
        connection.close()


def week_start(day):
    return (day - timedelta(days=day.weekday())).isoformat()


def recipe_map():
    return {row['id']: json.loads(row['payload']) for row in db().execute('SELECT * FROM recipes')}


def details(recipes):
    for row in db().execute('SELECT recipe, count(*) AS total, max(id) AS latest FROM records GROUP BY recipe'):
        recipe = recipes[row['recipe']]
        recipe['made'] = row['total']
        photo = db().execute('SELECT id FROM photos WHERE record IN (SELECT id FROM records WHERE recipe=?) '
                             'ORDER BY rowid DESC LIMIT 1', (row['recipe'],)).fetchone()
        if photo:
            recipe['made_photo'] = f'/api/photos/{photo[0]}/thumb'
    return recipes


DEFAULT_SEASONS = {
    '1': ['萝卜', '大白菜', '冬笋'], '2': ['青菜', '冬笋', '荠菜'], '3': ['荠菜', '春笋', '蚕豆'],
    '4': ['春笋', '蚕豆', '莴笋'], '5': ['蚕豆', '豌豆', '黄瓜'], '6': ['黄瓜', '番茄', '茄子'],
    '7': ['番茄', '茄子', '丝瓜'], '8': ['丝瓜', '莲藕', '冬瓜'], '9': ['莲藕', '芋头', '毛豆'],
    '10': ['莲藕', '芋头', '大闸蟹'], '11': ['莲藕', '萝卜', '青菜', '芋头'], '12': ['萝卜', '青菜', '冬笋'],
}


def settings():
    values = {'excluded': [], 'preferences': [], 'seasons': DEFAULT_SEASONS}
    values.update({k: json.loads(v) for k, v in db().execute('SELECT key, value FROM settings')})
    return values


def shopping(week, plan, recipes):
    checked = {row[0] for row in db().execute('SELECT item FROM checks WHERE week=?', (week,))}
    items = {}
    for entry in plan:
        recipe = recipes[entry['recipe']]
        for index, ingredient in enumerate(recipe['ingredients']):
            name, amount, unit = (ingredient.get(k) for k in ('name', 'amount', 'unit'))
            key = json.dumps([name, unit] if amount is not None else [name, entry['id'], index], ensure_ascii=False)
            item = items.setdefault(key, dict(key=key, name=name, amount=0 if amount is not None else None,
                                             unit=unit, checked=key in checked, recipes=[]))
            if amount is not None:
                item['amount'] += amount * entry['servings'] / recipe['servings']
            if recipe['name'] not in item['recipes']:
                item['recipes'].append(recipe['name'])
    return list(items.values())


def parse_week(value):
    try:
        day = date.fromisoformat(value)
        if day.weekday() == 0:
            return day.isoformat()
    except (ValueError, TypeError):
        pass
    return None
