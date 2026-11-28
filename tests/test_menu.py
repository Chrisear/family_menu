import io
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image
from pillow_heif import from_pillow

from menu.app import create_app
from menu.catalog import load_catalog
from menu.recommend import main_ingredient


class FamilyMenuTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.now = datetime(2026, 12, 27, 15, 59, tzinfo=timezone.utc)
        self.config = dict(ROOT=Path(self.temp.name), TESTING=True,
                           NOW=lambda: self.now, ADMIN_PASSWORD='local-test-admin',
                           FAMILY_CODE='local-test-family')
        self.app = create_app(self.config)
        self.admin = self.app.test_client()
        self.admin.post('/api/login', json={'role': 'admin', 'code': 'local-test-admin'})
        self.member = self.app.test_client()
        self.member.post('/api/login', json={'role': 'member', 'code': 'local-test-family', 'name': '妈妈'})
        self.recipe = self.admin.get('/api/recipes?q=番茄').json[0]['id']

    def test_login_accepts_pasted_whitespace_and_distinguishes_role(self):
        client = self.app.test_client()
        response = client.post('/api/login', json={'role': 'admin', 'code': ' local-test-admin\r\n'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json['user']['role'], 'admin')
        response = client.post('/api/login', json={'role': 'admin', 'code': 'local-test-family'})
        self.assertEqual(response.status_code, 401)

    def test_search_skips_source_only_recipes_but_keeps_existing_wishes(self):
        recipe_id = 'jiangxi-lianhua-blood-duck'
        week = self.member.get('/api/week').json['week']
        self.assertEqual(self.member.put('/api/wishes/' + recipe_id, json={'week': week}).status_code, 200)
        self.assertEqual(self.member.get('/api/recipes', query_string={'q':'莲花血鸭'}).json, [])
        self.assertEqual(self.member.get('/api/week').json['wishes'][0]['recipe']['id'], recipe_id)

    def test_fish_and_shrimp_filters_match_primary_ingredients(self):
        def finds(recipe_id, **query):
            return recipe_id in {r['id'] for r in self.member.get('/api/recipes', query_string=query).json}

        self.assertTrue(finds('fishery-huaiyang-steamed-shad', category='seafood:fish'))
        self.assertFalse(finds('fishery-huaiyang-steamed-shad', category='meat:pork'))
        self.assertFalse(finds('shellfish-abalone-chicken-soup', category='meat:chicken'))
        self.assertTrue(finds('shellfish-abalone-chicken-soup', category='seafood:abalone'))
        self.assertTrue(finds('fishery-wuxi-stir-fried-river-shrimp', category='seafood:shrimp', q='河虾'))
        self.assertTrue(finds('fishery-white-boiled-shrimp', category='seafood:shrimp', q='基围虾'))
        self.assertTrue(finds('shrimp-rosenbergii-wasabi', category='seafood:shrimp', q='罗氏虾'))
        self.assertTrue(finds('shrimp-rosenbergii-wasabi', category='seafood:shrimp', q='罗氏沼虾'))
        self.assertTrue(finds('river-steamed-wuchang', category='seafood:fish', q='鳊鱼'))
        self.assertTrue(finds('freshwater-crucian-vinegar-stew', category='seafood:fish', q='鲫鱼'))
        self.assertTrue(finds('zhejiang-qingtian-rice-fish', category='seafood:fish', q='鲤鱼'))
        self.assertTrue(finds('river-home-braised-chunks', category='seafood:fish', q='红烧鱼块'))
        self.assertTrue(finds('river-steamed-wuchang', category='seafood:fish', q='清蒸鱼'))
        self.assertTrue(finds('sweet-sour-ribs', cuisine='中式家常'))
        self.assertFalse(finds('sweet-sour-ribs', cuisine='无锡菜'))

    def test_refresh_replaces_previous_batch_when_enough_recipes_are_available(self):
        first = {recipe['id'] for recipe in self.admin.get('/api/today').json['recipes']}
        shared = {recipe['id'] for recipe in self.member.get('/api/today').json['recipes']}
        self.assertEqual(first, shared)
        changed = {recipe['id'] for recipe in self.admin.post('/api/today').json['recipes']}
        self.assertEqual(len(changed), 5)
        self.assertFalse(first & changed)

    def test_four_dishes_and_soup_do_not_repeat_during_a_week(self):
        self.now -= timedelta(days=6)
        shown = set()
        mains = set()
        for offset in range(7):
            with self.subTest(day=offset):
                menu = self.admin.get('/api/today').json['recipes']
                self.assertCountEqual([recipe['course'] for recipe in menu],
                                      ['vegetable', 'vegetable', 'protein', 'protein', 'soup'])
                ids = {recipe['id'] for recipe in menu}
                self.assertEqual(len(ids), 5)
                self.assertFalse(ids & shown)
                shown.update(ids)
                mains.update(main_ingredient(recipe) for recipe in menu)
                if offset == 0:
                    switched = self.admin.post('/api/today').json['recipes']
                    self.assertEqual(len(switched), 5)
                    ids = {recipe['id'] for recipe in switched}
                    self.assertFalse(ids & shown)
                    shown.update(ids)
                    mains.update(main_ingredient(recipe) for recipe in switched)
                self.now += timedelta(days=1)
        self.assertEqual(len(shown), 40)
        self.assertEqual(len(mains), 40)

    def test_opening_a_legacy_database_renames_the_dish_without_losing_wishes(self):
        recipe_id = 'restaurant-dongbei-laobian-dumplings'
        week = self.member.get('/api/week').json['week']
        self.member.put('/api/wishes/' + recipe_id, json={'week': week})
        with sqlite3.connect(self.config['ROOT'] / 'menu.sqlite3') as connection:
            connection.execute("UPDATE recipes SET payload=json_set(payload,'$.name',?) WHERE id=?",
                               ('沈阳老边煸馅饺子', recipe_id))
        client = create_app(self.config).test_client()
        client.post('/api/login', json={'role': 'admin', 'code': 'local-test-admin'})
        recipe = client.get('/api/week').json['wishes'][0]['recipe']
        self.assertEqual(recipe['name'], '沈阳煸馅饺子')
        self.assertEqual(recipe['id'], recipe_id)
        self.assertIn('老边饺子馆', recipe['menu_source']['name'])
        self.assertEqual(client.get('/api/week').json['wishes'][0]['recipe']['id'], recipe_id)

    def test_legacy_recommendation_is_rebuilt_but_its_seen_dish_stays_excluded(self):
        day = self.admin.get('/api/session').json['day']
        with sqlite3.connect(self.config['ROOT'] / 'menu.sqlite3') as connection:
            connection.execute('PRAGMA user_version = 1')
            connection.execute('INSERT INTO daily VALUES (?, ?, ?)',
                               (day, 0, json.dumps([{'id': self.recipe, 'reasons': []}])))
        client = create_app(self.config).test_client()
        client.post('/api/login', json={'role': 'admin', 'code': 'local-test-admin'})
        menu = client.get('/api/today').json['recipes']
        self.assertEqual(len(menu), 5)
        self.assertNotIn(self.recipe, {recipe['id'] for recipe in menu})
        with sqlite3.connect(self.config['ROOT'] / 'menu.sqlite3') as connection:
            self.assertIsNotNone(connection.execute('SELECT 1 FROM daily_seen WHERE day=? AND recipe=?',
                                                   (day, self.recipe)).fetchone())

    def test_each_regional_cuisine_has_illustrated_search_results(self):
        existing = ('湘菜', '江西菜', '山东菜', '四川菜', '广东菜', '无锡菜')
        added = ('浙江菜', '淮扬菜', '东北菜', '陕西菜', '闽菜', '新疆菜')
        session = self.member.get('/api/session').json
        self.assertTrue(set(existing + added) <= set(session['cuisines']))
        self.assertIn('中式家常', session['cuisine_styles'])
        catalog = load_catalog()
        for cuisine in existing + added:
            with self.subTest(cuisine=cuisine):
                recipes = self.admin.get('/api/recipes', query_string={'cuisine': cuisine}).json
                self.assertGreaterEqual(len(recipes), 5, cuisine)
                self.assertTrue(all(item.get('cuisine') == cuisine and item.get('reference') for item in recipes))
                self.assertGreaterEqual(sum(bool(r.get('menu_source')) for r in catalog
                                            if r['cuisine'] == cuisine), 2)
        alias = self.admin.get('/api/recipes', query_string={'q': '川菜 麻婆豆腐'}).json
        self.assertIn('mapo', {recipe['id'] for recipe in alias})

    def test_food_categories_can_combine_with_cuisine_and_keyword(self):
        def matching(**filters):
            response = self.member.get('/api/recipes', query_string=filters)
            self.assertEqual(response.status_code, 200)
            return {recipe['id'] for recipe in response.json}

        options = self.member.get('/api/session').json['food_categories']
        self.assertEqual(options[0], {'id': 'seafood', 'label': '水产'})
        self.assertIn('chopped-chili-fish-head', matching(category='seafood', cuisine='湘菜', q='剁椒'))
        self.assertNotIn('hunan-pepper-pork', matching(category='seafood', cuisine='湘菜'))
        self.assertNotIn('napa-dried-shrimp', matching(category='seafood'))
        self.assertIn('napa-dried-shrimp', matching(category='vegetables'))
        for category in ('vegetables', 'soup'):
            self.assertIn('lotus-soup', matching(category=category, q='莲藕'))
        self.assertNotIn('lotus-soup', matching(category='meat', q='莲藕'))
        self.assertEqual(self.member.get('/api/recipes?category=unknown').status_code, 400)

    def test_poultry_and_seafood_subtypes_filter_main_ingredients(self):
        def matching(**filters):
            response = self.member.get('/api/recipes', query_string=filters)
            self.assertEqual(response.status_code, 200)
            return {recipe['id'] for recipe in response.json}

        subtypes = self.member.get('/api/session').json['food_types']
        self.assertIn({'id': 'goose', 'label': '鹅'}, subtypes['meat'])
        self.assertIn({'id': 'scallop', 'label': '扇贝'}, subtypes['seafood'])
        self.assertIn('jiangxi-beer-duck', matching(category='meat:duck', cuisine='江西菜'))
        self.assertNotIn('jiangxi-beer-duck', matching(category='meat:chicken', cuisine='江西菜'))
        self.assertIn('shandong-braised-spanish-mackerel', matching(category='seafood:fish', q='鲅鱼'))
        self.assertIn('longjing-shrimp', matching(category='seafood:shrimp', cuisine='浙江菜'))
        self.assertNotIn('napa-dried-shrimp', matching(category='seafood:shrimp'))
        self.assertIn('shellfish-abalone-chicken-soup', matching(category='seafood:abalone'))
        self.assertNotIn('shellfish-abalone-chicken-soup', matching(category='seafood:fish'))
        self.assertNotIn('shellfish-abalone-chicken-soup', matching(category='meat:chicken'))
        self.assertIn('jiangxi-beer-duck', matching(category='meat:duck', cuisine='江西菜', q='啤酒鸭'))
        self.assertIn('fishery-wuxi-stir-fried-river-shrimp', matching(q='聚丰园'))
        self.assertEqual(self.member.get('/api/recipes?category=meat:oyster').status_code, 400)

    def test_illustrated_search_catalog_contains_at_least_300_distinct_dishes(self):
        recipes = self.member.get('/api/recipes').json
        pictured = [recipe for recipe in recipes if recipe.get('reference')]
        self.assertGreaterEqual(len(pictured), 300)
        self.assertEqual(len(pictured), len(recipes))
        self.assertEqual(len({recipe['name'] for recipe in pictured}), len(pictured))
        self.assertTrue(all(recipe['reference']['image'].startswith('/assets/food/') for recipe in pictured))

    def test_daily_menu_learns_from_regional_wishes_and_stays_varied(self):
        week = self.member.get('/api/week').json['week']
        for dish in ('mapo', 'kung-pao', 'sichuan-beef', 'sichuan-eggplant', 'twice-cooked-pork'):
            self.assertEqual(self.member.put(f'/api/wishes/{dish}', json={'week': week}).status_code, 200)
        self.now += timedelta(days=1)
        recipes = self.admin.get('/api/today').json['recipes']
        learned = [r for r in recipes if '家里近期偏爱四川菜' in r['reasons']]
        self.assertTrue(learned)
        self.assertLessEqual(sum(r.get('cuisine') == '四川菜' for r in recipes), 2)
        self.assertGreaterEqual(len({r['cuisine'] for r in recipes if r.get('cuisine')}), 3)


    def test_votes_are_unique_and_roll_over_at_beijing_monday(self):
        week = '2026-12-21'
        url = f'/api/wishes/{self.recipe}'
        for client in [self.member, self.member, self.admin]:
            self.assertEqual(client.put(url, json={'week': week}).status_code, 200)
        self.assertEqual(self.admin.get('/api/week').json['wishes'][0]['votes'], 2)
        self.now = datetime(2026, 12, 27, 16, 0, tzinfo=timezone.utc)
        self.assertEqual(self.member.get('/api/week').json['wishes'], [])
        self.assertEqual(self.member.put(url, json={'week': week}).status_code, 409)
        self.assertEqual(self.admin.get('/api/week?week=' + week).json['wishes'][0]['votes'], 2)

    def test_admin_can_cook_upload_and_reopen(self):
        payload = {'week': '2026-12-21', 'slot': 'sun-dinner', 'recipe_id': self.recipe, 'servings': 2}
        self.assertEqual(self.member.post('/api/plan', json=payload).status_code, 403)
        item = self.admin.post('/api/plan', json=payload).json['id']
        self.assertTrue(self.admin.get('/api/week').json['shopping'])
        self.assertEqual(self.admin.get('/api/records').json, [])
        record = self.admin.post(f'/api/plan/{item}/cook', json={'note': '少放糖'}).json['id']
        self.assertEqual(self.admin.post(f'/api/plan/{item}/cook', json={}).json['id'], record)
        rejected = self.admin.post(f'/api/records/{record}/photos', data={'photo': (io.BytesIO(b'bad'), 'bad.png')})
        self.assertEqual(rejected.status_code, 400)
        picture = io.BytesIO()
        Image.new('RGB', (12, 12)).save(picture, 'PNG')
        picture.seek(0)
        self.assertEqual(self.admin.post(f'/api/records/{record}/photos', data={'photo': (picture, 'food.png')}).status_code, 201)
        client = create_app(self.config).test_client()
        client.post('/api/login', json={'role': 'admin', 'code': 'local-test-admin'})
        saved = client.get('/api/records').json[0]
        self.assertEqual(saved['note'], '少放糖')
        with client.get(saved['photos'][0]['thumb']) as response:
            self.assertEqual(response.status_code, 200)
        self.assertNotIn(self.recipe, [r['id'] for r in client.get('/api/today').json['recipes']])

    def test_allergy_invalidates_daily_recommendations(self):
        self.admin.get('/api/today')
        self.admin.put('/api/settings', json={'excluded': ['鸡蛋'], 'preferences': [], 'seasons': {}})
        results = self.admin.get('/api/today').json['recipes']
        self.assertTrue(results)
        self.assertTrue(all('鸡蛋' not in [i['name'] for i in r['ingredients']] for r in results))

    def test_ipad_heic_photo_is_served_as_jpeg(self):
        item = self.admin.post('/api/plan', json={
            'week': '2026-12-21', 'slot': 'sun-dinner', 'recipe_id': self.recipe, 'servings': 2,
        }).json['id']
        record = self.admin.post(f'/api/plan/{item}/cook', json={}).json['id']
        file = io.BytesIO()
        from_pillow(Image.new('RGB', (16, 16), 'orange')).save(file)
        file.seek(0)
        upload = self.admin.post(f'/api/records/{record}/photos', data={'photo': (file, 'IMG_1234.HEIC')})
        self.assertEqual(upload.status_code, 201)
        with self.admin.get(f"/api/photos/{upload.json['id']}/full") as response:
            self.assertEqual(response.mimetype, 'image/jpeg')
