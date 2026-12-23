"""All HTML for leavetime: shared styles, login page, dashboard and settings."""
from __future__ import annotations

import html
from datetime import datetime, timedelta

import leavetime as lt
import settings as sf

LEAFLET_CSS = '<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">'
LEAFLET_JS = '<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>'

CSS = """
:root{--bg:#eef3f7;--ink:#16222e;--mute:#5d6e7e;--line:#d3dde6;--card:#fff;--accent:#0079b8;--onaccent:#fff;
 --accentbg:#d9ecf7;--warn:#a4570a;--warnbg:#fff1dc}
@media (prefers-color-scheme:dark){:root{--bg:#0d1824;--ink:#e6eef5;--mute:#8da0b2;--line:#233446;--card:#13222f;
 --accent:#62c3f0;--onaccent:#06131d;--accentbg:#17384d;--warn:#f3c47b;--warnbg:#3a2a12}
 .leaflet-tile-pane{filter:invert(1) hue-rotate(180deg) brightness(.9) contrast(.9)}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.5 "Avenir Next","Segoe UI",system-ui,sans-serif;
 padding:max(20px,env(safe-area-inset-top)) 20px max(32px,env(safe-area-inset-bottom))}
.wrap{max-width:980px;margin:0 auto}
main.narrow{max-width:380px;margin:12vh auto 0}
h1{font-size:1rem;font-weight:600;color:var(--mute);margin:0}
h1.brand{font-size:1.4rem;color:var(--ink);margin-bottom:20px}
h2{font-size:1.05rem;margin:36px 0 8px}
a{color:var(--accent)}
.bar{display:flex;justify-content:space-between;align-items:center;margin-bottom:18px}
.bar .back{color:var(--accent)}

.menu{position:relative}
.menu summary{list-style:none;cursor:pointer;width:44px;height:44px;margin-right:-10px;border-radius:50%;display:grid;place-items:center;color:var(--mute)}
.menu summary::-webkit-details-marker{display:none}
.menu summary:hover,.menu[open] summary{background:var(--card);color:var(--ink)}
.menu .panel{position:absolute;right:0;top:50px;width:min(350px,calc(100vw - 40px));background:var(--card);border:1px solid var(--line);
 border-radius:10px;padding:16px;box-shadow:0 10px 32px rgba(0,0,0,.18);z-index:2000}
.panel p{margin:0 0 10px}
.panel .mute{color:var(--mute);font-size:.85rem}
.panel hr{border:0;border-top:1px solid var(--line);margin:14px 0 6px}
.panel .item{display:block;width:100%;text-align:left;padding:8px 0;color:var(--ink);text-decoration:none;font-weight:500;background:none;border:0;border-radius:0;cursor:pointer;font:inherit}
.panel form{margin:0}

.grid{display:grid;gap:26px;grid-template-columns:1fr}
@media (min-width:800px){.grid{grid-template-columns:minmax(0,1fr) minmax(0,1fr);align-items:start}}
.hero{padding:4px 0 8px}
.hero .when{color:var(--mute);margin:0}
.hero .time{font-size:clamp(4.5rem,26vw,7.5rem);font-weight:700;letter-spacing:-.03em;line-height:1;color:var(--accent);
 font-variant-numeric:tabular-nums;margin:4px 0 10px}
.hero .what{margin:0;font-size:1.1rem}
.hero .sub{margin:2px 0 0;color:var(--mute)}
.alarm{display:inline-block;margin:18px 0 0;padding:8px 16px;border-radius:999px;background:var(--accentbg);font-size:1.05rem}
.alarm b{font-variant-numeric:tabular-nums}
.hero .sub2{margin:8px 0 0;color:var(--mute)}

.mapcard{border:1px solid var(--line);border-radius:10px;overflow:hidden;background:var(--card)}
.maphead{display:flex;justify-content:space-between;align-items:center;gap:8px 14px;flex-wrap:wrap;padding:10px 12px}
.seg{display:inline-flex;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.seg button{background:none;color:var(--ink);border:0;border-radius:0;padding:6px 12px;font-weight:500;font-size:.9rem}
.seg button[aria-pressed=true]{background:var(--accent);color:var(--onaccent)}
#mapstatus{color:var(--mute);font-size:.85rem}
#map{height:270px;background:var(--bg)}
.legend{display:flex;gap:16px;flex-wrap:wrap;padding:9px 12px;font-size:.82rem;color:var(--mute)}
.legend i{display:inline-block;width:18px;height:4px;border-radius:2px;margin-right:6px;vertical-align:middle}

ul.list{list-style:none;margin:0;padding:0}
ul.list li{display:grid;grid-template-columns:5.2rem 1fr;gap:12px;padding:12px 0;border-bottom:1px solid var(--line)}
.list .t{font-weight:700;font-size:1.25rem;font-variant-numeric:tabular-nums}
.list .d{color:var(--mute);font-size:.85rem}
.list .m{color:var(--mute);font-size:.9rem}
.note{background:var(--warnbg);color:var(--warn);padding:10px 14px;border-radius:8px;margin:0 0 20px}
.note a{color:inherit;font-weight:600}
.box{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px}
input.url{width:100%;font:inherit;font-size:.85rem;padding:9px 10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--ink)}
a.btn,button{display:inline-block;font:inherit;font-weight:600;color:var(--onaccent);background:var(--accent);border:0;border-radius:6px;padding:9px 14px;text-decoration:none;cursor:pointer}
button.mini{background:none;color:var(--accent);border:1px solid var(--line);padding:5px 10px;font-weight:500;font-size:.85rem;margin:0 8px 14px 0}
a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,summary:focus-visible,textarea:focus-visible{outline:3px solid var(--accent);outline-offset:2px}
details.more{margin-top:28px;color:var(--mute)}
details.more li{margin:4px 0}
footer{margin-top:34px;color:var(--mute);font-size:.85rem}

.f{display:block;margin:0 0 14px}
.f>span{display:block;font-weight:600;margin-bottom:4px}
.f input,.f select,.f textarea{width:100%;font:inherit;font-size:1rem;padding:10px;border:1px solid var(--line);border-radius:6px;background:var(--card);color:var(--ink)}
.f small{display:block;color:var(--mute);font-size:.85rem;margin-top:4px}
.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px}
fieldset.pcard{border:1px solid var(--line);border-radius:8px;padding:14px 16px 4px;margin:0 0 16px;background:var(--card);min-width:0}
.pcard legend{font-weight:700;padding:0 6px}
.pcard details{margin:0 0 14px;color:var(--mute)}
.pcard details summary{cursor:pointer;margin-bottom:8px}
.savebar{position:sticky;bottom:0;margin-top:18px;padding:12px 0 max(14px,env(safe-area-inset-bottom));background:var(--bg);
 border-top:1px solid var(--line);display:flex;gap:16px;align-items:center;z-index:5}
details.sect{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:0 0 12px}
details.sect>summary{position:relative;list-style:none;cursor:pointer;padding:14px 46px 14px 16px;border-radius:10px}
details.sect>summary::-webkit-details-marker{display:none}
details.sect>summary::after{content:"";position:absolute;right:18px;top:50%;width:8px;height:8px;margin-top:-6px;
 border-right:2px solid var(--mute);border-bottom:2px solid var(--mute);transform:rotate(45deg);transition:transform .15s}
details.sect[open]>summary::after{transform:rotate(-135deg);margin-top:-2px}
.st{display:block;font-weight:700;font-size:1.05rem}
.ss{display:block;color:var(--mute);font-size:.88rem;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.sbody{padding:16px 16px 4px;border-top:1px solid var(--line)}
.sbody>.lead:first-child{margin-top:0}
.errs{margin:6px 0 0;padding-left:20px}
.lead{color:var(--mute);margin:0 0 14px}
.check{display:flex;gap:12px;align-items:flex-start;margin:0 0 14px;cursor:pointer}
.check input{width:22px;height:22px;margin:2px 0 0;flex:none;accent-color:var(--accent)}
.check span{font-weight:600}
.check small{display:block;color:var(--mute);font-size:.85rem;font-weight:400}
#pushbox p{margin:0 0 10px}#pushbox .mute{color:var(--mute);font-size:.88rem}
#pushbox button{margin:0 8px 8px 0}
[hidden]{display:none!important}
"""

