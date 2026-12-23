"""Read one response per group. A failure aborts both groups without retry."""
import snapshot as s

SOURCE="CelesTrak"
GROUPS=("stations","visual")


def collect(load,generated):
    events=[]
    for group in GROUPS:
        rows=load(group)
        s.require(isinstance(rows,list),"Expected OMM array")
        for row in rows:
            identity=str(row["NORAD_CAT_ID"])
            s.require(identity.isdigit(),"Invalid catalog ID")
            epoch=row["EPOCH"]
            if not epoch.endswith("Z") and "+" not in epoch:
                epoch+="Z"
            detail=dict(NORAD_CAT_ID=int(identity),EPOCH=epoch,OBJECT_NAME=row["OBJECT_NAME"])
            for name,low,high in (("MEAN_MOTION",.00001,20),("ECCENTRICITY",0,.99999999),
                                  ("INCLINATION",0,180),("RA_OF_ASC_NODE",0,360),
                                  ("ARG_OF_PERICENTER",0,360),("MEAN_ANOMALY",0,360),
                                  ("BSTAR",-100,100),("MEAN_MOTION_DOT",-100,100),
                                  ("MEAN_MOTION_DDOT",-100,100)):
                detail[name]=s.number(row[name],low,high)
            events.append(s.event(identity,row["OBJECT_NAME"],"orbit",epoch,epoch,
                        "https://celestrak.org/satcat/table-satcat.php?CATNR="+identity,SOURCE,detail))
    return s.envelope("celestrak",SOURCE,generated,720,s.latest(events))


def normalize(folder,generated):
    return collect(lambda group:s.read(folder/(group+".json")),generated)


if __name__=="__main__":
    s.cli(normalize)
