"""Real windows of the app for the film: shoot.py main|match|player|library|settings|styles
Needs QT_QPA_PLATFORM=offscreen; player needs a real screen (xvfb-run, QT_QPA_PLATFORM=xcb), FILM and
SUBTITLES (Tears of Steel, mango.blender.org) and N=66 for the pictures of the playing film."""
import os,sys,tempfile,time,json,shutil,signal,traceback; what=sys.argv[1]; HERE=os.path.dirname(os.path.abspath(__file__)); O=HERE+"/shots/"; os.makedirs(O,exist_ok=True)
keep=tempfile.mkdtemp(); os.environ["APPDATA"]=keep; os.environ["PATHRENAMER_CONSOLE_LOG"]="ERROR"; os.environ["QT_SCALE_FACTOR"]=os.environ.get("SCALE","2.4")
sys.path.insert(0,HERE+"/../../src"); signal.alarm(int(os.environ.get("LIMIT","100")))
from pathlib import Path; import main,core,looks,licensing
from PyQt6.QtWidgets import QApplication,QLabel; from PyQt6.QtCore import QPoint
app=QApplication([])
def bad(*e): traceback.print_exception(*e); sys.stderr.flush(); os._exit(1)
sys.excepthook=bad; geo={}
def pump(s=.25,until=lambda:False):
    t=time.time()
    while time.time()-t<s and not until(): app.processEvents(); time.sleep(.004)
def shot(w,n): pump(.12); w.grab().save(O+n+".png")
def rect(w,win,name): p=w.mapTo(win,QPoint(0,0)); geo[name]=[p.x(),p.y(),w.width(),w.height()]
base=dict(main.DEFAULTS,first_run=False,check_updates=False,last_source_folder="",animations=False,root_tv="D:/Media/TV Shows",root_movie="D:/Media/Movies",root_anime="D:/Media/Anime"); main.cfg_save=lambda c:None; main.detect_conflicts=lambda o:[]; C=main.Candidate; inc=Path("D:/Downloads")
def window(kind="movie",style=None,size=(1120,830)):
    cfg=dict(base,media_type=kind); 
    if style: cfg["style"]=style
    main.cfg_load=lambda:dict(cfg); w=main.MainWindow(); w.resize(*size); w.show(); pump(.2); return w
def cand(name,dest,kind,conf=.98,reason="",subs=0):
    c=C(inc/name,dest,kind,conf); c.reason=reason or "Title matches, year matches" if kind=="movie" else reason or "Title and episode match"; c.subtitles=[(inc/(Path(name).stem+s),str(Path(dest).with_suffix(""))+s) for s in (".en.srt",".es.srt")[:subs]]; return c
MOV=[("Dune.Part.Two.2024.2160p.WEB-DL.DDP5.1.H265-FLUX.mkv","Dune Part Two (2024)",1),("Arrival.2016.1080p.BluRay.x264-GRP.mkv","Arrival (2016)",0),("inception_2010_720p_brrip_xvid.avi","Inception (2010)",2),("Interstellar.2014.IMAX.2160p.UHD.HDR.mkv","Interstellar (2014)",0),("Heat.1995.REMASTERED.1080p.x264.mkv","Heat (1995)",0)]
TV=[("severance.s02e07.1080p.web.h264.mkv","Severance (2022)/Season 02/Severance S02E07 - Chikhai Bardo.mkv"),("The.Office.US.S02E01.720p.x264.mkv","The Office (2005)/Season 02/The Office S02E01 - The Dundies.mkv"),("Slow.Horses.S03E05.1080p.WEB-DL.mkv","Slow Horses (2022)/Season 03/Slow Horses S03E05 - Cleaning Up.mkv"),("breaking.bad.302.hdtv.avi","Breaking Bad (2008)/Season 03/Breaking Bad S03E02 - Caballo sin Nombre.mkv")]
AN=[("[Group] Sousou no Frieren - 10 (1080p) [A1B2C3D4].mkv","Frieren (2023)/Season 01/Frieren S01E10 - A Powerful Mage.mkv"),("[Group] One Piece - 1071 [1080p].mkv","One Piece (1999)/Season 01/One Piece S01E1071 - Luffy's Peak Is Attained! Gear 5.mkv"),("[Group] Death Note - 25 [BD 1080p].mkv","Death Note (2006)/Season 01/Death Note S01E25 - Silence.mkv")]
def movies(): return [cand(a,f"{b}/{b} {'2160p' if '2160' in a else '1080p' if '1080' in a else '720p'}{Path(a).suffix}","movie",subs=s) for a,b,s in MOV]
def shows(k): return [cand(a,b,k) for a,b in (TV if k=="tv" else AN)]
def fill(w,cs,n=None):
    n=len(cs) if n is None else n; w.src.blockSignals(True); w.src.setText("D:/Downloads"); w._add_files_to_list([c.source for c in cs]) if w.file_list.count()==0 else None; w._scanning=True; w.table.clear_all(); w._cands=[]
    for c in cs[:n]: w._on_candidate(c)
    w._scanning=False; w.table.refresh_rows(); w._cands=w.table.get_cands(); w._update_summary(); w.btn_rename.setEnabled(n==len(cs)); w.status.showMessage(f"{n} file(s) matched" if n else ""); pump(.15)
