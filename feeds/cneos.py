"""Read complete CAD and Sentry snapshots from one local directory."""
from datetime import datetime
from math import sqrt
import re
from urllib.parse import quote
import snapshot as s

AU_KM = 149597870.7
LD_KM = 384400


def normalize(folder, generated):
    cad = s.read(folder/'cad.json')
    sentry = s.read(folder/'sentry.json')
    watch = {r['des'].strip() for r in sentry['data']}
    records = {}
    rows = cad.get('data', [])
    s.require(int(cad['count']) == len(rows), 'Incomplete CAD')
    for row in rows:
        r = dict(zip(cad['fields'], row, strict=True))
        des = r['des'].strip()
        date = r['cd'].strip()
        when = datetime.strptime(date, '%Y-%b-%d %H:%M').isoformat()
        au = s.number(float(r['dist']), 0, 1)
        km = au * AU_KM
        speed = s.number(float(r['v_rel']), 0, 1000)
        h = None if r['h'] is None else s.number(float(r['h']), -50, 100)
        diameter = None if r['diameter'] is None else s.number(float(r['diameter']), 0, 100000)
        estimate = [round(1329 * 10**(-h/5) / sqrt(p), 6) for p in (.25,.05)] if h is not None else None
        kind = 'comet' if re.match(r'^(?:[CPDXAI]/|\d+[PD](?:$|/|-))',des) else 'asteroid'
        key = des+' '+date
        records[key] = dict(id=key,title=r['fullname'].strip() or des,designation=des,
            occurred_at=date, updated_at=s.stamp(generated), sort_time=when,
            dist_au=au,dist_km=round(km,2),dist_ld=round(km/LD_KM,6),
            v_rel_kms=speed,h=h,diameter_km=diameter,diameter_est_km=estimate,
            sentry=des in watch,kind=kind,url='https://ssd.jpl.nasa.gov/tools/sbdb_lookup.html#/?sstr='+quote(des,safe=''),
            detail=dict(time_scale='TDB as supplied by JPL, approximately UTC within a minute',
                        estimate='Estimated from H using albedo 0.25 to 0.05'))
    events = sorted(records.values(),key=lambda e:(e['sort_time'],e['id']))
    return s.envelope('close_approaches','NASA/JPL CNEOS',generated,2880,events)


if __name__=='__main__':
    s.cli(normalize)