CLOSE_MENU_JS = """<script>document.addEventListener('click',function(e){var m=document.querySelector('.menu');
if(m&&m.open&&!m.contains(e.target))m.open=false;});</script>"""

MAP_JS = """<script>
(function(){
var el=document.getElementById('map'),status=document.getElementById('mapstatus');
if(!el)return;
if(!window.L){status.textContent='The map could not load.';return;}
var map=L.map(el,{scrollWheelZoom:false});
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{maxZoom:18,attribution:'&copy; OpenStreetMap contributors'}).addTo(map);
map.setView([52.0,4.7],8);
var layer=L.layerGroup().addTo(map);
var colors={NORMAL:'#2e9e5b',SLOW:'#e8962e',TRAFFIC_JAM:'#d33b3b'},unknown='#5d8fb0';
var buttons=document.querySelectorAll('.seg button');
function load(mode){
  buttons.forEach(function(b){b.setAttribute('aria-pressed',b.dataset.mode===mode?'true':'false');});
  status.textContent='Loading route…';
  fetch('/api/route.json?mode='+mode,{credentials:'same-origin'})
   .then(function(r){return r.json();})
   .then(function(d){
     if(d.error){status.textContent=d.error;return;}
     layer.clearLayers();var all=[];
     d.segments.forEach(function(s){
       L.polyline(s.points,{color:colors[s.speed]||unknown,weight:6,opacity:.95,lineCap:'round'}).addTo(layer);
       all=all.concat(s.points);});
     if(all.length){
       L.circleMarker(all[0],{radius:7,color:'#fff',weight:2,fillColor:'#16222e',fillOpacity:1}).addTo(layer);
       L.circleMarker(all[all.length-1],{radius:7,color:'#fff',weight:2,fillColor:'#0079b8',fillOpacity:1}).addTo(layer);
       map.fitBounds(L.latLngBounds(all),{padding:[24,24]});}
     status.textContent=d.summary;})
   .catch(function(){status.textContent='Could not load the route.';});
}
buttons.forEach(function(b){b.addEventListener('click',function(){load(b.dataset.mode);});});
load('leave');
})();
</script>"""

