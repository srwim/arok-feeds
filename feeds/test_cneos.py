import tempfile
import unittest
from pathlib import Path
import cneos
import snapshot as s


class Approaches(unittest.TestCase):
    def test_ruler(self):
        source=Path(__file__).parent/'fixtures/synthetic-cneos'
        read=lambda p:cneos.normalize(p,1797818400000)
        snap=read(source)
        self.assertEqual(s.encode(snap),s.encode(read(source)))
        a=snap['events']
        self.assertEqual(len(a),4)
        self.assertTrue(a[0]['sentry'])
        self.assertLess(a[0]['dist_ld'],1)
        self.assertIsNone(a[0]['diameter_km'])
        self.assertLess(*a[0]['diameter_est_km'])
        self.assertEqual(a[2]['kind'],'comet')
        self.assertEqual([e['sort_time'] for e in a],sorted(e['sort_time'] for e in a))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)
            (path/'cad.json').write_bytes((source/'malformed.json').read_bytes())
            (path/'sentry.json').write_bytes((source/'sentry.json').read_bytes())
            with self.assertRaises(ValueError):
                read(path)
