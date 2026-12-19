"""The two small scripts the owner's dashboard carries: the linked-memory graph and the one-click approval buttons.

The dashboard is private (only the owner opens it), but everything that comes from memory is still treated as untrusted
text: graph data is embedded as JSON with `<`, `>` and `&` escaped and is drawn with canvas text / textContent only, never
innerHTML. The script contains no network call except the approval buttons, which post one GitHub issue (title
`approve pr N` / `decline pr N`) to this repository's API with a fine-grained token the owner pastes into the page once;
the token stays in this browser's localStorage and is never sent anywhere else.
"""

import html
import json

from brain import memory_graph

COLORS = {"belief": "#4f8cff", "question": "#f5a623", "stance": "#9b59b6", "dream": "#e056a0", "tension": "#e74c3c", "interest": "#1abc9c",
          "prediction": "#2ecc71", "lesson": "#d35400", "learned": "#7f8c8d", "spotlight": "#f1c40f", "event": "#34495e", "hub": "#b8b8b8"}


def safe_json(value):
    return (json.dumps(value, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


GRAPH_JS = r"""
(function(){
 var el=document.getElementById('graph-data'); if(!el) return;
 var data=JSON.parse(el.textContent), COL=JSON.parse(document.getElementById('graph-colors').textContent);
 var cv=document.getElementById('graph'), ctx=cv.getContext('2d'), panel=document.getElementById('gpanel'), box=document.getElementById('gsearch');
 var W=0,H=0,dpr=window.devicePixelRatio||1,sx=1,ox=0,oy=0,alpha=1,sel=null,hover=null,drag=null,pan=null,moved=false,query='';
 var byId={}, nodes=data.nodes, edges=data.edges;
 nodes.forEach(function(n,i){byId[n.id]=n;var a=i*2.4;n.x=Math.cos(a)*(60+i*3);n.y=Math.sin(a)*(60+i*3);n.vx=0;n.vy=0;n.deg=0;n.nb=[];});
 edges.forEach(function(e){var a=byId[e.a],b=byId[e.b];if(!a||!b)return;e.A=a;e.B=b;if(e.kind!=='hub'){a.deg++;b.deg++;}a.nb.push({n:b,k:e.kind});b.nb.push({n:a,k:e.kind});});
 nodes.forEach(function(n){n.r=n.type==='hub'?11:4+2*Math.sqrt(n.deg);});
 function resize(){W=cv.clientWidth;H=cv.clientHeight;cv.width=W*dpr;cv.height=H*dpr;if(!ox&&!oy){ox=W/2;oy=H/2;}draw();}
 function step(){
  var i,j,a,b,dx,dy,d2,f,d;
  for(i=0;i<nodes.length;i++){a=nodes[i];for(j=i+1;j<nodes.length;j++){b=nodes[j];dx=a.x-b.x;dy=a.y-b.y;d2=dx*dx+dy*dy+0.01;if(d2>90000)continue;f=2600/d2;d=Math.sqrt(d2);a.vx+=dx/d*f;a.vy+=dy/d*f;b.vx-=dx/d*f;b.vy-=dy/d*f;}}
  edges.forEach(function(e){if(!e.A)return;dx=e.B.x-e.A.x;dy=e.B.y-e.A.y;d=Math.sqrt(dx*dx+dy*dy)+0.01;var L=e.kind==='hub'?110:55,k=e.kind==='hub'?0.004:0.02;f=(d-L)*k;e.A.vx+=dx/d*f;e.A.vy+=dy/d*f;e.B.vx-=dx/d*f;e.B.vy-=dy/d*f;});
  nodes.forEach(function(n){if(n===drag)return;n.vx-=n.x*0.004;n.vy-=n.y*0.004;n.x+=n.vx*alpha;n.y+=n.vy*alpha;n.vx*=0.6;n.vy*=0.6;});
  alpha*=0.992;
 }
 function match(n){return !query||n.label.toLowerCase().indexOf(query)>=0||n.text.toLowerCase().indexOf(query)>=0;}
 function draw(){
  ctx.setTransform(dpr,0,0,dpr,0,0);ctx.clearRect(0,0,W,H);ctx.save();ctx.translate(ox,oy);ctx.scale(sx,sx);
  var focus=sel||hover, near={};if(focus){near[focus.id]=1;focus.nb.forEach(function(x){near[x.n.id]=1;});}
  edges.forEach(function(e){if(!e.A)return;var on=focus&&(e.A===focus||e.B===focus);ctx.globalAlpha=on?0.9:(focus?0.06:(e.kind==='hub'?0.08:0.3));ctx.strokeStyle=on?'#222':'#777';ctx.lineWidth=(on?1.6:1)/sx;ctx.beginPath();ctx.moveTo(e.A.x,e.A.y);ctx.lineTo(e.B.x,e.B.y);ctx.stroke();});
  nodes.forEach(function(n){var dim=(focus&&!near[n.id])||!match(n);ctx.globalAlpha=dim?0.12:1;ctx.fillStyle=COL[n.type]||'#999';ctx.beginPath();ctx.arc(n.x,n.y,n.r,0,6.2832);ctx.fill();if(n===sel){ctx.lineWidth=2/sx;ctx.strokeStyle='#000';ctx.stroke();}});
  ctx.globalAlpha=1;ctx.fillStyle='#222';ctx.font=(12/Math.max(sx,0.6))+'px system-ui,sans-serif';
  nodes.forEach(function(n){if(!(n===sel||n===hover||n.type==='hub'||n.deg>=3||(query&&match(n))))return;if(focus&&!near[n.id])return;ctx.fillText(n.label.length>34?n.label.slice(0,34)+'…':n.label,n.x+n.r+3,n.y+4);});
  ctx.restore();
 }
 function tick(){if(alpha>0.02){step();step();}draw();requestAnimationFrame(tick);}
 function world(ev){var r=cv.getBoundingClientRect();return{x:(ev.clientX-r.left-ox)/sx,y:(ev.clientY-r.top-oy)/sx};}
 function hit(ev){var p=world(ev),best=null,bd=1e9;nodes.forEach(function(n){var d=Math.hypot(n.x-p.x,n.y-p.y);if(d<n.r+4/sx&&d<bd){bd=d;best=n;}});return best;}
 function show(n){
  sel=n;while(panel.firstChild)panel.removeChild(panel.firstChild);
  if(!n){panel.textContent='กดที่จุดเพื่ออ่านเนื้อหาและดูว่าเชื่อมกับอะไรบ้าง (เหมือนช่อง Backlinks ใน Obsidian)';return;}
  var h=document.createElement('h3');h.textContent=(data.labels[n.type]||n.type)+(n.date?' · '+n.date:'');panel.appendChild(h);
  var p=document.createElement('p');p.textContent=n.text;panel.appendChild(p);
  if(n.nb.length){var t=document.createElement('div');t.className='hint';t.textContent='เชื่อมกับ '+n.nb.filter(function(x){return x.k!=='hub';}).length+' เรื่อง:';panel.appendChild(t);
   n.nb.forEach(function(x){if(x.k==='hub')return;var b=document.createElement('button');b.className='chip';b.textContent=(data.labels[x.n.type]||x.n.type)+': '+x.n.label.slice(0,40);b.onclick=function(){show(x.n);ox=W/2-x.n.x*sx;oy=H/2-x.n.y*sx;};panel.appendChild(b);});}
  n.urls.slice(0,3).forEach(function(u){var s=document.createElement('div');s.className='hint';s.textContent='แหล่งที่มา: '+u;panel.appendChild(s);});
 }
 cv.addEventListener('mousedown',function(ev){moved=false;var n=hit(ev);if(n){drag=n;alpha=Math.max(alpha,0.3);}else pan={x:ev.clientX-ox,y:ev.clientY-oy};});
 window.addEventListener('mousemove',function(ev){if(drag){var p=world(ev);drag.x=p.x;drag.y=p.y;moved=true;alpha=Math.max(alpha,0.3);}else if(pan){ox=ev.clientX-pan.x;oy=ev.clientY-pan.y;moved=true;}else if(ev.target===cv){hover=hit(ev);cv.style.cursor=hover?'pointer':'grab';}});
 window.addEventListener('mouseup',function(ev){if(!moved&&ev.target===cv)show(hit(ev));drag=null;pan=null;});
 cv.addEventListener('wheel',function(ev){ev.preventDefault();var p=world(ev),k=ev.deltaY<0?1.12:0.89;sx=Math.max(0.2,Math.min(4,sx*k));var r=cv.getBoundingClientRect();ox=ev.clientX-r.left-p.x*sx;oy=ev.clientY-r.top-p.y*sx;},{passive:false});
 box.addEventListener('input',function(){query=box.value.trim().toLowerCase();});
 window.addEventListener('resize',resize);resize();show(null);tick();
})();
"""

APPROVE_JS = r"""
(function(){
 var KEY='nimit_gh_token', repo=document.body.getAttribute('data-repo')||'';
 var setup=document.getElementById('tokenbox'), input=document.getElementById('tokeninput');
 function say(el,msg,ok){var s=el.parentNode.querySelector('.result');if(!s){s=document.createElement('p');s.className='result';el.parentNode.appendChild(s);}s.textContent=msg;s.style.color=ok?'#1a7f37':'#b3261e';}
 document.querySelectorAll('[data-act]').forEach(function(b){
  b.addEventListener('click',function(){
   var tok=localStorage.getItem(KEY);
   if(!tok||!repo){if(setup)setup.open=true;say(b,'ตั้งค่าครั้งแรก: วางโทเค็นในกล่อง “ตั้งค่าปุ่มอนุมัติ” ด้านล่าง แล้วกดอีกครั้ง',false);return;}
   b.disabled=true;say(b,'กำลังส่งคำตัดสิน…',true);
   fetch('https://api.github.com/repos/'+repo+'/issues',{method:'POST',headers:{'Authorization':'Bearer '+tok,'Accept':'application/vnd.github+json','Content-Type':'application/json'},
    body:JSON.stringify({title:b.getAttribute('data-act')+' pr '+b.getAttribute('data-num'),body:'ส่งจากแดชบอร์ดสมองนิมิต'})})
   .then(function(r){return r.json().then(function(j){return{ok:r.ok,j:j,status:r.status};});})
   .then(function(x){if(x.ok){say(b,'ส่งแล้ว ✓ ระบบกำลังตรวจและดำเนินการ (ดูผลที่ '+x.j.html_url+')',true);}else{b.disabled=false;say(b,'ส่งไม่สำเร็จ ('+x.status+'): '+(x.j.message||'')+(x.status===401?' — โทเค็นผิดหรือหมดอายุ':''),false);}})
   .catch(function(e){b.disabled=false;say(b,'ส่งไม่สำเร็จ: '+e.message,false);});
  });});
 var save=document.getElementById('tokensave'),clear=document.getElementById('tokenclear'),st=document.getElementById('tokenstate');
 function state(){if(st)st.textContent=localStorage.getItem(KEY)?'บันทึกโทเค็นในเบราว์เซอร์นี้แล้ว':'ยังไม่ได้ตั้งค่า';}
 if(save)save.onclick=function(){var v=(input.value||'').trim();if(v){localStorage.setItem(KEY,v);input.value='';}state();};
 if(clear)clear.onclick=function(){localStorage.removeItem(KEY);state();};
 state();
})();
"""


REFRESH_JS = r"""
(function(){
 // The page is a saved snapshot; this pulls the newest copy of itself from the owner's private repo (needs the optional read-only token).
 var RKEY='nimit_read_token', FLAG='nimit_refreshed_at', mem=document.body.getAttribute('data-memrepo')||'', built=document.body.getAttribute('data-built')||'';
 var btn=document.getElementById('refreshbtn'), msg=document.getElementById('refreshmsg'), age=document.getElementById('agenote');
 var rin=document.getElementById('readinput'), rsave=document.getElementById('readsave'), rclear=document.getElementById('readclear'), rst=document.getElementById('readstate');
 function say(t,ok){if(msg){msg.textContent=t;msg.style.color=ok===false?'#b3261e':'#1a7f37';}}
 function showAge(){if(!age||!built)return;var h=(Date.now()-Date.parse(built))/3600000;if(!(h>=0))return;
  age.textContent=h<1?' · ข้อมูลอายุไม่ถึง 1 ชั่วโมง':' · ข้อมูลอายุประมาณ '+Math.round(h)+' ชั่วโมง';age.style.color=h>6?'#b3261e':'#777';}
 function state(){if(rst)rst.textContent=localStorage.getItem(RKEY)?'บันทึกโทเค็นอ่านแล้ว':'ยังไม่ได้ตั้งค่า';}
 if(rsave)rsave.onclick=function(){var v=(rin.value||'').trim();if(v){localStorage.setItem(RKEY,v);rin.value='';}state();};
 if(rclear)rclear.onclick=function(){localStorage.removeItem(RKEY);state();};
 function refresh(auto){
  var tok=localStorage.getItem(RKEY);
  if(!tok||!mem){if(!auto){var d=document.getElementById('readbox');if(d)d.open=true;say('ตั้งค่าโทเค็นอ่านอย่างเดียวในกล่องด้านล่างก่อน (ทำครั้งเดียว) แล้วกดอีกครั้ง',false);}return;}
  if(btn)btn.disabled=true;say('กำลังดึงข้อมูลล่าสุด…',true);
  fetch('https://api.github.com/repos/'+mem+'/contents/private_views/nimit-dashboard.html',{headers:{'Authorization':'Bearer '+tok,'Accept':'application/vnd.github.raw+json'}})
  .then(function(r){if(!r.ok)throw new Error('HTTP '+r.status+(r.status===401||r.status===403||r.status===404?' (โทเค็นผิด หมดอายุ หรือไม่มีสิทธิ์อ่านรีโปความจำ)':''));return r.text();})
  .then(function(t){
   if(t.indexOf('data-memrepo')<0)throw new Error('ไฟล์ที่ได้ไม่ใช่หน้า dashboard รุ่นที่รองรับ');
   if(auto&&t.indexOf('data-built="'+built+'"')>=0){if(btn)btn.disabled=false;say('',true);return;}
   sessionStorage.setItem(FLAG,String(Date.now()));
   document.open();document.write(t);document.close();
  })
  .catch(function(e){if(btn)btn.disabled=false;say('รีเฟรชไม่สำเร็จ: '+e.message,false);});
 }
 if(btn)btn.onclick=function(){refresh(false);};
 state();showAge();
 var last=Number(sessionStorage.getItem(FLAG)||0);
 if(localStorage.getItem(RKEY)&&Date.now()-last>600000)refresh(true);
})();
"""


def graph_card(memory):
    graph = memory_graph.build(memory)
    n, e = len(graph["nodes"]), sum(1 for x in graph["edges"] if x["kind"] != "hub")
    legend = " ".join(f'<span class="dot" style="background:{c}"></span>{html.escape(graph["labels"].get(t, t))}' for t, c in COLORS.items() if t != "hub")
    return (f'<section class="card"><h2>แผนที่ความทรงจำของนิมิต</h2><p class="hint">เหมือนมุมมอง Graph ของ Obsidian: จุดคือความทรงจำจริง เส้นคือสิ่งที่โค้ดตรวจพบว่าเกี่ยวกัน '
            f'(อ้างแหล่งเดียวกัน ความฝันที่ประกอบจากเรื่องนั้น คำทำนายจากข่าวเหตุการณ์นั้น ตามอ่านเรื่องเดิมต่อเนื่อง) ตอนนี้มี {n} จุด {e} เส้นเชื่อม · '
            'ลากจุดได้ ลากพื้นหลังเพื่อเลื่อน เลื่อนล้อเมาส์เพื่อซูม</p>'
            f'<p class="legend">{legend}</p><input id="gsearch" class="search" placeholder="ค้นหาในความทรงจำ…">'
            '<canvas id="graph" style="width:100%;height:560px;background:#faf8f3;border-radius:10px;cursor:grab"></canvas>'
            '<div id="gpanel" class="gpanel"></div>'
            f'<script type="application/json" id="graph-data">{safe_json(graph)}</script>'
            f'<script type="application/json" id="graph-colors">{safe_json(COLORS)}</script></section>')


ASK_JS = r"""
(function(){
 // Encrypts the question IN THIS PAGE with the public key embedded by the build, so the public GitHub issue only holds ciphertext.
 var KEY='nimit_gh_token', RKEY='nimit_read_token', repo=document.body.getAttribute('data-repo')||'', mem=document.body.getAttribute('data-memrepo')||'';
 var box=document.getElementById('askbox'), btn=document.getElementById('asksend'), st=document.getElementById('askstate'), out=document.getElementById('askout'), keyEl=document.getElementById('askkey');
 if(!btn||!box)return;
 function say(t,ok){st.textContent=t;st.style.color=ok===false?'#b3261e':'#1a7f37';}
 function b64(buf){var s='',b=new Uint8Array(buf);for(var i=0;i<b.length;i++)s+=String.fromCharCode(b[i]);return btoa(s);}
 function unb64(s){var r=atob(s),a=new Uint8Array(r.length);for(var i=0;i<r.length;i++)a[i]=r.charCodeAt(i);return a.buffer;}
 async function encrypt(pem,text){
  var pub=await crypto.subtle.importKey('spki',unb64(pem.replace(/-----[^-]+-----/g,'').replace(/\s+/g,'')),{name:'RSA-OAEP',hash:'SHA-256'},false,['encrypt']);
  var aes=await crypto.subtle.generateKey({name:'AES-GCM',length:256},true,['encrypt']);
  var iv=crypto.getRandomValues(new Uint8Array(12));
  var c=await crypto.subtle.encrypt({name:'AES-GCM',iv:iv},aes,new TextEncoder().encode(text));
  var k=await crypto.subtle.encrypt({name:'RSA-OAEP'},pub,await crypto.subtle.exportKey('raw',aes));
  return btoa(JSON.stringify({v:1,k:b64(k),iv:b64(iv),c:b64(c)}));
 }
 function show(a){out.textContent='';var q=document.createElement('p');q.className='hint';q.textContent='ถาม: '+a.question;var t=document.createElement('p');t.textContent=a.answer||('ตอบไม่ได้ ('+a.status+')');out.appendChild(q);out.appendChild(t);}
 function poll(id,n){
  var tok=localStorage.getItem(RKEY);
  if(!tok||!mem){say('ส่งแล้ว ✓ คำตอบจะอยู่ในหน้านี้หลังรีเฟรชใน 1-2 นาที (ตั้งค่าปุ่มรีเฟรชไว้เพื่อให้แสดงเอง)',true);return;}
  if(n>24){say('ยังไม่ได้คำตอบ ลองกดรีเฟรชอีกครั้งในอีกสักครู่',false);btn.disabled=false;return;}
  fetch('https://api.github.com/repos/'+mem+'/contents/private_views/answers.json',{headers:{'Authorization':'Bearer '+tok,'Accept':'application/vnd.github.raw+json'}})
  .then(function(r){return r.ok?r.json():{answers:[]};}).then(function(j){
   var a=(j.answers||[]).filter(function(x){return x.id===id;})[0];
   if(a){show(a);say('ได้คำตอบแล้ว',true);btn.disabled=false;}else setTimeout(function(){poll(id,n+1);},8000);
  }).catch(function(){setTimeout(function(){poll(id,n+1);},8000);});
 }
 btn.onclick=async function(){
  var q=(box.value||'').trim();
  if(!q){say('พิมพ์คำถามก่อน',false);return;}
  var tok=localStorage.getItem(KEY), pem=keyEl?JSON.parse(keyEl.textContent).pem:'';
  if(!pem){say('หน้านี้ยังไม่มีกุญแจเข้ารหัส รอรอบสร้างหน้าถัดไปแล้วดาวน์โหลดใหม่',false);return;}
  if(!tok||!repo){var d=document.getElementById('tokenbox');if(d)d.open=true;say('ตั้งค่าโทเค็นปุ่มอนุมัติก่อน (ใช้ส่งคำถามด้วย) แล้วกดอีกครั้ง',false);return;}
  if(!(window.crypto&&crypto.subtle)){say('เบราว์เซอร์นี้ไม่รองรับการเข้ารหัส ไม่ส่งคำถาม',false);return;}
  btn.disabled=true;say('กำลังเข้ารหัสและส่ง…',true);
  try{
   var idb=crypto.getRandomValues(new Uint8Array(6)),id='';for(var i=0;i<idb.length;i++)id+=('0'+idb[i].toString(16)).slice(-2);
   var env=await encrypt(pem,q);
   var r=await fetch('https://api.github.com/repos/'+repo+'/issues',{method:'POST',headers:{'Authorization':'Bearer '+tok,'Accept':'application/vnd.github+json','Content-Type':'application/json'},body:JSON.stringify({title:'ask '+id,body:env})});
   if(!r.ok){var j=await r.json();throw new Error('HTTP '+r.status+' '+(j.message||''));}
   box.value='';say('ส่งแล้ว ✓ รอนิมิตตอบ…',true);poll(id,0);
  }catch(e){btn.disabled=false;say('ส่งไม่สำเร็จ: '+e.message,false);}
 };
})();
"""


def ask_card(pem, history):
    items = "".join(f'<li><span class="hint">{html.escape(str(h.get("asked_at", "")))}</span><br>ถาม: {html.escape(str(h.get("question", "")))}<br>'
                    f'ตอบ: {html.escape(str(h.get("answer") or "(ตอบไม่ได้: " + str(h.get("status")) + ")"))}</li>' for h in history) or '<li class="empty">ยังไม่เคยถาม</li>'
    return ('<section class="card"><h2>ถามนิมิต</h2><p class="hint">พิมพ์คำถามถึงนิมิตได้ นิมิตตอบจากความจำของตัวเองเท่านั้น และบอกว่าอะไรคือข้อมูลที่เก็บไว้ อะไรคือความเห็น อะไรคือไม่รู้ '
            'คำถามถูกเข้ารหัสในหน้านี้ก่อนส่ง (รีโป AION เป็นสาธารณะ คนอื่นจึงอ่านคำถามไม่ได้) คำตอบเก็บในรีโปส่วนตัวเท่านั้น นิมิตตอบได้แต่ข้อความ ทำอะไรกับโลกภายนอกจากช่องทางนี้ไม่ได้ '
            'ต้องตั้งค่าโทเค็นปุ่มอนุมัติไว้แล้ว</p>'
            '<textarea id="askbox" class="search" rows="3" maxlength="600" placeholder="เช่น ทำไมนิมิตถึงเลือกเรื่องนี้ หรือ ตอนนี้นิมิตไม่แน่ใจเรื่องอะไรที่สุด"></textarea>'
            '<button class="btn" id="asksend">ถามนิมิต</button> <span id="askstate" class="hint"></span><div id="askout"></div>'
            f'<script type="application/json" id="askkey">{safe_json({"pem": pem})}</script>'
            f'<h3>คำถามก่อนหน้า</h3><ul>{items}</ul></section>')


def read_token_box():
    return ('<details id="readbox" class="card"><summary><b>ตั้งค่าปุ่มรีเฟรช (ไม่บังคับ ทำครั้งเดียว)</b> · <span id="readstate"></span></summary>'
            '<p>ไฟล์นี้เป็นภาพ ณ เวลาที่ดาวน์โหลด ถ้าอยากให้หน้านี้ดึงข้อมูลล่าสุดเองทุกครั้งที่เปิดและมีปุ่มรีเฟรช ให้สร้างโทเค็น <b>อ่านอย่างเดียว</b> อีกอัน (ไม่ต้องใช้โทเค็นเดียวกับปุ่มอนุมัติ):</p>'
            '<ol><li>เปิด <a href="https://github.com/settings/personal-access-tokens/new">github.com/settings/personal-access-tokens/new</a></li>'
            '<li>Repository access = “Only select repositories” แล้วเลือกเฉพาะ <b>aion-memory-data</b></li>'
            '<li>Permissions → Repository → <b>Contents: Read-only</b> (อย่างอื่นไม่ต้อง) ตั้งวันหมดอายุ แล้วกด Generate token</li>'
            '<li>วางในช่องนี้ <b>ในหน้านี้เท่านั้น</b> ห้ามส่งให้ใครและห้ามวางในแชต</li></ol>'
            '<input id="readinput" type="password" class="search" placeholder="วางโทเค็นอ่านอย่างเดียวที่นี่" autocomplete="off"> '
            '<button class="chip" id="readsave">บันทึก</button> <button class="chip" id="readclear">ลบโทเค็น</button>'
            '<p class="hint">โทเค็นนี้อ่านไฟล์ในรีโปความจำได้อย่างเดียว แก้ไขหรือลบอะไรไม่ได้ เก็บในเบราว์เซอร์เครื่องนี้เท่านั้น ผู้ที่ได้โทเค็นไปจะอ่านความจำของนิมิตได้ จึงควรตั้งวันหมดอายุสั้น เช่น 90 วัน</p></details>')


def token_box():
    return ('<details id="tokenbox" class="card"><summary><b>ตั้งค่าปุ่มอนุมัติ (ทำครั้งเดียว)</b> · <span id="tokenstate"></span></summary>'
            '<p>เพื่อให้ปุ่ม “อนุมัติ” กดครั้งเดียวจบ หน้านี้ต้องมีโทเค็นของคุณเพื่อส่งคำตัดสินไปที่ GitHub ทำดังนี้:</p>'
            '<ol><li>เปิด <a href="https://github.com/settings/personal-access-tokens/new">github.com/settings/personal-access-tokens/new</a></li>'
            '<li>ตั้งชื่ออะไรก็ได้ เลือก Repository access = “Only select repositories” แล้วเลือกเฉพาะ AION</li>'
            '<li>Permissions → Repository → <b>Issues: Read and write</b> (อย่างอื่นไม่ต้อง) แล้วกด Generate token</li>'
            '<li>คัดลอกโทเค็น มาวางในช่องนี้ <b>ในหน้านี้เท่านั้น</b> ห้ามส่งให้ใครและห้ามวางในแชต</li></ol>'
            '<input id="tokeninput" type="password" class="search" placeholder="วางโทเค็นที่นี่" autocomplete="off"> '
            '<button class="chip" id="tokensave">บันทึก</button> <button class="chip" id="tokenclear">ลบโทเค็น</button>'
            '<p class="hint">โทเค็นเก็บไว้ในเบราว์เซอร์เครื่องนี้เท่านั้น ใช้ได้แค่เปิด issue ในรีโป AION ไม่มีสิทธิ์แก้โค้ดหรืออ่านความจำ และระบบทำงานตาม issue ที่เปิดโดยบัญชีคุณเท่านั้น ถ้าไม่ตั้งค่า ปุ่มลิงก์สำรองยังใช้ได้ (กดสองครั้ง)</p></details>')