MOVE_JS = """<script>
document.addEventListener('click',function(e){var b=e.target.closest('[data-move]');if(!b)return;
var c=b.closest('.pcard'),p=c.previousElementSibling,n=c.nextElementSibling;
if(b.dataset.move==='up'&&p&&p.classList.contains('pcard'))c.parentNode.insertBefore(c,p);
if(b.dataset.move==='down'&&n&&n.classList.contains('pcard'))c.parentNode.insertBefore(n,c);});
</script>"""

SECTION_JS = """<script>
(function(){function go(){var id=location.hash.slice(1);if(!id)return;var el=document.getElementById(id);
if(el&&el.tagName==='DETAILS'){el.open=true;el.scrollIntoView();}}
window.addEventListener('hashchange',go);go();})();
</script>"""

COUNTDOWN_JS = """<script>
(function(){
var el=document.getElementById('countdown');if(!el)return;
var t=Date.parse(el.dataset.leave);if(isNaN(t))return;
var loaded=Date.now();
function fmt(mins){
  if(mins>=48*60)return Math.floor(mins/1440)+' days';
  var h=Math.floor(mins/60),m=mins%60;
  return h===0?m+' min':(m===0?h+' h':h+' h '+m+' min');}
function tick(){
  var ms=t-Date.now();
  if(ms<=0){el.textContent='Leave time has passed';return;}
  var mins=Math.floor(ms/60000);
  el.textContent=mins<1?'in less than a minute':'in '+fmt(mins);}
tick();setInterval(tick,10000);
document.addEventListener('visibilitychange',function(){
  if(document.visibilityState!=='visible')return;
  if(Date.now()-loaded>120000){location.reload();}else{tick();}});
window.addEventListener('pageshow',tick);
})();
</script>"""

GEAR = ('<svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/>'
        '<path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 '
        '1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 '
        '2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9 '
        '1.65 1.65 0 0 0 4.27 7.18l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3 '
        'a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06 '
        'a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>')


SW_JS = """self.addEventListener('install',function(){self.skipWaiting();});
self.addEventListener('activate',function(e){e.waitUntil(self.clients.claim());});
self.addEventListener('push',function(e){
  var d={};try{d=e.data.json();}catch(x){d={body:e.data?e.data.text():''};}
  var o={body:d.body||'',icon:'/static/icon-192.png',badge:'/static/icon-192.png',data:{url:d.url||'/'}};
  if(d.tag){o.tag=d.tag;o.renotify=true;}
  e.waitUntil(self.registration.showNotification(d.title||'Leave for work',o));
});
self.addEventListener('notificationclick',function(e){
  e.notification.close();
  var url=(e.notification.data&&e.notification.data.url)||'/';
  e.waitUntil(self.clients.matchAll({type:'window',includeUncontrolled:true}).then(function(list){
    for(var i=0;i<list.length;i++){if('focus' in list[i]){return list[i].focus();}}
    return self.clients.openWindow(url);
  }));
});
"""