def library():
    global d
    import random; os.chdir(tempfile.mkdtemp()); root=Path("D:/Media"); T=root/"TV Shows"; M=root/"Movies"; A=root/"Anime"
    def touch(*n):
        for x in n: x=Path(x); x.parent.mkdir(parents=True,exist_ok=True); x.touch()
    rng=lambda a,b: range(a,b+1)
    touch(*[T/f"The Office (2005)/Season 02/The Office S02E{e:02d}.mkv" for e in rng(1,22) if e not in (5,9,10,11)],*[T/f"The Office (2005)/Season {s:02d}/The Office S{s:02d}E{e:02d}.mkv" for s,n in ((1,6),(3,25)) for e in rng(1,n)])
    touch(*[T/f"Breaking Bad (2008)/Season {s:02d}/Breaking Bad S{s:02d}E{e:02d}.mkv" for s,n in ((1,7),(2,13),(3,13),(4,13),(5,16)) for e in rng(1,n) if (s,e)!=(3,4)],*[T/f"Chernobyl (2019)/Season 01/Chernobyl S01E{e:02d}.mkv" for e in rng(1,5)],*[T/f"Severance (2022)/Season 01/Severance S01E{e:02d}.mkv" for e in rng(1,9) if e!=8]); touch(A/"Death Note (2006)/Season 01/Death Note S01E01.mkv",*[A/f"Death Note (2006)/Season 01/Death Note S01E{e:02d}.mkv" for e in rng(2,37)],M/"Dune (2021)/Dune (2021).mkv",M/"Arrival (2016)/Arrival (2016).mkv")
    base.update(root_tv=str(T),root_movie=str(M),root_anime=str(A)); w=window(); w.btn_checkup.click(); d=w._checkup; d.resize(960,660); pump(.3); d.btn_check.click(); pump(.5); pump(60,lambda:not d.running()); print(d.status.text()); d.tabs.setCurrentIndex(0); t=d.pages[0][0]; from PyQt6.QtWidgets import QTreeWidgetItem
    for i in range(t.topLevelItemCount()):
        it=t.topLevelItem(i); print(it.text(0),it.text(1),it.text(2))
        if "Office" in it.text(0) or "Breaking" in it.text(0) or "Sever" in it.text(0):
            it.setExpanded(True)
            for j in range(it.childCount()): it.child(j).setExpanded("Season 2" in it.child(j).text(0) or "Breaking" in it.text(0) or "Sever" in it.text(0))
    shot(d,"library"); rect(t,d,"tree"); geo["size"]=[d.width(),d.height()]
def film():
    import subtiming,player; tmp=Path(tempfile.mkdtemp())/"Films"; tmp.mkdir(); v=tmp/"Tears of Steel (2012).mkv"; os.symlink(os.environ["FILM"],v); sub=tmp/"Tears of Steel (2012).eng.srt"; sub.write_bytes(subtiming.SubtitleFile(os.environ["SUBTITLES"]).retimed(-7.4))
    w=window(); d=player.TimingDialog(v,w.renamer,core.find_subtitle_siblings(v),None,w,colors=looks.palette_for(dict(base))); d.resize(1000,760); d.show(); grab=lambda n: app.primaryScreen().grabWindow(int(d.winId())).save(O+n+".png")
    pump(40,lambda:d._judged); d.player.pause(); d.player.setPosition(28700); pump(.8); grab("player-found"); print(d.note.text(),d._answer,d.rect()); rect(d.note,d,"note"); rect(d.btn_fix,d,"fix"); geo["size"]=[d.width(),d.height()]
    for k in range(37): f=k/36; f=f*f*(3-2*f); d._set(7.5*f,1.0); pump(.05); grab(f"player-move-{k:02d}")
    d._set(0,1.0); d.btn_fix.click(); pump(.6); grab("player-fixed"); print("|",d.note.text())
    for i in range(int(os.environ.get("N","0"))): d.player.setPosition(28700+i*42); pump(.13); grab(f"play-{i:03d}")
