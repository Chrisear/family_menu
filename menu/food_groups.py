import re


FOOD_CATEGORIES = {
    'seafood': '水产',
    'vegetables': '蔬菜',
    'meat': '肉类',
    'eggs': '蛋类',
    'soy': '豆制品',
    'staples': '主食',
    'soup': '汤羹',
}

MAIN_GROUPS = {
    'eggs': re.compile(r'鸡蛋|鸭蛋|鹅蛋|鹌鹑蛋|皮蛋|咸蛋|\beggs?\b', re.I),
    'soy': re.compile(r'豆腐|豆干|豆皮|腐竹|百叶|千张|豆浆|豆花|天贝|\b(?:tofu|tempeh)\b', re.I),
    'staples': re.compile(
        r'面条|宽面|乌冬|凉皮|拉皮|米粉|面粉|麦粉|荞麦粉|拉面|面皮|米饭|馒头|玉米面|米线|河粉|面筋|'
        r'春卷皮|大米|糯米|小米|年糕|黄米面|巴斯马蒂米|扁米|藜麦|通心粉|意面|云吞面|薄饼|法棍|米纸|吐司|面包|'
        r'\b(?:rice|noodles?|pasta|flour|bread|tortilla)\b', re.I),
    'vegetables': re.compile(
        r'蔬菜|白菜|娃娃菜|卷心菜|青菜|甘蓝|菜花|花菜|冬瓜|南瓜|黄瓜|丝瓜|莲藕|藕|番茄|土豆|马铃薯|茄子|'
        r'萝卜|山药|芋|菇|菌|木耳|青椒|彩椒|辣椒|豆芽|豇豆|荷兰豆|蚕豆|毛豆|豌豆|四季豆|西兰花|菠菜|'
        r'芹菜|笋|芥兰|油菜|红薯|韭菜|洋葱|生菜|芸豆|鹰嘴豆|扁豆|马兰头|野菜|甜菜根|木薯|秋葵|葡萄叶|'
        r'黑豆|白豆|黑绿豆|西葫芦|\b(?:cabbage|eggplant|aubergine|potatoes?|tomatoes?|spinach|broccoli|'
        r'cauliflower|peas|carrots?|squash|courgettes?|zucchini|mushrooms?|beans?|lentils?)\b', re.I),
}

FOOD_TYPES = {
    'meat': {
        'chicken': ('鸡', r'(?<!火)鸡(?!枞|腿菇|骨草)|\bchicken\b'),
        'duck': ('鸭', r'鸭|\bduck\b'),
        'goose': ('鹅', r'鹅|\bgoose\b'),
        'pork': ('猪肉', r'猪|(?<![牛羊])排骨|五花肉|肉馅|火腿|腊肉|腊味|香肠|\b(?:pork|ham|bacon|sausage)\b'),
        'beef': ('牛肉', r'牛(?!蛙|奶|乳|油|蒡)|\b(?:beef|veal|oxtail)\b'),
        'lamb': ('羊肉', r'羊(?!奶|乳|油|肚菌)|\b(?:lamb|mutton|goat)\b'),
        'other': ('其他肉类', r'牛蛙|火鸡|兔肉|鸽子|鹌鹑肉|\b(?:turkey|rabbit|frog)\b'),
    },
    'seafood': {
        'fish': ('鱼', r'(?<![鲍鱿墨章])鱼|鳝|鳗|团头鲂|\b(?:fish|salmon|cod|trout|tuna|eel|carp|mackerel|halibut|bass|bream)\b'),
        'shrimp': ('虾', r'虾|\b(?:prawns?|shrimps?)\b'),
        'crab': ('蟹', r'蟹|\bcrabs?\b'),
        'oyster': ('生蚝', r'蚝|海蛎|牡蛎|蚵仔|\boysters?\b'),
        'clam': ('花甲／蛤蜊', r'花甲|花蛤|蛤蜊|文蛤|白蛤|蛤仔|\bclams?\b'),
        'scallop': ('扇贝', r'扇贝|鲜贝|带子|瑶柱|干贝|\bscallops?\b'),
        'abalone': ('鲍鱼', r'鲍鱼|\babalone\b'),
        'other-shellfish': ('蛏子／贻贝等', r'蛏|贻贝|青口|淡菜|海螺|\b(?:mussels?|whelks?)\b'),
        'squid': ('鱿鱼／墨鱼等', r'章鱼|墨鱼|鱿鱼|八爪鱼|\b(?:squid|octopus|cuttlefish)\b'),
        'other': ('其他水产', r'海参|海蜇|裙带菜|\b(?:sea cucumber|jellyfish)\b'),
    },
}