PUSH_JS = """<script>
(function(){
var box=document.getElementById('pushbox');if(!box)return;
var $=function(i){return document.getElementById(i);};
var stateEl=$('pushstate'),noteEl=$('pushnote'),bEnable=$('pushenable'),bTest=$('pushtest'),bDisable=$('pushdisable');
var ios=/iPhone|iPad|iPod/.test(navigator.userAgent)||(navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);
var standalone=navigator.standalone===true||window.matchMedia('(display-mode: standalone)').matches;
var supported='serviceWorker' in navigator&&'PushManager' in window&&'Notification' in window;
function key(s){var p='='.repeat((4-s.length%4)%4),b=(s+p).replace(/-/g,'+').replace(/_/g,'/'),r=atob(b),o=new Uint8Array(r.length);for(var i=0;i<r.length;i++)o[i]=r.charCodeAt(i);return o;}
function post(u,b){return fetch(u,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(b||{})}).then(function(r){return r.json();});}
function show(on){[bEnable,bTest,bDisable].forEach(function(b){b.hidden=on.indexOf(b)<0;});}
async function current(){var reg=await navigator.serviceWorker.getRegistration('/');return reg?reg.pushManager.getSubscription():null;}
async function update(){
  show([]);
  if(!supported){
    stateEl.textContent=ios&&!standalone?'To get notifications, add this page to your Home Screen first.':'This browser does not support push notifications.';
    if(ios&&!standalone)noteEl.textContent='In Safari tap the Share button, choose Add to Home Screen, then open Leave from your Home Screen, sign in again and come back to this page.';
    return;}
  if(Notification.permission==='denied'){stateEl.textContent='Notifications are blocked for this app. Allow them in iPhone Settings, Notifications.';return;}
  var sub=await current(),n=parseInt(box.dataset.devices||'0',10);
  if(sub){stateEl.textContent='Notifications are on for this device.'+(n>1?' ('+n+' devices in total)':'');show([bTest,bDisable]);}
  else{stateEl.textContent='Notifications are off for this device.'+(n>0?' ('+n+' other device'+(n>1?'s are':' is')+' turned on)':'');show([bEnable]);}
}
bEnable.addEventListener('click',async function(){
  noteEl.textContent='';
  try{
    var perm=await Notification.requestPermission();
    if(perm!=='granted'){await update();return;}
    var reg=await navigator.serviceWorker.register('/sw.js');await navigator.serviceWorker.ready;
    var sub=await reg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key(box.dataset.key)});
    var r=await post('/api/push/subscribe',{subscription:sub.toJSON()});
    if(r.error)noteEl.textContent=r.error;else box.dataset.devices=r.devices;
  }catch(e){noteEl.textContent='Could not turn on notifications: '+e.message;}
  update();});
bTest.addEventListener('click',async function(){
  noteEl.textContent='Sending…';
  try{var r=await post('/api/push/test');
    noteEl.textContent=r.sent?'Sent. It should arrive within a few seconds.':'Nothing could be sent'+(r.error?': '+r.error:'. Try turning notifications off and on again for this device.');
  }catch(e){noteEl.textContent='Could not send: '+e.message;}});
bDisable.addEventListener('click',async function(){
  try{var sub=await current();if(sub){await post('/api/push/unsubscribe',{endpoint:sub.endpoint});await sub.unsubscribe();}}catch(e){}
  box.dataset.devices=Math.max(0,parseInt(box.dataset.devices||'1',10)-1);noteEl.textContent='';update();});
update();
})();
</script>"""


def esc(x) -> str:
    return html.escape(str(x))


def shell(title: str, body: str, head: str = "", tail: str = "") -> str:
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="#0d1824">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Leave">
<link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/static/icon-180.png">
<link rel="icon" href="/static/icon-192.png">
<title>{esc(title)}</title>{head}<style>{CSS}</style></head><body><div class="wrap">{body}</div>{tail}</body></html>"""


def fmt_in(delta: timedelta) -> str:
    mins = int(delta.total_seconds() // 60)
    if mins < 48 * 60:
        return lt.fmt_duration(max(mins, 0))
    return f"{mins // 1440} days"


# --------------------------------------------------------------------------- #
# Login
# --------------------------------------------------------------------------- #
def login_page(error: str = "", nxt: str = "/") -> str:
    err = f'<p class="note">{esc(error)}</p>' if error else ""
    return shell("Sign in", f"""<main class="narrow"><h1 class="brand">Leave for work</h1>{err}
