from pathlib import Path
import hashlib
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import dials as d
import gdelt
import snapshot as s

NOW=1797818400000
FIX=Path(__file__).parent/'fixtures/dials'


class Dials(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out=Path(tmp.name)
        self.history=s.read(FIX/'history.json')['days']
        self.docs={k:s.read(FIX/(k+'.json')) for k in d.SOURCES}

    def compute(self,key="pulse"):
        counts,regions=d.observe(self.docs,NOW)
        return d.score(key,self.history,NOW,counts,regions,self.docs['conflict'])

    def test_worked(self):
        # Pulse: counts 20,5,2,3,1. Medians 19,4,3,3,1. MADs 1,0,0,0,0.
        # Scores 1/2.4826,1,-1,0,0. Mean 0.08056070249 -> 51.342678, level 4.
        # Tension: 6 and 100*11/12. Medians 5,92. Both MADs 0.
        # Scores 1 and -1/3. Mean 1/3 -> 55.555556, level 4.
        a=self.compute()
        b=self.compute('tension')
        self.assertEqual([x['current'] for x in a['inputs'].values()],[20,5,2,3,1])
        for item,expected in zip(a['inputs'].values(),[1/2.4826,1,-1,0,0]):
            self.assertAlmostEqual(item['s'],expected)
        self.assertEqual((a['value'],a['level']),(51.342678,4))
        self.assertEqual((b['value'],b['level']),(55.555556,4))
        self.assertEqual(b['movers'],[])
        totals=self.docs['conflict']['region_totals']
        totals['US06']=[30,19]
        self.assertFalse(self.compute('tension')['movers'])
        totals['US06']=[30,20]
        b=self.compute('tension')
        self.assertEqual([m['id'] for m in b['movers']],['US06'])
        self.assertEqual(b['value'],55.555556)
        self.assertTrue(all(m['z'] > 0 for m in b['movers']))
        for row in list(self.history.values())[:16]:
            row['regions'].pop('US06')
        self.assertIn('US06',[e['id'] for e in self.compute('tension')['movers']])
        for row in list(self.history.values())[16:17]:
            row['regions'].pop('US06')
        self.assertNotIn('US06',[e['id'] for e in self.compute('tension')['movers']])

    def test_no_positive_movers(self):
        for row in self.history.values():
            for region in row['regions']:
                row['regions'][region] = [3,1 if region == 'AU' else 2]
        result = self.compute('tension')
        self.assertIsNotNone(result['value'])
        self.assertEqual(result['movers'], [])

    def test_edges_and_clip(self):
        self.assertEqual([d.level(n)[0] for n in (34.99,35,65,80,92,92.01)],[5,4,3,2,2,1])
        self.docs['firms']['total_detections']=100
        self.docs['earthquakes']['events']=[]
        result=self.compute()['inputs']
        self.assertEqual(result['firms']['s'],3)
        self.assertEqual(result['earthquakes']['s'],-3)

    def test_warmup_and_exclusions(self):
        day=self.history.pop('2026-12-20')
        self.assertEqual(self.compute()['days'],29)
        self.assertIsNone(self.compute()['value'])
        self.history['2026-12-20']=day
        self.docs['earthquakes']['expires_at']=s.stamp(NOW)
        self.assertEqual(self.compute()['excluded'],['earthquakes'])
        self.assertEqual(self.compute()['value'],50)
        for key in ('nws','firms'):
            self.docs[key]['expires_at']=s.stamp(NOW-1)
        self.assertIsNone(self.compute()['value'])
        self.docs['conflict']['total_events']=0
        self.assertEqual(self.compute('tension')['excluded'],['share'])
        self.assertIsNotNone(self.compute('tension')['value'])

    def test_stale_flag(self):
        self.docs['conflict']['stale']=True
        result=self.compute('tension')
        self.assertEqual(result['excluded'],['violence','share'])
        self.assertIsNone(result['value'])
        self.assertFalse(result['movers'])

    def test_utc_history(self):
        midnight=s.millis('2026-12-21T00:00:00Z')
        days=d.update({},midnight-1,{'firms':1},{})
        self.assertIn('2026-12-19',days)
        days=d.update(days,midnight,{'firms':2},{})
        self.assertEqual(d.update(days,midnight+1,{'firms':3},{}),days)
        self.assertEqual(days['2026-12-20']['values']['firms'],2)
        with self.assertRaises(ValueError):
            d.update(days,midnight+50*d.DAY,{}, {})
        self.assertEqual(len(d.update(days,midnight+50*d.DAY,{}, {},True)),1)

    def test_full_region_coverage_and_observation_threshold(self):
        conflict=self.docs['conflict']
        conflict['omitted_regions']=1
        conflict['region_totals']['TRIMMED']=[12,6]
        values,regions=d.observe(self.docs,NOW)
        self.assertEqual(values['conflict'],conflict['multi_source_events'])
        self.assertEqual(regions['TRIMMED'],[12,6])
        old={'2026-12-19':dict(values={},regions={'TRACKED':[8,2]})}
        for slots in (91,92):
            conflict['slots_observed']=slots
            with patch('dials.checked',side_effect=lambda path,key,now:self.docs[key]):
                result=d.run(FIX,self.out,NOW,reset=True)
            row=result['history']['days']['2026-12-20']
            self.assertEqual(row['values']['firms'],5)
            self.assertEqual(set(row['values']) & {'violence','share','conflict'},
                             set() if slots==91 else {'violence','share','conflict'})
            self.assertEqual(row['regions'],{} if slots==91 else regions)
            days=d.update(old,NOW,values,regions,complete=slots>=92)
            self.assertNotIn('TRIMMED',days['2026-12-19']['regions'])
            counts=days['2026-12-20']['regions']
            self.assertEqual(counts.get('TRACKED'),[0,0] if slots==92 else None)
            self.assertNotIn('UNKNOWN',counts)

    def test_usual_and_trimmed_movers(self):
        rows=[dict(values={'conflict':100+i},regions={'SMALL':[i,0]}) for i in range(14)]
        self.assertEqual(d.usual(rows[:13]),{'regions':{}})
        self.assertEqual(d.usual(rows),{'world':[106.5,14],'regions':{'SMALL':[6.5,14]}})
        self.docs['conflict']['region_totals']['US06']=[50,40]
        self.docs['conflict']['events']=[]
        result=self.compute('tension')
        self.assertEqual(result['usual']['world'],[9,30])
        self.assertEqual(result['usual']['regions']['US06'],[3,30])
        self.assertFalse(result['movers'])
        self.assertEqual(result['value'],55.555556)
        self.assertEqual(result['schema'],'arok.tension.v2')
        self.assertEqual(self.compute()['schema'],'arok.pulse.v1')

    def test_cap_keeps_days(self):
        days={}
        # Large IDs force multiple 25-region reductions. High totals win over violence.
        regions={str(i).zfill(65):[i,1 if i<100 else 0] for i in range(1,321)}
        for i in range(35):
            days=d.update(days,NOW+i*d.DAY,{'violence':1,'conflict':400},regions)
        self.assertEqual(len(days),35)
        count=len(list(days.values())[-1]['regions'])
        self.assertTrue(0<count<300 and count%25==0)
        self.assertIn(str(320).zfill(65),list(days.values())[-1]['regions'])
        self.assertLessEqual(len(s.encode(d.envelope('history',NOW,days=days)))+1,400000)

    def test_late_history_is_separate_from_live(self):
        docs=self.docs
        docs["earthquakes"]["events"]=[{"occurred_at":s.stamp(NOW-d.DAY+1000)}]
        for lag in (6,7,8,9):
            days={}
            for day in range(30):
                generated=NOW+day*d.DAY
                for doc in docs.values():
                    doc.update(generated_at=s.stamp(generated),expires_at=s.stamp(generated+1800000))
                docs["earthquakes"]["events"][0]["occurred_at"]=s.stamp(generated-d.DAY+1000)
                now=generated+lag*3600000
                self.assertEqual(d.observe(docs,now),({},{}))
                values,counts=d.observe(docs,now,daily=True)
                self.assertEqual(values["earthquakes"],1)
                days=d.update(days,now,values,counts)
                self.assertEqual(d.observe(docs,generated+d.DAY,daily=True),({},{}))
            self.assertEqual(d.usual(list(days.values()))["world"][1],30)

    def test_same_day_recovery(self):
        day='2026-12-20'
        cold=d.update({},NOW,{'firms':2,'violence':8},{'AA':[9,8]},complete=False)
        warm=d.update(cold,NOW+3600000,{'firms':3,'gdacs':1,'violence':4,'conflict':6},
                      {'BB':[6,4]})
        self.assertEqual(cold[day]['values'],{'firms':2})
        self.assertEqual(warm[day],dict(values={'firms':2,'gdacs':1,'violence':4,'conflict':6},
                                       regions={'BB':[6,4]}))
        later=d.update(warm,NOW+7200000,{'violence':9,'share':30,'conflict':11},{'CC':[11,9]})
        self.assertEqual(warm,later)
        self.assertEqual(d.update(cold,NOW+d.DAY,{'gdacs':7},{})[day],cold[day])

    def test_limits(self):
        days={}
        for i in range(40):
            days=d.update(days,NOW+i*d.DAY,{'violence':1},{str(k):[k,0] for k in range(400)})
        self.assertEqual(len(days),35)
        self.assertTrue(all(len(r['regions'])==300 and '99' not in r['regions'] for r in days.values()))
        with patch('dials.update',return_value={'2026-12-20':{'values':{},'regions':{'x'*400000:[1,1]}}}):
            with self.assertRaises(ValueError):
                d.run(FIX,self.out,NOW)
        self.assertFalse(list(self.out.iterdir()))

    def test_history_absent_corrupt_and_repeat(self):
        docs=d.run(FIX,self.out,NOW)
        self.assertEqual(len(docs['history']['days']),1)
        before={p:p.read_bytes() for p in self.out.iterdir()}
        d.run(FIX,self.out,NOW)
        self.assertTrue(all(p.read_bytes()==raw for p,raw in before.items()))
        for data in (b'bad',b'{}'):
            path=self.out/'bad'
            path.write_bytes(data)
            with self.assertRaises((KeyError,ValueError)):
                d.run(FIX,self.out,NOW,path)
        with self.assertRaises(OSError):
            d.run(FIX,self.out,NOW,FIX)
        self.assertTrue(all(p.read_bytes()==raw for p,raw in before.items()))

    def test_newest_integrity(self):
        self.assertEqual(self.docs['conflict']['schema'],'arok.conflict.v3')
        self.assertEqual(self.docs['conflict']['total_events'],12)
        index=self.out/'lastupdate.txt'
        lines=[]
        for suffix in ('export.CSV','gkg.csv'):
            file=self.out/('20261221014500.'+suffix+'.zip')
            with zipfile.ZipFile(file,'w') as archive:
                archive.writestr(file.stem,b'Synthetic')
            digest=hashlib.md5(file.read_bytes(),usedforsecurity=False).hexdigest()
            lines.append(f'{file.stat().st_size} {digest} http://data.gdeltproject.org/gdeltv2/{file.name}')
        index.write_text('\n'.join(lines))
        self.assertEqual(set(gdelt.files(index)),{'export','gkg'})
        file.write_bytes(b'x'*file.stat().st_size)
        with self.assertRaisesRegex(ValueError,'MD5'):
            gdelt.files(index)