if what=="main":
    w=window(); cs=movies()
    for n in range(6): fill(w,cs,n); shot(w,f"movie-{n}")
    rect(w.file_list,w,"files"); rect(w.table,w,"table"); rect(w.btn_rename,w,"rename"); v=w.table.viewport(); p=v.mapTo(w,QPoint(0,0)); geo["rows"]=[[p.x(),p.y()+w.table.rowViewportPosition(r),v.width(),w.table.rowHeight(r)] for r in range(5)]; geo["cols"]=[[w.table.columnViewportPosition(c),w.table.columnWidth(c)] for c in range(5)]
    for k in ("tv","anime"): x=window(k); fill(x,shows(k)); shot(x,k)
if what=="match":
    w=window(); from PyQt6.QtGui import QPixmap; ms=[dict(title="Pinocchio",year="2022",country="US",rating=5.1,overview="A wooden puppet embarks on a thrilling adventure to become a real boy.",reason="the newest one with this name",poster="/x"),dict(title="Pinocchio",year="2019",country="IT",rating=6.2,overview="In this live-action adaptation of the beloved fairytale, old woodcarver Geppetto fashions a wooden puppet, Pinocchio, who magically comes to life.",poster="/x")]
    posters=iter((1,0)); from PyQt6.QtCore import Qt
    def art(self,label,url): px=QPixmap(HERE+f'/poster{next(posters)}.png'); px=px.scaled(288,432,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation); px.setDevicePixelRatio(2.4); label.setText(''); label.setPixmap(px)
    main.MatchSelectorDialog._load_poster=art
    d=main.MatchSelectorDialog("Pinocchio.1080p.WEB.H264.mkv",ms,w,search=lambda t:[],query="Pinocchio",files=[inc/"Pinocchio.1080p.WEB.H264.mkv"],kind="movie"); d.resize(920,430); d.show(); pump(.3); shot(d,"match"); geo["size"]=[d.width(),d.height()]; from PyQt6.QtWidgets import QPushButton; [rect(b,d,"use%d"%i) for i,b in enumerate(b for b in d.findChildren(QPushButton) if "Use" in b.text())]
if what=="settings":
    w=window(); licensing.POLAR_ORGANIZATION_ID="org"
    for kind in ("plex","jellyfin","emby","kodi"):
        d=main.SettingsDialog(dict(base,media_server=kind,watch_enabled=True,watch_folder="D:/Downloads",watch_auto_rename=True,plex_auto_scan=True,plex_url="http://192.168.1.20:32400",plex_token=main.protect("x"*20),jellyfin_url="http://192.168.1.20:8096",jellyfin_key=main.protect("x"*20),emby_url="http://192.168.1.20:8096",emby_key=main.protect("x"*20),kodi_url="http://192.168.1.30:8080",kodi_user="kodi",kodi_password=main.protect("x"*8)),w,"Automation"); d.resize(860,640); d.show(); d.plex_status.setText(f"Connected to {dict(plex='Plex',jellyfin='Jellyfin',emby='Emby',kodi='Kodi')[kind]}: Movies, TV Shows, Anime."); pump(.2); shot(d,"server-"+kind); rect(d.server_kind,d,"server"); rect(d.plex_status,d,"status"); d.close()
    d=main.SettingsDialog(dict(base,opensubtitles_username="moviefan",opensubtitles_password=main.protect("x"*10),subs_auto=True),w,"Subtitles"); d.resize(860,560); d.os_key.setPlaceholderText("Built in"); d.show(); d.os_status.setText("Signed in. Your account allows 20 downloads a day."); pump(.2); shot(d,"own"); rect(d.subs_how,d,"how"); rect(d.os_user,d,"user"); d.close(); d=main.SettingsDialog(dict(base),w,"Pro"); d.resize(860,560); d.show(); pump(.2); shot(d,"pro"); rect(d.pro_status,d,"pro")
if what=="styles":
    looks_names=[k[0] for k in looks.STYLES]
    for s in looks_names:
        w=window(style=s); fill(w,movies()); shot(w,"style-"+s); w.close()
    geo["styles"]=looks_names
if what=="library": library()
if what=="player": film()
json.dump(geo,open(O+what+".json","w")); print(what,geo); sys.stdout.flush(); os._exit(0)
