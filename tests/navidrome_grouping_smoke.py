"""Optional real Navidrome grouping smoke test, using only generated silent audio.
Run: NAVIDROME_BIN=/path/to/navidrome python tests/navidrome_grouping_smoke.py
"""
import os, socket, sqlite3, subprocess, sys, tempfile, time, uuid
from pathlib import Path
from mutagen import File
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import v78

base=Path(__file__).resolve().parents[1]
binary=os.environ.get('NAVIDROME_BIN','navidrome')
with tempfile.TemporaryDirectory(prefix='mr78-nd-') as folder:
    root=Path(folder);music=root/'music';data=root/'data';data.mkdir()
    cases=[('A','Single One','One','Singles','2017','flac'),('A','Single Two','Two','Singles','2022','mp3'),('A','Single Three','Three','Singles','2025','m4a'),
           ('A','Normal release one','Album song','Same title','2021','flac'),('A','Normal release two','Album song two','Same title','2021','flac'),('B','Single','Four','Singles','2024','flac')]
    for artist,release,title,album,date,fmt in cases:
        p=music/artist/('Singles' if album=='Singles' else release)/(title+'.'+fmt);p.parent.mkdir(parents=True,exist_ok=True)
        subprocess.run(['ffmpeg','-loglevel','error','-f','lavfi','-i','anullsrc=r=44100:cl=mono','-t','1.1','-metadata','artist='+artist,'-metadata','album_artist='+artist,
                        '-metadata','title='+title,'-metadata','album='+album,'-metadata','date='+date,'-y',str(p)],check=True)
        f=File(p,easy=True);f['musicbrainz_albumid']=[str(uuid.uuid4())];f['musicbrainz_trackid']=[str(uuid.uuid4())];f.save()
        if album=='Singles':
            raw=File(p)
            for key in list(raw.tags.keys()):
                if v78.category(key) in ('singles_identity','cleanup_requestarr_id'):del raw[key]
            raw.save()
    cfg=root/'navidrome.toml'
    cfg.write_text(f'MusicFolder = "{music}"\nDataFolder = "{data}"\nEnableExternalServices = false\nLogLevel = "warn"\n'+(base/'navidrome-singles.example.toml').read_text())
    with socket.socket() as sock:sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    with (root/'server.log').open('w+') as log:
        proc=subprocess.Popen([binary,'-c',str(cfg),'--port',str(port),'--address','127.0.0.1'],stdout=log,stderr=log)
        try:
            deadline=time.monotonic()+40;rows=[]
            while time.monotonic()<deadline:
                if proc.poll() is not None:raise RuntimeError('Navidrome exited')
                try:
                    with sqlite3.connect(data/'navidrome.db') as c:
                        files=c.execute('select count(*) from media_file').fetchone()[0]
                        rows=c.execute('select album,album_artist,count(distinct album_id),count(*) from media_file group by album,album_artist order by album,album_artist').fetchall()
                    if files==len(cases):break
                except sqlite3.Error:pass
                time.sleep(.25)
            expected=[('Same title','A',2,2),('Singles','A',1,3),('Singles','B',1,1)]
            assert rows==expected,(rows,expected)
            print('Verified:',rows)
        finally:
            proc.terminate()
            try:proc.wait(5)
            except subprocess.TimeoutExpired:proc.kill();proc.wait()
