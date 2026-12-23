import json
from pathlib import Path
import tempfile
import unittest
import gdelt
import kev
import snapshot as s

FIX=Path(__file__).parent/'fixtures'
DATA=FIX/'synthetic-gdelt'
INDEX=DATA/'lastupdate.txt'
NOW=1797818400000


class Reports(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out=Path(tmp.name)

    def test_stable_region_points(self):
        f=gdelt.files(INDEX)['export'].read_text().splitlines()[0].split('\t')
        path=self.out/'events'
        state=None
        for i,(kind,expected) in enumerate([(0,None),(1,11),(3,12),(4,12),(5,14),(2,14),(1,14)]):
            t=NOW+i*gdelt.SLOT
            f[51],f[56],f[59]=str(kind),str(10+i),gdelt.slot_name(t)
            path.write_text('\t'.join(f))
            state=gdelt.advance(path,t,state,dict(last_slot=f[59],gap_slots=[]),[])
            self.assertEqual(gdelt.display(state)['events'][0]['latitude'],expected)
        t+=gdelt.DAY
        f[59]=gdelt.slot_name(t)
        path.write_text('\t'.join(f))
        state=gdelt.advance(path,t,state,dict(last_slot=f[59],gap_slots=[]),[])
        self.assertEqual(gdelt.display(state)['events'][0]['latitude'],16)

    def test_labels_follow_best_point(self):
        f=gdelt.files(INDEX)['export'].read_text().splitlines()[0].split('\t')
        path=self.out/'events'
        for names,expected in [
            (['Haifa, Israel','Tel Aviv, Israel'],'Israel, area not named'),
            (['Kyiv, Kyyiv, Misto, Ukraine'],'Kyyiv, Misto, Ukraine')]:
            state=None
            for i,name in enumerate(names+['Kyyiv, Misto, Ukraine']):
                f[51]='3' if i<len(names) else '5'
                f[52],f[59]=name,gdelt.slot_name(NOW+i*gdelt.SLOT)
                path.write_text('\t'.join(f))
                state=gdelt.advance(path,NOW,state,dict(last_slot=f[59],gap_slots=[]),[])
                self.assertEqual(state['regions'][f[54]][0],expected if i<len(names) else name)

    def test_rollup(self):
        gdelt.publish(INDEX,self.out,NOW,DATA/'previous',DATA/'outlets.json')
        conflict=s.read(self.out/'conflict.json')
        by_id={e['id']:e for e in conflict['events']}
        self.assertNotIn('OLD',by_id)
        self.assertNotIn('CA01',by_id)
        self.assertEqual((by_id['AU']['level'],by_id['AU']['longitude']),('country',130))
        region=by_id['US06']
        self.assertEqual(region['name'],'California, United States')
        self.assertEqual(by_id['AU']['name'],'Australia')
        self.assertEqual(by_id['BR12']['name'],'Goias, Brazil')
        self.assertEqual(region['total'],5)
        self.assertEqual(region['groups'],{'unrest':1,'force posture':1,'coercion':1,'violence':2})
        self.assertEqual((region['longitude'],region['latitude']),(-122,39))
        self.assertEqual(len(region['urls']),2)
        self.assertTrue(region['urls'][0]['url'].endswith('/104'))
        headlines=s.read(self.out/'news.json')['events']
        self.assertEqual(len(headlines),6)
        self.assertTrue(all(item['url'].startswith('https:') for item in headlines))
        self.assertEqual({t for item in headlines for t in item['topics']},set(gdelt.TOPICS))
        self.assertEqual([i['seen_at'] for i in headlines],sorted((i['seen_at'] for i in headlines),reverse=True))
        self.assertLessEqual(len(s.encode(conflict))+1,300000)

    def test_replay_and_outage(self):
        gdelt.publish(INDEX,self.out,NOW,DATA/'previous',DATA/'outlets.json')
        files={p:p.read_bytes() for p in (self.out/'news.json',self.out/'conflict.json')}
        gdelt.publish(INDEX,self.out,NOW,self.out,DATA/'outlets.json')
        for p,raw in files.items():
            self.assertEqual(raw,p.read_bytes())
        with self.assertRaises(ValueError):
            gdelt.publish(self.out/'missing',self.out,NOW,self.out)
        for p,raw in files.items():
            self.assertEqual(raw,p.read_bytes())
            self.assertTrue(s.read(p.with_suffix('.json.status.json'))['stale'])

    def test_empty_malformed(self):
        p=self.out/'rows'
        for fn in (gdelt.news,gdelt.conflict):
            p.write_bytes(b'')
            self.assertEqual(fn(p,NOW)['events'],[])
            p.write_bytes(b'too\tshort\n')
            with self.assertRaises(ValueError):
                fn(p,NOW)

    def test_late_runs_equal_quarter_hour_reference(self):
        import hashlib
        index=self.out/'lastupdate.txt'
        row=gdelt.files(INDEX)['export'].read_text().splitlines()[0].split('\t')
        start=NOW-100*gdelt.SLOT
        def stage(step):
            slot=gdelt.slot_name(start+step*gdelt.SLOT)
            row[59]=slot
            path=self.out/(slot+'.export.CSV')
            with path.open('w') as out:
                for j in range(1+step%4):
                    row[0],row[54]=str(step*10+j),'R'+str((j+step)%9)
                    out.write('\t'.join(row)+'\n')
            digest=hashlib.md5(path.read_bytes(),usedforsecurity=False).hexdigest()
            return f'{path.stat().st_size} {digest} https://example.org/{path.name}'
        lines={i:stage(i) for i in range(-95,101)}
        def run(steps):
            folder=self.out/('run'+str(steps[1]))
            for i in steps:
                index.write_text(lines[i])
                gdelt.publish(index,folder,start+i*gdelt.SLOT,folder if i else None)
                doc=s.read(folder/'conflict.json')
                self.assertEqual(doc['slots_observed'],96)
                self.assertEqual(doc['missing_slots'],0)
                self.assertEqual(doc['total_events'],sum(1+j%4 for j in range(i-95,i+1)))
            return doc
        perfect=run(list(range(101)))
        for gap in [24,36,92,100]:
            steps=list(range(0,100,gap))+[100] if gap<=36 else [0,gap,*range(gap+1,101)]
            self.assertEqual(run(steps),perfect)
        self.assertEqual(len(gdelt.editions(NOW,[NOW-i*gdelt.SLOT for i in range(96)])),8)

    def test_one_report_per_article_place_and_group(self):
        row=gdelt.files(INDEX)['export'].read_text().splitlines()[0].split('\t')
        def event(i,code,place,url,sources='1'):
            f=row[:]
            f[0],f[28],f[32],f[53],f[54],f[60]=str(i),code,sources,place[:2],place,url
            return '\t'.join(f)
        a,b='https://one.example.org/a','https://two.example.org/b'
        path=self.out/'rows'
        path.write_text('\n'.join([event(1,'18','US06',a),event(2,'19','US06',a),event(3,'20','US06',a,'9'),
            event(4,'14','US06',a),event(5,'18','FR75',a),event(6,'18','US06',b),event(7,'18','',b)])+'\n')
        doc=gdelt.conflict(path,NOW)
        self.assertEqual((doc['total_events'],doc['reports'],doc['unplaced_events']),(7,5,1))
        self.assertEqual(doc['region_totals'],{'US06':[3,2],'FR75':[1,1]})

    def test_labels_ahead_of_the_clock(self):
        # GDELT publishes the 10:15 file at about 10:05.
        now=NOW-10*60000
        gdelt.publish(INDEX,self.out,now,DATA/'previous',DATA/'outlets.json')
        news=s.read(self.out/'news.json')
        self.assertEqual(len(news['events']),6)
        for name in ('news.json','conflict.json'):
            doc=s.read(self.out/name)
            for item in doc['events']:
                self.assertLessEqual(s.millis(item.get('seen_at') or item['occurred_at']),now)

    def test_first_run_is_a_full_day(self):
        latest,slots,gaps=gdelt.plan(INDEX,None)
        self.assertEqual((len(slots),slots[-1],slots[0],gaps),(96,latest,latest-95*gdelt.SLOT,set()))
        self.assertEqual(len(gdelt.editions(latest,slots)),8)

    def test_gkg_failure_is_not_a_gap(self):
        import shutil
        staged=self.out/'input'
        shutil.copytree(DATA,staged)
        for file in staged.glob('*.gkg.csv'):
            file.write_bytes(b'invalid')
        gdelt.publish(staged/'lastupdate.txt',self.out,NOW,staged/'previous')
        doc=s.read(self.out/'conflict.json')
        self.assertEqual(doc['missing_slots'],0)
        self.assertEqual(doc['total_events'],12)
        self.assertEqual(doc['titled_links'],0)

    def test_export_quarantine(self):
        import shutil
        import zipfile
        from unittest.mock import patch
        staged=self.out/'input'
        shutil.copytree(DATA,staged)
        slot=staged/'20261221013000.export.CSV'
        good=slot.read_bytes()
        index=staged/'lastupdate.txt'
        for bad in [b'',good+b'\nshort\n',good+b'\n'+good.replace(b'105',b'invalid')]:
            slot.write_bytes(bad)
            pairs,meta=gdelt.inputs(index,s.read(staged/'previous/gdelt-state.json'))
            self.assertEqual(meta['missing_slots'],1)
            self.assertEqual(len(pairs),1)
        wrong=good.replace(b'20261221013000',b'20261221014500')
        for sample in [wrong,good+wrong+wrong]:
            slot.write_bytes(sample)
            pairs,meta=gdelt.inputs(index,s.read(staged/'previous/gdelt-state.json'))
            self.assertEqual(meta['missing_slots'],1)
            self.assertEqual(len(pairs),1)
        slot.write_bytes(good+good.replace(b'20261221013000',b'20261221014500'))
        with patch('builtins.print') as output:
            pairs,meta=gdelt.inputs(index,s.read(staged/'previous/gdelt-state.json'))
            output.assert_called_with('Rows skipped for slot mismatch:',1)
        self.assertEqual(len(list(gdelt.export_rows(slot))),1)
        with self.assertRaises(zipfile.BadZipFile):
            bad=self.out/'bad.zip'
            bad.write_bytes(b'broken')
            gdelt.validate_export(bad,NOW)
        slot.write_bytes(good)
        self.assertEqual(gdelt.inputs(index,s.read(staged/'previous/gdelt-state.json'))[1]['missing_slots'],0)

    def test_download_failures(self):
        from unittest.mock import Mock
        from subprocess import CompletedProcess
        import export_download
        slots=self.out/'slots'
        keys=[gdelt.slot_name(NOW-i*gdelt.SLOT) for i in range(7)]
        slots.write_text(''.join(k+'\n' for k in keys))
        server=CompletedProcess([],0,b'500')
        dropped=CompletedProcess([],18,b'200')
        missing=CompletedProcess([],0,b'404')
        run=Mock(side_effect=[missing,server,missing]+[server,dropped]*5)
        with self.assertRaises(RuntimeError):
            export_download.fetch(slots,run)
        self.assertEqual(run.call_count,13)
        self.assertEqual(sorted(p.stem for p in self.out.glob('*.404')),sorted(keys[:6]))

    def test_timeout_budget(self):
        from unittest.mock import Mock
        from subprocess import CompletedProcess
        import export_download
        slots=self.out/'slots'
        fail=CompletedProcess([],28,b'000')
        slots.write_text(''.join(gdelt.slot_name(NOW-i*gdelt.SLOT)+'\n' for i in range(5)))
        run=Mock(return_value=fail)
        with self.assertRaises(RuntimeError):
            export_download.fetch(slots,run)
        self.assertEqual(run.call_count,10)
        self.assertEqual(len(list(self.out.glob('*.404'))),4)

    def test_slots(self):
        import shutil
        staged=self.out/'slots'
        shutil.copytree(DATA,staged)
        index=staged/'lastupdate.txt'
        prior=s.read(staged/'previous/gdelt-state.json')
        pairs,meta=gdelt.inputs(index,prior)
        self.assertEqual([p["export"].name[:14] for p in pairs],["20261221013000","20261221014500"])
        self.assertEqual(meta["missing_slots"],0)
        self.assertEqual(meta["last_slot"],"20261221014500")
        (staged/'20261221013000.404').touch()
        gdelt.publish(index,self.out,NOW,staged/'previous')
        doc=s.read(self.out/'conflict.json')
        self.assertEqual(doc['missing_slots'],1)
        self.assertEqual(doc['gap_slots'],['20261221013000'])
        self.assertNotIn('BR12',[e['id'] for e in doc['events']])
        self.assertEqual(s.read(self.out/'news.json')['missing_slots'],1)
        prior["last_slot"]="20261220230000"
        _,slots,gaps=gdelt.plan(index,prior)
        self.assertEqual(len(slots),11)
        self.assertEqual(len(gaps),0)
        self.assertEqual(gdelt.slot_name(slots[0]),"20261220231500")
        self.assertEqual(gdelt.plan(index,doc)[1],[])

    def test_5000_regions(self):
        src=gdelt.files(INDEX)['export'].read_text().splitlines()[0].split('\t')
        path=self.out/'large.tsv'
        with path.open('w') as f:
            for i in range(5000):
                src[54]='R'+str(i)
                src[52]=f'Synthetic city, Region {i}, Sample'
                for j in range(5 if i==4999 else 1):
                    src[0]=str(i*10+j)
                    src[60]=f'https://host{j}.example.org/{i}'
                    f.write('\t'.join(src)+'\n')
        snap=gdelt.conflict(path,NOW,{f'host{i}.example.org':dict(name=str(i),on=True) for i in range(5)})
        self.assertLessEqual(len(s.encode(snap))+1,300000)
        self.assertGreater(snap['omitted_regions'],0)
        self.assertEqual(len(snap['region_totals']),5000)
        self.assertEqual(len(snap['events'])+snap['omitted_regions'],5000)
        self.assertEqual(sum(e['total'] for e in snap['events'])+snap['omitted_events'],5004)
        self.assertEqual(snap['events'][0]['id'],'R4999')
        self.assertEqual(len(snap['events'][0]['urls']),3)
        self.assertEqual(snap,gdelt.conflict(path,NOW,{f'host{i}.example.org':dict(name=str(i),on=True) for i in range(5)}))

    def test_prefer_listed_links(self):
        f=gdelt.files(INDEX)['export'].read_text().splitlines()[0].split('\t')
        path=self.out/'events'
        with path.open('w') as out:
            for i in range(9):
                f[0],f[33]=str(i),str(i+1)
                f[60]=f'https://unknown{i}.example.org/' if i else 'https://www.bbc.co.uk/story'
                out.write('\t'.join(f)+'\n')
        table={'bbc.co.uk':dict(name='BBC News',on=True)}
        state=gdelt.advance(path,NOW,None,dict(last_slot=f[59],gap_slots=[]),[],table)
        self.assertEqual(len(next(iter(state['links'].values()))),5)
        self.assertEqual(gdelt.display(state,table)['events'][0]['urls'][0]['outlet'],'BBC News')

    def test_disable_on_repeat_and_invalid_directory(self):
        outlet=self.out/'policy.json'
        table=gdelt.directory(DATA/'outlets.json')
        gdelt.publish(INDEX,self.out,NOW,DATA/'previous',DATA/'outlets.json')
        for name in ['local.example.org','desk1.example.org']:
            table[name]['on']=False
        outlet.write_bytes(s.encode(table))
        gdelt.publish(INDEX,self.out,NOW+1000,self.out,outlet)
        gdelt.publish(INDEX,self.out,NOW+2000,self.out,outlet)
        for key in ['conflict','gdelt-state','news']:
            raw=(self.out/(key+'.json')).read_text()
            self.assertNotIn('local.example.org',raw)
            self.assertNotIn('desk1.example.org',raw)
            self.assertEqual(s.read(self.out/(key+'.json'))['generated_at'],s.stamp(NOW))
        outlet.write_bytes(s.encode({'a.b':'x'}))
        with self.assertRaises(ValueError):
            gdelt.publish(INDEX,self.out,NOW+3000,self.out,outlet)
        for key in ['conflict','gdelt-state','news']:
            self.assertTrue(s.read(self.out/(key+'.json.status.json'))['stale'])

    def test_titles(self):
        p=self.out/'headlines'
        row=gdelt.files(INDEX)['gkg'].read_text().splitlines()[0].split('\t')
        row[26]='<PAGE_TITLE><em>Synthetic</em> &amp;amp; '+('x'*300)+'</PAGE_TITLE>'
        p.write_text(('\t'.join(row)+'\n')*2)
        item,=gdelt.news(p,NOW)['events']
        self.assertNotIn('<',item['title'])
        self.assertTrue(item['title'].startswith('Synthetic & '))
        self.assertEqual(len(item['title']),200)
        p.write_text(''.join('\t'.join(row).replace('desk1','desk'+str(i)).replace('Synthetic',str(i))+'\n' for i in range(240)))
        self.assertEqual(len(gdelt.news(p,NOW)['events']),60)
        table={f'desk{i}.example.org':dict(name=str(i),on=True) for i in range(140)}
        data=gdelt.news(p,NOW,table=table)
        self.assertEqual(len(data['events']),200)
        self.assertLessEqual(len(s.encode(data))+1,200000)

    def test_title_join_and_switches(self):
        row=gdelt.files(INDEX)['gkg'].read_text().splitlines()[0].split('\t')
        a,b,c=['https://local.example.org/'+v for v in ('one','two','missing')]
        path=self.out/'20261221014500.gkg.csv'
        t=gdelt.utc(path.name[:14])
        links={'US06':[[3,t,a,None],[2,t,b,None],[1,t,c,None],[1,t-gdelt.SLOT,a,None]]}
        row[7]=row[8]=''
        row[26]='<PAGE_TITLE>&lt;em&gt;Shared&lt;/em&gt;   <b>title</b></PAGE_TITLE>'
        with path.open('w') as f:
            for url in (a,b):
                row[4]=url
                f.write('\t'.join(row)+'\n')
        self.assertFalse(gdelt.news(path,NOW,links=links)['events'])
        self.assertEqual([r[-1] for r in links['US06']],['Shared title','Shared title',None,None])
        table={'bbc.co.uk':dict(name='BBC News',on=True),'off.bbc.co.uk':dict(name='Off',on=False)}
        self.assertEqual(gdelt.publisher('news.bbc.co.uk',table),'BBC News')
        for host in ('off.bbc.co.uk','bbc.co.uk.example.com','evilbbc.co.uk'):
            self.assertIsNone(gdelt.publisher(host,table))
        for url in ('http://bbc.co.uk','https://user@bbc.co.uk','https://:pw@bbc.co.uk'):
            self.assertFalse(gdelt.domain(url))
        row[7]='MILITARY'
        with path.open('w') as f:
            for i in range(15):
                row[4]=f'https://s{i}.bbc.co.uk/story/{i}'
                row[26]=f'<PAGE_TITLE>Story {i}</PAGE_TITLE>'
                f.write('\t'.join(row)+'\n')
        pool=gdelt.news(path,NOW,table=table)
        self.assertEqual(len(pool['events']),10)
        table['bbc.co.uk']['on']=False
        self.assertFalse(gdelt.news([],NOW,pool,table=table)['events'])
        gdelt.publish(INDEX,self.out,NOW,DATA/'previous',DATA/'outlets.json')
        state=s.read(self.out/'gdelt-state.json')
        self.assertTrue(gdelt.display(state,gdelt.directory(DATA/'outlets.json'))['total_links'])
        self.assertEqual(gdelt.display(state,{})['total_links'],0)
        state['links']['US06'][0][3]='Region title'
        end=gdelt.utc(state['last_slot'])+gdelt.SLOT
        replay=gdelt.advance([],NOW,state,dict(last_slot=gdelt.slot_name(end),gap_slots=[]),[])
        visible=gdelt.display(replay,gdelt.directory(DATA/'outlets.json'))
        self.assertEqual(visible['titled_links'],1)
        self.assertEqual(visible['events'][0]['urls'][0]['title'],'Region title')

    def test_consecutive_slots(self):
        from collections import Counter
        from random import Random
        rng=Random(730)
        fields=gdelt.files(INDEX)['export'].read_text().splitlines()[0].split('\t')
        path=self.out/'slot'
        expected=Counter()
        start=NOW-95*gdelt.SLOT
        state=dict(last_slot=gdelt.slot_name(start-gdelt.SLOT))
        for step in range(96):
            now=start+step*gdelt.SLOT
            stamp=gdelt.slot_name(now)
            fields[59]=stamp
            with path.open('w') as out:
                for n in range(1500):
                    # Three coded events from one article are one report.
                    if n%3==0:
                        key='R%03d'%int(653*rng.random()**2)
                        fields[54]=key
                        fields[60]=f'https://host{n%8}.example.org/{key}/{step}/{n}'
                    fields[0]=str(step*1500+n)
                    fields[32]='1'
                    out.write('\t'.join(fields)+'\n')
                    if n%3==0:
                        expected[key]+=1
            state=gdelt.advance(path,now,state,dict(last_slot=stamp,gap_slots=[]),[])
            doc=gdelt.display(state)
            self.assertEqual(doc['slots_observed'],step+1)
            self.assertEqual(doc['reports'],sum(expected.values()))
            self.assertEqual({k:v[0] for k,v in doc['region_totals'].items()},expected)
            self.assertLessEqual(len(s.encode(doc))+1,300000)
            self.assertEqual(len(doc['events']),min(150,len(expected)))
            for event in doc['events']:
                self.assertEqual(event['total'],expected[event['id']])
                if (step+1)%4 in (0,3):
                    self.assertEqual(sum(x or 0 for x in event['trend']),event['total'])
                if step<4:
                    self.assertEqual(event['trend'][-1] is None,step<2)
        self.assertEqual(len(expected),653)
        self.assertEqual(state['totals'][-1][1],1500)
        print('96 slots, regions, state bytes, display bytes:',len(expected),len(s.encode(state))+1,len(s.encode(doc))+1)
        # Expire the oldest bucket and leave the newest hour entirely missing.
        end=NOW+4*gdelt.SLOT
        state=gdelt.advance([],end,state,dict(last_slot=gdelt.slot_name(end),
            gap_slots=[gdelt.slot_name(end-i*gdelt.SLOT) for i in range(4)]),[])
        doc=gdelt.display(state)
        self.assertEqual(doc['slots_observed'],92)
        self.assertEqual(doc['reports'],92*500)
        self.assertIsNone(doc['events'][0]['trend'][-1])

    def test_link_shedding(self):
        from unittest.mock import patch
        for limit in (3,1):
            doc=s.seal(dict(rows=[[0,'XY',1,2,3,4]],links={'XY':['x'*200]*5}))
            with patch.object(gdelt,'STATE_CAP',limit*200+200),patch('builtins.print') as output:
                packed=gdelt.fit_state(doc)
                output.assert_called_with('State link limit per region:',limit)
                self.assertEqual(len(packed['links']['XY']),limit)
                self.assertEqual(packed['rows'],[[0,'XY',1,2,3,4]])

    def test_heavy_state_with_titles_and_pool(self):
        export=self.out/'heavy.tsv'
        articles=self.out/'heavy.gkg'
        event=gdelt.files(INDEX)['export'].read_text().splitlines()[0].split('\t')
        article=gdelt.files(INDEX)['gkg'].read_text().splitlines()[0].split('\t')
        table={f'site{i}.example.org':dict(name=str(i),on=True) for i in range(14)}
        article[7]='MILITARY'
        with export.open('w') as events,articles.open('w') as stories:
            for i in range(36000):
                event[0],event[32],event[54]=str(i),'2','R%03d'%(i%700)
                event[59]=gdelt.slot_name(NOW-(95-i//375)*gdelt.SLOT)
                event[60]=f'https://site{(i//700+i%4)%20}.example.org/reports/{i}'
                events.write('\t'.join(event)+'\n')
                article[1],article[4]=event[59],event[60]
                article[26]='<PAGE_TITLE>'+str(i).ljust(200,'x')+'</PAGE_TITLE>'
                stories.write('\t'.join(article)+'\n')
        old=dict(last_slot=gdelt.slot_name(NOW-gdelt.DAY))
        state=gdelt.advance(export,NOW,old,dict(last_slot=gdelt.slot_name(NOW),gap_slots=[]),[],table)
        state['news']=gdelt.news(articles,NOW,table=table,links=state['links'])['events']
        state.pop('sha256')
        length=len(s.encode(s.seal(state)))+1
        self.assertEqual(len(state['news']),200)
        self.assertEqual(len(state['rows']),36000)
        self.assertEqual(sum(len(group) for group in state['links'].values()),3500)
        self.assertTrue(all(len(item[3])==200 for group in state['links'].values() for item in group))
        self.assertGreater(length,1500000)
        self.assertLessEqual(length,gdelt.STATE_CAP)
        self.assertEqual(gdelt.display(state,table)['reports'],36000)
        print('Heavy state bytes:',length)

    def test_interrupted_publication(self):
        import shutil
        from unittest.mock import patch
        order=['outlets','conflict','news','gdelt-state']
        workflow=Path(__file__).parent/'.github-workflow-earthquakes.yml'
        if not workflow.exists():
            workflow=workflow.parent.parent/'.github/workflows/vigil.yml'
        text=workflow.read_text().split('  gdelt:\n')[1].split('  kev:\n')[0]
        positions=[text.index('RNTO '+key+'.json') for key in order]
        self.assertEqual(positions,sorted(positions))
        self.assertIn('gator3265.hostgator.com',text)
        gdelt.publish(INDEX,self.out,NOW,DATA/'previous',DATA/'outlets.json')
        for cutoff in range(1,len(order)):
            remote=self.out/str(cutoff)
            remote.mkdir()
            shutil.copy(DATA/'previous/gdelt-state.json',remote)
            for key in order[:cutoff]:
                shutil.copy(self.out/(key+'.json'),remote)
            gdelt.publish(INDEX,remote,NOW,remote,DATA/'outlets.json')
            for key in order:
                name=key+'.json'
                self.assertEqual((remote/name).read_bytes(),(self.out/name).read_bytes())
        before={key:(self.out/(key+'.json')).read_bytes() for key in order}
        for cap in ['STATE_CAP','DISPLAY_CAP']:
            with patch.object(gdelt,cap,100),self.assertRaises(ValueError):
                gdelt.publish(INDEX,self.out,NOW,DATA/'previous',DATA/'outlets.json')
            for key,content in before.items():
                self.assertEqual((self.out/(key+'.json')).read_bytes(),content)

    def test_kev(self):
        source=FIX/'synthetic-kev.json'
        doc=kev.normalize(source,NOW)
        self.assertEqual((doc['added7'],doc['added30'],doc['count']),(2,3,4))
        self.assertEqual([e['dateAdded'] for e in doc['events']],['2026-12-20','2026-12-16','2026-12-04'])
        self.assertEqual(s.encode(doc),s.encode(kev.normalize(source,NOW)))
        path=self.out/'large'
        src=s.read(source)
        src['vulnerabilities']=[dict(src['vulnerabilities'][0],cveID=f'CVE-2099-{1000+i}') for i in range(600)]
        src['count']=600
        path.write_text(json.dumps(src))
        self.assertLessEqual(len(s.encode(kev.normalize(path,NOW)))+1,100000)
        dst=self.out/'catalog.json'
        s.publish(source,dst,lambda p:kev.normalize(p,NOW))
        original=dst.read_bytes()
        with self.assertRaises(ValueError):
            s.publish(self.out/'missing',dst,lambda p:kev.normalize(p,NOW))
        self.assertEqual(original,dst.read_bytes())
