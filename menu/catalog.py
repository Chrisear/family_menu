import json
from pathlib import Path

CUISINE_ALIASES = {
    '湘菜': ('湖南菜', '湖南家常菜'),
    '江西菜': ('赣菜', '贛菜'),
    '山东菜': ('鲁菜', '魯菜'),
    '四川菜': ('川菜', '四川家常菜'),
    '广东菜': ('粤菜', '粵菜', '广式菜'),
    '无锡菜': ('锡帮菜', '锡菜', '無錫菜'),
    '浙江菜': ('浙菜', '杭帮菜', '杭州菜'),
    '淮扬菜': ('淮揚菜', '扬州菜', '淮安菜'),
    '东北菜': ('東北菜', '东北家常菜'),
    '陕西菜': ('陕菜', '陕西家常菜', '关中菜'),
    '闽菜': ('福建菜', '閩菜'),
    '新疆菜': ('新疆家常菜', '新疆风味'),
    '湖北菜': ('鄂菜', '湖北风味'),
    '北京菜': ('京菜', '京式', '北京风味'),
}
CUISINE_STYLES = {
    '中式家常': ('家常菜', '中式家常菜'),
    '日韩风味': ('日韩家常',),
    '东南亚风味': ('东南亚菜',),
    '南亚风味': ('南亚菜',),
    '欧美风味': ('欧美菜', '西式家常'),
    '中东与非洲风味': ('中东菜', '非洲菜'),
    '其他家常': (),
}
CUISINE_ALIASES.update(CUISINE_STYLES)

EXISTING_CUISINES = {
    'hunan-red-pork': '湘菜',
    'mapo': '四川菜',
    'kung-pao': '四川菜',
    'sichuan-beef': '四川菜',
    'sichuan-long-beans': '四川菜',
    'sichuan-eggplant': '四川菜',
    'twice-cooked-pork': '四川菜',
    'sweet-pork': '广东菜',
}
PREVIOUS_RECIPE_CUISINES = {
    'sweet-sour-ribs': '无锡菜',
    'shellfish-clam-clear': '闽菜',
    'shellfish-abalone-shiitake': '广东菜',
}

CARD_PREVIEW_SCALE = {
    'sweet-pork': 1.35,
    'tomato-egg': 1.25,
    'greens': 1.25,
}

PREVIOUS_RECIPE_NAMES = {
    'restaurant-dongbei-laobian-dumplings': '沈阳老边煸馅饺子',
}

CATALOG_FILES = (
    'catalog.json',
    'catalog-family.json',
    'catalog-regional.json',
    'catalog-regional-more.json',
    'catalog-regional-east.json',
    'catalog-regional-inland.json',
    'catalog-cookbook-early.json',
    'catalog-cookbook-late.json',
    'catalog-jiangxi.json',
    'catalog-restaurant-inland.json',
    'catalog-restaurant-poultry.json',
    'catalog-restaurant-extra-east.json',
    'catalog-restaurant-local.json',
    'catalog-fish-prawns.json',
    'catalog-shellfish.json',
    'catalog-bream-fish.json',
    'catalog-carp-fish.json',
    'catalog-shrimp-species.json',
)


def canonical_cuisine(name):
    return next((cuisine for cuisine, aliases in CUISINE_ALIASES.items() if name in (cuisine, *aliases)), None)


def load_catalog():
    directory = Path(__file__).parent
    styles = json.loads((directory / 'cuisine-styles.json').read_text(encoding='utf-8'))
    recipes = []
    for name in CATALOG_FILES:
        recipes.extend(json.loads((directory / name).read_text(encoding='utf-8')))
    for recipe in recipes:
        recipe_id = recipe['id']
        cuisine = EXISTING_CUISINES.get(recipe_id, recipe.get('cuisine'))
        if recipe_id in PREVIOUS_RECIPE_CUISINES:
            cuisine = '中式家常'
        recipe['cuisine'] = canonical_cuisine(cuisine) or styles.get(recipe_id, '其他家常')
        if recipe['id'] in CARD_PREVIEW_SCALE:
            recipe['reference']['preview_scale'] = CARD_PREVIEW_SCALE[recipe['id']]
    return recipes


def has_display_photo(recipe):
    return bool((recipe.get('reference') or {}).get('image') or recipe.get('made_photo'))
