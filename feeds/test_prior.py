from pathlib import Path
from tempfile import TemporaryDirectory
import os
import unittest
from unittest.mock import Mock, patch

import dials
import gdelt
import prior
import snapshot as s


class PriorGate(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder=Path(tmp.name)

    def test_first_run_and_lost_data(self):
        for name,witnesses in prior.WITNESSES.items():
            for first,second in [(404,404),(200,404),(404,200),(200,200),(403,404),(404,500)]:
                statuses=dict(zip((name,*witnesses),(404,first,second)))
                read=lambda key:(statuses[key],b'')
                with self.subTest(primary=name,statuses=statuses):
                    if first==second==404:
                        prior.prepare(self.folder,name,'schedule','none',read)
                    else:
                        with self.assertRaises(ValueError):
                            prior.prepare(self.folder,name,'schedule','none',read)
                    self.assertFalse((self.folder/name).exists())
            for status in [301,403,500]:
                with self.assertRaises(ValueError):
                    prior.prepare(self.folder,name,'schedule','none',lambda _:(status,b''))
            with self.assertRaises(TimeoutError):
                prior.prepare(self.folder,name,'schedule','none',Mock(side_effect=TimeoutError()))

    def test_reset_only_matching_dispatch(self):
        read=Mock(side_effect=AssertionError('Unexpected read'))
        for name in prior.WITNESSES:
            prior.prepare(self.folder,name,'workflow_dispatch',name,read)
            with self.assertRaises(ValueError):
                prior.prepare(self.folder,name,'schedule',name,read)
            with self.assertRaises(ValueError):
                prior.prepare(self.folder,name,'workflow_dispatch','wrong.json',read)
            self.assertFalse((self.folder/name).exists())

    def test_bad_prior_rejected_by_reader(self):
        for name in prior.WITNESSES:
            path=self.folder/name
            for raw in (b'{',b'{}',s.encode(dict(sha256='broken')),s.encode(s.seal(dict(schema='old',sequence=1)))):
                prior.prepare(self.folder,name,'schedule','none',lambda _:(200,raw))
                with self.assertRaises((ValueError,KeyError)):
                    if name=='history.json':
                        dials.checked(path,'history',2)
                    else:
                        gdelt.previous(self.folder,2)
                path.unlink()

    def test_query_and_curl_status(self):
        with patch.dict(os.environ,GITHUB_RUN_ID='123',GITHUB_RUN_ATTEMPT='2'),patch('prior.subprocess.run') as curl:
            curl.return_value.stdout=b'{}200'
            self.assertEqual(prior.download('history.json'),(200,b'{}'))
            self.assertEqual(curl.call_args.args[0][-1],'https://arok.ai/feeds/history.json?run=123-2')
            self.assertTrue(curl.call_args.kwargs['check'])
