import importlib.util
import sys
import unittest
from pathlib import Path
from datetime import date
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch
p=Path(__file__).parents[1]/'custom_components/judo_connectivity/protocol.py'
spec=importlib.util.spec_from_file_location('judo_protocol',p); j=importlib.util.module_from_spec(spec); sys.modules[spec.name]=j; spec.loader.exec_module(j)
class ProtocolTests(unittest.TestCase):
    def test_device_collision(self):
        self.assertFalse(j.commands(0x33)['hardness'].write)
        self.assertTrue(j.commands(0x44)['close_water'].write)
        self.assertEqual(j.commands(0x33)['hardness'].path(),j.commands(0x44)['close_water'].path())
        self.assertNotIn('hardness',j.commands(0x44))
        self.assertNotIn('regenerate',j.commands(0x34))
    def test_regeneration(self): self.assertEqual(j.commands(0x33)['regenerate'].path(),'350000')
    def test_serial(self): self.assertEqual(j.decode('serial',bytes.fromhex('69e30300'),0x33)['serial'],'254825')
    def test_firmware(self): self.assertEqual(j.decode('firmware',bytes.fromhex('6a1402'),0x33)['firmware'],'2.20j')
    def test_salt(self): self.assertEqual(j.decode('salt',bytes.fromhex('f6541100'),0x33),{'salt_mass':21.75,'salt_days':17})
    def test_water(self): self.assertEqual(j.decode('total_water',bytes.fromhex('EC221000'),0x33)['total_water'],1057516)
    def test_xl_salt(self): self.assertEqual(j.decode('salt',bytes.fromhex('F7A302001700'),0x6e),{'salt_mass':173.047,'salt_days':23})
    def test_stats(self):
        self.assertEqual(j.commands(0x33)['water_day'].path(day=date(2023,8,13),model=0x33),'FB000D0807E7')
        self.assertEqual(j.commands(0x58)['water_day'].path(day=date(2024,6,21),model=0x58),'FB001506E807')
        self.assertEqual(j.commands(0x58)['water_week'].path(day=date(2024,6,21),model=0x58),'FC0019E807')
        self.assertEqual(j.decode('water_year',bytes.fromhex('040000AA06000019'),0x58)['records'],[{'index':4,'value':170},{'index':6,'value':25}])
    def test_status(self):
        self.assertTrue(j.decode('status',bytes.fromhex('04400000'),0x44)['valve_open'])
        self.assertEqual(j.decode('status',bytes.fromhex('000000003804060012001900BA010C00'),0x6e)['water_flow'],1080)
    def test_error(self):
        with self.assertRaises(j.ApiError): j.response_data('{"data":"FF0001"}')
        with self.assertRaises(j.ApiError): j.response_data('{"data":"1"}')
        with self.assertRaises(j.ApiError): j.decode('salt',b'\0',0x33)
        with self.assertRaises(ValueError): j.commands(0x33)['set_hardness'].path('abcdef')
        with self.assertRaises(ValueError): j.commands(0x33)['set_holiday'].path()
    def test_http_error_explanations(self):
        class Handler(BaseHTTPRequestHandler):
            status=400
            def do_GET(self):
                self.send_response(self.status); self.end_headers()
            def log_message(self,*args): pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler); thread=Thread(target=server.serve_forever,daemon=True); thread.start()
        standalone_path=Path(__file__).parents[1]/'debugging/judo_api_debug.py'
        standalone_spec=importlib.util.spec_from_file_location('judo_debug_test',standalone_path)
        standalone=importlib.util.module_from_spec(standalone_spec); sys.modules[standalone_spec.name]=standalone; standalone_spec.loader.exec_module(standalone)
        original=j.http.client.HTTPConnection
        try:
            with patch.object(j.http.client,'HTTPConnection',side_effect=lambda host,timeout:original(host,server.server_port,timeout=timeout)),patch.object(j.time,'sleep'):
                for module in (j,standalone):
                    for status,message in ((400,'command not allowed'),(429,'not processed within 1.5 seconds')):
                        with self.subTest(module=module.__name__,status=status):
                            Handler.status=status
                            client=module.Client('127.0.0.1','admin','secret',delay=0,retries=0)
                            with self.assertRaisesRegex(module.ApiError,message): client.request('5100')
        finally: server.shutdown(); server.server_close(); thread.join()
    def test_http_busy(self):
        class Handler(BaseHTTPRequestHandler):
            calls=0
            def do_GET(self):
                type(self).calls+=1
                self.send_response(429 if self.calls==1 else 200); self.send_header('Retry-After','2'); self.end_headers()
                if self.calls>1: self.wfile.write(b'{"data":"33"}')
            def log_message(self,*args): pass
        server=ThreadingHTTPServer(('127.0.0.1',0),Handler); t=Thread(target=server.serve_forever,daemon=True); t.start()
        original=j.http.client.HTTPConnection
        try:
            with patch.object(j.http.client,'HTTPConnection',side_effect=lambda host,timeout:original(host,server.server_port,timeout=timeout)),patch.object(j.time,'sleep'):
                client=j.Client('127.0.0.1','admin','secret',delay=0)
                self.assertEqual(client.identify(),0x33); self.assertEqual(Handler.calls,2)
                Handler.calls=0
                with self.assertRaises(j.ApiError): client.request('350000',True)
                self.assertEqual(Handler.calls,1)
        finally: server.shutdown(); server.server_close(); t.join()
if __name__=='__main__': unittest.main()
