# SPDX-License-Identifier: GPL-3.0-or-later
from pathlib import Path
import shlex
import tempfile
import unittest
from unittest.mock import patch
import preferences
import places
from preferences import pmlib

SHOP = {'id': '111111', 'threads_id': '', 'name': "Doña Ana's $HOME `shop`", 'address': 'Av. 1, Quito', 'lat': -0.187, 'lon': -78.4977}


class PlacesTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(); self.addCleanup(folder.cleanup)
        self.env = Path(folder.name) / '.env'; self.env.write_text('PRIVATE_SECRET=keep\n')
        for target in (patch.object(preferences, 'ROOT', Path(folder.name)), patch.object(places, 'check', return_value=None)):
            target.start(); self.addCleanup(target.stop)

    def values(self):
        return preferences.read_values(self.env)

    def test_a_place_survives_storage_and_the_line_is_safe_for_a_shell(self):
        result = preferences.place_save(SHOP)
        self.assertEqual(result['places'], [dict(SHOP, key='111111')])
        line = next(line for line in self.env.read_text().splitlines() if line.startswith('POST_PLACES='))
        self.assertEqual(shlex.split(line), [line]); self.assertNotIn('$', line)
        self.assertIn('PRIVATE_SECRET=keep', self.env.read_text())
        self.assertEqual(places.name_for(self.values(), '111111'), SHOP['name'])

    def test_a_default_set_by_id_alone_is_listed_and_can_be_named(self):
        self.env.write_text('POST_LOCATION_ID=111111\n')
        self.assertEqual([(p['key'], p['name']) for p in preferences.places_status()['places']], [('111111', '')])
        result = preferences.place_save(dict(SHOP, key='111111'))
        self.assertEqual((len(result['places']), result['default_place']), (1, '111111'))

    def test_the_default_follows_an_edit_and_clears_with_a_removal(self):
        preferences.place_save(SHOP)
        self.env.write_text(self.env.read_text() + 'POST_LOCATION_ID=111111\n')
        self.assertEqual(preferences.place_save(dict(SHOP, key='111111', id='222222'))['default_place'], '222222')
        self.assertEqual(self.values()['POST_LOCATION_ID'], '222222')
        result = preferences.place_remove({'key': '222222'})
        self.assertEqual((result['places'], result['default_place'], self.values()['POST_LOCATION_ID']), ([], '', ''))

    def test_bad_or_repeated_places_change_nothing(self):
        preferences.place_save(SHOP); before = self.env.read_bytes()
        for change in ({'name': ''}, {'id': 'facebook.com/shop'}, {'id': ''}, {'id': '222222', 'lat': 91}, {'id': '222222', 'lat': True}, {}, {'key': '999999'}):
            with self.subTest(change=change), self.assertRaises((ValueError, pmlib.PMError)):
                preferences.place_save(dict(SHOP, **change))
            self.assertEqual(self.env.read_bytes(), before)

    def test_facebook_fills_a_page_it_can_read_and_refuses_one_without_an_address(self):
        page = {'id': '222222', 'threads_id': '', 'name': 'Shop', 'address': 'Main St', 'lat': 1.5, 'lon': 2.5, 'has_address': True}
        places.check.return_value = page
        result = preferences.place_save({'id': '222222'})
        self.assertTrue(result['checked']); self.assertEqual((result['places'][0]['name'], result['places'][0]['lat']), ('Shop', 1.5))
        places.check.return_value = dict(page, has_address=False)
        with self.assertRaisesRegex(ValueError, 'no address'):
            preferences.place_save({'id': '333333', 'name': 'Bare'})

    def test_damaged_storage_never_breaks_the_composer(self):
        for raw in ('%%%', 'bm90IGpzb24', 'W251bGwsIDEsIHt9XQ'):
            self.assertEqual(places.book({'POST_PLACES': raw})['places'], [])
        self.assertEqual(places.book({'POST_LOCATION_ID': 'my shop'})['default_place'], '')

    def test_own_pages_are_read_with_tokens_kept_out_of_the_result(self):
        token, user = 'page-token-' + 'x' * 20, 'user-token-' + 'y' * 20
        shop = {'id': '111111', 'name': 'Shop', 'location': {'street': 'Main St', 'city': 'Quito', 'latitude': 1, 'longitude': 2}}
        def http(method, url, headers=None, timeout=None):
            self.assertEqual(method, 'GET'); self.assertNotIn('token', url)
            if 'me/accounts' in url:
                self.assertIn(user, headers['Authorization'])
                return 200, {'data': [{'id': '444444', 'name': 'Bare'}, shop]}
            return 200, shop
        with patch.object(pmlib, 'psql', return_value=[['instagram', token + '___' + user], ['facebook', token], ['facebook', 'short']]), \
                patch.object(pmlib, 'http', side_effect=http):
            result = places.pages({})
        self.assertEqual([(p['id'], p['address'], p['has_address']) for p in result['pages']], [('444444', '', False), ('111111', 'Main St, Quito', True)])
        self.assertNotIn('token', str(result))


if __name__ == '__main__':
    unittest.main()