<form method="post" action="/login" class="box">
<input type="text" name="username" value="leavetime" autocomplete="username" hidden>
<label class="f"><span>Password</span><input type="password" name="password" autocomplete="current-password" autofocus required></label>
<input type="hidden" name="next" value="{esc(nxt)}">
<button type="submit">Sign in</button></form></main>""")


# --------------------------------------------------------------------------- #
# Dashboard
# --------------------------------------------------------------------------- #
def alarm_block(adv: dict) -> str:
    if adv["kind"] == "alarm":
        return (f'<p class="alarm">Set alarm at <b>{adv["alarm"]:%H:%M}</b></p>'
                f'<p class="sub2">Start getting ready at {adv["start"]:%H:%M}</p>')
    return f'<p class="alarm">Start getting ready at <b>{adv["start"]:%H:%M}</b></p>'


def row_label(d) -> str:
    return f"{d.profile.name.capitalize()} {d.ref}" if d.ref != d.title else d.title


def menu(feed_url: str) -> str:
    webcal = "webcal://" + feed_url.split("://", 1)[1]
    return f"""<details class="menu"><summary aria-label="Menu and settings">{GEAR}</summary>
<div class="panel">
<p><b>Add to your iPhone calendar</b></p>
<p class="mute">Subscribe once and your get-ready and leave times stay up to date, each with an alert.</p>
<p><a class="btn" href="{esc(webcal)}">Subscribe in Calendar</a></p>
<p class="mute">Or copy this link into Settings, Calendar, Accounts, Add Account, Other, Add Subscribed Calendar:</p>
<input class="url" readonly value="{esc(feed_url)}" onclick="this.select()">
<hr>
<a class="item" href="/settings#notifications">Notifications</a>
<a class="item" href="/settings">All settings</a>
<form method="post" action="/refresh"><button class="item">Refresh now</button></form>
<form method="post" action="/logout"><button class="item">Sign out</button></form>
</div></details>"""


def dashboard(*, now: datetime, items: list, unmatched: list, updated, error: str | None,
              mock: bool, feed_url: str) -> str:
    notes = ""
    if error:
        notes += f'<p class="note">{esc(error)} <a href="/settings">Open settings</a></p>'
    if mock:
        notes += ('<p class="note">Traffic is simulated (test mode). '
                  '<a href="/settings">Choose Google in settings</a> for real traffic and the real route.</p>')
    if updated is None and not error:
        notes += '<p class="note">Loading your roster. Reload in a moment.</p>'

    if items:
        first = items[0]
        p, adv = first["plan"], first["adv"]
        d = p.duty
        if p.leave > now:
            sub = "in less than a minute" if (p.leave - now) < timedelta(minutes=1) else f"in {fmt_in(p.leave - now)}"
        else:
            sub = "Leave time has passed"
        hero = f"""<section class="hero">
<p class="when">{p.leave:%A %d %B}</p>
<p class="time">{p.leave:%H:%M}</p>
<p class="what">Leave home &middot; <span id="countdown" data-leave="{p.leave.isoformat()}">{sub}</span></p>
<p class="sub">Report {d.report:%H:%M} &middot; {esc(d.ref)} &middot; {lt.fmt_duration(p.drive_min)} drive</p>
{alarm_block(adv)}</section>"""
        mapcard = f"""<section class="mapcard" aria-label="Route">
<div class="maphead"><div class="seg" role="group" aria-label="Traffic view">
<button type="button" data-mode="leave" aria-pressed="true">Expected at {p.leave:%H:%M}</button>
<button type="button" data-mode="now" aria-pressed="false">Right now</button></div>
<span id="mapstatus" aria-live="polite">Loading route…</span></div>
<div id="map" role="img" aria-label="Map of your driving route"></div>
<div class="legend"><span><i style="background:#2e9e5b"></i>Flowing</span>
<span><i style="background:#e8962e"></i>Slow</span><span><i style="background:#d33b3b"></i>Heavy</span></div></section>"""
        rows = ""
        for it in items[1:]:
            q, a = it["plan"], it["adv"]
            dd = q.duty
            tip = f"Alarm {a['alarm']:%H:%M}" if a["kind"] == "alarm" else f"Get ready {a['start']:%H:%M}"
            rows += (f'<li><div><div class="t">{q.leave:%H:%M}</div><div class="d">{q.leave:%a %d %b}</div></div>'
                     f'<div>{esc(row_label(dd))}<div class="m">Report {dd.report:%H:%M} &middot; '
                     f'{lt.fmt_duration(q.drive_min)} drive &middot; {tip}</div></div></li>')
        later = f'<h2>Later</h2><ul class="list">{rows}</ul>' if rows else ""
        top = f'<div class="grid">{hero}{mapcard}</div>'
    else:
        top = '<section class="hero"><p class="what">No duties found in the coming days.</p></section>'
        later = ""

    unm = ""
    if unmatched:
        li = "".join(f"<li>{u.start:%a %d %b %H:%M} &middot; {esc(u.title)}</li>" for u in unmatched)
        unm = (f'<details class="more"><summary>{len(unmatched)} calendar event(s) not recognised as duties</summary>'
               f'<ul>{li}</ul><p>If one needs a leave time, add a duty type or keyword in '
               f'<a href="/settings">settings</a>.</p></details>')

    upd = f"Updated {updated:%a %d %b %H:%M}" if updated else "Not updated yet"
    body = f"""<div class="bar"><h1>Leave for work</h1>{menu(feed_url)}</div>{notes}{top}{later}{unm}