TYPE_MATCHERS = {
    category: {kind: re.compile(pattern, re.I) for kind, (_, pattern) in types.items()}
    for category, types in FOOD_TYPES.items()
}
SEASONINGS_AND_EGGS = re.compile(
    r'鱼香|鱼露|木鱼花|墨鱼汁|虾米|虾皮|虾酱|虾籽|蟹味菇|蚝油|鸡精|鸡汁|(?:鸡|鸭|鹅)蛋|'
    r'\b(?:fish sauce|shrimp paste|oyster sauce|(?:chicken|duck|goose) eggs?)\b',
    re.I,
)

SECONDARY_GROUPS = {
    'tomato-egg': ('eggs',),
    'tofu-vegetable': ('vegetables',),
    'dumplings': ('meat', 'staples'),
    'lotus-soup': ('meat',),
    'radish': ('meat',),
    'wonton': ('staples',),
    'beef-lo-mein': ('staples',),
    'shrimp-chow-fun': ('staples',),
    'chicken-congee': ('staples',),
    'chicken-fried-rice': ('staples',),
    'shrimp-snow-peas': ('vegetables',),
    'vietnamese-pork-noodles': ('staples',),
    'beef-broccoli': ('vegetables',),
    'katsudon': ('staples', 'eggs'),
    'beef-pho': ('staples',),
    'vietnamese-veggie-hotpot': ('vegetables',),
    'thai-shrimp-fried-rice': ('staples',),
    'eggplant-omelette': ('eggs',),
    'chilli-prawn-pasta': ('staples',),
    'bolognese': ('staples',),
    'pumpkin-linguine': ('staples',),
    'cantonese-claypot-rice': ('meat',),
    'wuxi-stuffed-gluten': ('meat',),
    'saozi-noodles': ('meat',),
    'shacha-noodles': ('seafood',),
    'lamb-pilaf': ('staples',),
}

def food_types(recipe, category):
    primary = SEASONINGS_AND_EGGS.sub(' ', recipe.get('main', ''))
    return {
        kind for kind, pattern in TYPE_MATCHERS.get(category, {}).items()
        if pattern.search(primary)
    }


def primary_food_groups(recipe):
    main = recipe.get('main', '')
    return ({group for group, pattern in MAIN_GROUPS.items() if pattern.search(main)}
            | {category for category in FOOD_TYPES if food_types(recipe, category)})


def search_food_groups(recipe):
    groups = primary_food_groups(recipe)
    if 'staples' in food_groups(recipe):
        groups.add('staples')
    if recipe['name'].endswith(('汤', '羹')) and '蒸' not in recipe['method']:
        groups.add('soup')
    return groups


def food_groups(recipe):
    if 'food_groups' in recipe:
        return set(recipe['food_groups'])
    groups = primary_food_groups(recipe)
    groups.update(SECONDARY_GROUPS.get(recipe['id'], ()))
    name = recipe.get('name', '')
    method = recipe.get('method', '')
    if '煮汤' in method or re.search(r'汤$|羹$|汤面$|汤粉$|\b(?:soup|broth)\b', name, re.I):
        groups.add('soup')
    return groups
