import unittest

import test_auth


class RouteRenderSmokeTests(unittest.TestCase):
    setUp = test_auth.AuthenticationTests.setUp
    tearDown = test_auth.AuthenticationTests.tearDown
    token = test_auth.AuthenticationTests.token
    login = test_auth.AuthenticationTests.login

    def test_all_admin_pages_render_without_endpoint_errors(self):
        for route in ('/', '/forgot-password'):
            self.assertEqual(self.client.get(route).status_code, 200, route)

        self.login('admin')
        routes = (
            '/admin-dashboard',
            '/pos',
            '/product-entry',
            '/inventory',
            '/categories',
            '/reports',
            '/employee-management',
            '/settings',
            '/purchase-receipts',
            '/receipts',
            '/reorder-recommendations',
            '/supplier-management',
        )
        for route in routes:
            response = self.client.get(route)
            self.assertEqual(response.status_code, 200, route)