<footer>{upd}. Traffic estimates are rechecked more often as the day gets closer.</footer>"""
    head = '<meta http-equiv="refresh" content="300">' + (LEAFLET_CSS if items else "")
    tail = CLOSE_MENU_JS + ((COUNTDOWN_JS + LEAFLET_JS + MAP_JS) if items else "")
    return shell("Leave home", body, head, tail)


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #
def tz_select(current: str) -> str:
    groups = sf.timezone_groups()
    known = {v for _, items in groups for v, _ in items}
    html_ = "" if (not current or current in known) else \
        f'<option value="{esc(current)}" selected>{esc(current)} (current)</option>'
    for region, items in groups:
        opts = "".join(f'<option value="{esc(v)}"{" selected" if v == current else ""}>{esc(label)}</option>'
                       for v, label in items)
        html_ += f'<optgroup label="{esc(region)}">{opts}</optgroup>'
    return ('<label class="f"><span>Timezone</span><select name="timezone">' + html_ +
            '</select><small>Used to read your roster times and to show leave times.</small></label>')


def settings_page(s: dict, errors: list[str] | None, *, env_url: bool, has_url: bool,
                  key_note: str, can_change_pw: bool, push_key: str = "", devices: int = 0,
                  feed_url: str = "") -> str:
    g, d, w, nt = s["general"], s["defaults"], s["wake"], s["notify"]
    open_all = bool(errors)          # with errors, show everything so nothing is hidden
    num = 'inputmode="numeric" pattern="[0-9]*"'

    def as_int(v) -> int:
        try:
            return int(v)
        except (TypeError, ValueError):
            return 0

    def check(name, label, on, help=""):
        h = f"<small>{help}</small>" if help else ""
        return (f'<label class="check"><input type="checkbox" name="{name}" value="1"{" checked" if on else ""}>'
                f'<span>{label}{h}</span></label>')

    def field(label, name, value, help="", extra=""):
        h = f"<small>{help}</small>" if help else ""
        return f'<label class="f"><span>{label}</span><input name="{name}" value="{esc(value)}" {extra}>{h}</label>'

    def select(label, name, options, current, help=""):
        opts = "".join(f'<option value="{k}"{" selected" if str(k) == str(current) else ""}>{esc(v)}</option>'
                       for k, v in options)
        h = f"<small>{help}</small>" if help else ""
        return f'<label class="f"><span>{label}</span><select name="{name}">{opts}</select>{h}</label>'

    def section(sid, title, summary, inner):
        return (f'<details class="sect" id="{sid}"{" open" if open_all else ""}><summary>'
                f'<span class="st">{esc(title)}</span><span class="ss">{esc(summary)}</span></summary>'
                f'<div class="sbody">{inner}</div></details>')

    def card(p):
        title = esc(p["name"]) if p["name"] else "New duty type"
        return f"""<fieldset class="pcard"><legend>{title}</legend>
<button type="button" class="mini" data-move="up">Move up</button><button type="button" class="mini" data-move="down">Move down</button>
{field("Name", "p_name", p["name"], "Shown in the calendar event, for example flight or sim", 'autocapitalize="none"')}
{select("Recognise an event when its title", "p_mode", sf.MODES, p["mode_choice"])}
{field("Keywords", "p_keywords", ", ".join(p["keywords"]),
       "Separate with commas, for example LOE, LPC, OPC. Capital letters don't matter and whole words only.",
       'autocapitalize="none" autocorrect="off" spellcheck="false"')}
{field("Destination address", "p_dest", p["destination"])}
{field("Starting address", "p_origin", p["origin"], "Leave empty to start from home")}
<div class="pair">{field("Buffer after driving (min)", "p_buffer", p["buffer_min"], "Parking, bus, walking", num + f' placeholder="{esc(d["buffer_min"])}"')}
{field("Safety margin (min)", "p_safety", p["safety_min"], "For traffic surprises", num + f' placeholder="{esc(d["safety_min"])}"')}</div>
<details><summary>Custom pattern (advanced)</summary>
{field("Pattern", "p_match", p["match"], "A regular expression. Only used when the keywords box is empty.",
       'autocapitalize="none" autocorrect="off" spellcheck="false"')}</details>
