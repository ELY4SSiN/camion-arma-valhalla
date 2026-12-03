import io
import unittest
from unittest.mock import patch
try:
    from app import app
    from optimizer import optimize, DEFAULTS, example
except ModuleNotFoundError:
    app=None

@unittest.skipIf(app is None,'Flask unavailable in test environment')
class ApiTests(unittest.TestCase):
    def setUp(self): self.client=app.test_client()
    def test_health_and_home(self):
        self.assertEqual(self.client.get('/health').json,{'status':'ok'}); self.assertEqual(self.client.get('/').status_code,200)
    def test_import(self):
        data=io.BytesIO('nom;tonnage;priorite;lat;lon\nTest;2,5;1;33,5;-7,6\n'.encode())
        r=self.client.post('/api/import',data={'file':(data,'test.csv')}); self.assertEqual(r.status_code,200); self.assertEqual(r.json['rows'][0]['tonnage'],2.5)
    def test_optimize(self):
        with patch('app.optimize',side_effect=lambda p:optimize(p,solver=lambda *a:None)):
            r=self.client.post('/api/optimize',json={**DEFAULTS,'routing_mode':'haversine','rows':example()}); self.assertEqual(r.status_code,200); self.assertEqual(r.json['total_tonnage'],26.1)
    def test_invalid(self): self.assertEqual(self.client.post('/api/optimize',json={}).status_code,400)
