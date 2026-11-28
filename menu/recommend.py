import hashlib
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import timedelta
from itertools import combinations

from .catalog import has_display_photo
from .food_groups import food_groups, food_types
from .store import db, settings


COURSE_COUNTS = {'vegetable': 2, 'protein': 2, 'soup': 1}
MEAL_ORDER = (
    ('soup', None), ('vegetable', None), ('vegetable', None), ('protein', True), ('protein', False),
)
ANIMAL_GROUPS = {'meat', 'seafood'}
PLANT_OR_EGG_GROUPS = {'eggs', 'soy'}
PRIMARY_ALIASES = {
    '西红柿': '番茄', '马铃薯': '土豆', '菜花': '花菜',
    '包菜': '卷心菜', '圆白菜': '卷心菜', '白萝卜': '萝卜',
    '上海青': '青菜', '小白菜': '青菜', '乌鳢': '黑鱼',
}


@dataclass(frozen=True)
class Candidate:
    recipe: dict
    roles: set
    main: str
    animal: bool
    score: float
    reasons: list


def meal_roles(recipe, groups):
    if 'staples' in groups:
        return set()
    if ('soup' in groups and recipe['name'].endswith(('汤', '羹'))
            and '蒸' not in recipe['method']):
        return {'soup'}
    roles = set()
    if groups & (ANIMAL_GROUPS | PLANT_OR_EGG_GROUPS):
        roles.add('protein')
    if 'vegetables' in groups and not groups & ANIMAL_GROUPS:
        roles.add('vegetable')
    return roles


def main_ingredient(recipe):
    primary = {'main': recipe['main']}
    for category in ('meat', 'seafood'):
        types = food_types(primary, category) - {'fish', 'other'}
        if types:
            return category + ':' + '+'.join(sorted(types))
    name = recipe['main'].strip().casefold()
    return PRIMARY_ALIASES.get(name, name)


def can_fill_courses(candidates, requirements, used_mains):
    requested = [course for course, quantity in requirements.items() if quantity]
    if not requested:
        return True
    roles_by_main = defaultdict(set)
    for candidate in candidates:
        if candidate.main not in used_mains:
            roles_by_main[candidate.main].update(candidate.roles)

    # An ingredient that fits several courses can be allocated to only one.
    for size in range(1, len(requested) + 1):
        for courses in combinations(requested, size):
            eligible = sum(not roles.isdisjoint(courses) for roles in roles_by_main.values())
            if eligible < sum(requirements[course] for course in courses):
                return False
    return True