<label class="f"><span>Remove this duty type?</span><select name="p_action"><option value="keep">Keep it</option><option value="delete">Delete it</option></select></label>
</fieldset>"""

    blank = {"name": "", "keywords": [], "mode_choice": "contains", "match": "", "destination": "",
             "origin": "", "buffer_min": "", "safety_min": ""}
    cards = "".join(card(p) for p in s["profiles"]) + card(blank)

    if env_url:
        url_field = ('<p class="f"><span>Roster link</span><small>Set through the ROSTER_URL variable on the '
                     'container. Change it there.</small></p>')
    else:
        ph = "A link is saved. Leave empty to keep it." if has_url else "https://… or webcal://…"
        url_field = field("Roster link", "roster_url", "", "Your roster calendar link. It stays on this server.",
                          f'type="password" placeholder="{ph}" autocomplete="off"')

    if can_change_pw:
        pw = f"""<p class="lead">Leave these empty to keep your current password.</p>
{field("Current password", "current_password", "", "", 'type="password" autocomplete="current-password"')}
<div class="pair">{field("New password", "new_password", "", "At least 8 characters", 'type="password" autocomplete="new-password"')}
{field("New password again", "new_password2", "", "", 'type="password" autocomplete="new-password"')}</div>"""
    else:
        pw = ('<p class="lead">The password is set through the LEAVETIME_PASSWORD variable on the container. '
              'Change it there.</p>')

    webcal = ("webcal://" + feed_url.split("://", 1)[1]) if feed_url else ""
    feed_box = (f'<p><a class="btn" href="{esc(webcal)}">Subscribe in Calendar</a></p>'
                f'<label class="f"><span>Calendar link</span><input readonly value="{esc(feed_url)}" onclick="this.select()">'
                f'<small>Anyone with this link can see your leave times, so keep it private.</small></label>') if feed_url else ""

    err = ""
    if errors:
        err = ('<div class="note"><b>Not saved.</b><ul class="errs">'
               + "".join(f"<li>{esc(e)}</li>" for e in errors) + "</ul></div>")

    # ---- one-line summaries shown on each collapsed section ----------------------------
    roster_state = "roster link set" if (env_url or has_url) else "no roster link yet"
    sum_home = f"{s['home']['address'] or 'No home address'} · {roster_state}"
    sum_wake = (f"Usual wake-up {w['time']} · " if w["time"] else "") + \
        f"{w['wake_min']} min to wake up · {w['ready_min']} min to get ready"
    sum_duty = ", ".join(p["name"] for p in s["profiles"]) or "None yet"
    rounding = f"rounded to {g['round_minutes']} min" if as_int(g["round_minutes"]) > 1 else "no rounding"
    sum_traffic = (f"{'Google Maps' if s['routing']['provider'] == 'google' else 'Test mode'} · buffer "
                   f"{d['buffer_min']} min · safety {d['safety_min']} min · {rounding}")
    lead = as_int(g["alarm_lead_min"])
    sum_cal = (("Alert at the leave time" if lead == 0 else f"Alert {lead} min before leaving") +
               " · get-ready events " + ("on" if g["feed_get_ready"] else "off"))
    kinds_on = sum(1 for k in ("heads_up", "ready", "leave", "changes") if nt[k])
    sum_notify = ("Paused" if not nt["enabled"] else f"{kinds_on} of 4 message types on") + \
        f" · {devices} device{'' if devices == 1 else 's'}"
    sum_pw = "Change your sign-in password" if can_change_pw else "Set through LEAVETIME_PASSWORD"
    sum_adv = f"{g['timezone']} · {g['lookahead_days']} days ahead · check every {g['refresh_minutes']} min"

    sections = [
        section("home-roster", "Home and roster", sum_home,
                field("Home address", "home", s["home"]["address"], "Where you start driving from",
                      'autocomplete="off"') + url_field),
        section("getting-up", "Getting up", sum_wake, f"""<p class="lead">Used to show when to set your alarm or start getting ready before each duty.</p>
