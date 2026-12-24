"""Read-only regression for the public DES history and isolated census."""
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from pathlib import Path
from copy import deepcopy
from memory import Blocked
from fixture import commit
from patrimony import cycle
from recovery_operational import merge_domain
from test_recovery_merges_boundary import merged, Graph, B, C, D, E, F


class MergeInventory(unittest.TestCase):
    def setUp(self):
        self.rows = [merged(1,1,B,C,D), merged(2,2,B,E,F)]
        self.bound = dict(frontier=B,start=B,historical={})
        self.objects = [commit(C,[B]),commit(D,[B,C]),commit(E,[B]),commit(F,[D,E])]

    def domain(self):
        return merge_domain(Graph(self.objects),self.bound,F,self.rows)

    def test_interleaved_is_observed_but_never_qualified(self):
        self.assertEqual(self.domain(),{'1'})
        self.rows.reverse()
        self.assertEqual(self.domain(),{'1'})
        self.rows[0]['base']['sha']=D
        self.assertEqual(self.domain(),{'1','2'})

    def test_bad_lineage_still_stops_the_cycle(self):
        for target in ('base','head','edge','cycle','missing','octopus','duplicate','unrelated'):
            self.setUp()
            with self.subTest(target=target), self.assertRaises(Blocked):
                if target=='base': self.rows[1]['base']['sha']=C
                if target=='head': self.rows[1]['head']['sha']=C
                if target=='edge': self.objects[2]=commit(E,[C])
                if target=='cycle': self.objects[2]=commit(E,[E])
                if target=='missing': self.rows.pop()
                if target=='octopus': self.objects[3]=commit(F,[D,E,C])
                if target=='duplicate': self.rows+=deepcopy(self.rows)
                if target=='unrelated': self.objects.pop(2)
                self.domain()


class Census(unittest.TestCase):
    def test_one_transient_public_read_only(self):
        with patch.object(cycle.time,'sleep') as sleep, patch.object(cycle,'acquire_aggregate',
                side_effect=[URLError(TimeoutError()),'fresh']) as reader:
            self.assertEqual(cycle.census(Path('fixture')),'fresh')
            self.assertEqual(reader.call_count,2)
            sleep.assert_called_once_with(2)

    def test_never_retry_auth_quota_drift_or_leak_details(self):
        for err in (HTTPError('private',403,'hidden',{},None),
                    HTTPError('private',429,'hidden',{},None),
                    HTTPError('private',503,'hidden',{'Retry-After':'60'},None),
                    ValueError('private'), RuntimeError('source moved during clone'),
                    URLError('private')):
            with patch.object(cycle,'acquire_aggregate',side_effect=err) as reader:
                with self.assertRaises(type(err)):cycle.census(None)
                self.assertEqual(reader.call_count,1)
                self.assertNotIn('private',cycle.public_reason(err))
                self.assertNotIn('hidden',cycle.public_reason(err))

    def test_no_retry_loop(self):
        err=HTTPError('private',502,'hidden',{},None)
        with patch.object(cycle.time,'sleep'), patch.object(cycle,'acquire_aggregate',side_effect=err) as reader:
            with self.assertRaises(HTTPError):cycle.census(None)
            self.assertEqual(reader.call_count,2)
