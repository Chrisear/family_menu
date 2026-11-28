import json
import os
import re
from functools import lru_cache
from time import monotonic
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .catalog import load_catalog


class Unavailable(Exception):
    pass


NAMES = {
    '宫保鸡丁': 'Kung Pao Chicken', '麻婆豆腐': 'Ma Po Tofu', '豆腐': 'tofu',
    '西兰花': 'broccoli', '番茄炒蛋': 'Chinese Tomato Egg Stir Fry',
    '鸡肉': 'chicken', '鸡': 'chicken', '牛肉': 'beef', '炒饭': 'fried rice',
    '鱼': 'fish', '虾': 'shrimp', '猪肉': 'pork', '排骨': 'ribs', '黄瓜': 'cucumber',
    '茄子': 'eggplant', '白菜': 'cabbage', '汤': 'soup', '面': 'noodles', '馄饨': 'Wontons',
    '饺子': 'dumplings', '鸡蛋': 'egg', '咖喱': 'curry', '土豆': 'potato',
    '排骨汤': 'rib soup', '酸辣汤': 'Hot and Sour Soup', '糖醋里脊': 'Sweet and Sour Pork',
    '咕咾肉': 'Sweet and Sour Pork', '蛋花汤': 'Egg Drop Soup', '鸡肉粥': 'Chicken Congee',
    '虾仁炒荷兰豆': 'Shrimp With Snow Peas', '西兰花炒牛肉': 'Beef and Broccoli Stir-Fry',
    '油淋茄子': 'Sichuan Eggplant', '芝麻拌黄瓜': 'Sesame Cucumber Salad',
    '虾米白菜': 'Napa Cabbage with Dried Shrimp', '凉拌豆腐': 'Silken Tofu with Sesame Soy Sauce',
}
CURATED = {'52945': 'kung-pao', '52947': 'mapo', '52948': 'wonton', '52949': 'sweet-pork',
           '52955': 'egg-drop', '53372': 'tomato-egg', '53378': 'cucumber'}


@lru_cache(maxsize=1)
def curated_recipes():
    catalog = load_catalog()
    legacy_ids = {recipe_id: provider_id for provider_id, recipe_id in CURATED.items()}
    return {provider_id: recipe for recipe in catalog
            if (provider_id := recipe.get('provider_id') or legacy_ids.get(recipe['id']))}


@lru_cache(maxsize=96)
def read(endpoint, params, _cache_bucket):
    key = os.environ.get('MEALDB_API_KEY', '1')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', key):
        raise Unavailable()
    address = 'https://www.themealdb.com/api/json/v1/' + key + '/' + endpoint + '.php?' + urlencode(params)
    request = Request(address, headers={'User-Agent': 'FamilyMenu/1.0 (personal recipe discovery)'})
    try:
        with urlopen(request, timeout=7) as response:
            data = json.loads(response.read(1_500_000))
            return data.get('meals') or []
    except (OSError, ValueError, AttributeError) as error:
        raise Unavailable() from error


def fetch(endpoint, **params):
    return read(endpoint, tuple(params.items()), int(monotonic() // 900))


def normalize(meal):
    title, meal_id = meal['strMeal'], meal['idMeal']
    curated = curated_recipes().get(meal_id, {})
    ingredients = []
    for index in range(1, 21):
        name = (meal.get(f'strIngredient{index}') or '').strip()
        measure = (meal.get(f'strMeasure{index}') or '').strip()
        if name:
            ingredients.append(dict(name=name, unit=measure or '按原菜谱', amount=None))
    chinese = next((word for word, english in NAMES.items() if english.casefold() == title.casefold()), None)
    return dict(id='mealdb-' + meal_id, name=curated.get('name') or chinese or title, aliases=[title],
                main=ingredients[0]['name'] if ingredients else '', method='参见原菜谱', tastes=[],
                ingredients=ingredients, servings=1, minutes=None, difficulty=None,
                complete=False, steps=[], external=True,
                source='https://www.themealdb.com/meal/' + meal_id, source_name='TheMealDB',
                reference=curated.get('reference'), cuisine=curated.get('cuisine'))


def search(query):
    english = NAMES.get(query, query)
    if english == query:
        english = next((recipe['provider_title'] for recipe in curated_recipes().values()
                        if recipe.get('provider_title') and query in (recipe['name'], *recipe['aliases'])), query)
    meals = fetch('search', s=english)
    if not meals and re.fullmatch(r'[A-Za-z][A-Za-z ]{1,35}', english):
        meals = fetch('filter', i=english.replace(' ', '_'))
    return [normalize(meal) for meal in meals[:24]]


def lookup(recipe_id):
    if not isinstance(recipe_id, str) or not re.fullmatch(r'mealdb-[0-9]{1,10}', recipe_id):
        return None
    meals = fetch('lookup', i=recipe_id.removeprefix('mealdb-'))
    return normalize(meals[0]) if meals else None