<label class="f"><span>Usual wake-up time on days off</span><input type="time" name="wake_time" value="{esc(w['time'])}"><small>Leave empty to only show when to start getting ready.</small></label>
<div class="pair">{field("Time to wake up (min)", "wake_min", w["wake_min"], "From the alarm until you can start getting ready", num)}
{field("Time to get ready (min)", "ready_min", w["ready_min"], "From starting to get ready until you walk out the door", num)}</div>"""),
        section("duty-types", "Duty types", sum_duty, f"""<p class="lead">Events are checked from top to bottom and the first match wins, so keep specific types such as the simulator above general ones. Empty buffer fields use the defaults under Traffic and timing.</p>
{cards}"""),
        section("traffic", "Traffic and timing", sum_traffic, f"""{select("Traffic source", "provider", sf.PROVIDERS, s["routing"]["provider"], key_note)}
<div class="pair">{field("Default buffer after driving (min)", "buffer_min", d["buffer_min"], "Parking, bus, walking to the report desk", num)}
{field("Default safety margin (min)", "safety_min", d["safety_min"], "Extra time for traffic surprises", num)}</div>
{select("Round times down to", "round_minutes", sf.ROUND_OPTIONS, g["round_minutes"],
        "Applies to the leave time, the alarm and the start-getting-ready time. Rounds down so you are never late. Drive times stay exact.")}"""),
        section("calendar", "Calendar feed", sum_cal, f"""{check("feed_get_ready", "Add get-ready events",
        g["feed_get_ready"], "Adds a “Wake up and get ready” event (or “Get ready” when no alarm is needed) before each “Leave home” event, with an alert when it starts.")}
{field("Leave-home alert lead time (min)", "alarm_lead_min", g["alarm_lead_min"], "Minutes before the leave time that its alert goes off. 0 alerts at the leave time.", num)}
{feed_box}"""),
        section("notifications", "Notifications", sum_notify, f"""<p class="lead">Push notifications to your phone. On iPhone they only work once this page is added to your Home Screen.</p>
<div class="box" id="pushbox" data-key="{esc(push_key)}" data-devices="{devices}">
<p id="pushstate">Checking this device…</p>
<div><button type="button" id="pushenable" hidden>Turn on for this device</button>
<button type="button" id="pushtest" hidden>Send a test notification</button>
<button type="button" id="pushdisable" class="mini" hidden>Turn off for this device</button></div>
<p class="mute" id="pushnote"></p></div>
<div style="height:18px"></div>
{check("n_enabled", "Send notifications", nt["enabled"], "Turn this off to pause all of them.")}
{check("n_heads_up", "Evening reminder", nt["heads_up"], "Tells you the evening before when to set your alarm, or when to start getting ready, and when you leave.")}
<label class="f"><span>Evening reminder time</span><input type="time" name="n_heads_up_time" value="{esc(nt['heads_up_time'])}"></label>
{check("n_ready", "Time to start getting ready", nt["ready"], "A nudge when it is time to get ready.")}
{check("n_leave", "Time to leave", nt["leave"], "A reminder shortly before your leave time.")}
{field("Minutes before the leave time", "n_leave_lead", nt["leave_lead_min"], "0 sends it exactly at the leave time.", num)}
{check("n_changes", "Leave time changed", nt["changes"], "A message when traffic or your roster moves the leave time after you were told.")}
{field("Only if it moves by at least (min)", "n_change_min", nt["change_min"], "", num)}"""),
        section("password", "Password", sum_pw, pw),
        section("advanced", "Advanced", sum_adv, f"""{tz_select(g["timezone"])}
<div class="pair">{field("Days to look ahead", "lookahead_days", g["lookahead_days"], "", num)}
{field("Roster check interval (min)", "refresh_minutes", g["refresh_minutes"], "", num)}</div>
{select("Where the report time comes from", "time_source", sf.TIME_SOURCES, g["time_source"])}
<label class="f"><span>Events to leave out of the “not recognised” list</span><textarea name="ignore" rows="3" autocapitalize="none" spellcheck="false">{esc(chr(10).join(g["ignore"]))}</textarea><small>One regular expression per line.</small></label>"""),
    ]

    body = f"""<div class="bar"><h1>Settings</h1><a class="back" href="/">Back to dashboard</a></div>{err}
<form method="post" action="/settings">
{"".join(sections)}
<div class="savebar"><button type="submit">Save settings</button><a href="/">Cancel</a></div>
</form>"""
    return shell("Settings", body, "", MOVE_JS + PUSH_JS + SECTION_JS)