def recommend(day, variant, recipes):
    config = settings()
    seasonal = set(config['seasons'].get(str(day.month), []))
    excluded = [word.casefold() for word in config['excluded']]
    recent = db().execute('SELECT recipe, cooked FROM records WHERE cooked>=?',
                          ((day - timedelta(days=28)).isoformat(),)).fetchall()
    lately = {row['recipe'] for row in recent if row['cooked'][:10] >= (day - timedelta(days=6)).isoformat()}
    last_two_weeks = {row['recipe'] for row in recent if row['cooked'][:10] >= (day - timedelta(days=13)).isoformat()}
    recent_main = {main_ingredient(recipes[row['recipe']]) for row in recent
                   if row['cooked'][:10] >= (day - timedelta(days=2)).isoformat()}
    tried_methods = {recipes[row['recipe']]['method'] for row in recent}
    shown = Counter()
    shown_cuisines = Counter()
    for row in db().execute('SELECT recipe FROM daily_seen WHERE day>=? AND day<?',
                            ((day - timedelta(days=3)).isoformat(), day.isoformat())):
        shown[row['recipe']] += 1
        cuisine = recipes[row['recipe']].get('cuisine')
        if cuisine:
            shown_cuisines[cuisine] += 1
    start_week = day - timedelta(days=day.weekday())
    weekly_ids = {row['recipe'] for row in db().execute(
        'SELECT recipe FROM daily_seen WHERE day>=? AND day<?',
        (start_week.isoformat(), (start_week + timedelta(days=7)).isoformat()),
    )}
    weekly_mains = {main_ingredient(recipes[recipe_id]) for recipe_id in weekly_ids}
    weekly_methods = Counter(recipes[recipe_id]['method'] for recipe_id in weekly_ids)
    weekly_names = {recipes[recipe_id]['name'] for recipe_id in weekly_ids}
    per_member = defaultdict(Counter)
    regional_signals = defaultdict(Counter)
    start = (day - timedelta(days=28)).isoformat()
    for row in db().execute('SELECT member, recipe FROM wishes WHERE added>=?', (start,)):
        recipe = recipes[row['recipe']]
        per_member[row['member']].update(recipe['tastes'])
        if recipe.get('cuisine'):
            regional_signals[row['member']][recipe['cuisine']] += 1
    for row in db().execute('SELECT member, recipe, stars FROM ratings JOIN records ON records.id=ratings.record '
                            'WHERE cooked>=?', (start,)):
        recipe = recipes[row['recipe']]
        rating = (row['stars'] - 3) / 2
        for taste in recipe['tastes']:
            per_member[row['member']][taste] += rating
        if recipe.get('cuisine') and rating:
            regional_signals[row['member']][recipe['cuisine']] += rating
    preferences = Counter(config['preferences'])
    for counts in per_member.values():
        scale = max(1, sum(abs(value) for value in counts.values()))
        for taste, score in counts.items():
            preferences[taste] += score / scale / len(per_member)
    regional_preferences = Counter()
    for counts in regional_signals.values():
        # Start from a neutral prior so a single choice only shifts the mix a little.
        scale = 4 + sum(abs(value) for value in counts.values())
        for cuisine, score in counts.items():
            regional_preferences[cuisine] += score / scale / len(regional_signals)

    candidates = []
    for recipe in recipes.values():
        ingredients = {item['name'] for item in recipe['ingredients']}
        if not recipe['complete'] or not has_display_photo(recipe) or recipe['name'] in weekly_names or recipe['id'] in lately or any(
                word in part.casefold() for word in excluded for part in ingredients):
            continue
        groups = food_groups(recipe)
        roles = meal_roles(recipe, groups)
        if not roles:
            continue
        main = main_ingredient(recipe)
        if main in weekly_mains:
            continue
        matched = sorted(ingredients & seasonal)
        taste = max((preferences[tag] for tag in recipe['tastes']), default=0)
        new_method = recipe['method'] not in tried_methods
        familiar_main = main in recent_main
        diversity = 0 if familiar_main else 25
        cuisine = recipe.get('cuisine')
        regional_preference = regional_preferences[cuisine] if cuisine else 0
        score = 30 * bool(matched) + 25 * min(1, taste) + diversity + 20 * new_method
        score -= 18 * shown[recipe['id']]
        score += 52 * regional_preference
        if cuisine:
            score -= min(16, 4 * shown_cuisines[cuisine])
        if recipe['id'] in last_two_weeks:
            score -= 25
        if '炸' in recipe['method']:
            score -= 13
        jitter = int(hashlib.sha256(f"{day}/{variant}/{recipe['id']}".encode()).hexdigest()[:8], 16) / 2**32
        reasons = []
        if matched:
            reasons.append('无锡时令 · ' + '、'.join(matched))
        if taste > 0:
            reasons.append('符合家里的口味')
        if regional_preference >= 0.25:
            reasons.append('家里近期偏爱' + cuisine)
        if not familiar_main:
            reasons.append('换换主食材' if recent else '家常餐桌搭配')
        if new_method:
            reasons.append(('近期少做' if recent else '试试') + recipe['method'])
        candidates.append(Candidate(recipe, roles, main, bool(groups & ANIMAL_GROUPS),
                                    score + jitter * (18 if variant else 6), reasons))

    chosen = []
    mains = set()
    methods = Counter()
    tastes = Counter()
    cuisines = Counter()
    future = Counter({course: quantity * (6 - day.weekday()) for course, quantity in COURSE_COUNTS.items()})
    # Pick the soup before other dishes compete for its main ingredient.
    for index, (course, prefer_animal) in enumerate(MEAL_ORDER):
        def rank(candidate):
            recipe = candidate.recipe
            cuisine = recipe.get('cuisine')
            diversity_penalty = (18 * methods[recipe['method']] + 3 * weekly_methods[recipe['method']]
                                 + 8 * sum(tastes[tag] for tag in recipe['tastes']))
            if cuisine:
                diversity_penalty += 18 * cuisines[cuisine]
            has_room = not cuisine or cuisines[cuisine] < 2
            adds_variety = len(cuisines) >= 3 or bool(cuisine and cuisine not in cuisines)
            fits_role = candidate.animal == prefer_animal if course == 'protein' else candidate.roles == {course}
            return fits_role, has_room, adds_variety, candidate.score - diversity_penalty

        available = sorted(
            (candidate for candidate in candidates if course in candidate.roles and candidate.main not in mains),
            key=rank, reverse=True,
        )
        if not available:
            continue
        remaining = Counter(upcoming for upcoming, _ in MEAL_ORDER[index + 1:])
        winner = next((candidate for candidate in available
                       if can_fill_courses(candidates, remaining + future, mains | {candidate.main})), None)
        if winner is None:
            winner = next((candidate for candidate in available
                           if can_fill_courses(candidates, remaining, mains | {candidate.main})), available[0])
        candidates.remove(winner)
        recipe = winner.recipe
        mains.add(winner.main)
        methods[recipe['method']] += 1
        tastes.update(recipe['tastes'])
        if recipe.get('cuisine'):
            cuisines[recipe['cuisine']] += 1
        chosen.append({'id': recipe['id'], 'course': course,
                       'reasons': winner.reasons or ['给本周菜单多一个选择']})
    chosen.sort(key=lambda item: item['course'] == 'soup')
    return chosen, can_fill_courses(candidates, future, mains)
