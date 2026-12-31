/* The chart on both pages: candles, averages, volume and the RS line, with candle sizes, zoom and measuring.
   A page hands over a series and a few functions of its own (labels, extra marks). Used by index.html and ../trainer/index.html. */
const Candles = (() => {
const COL={ema:'#1f9dc4',sma:'#8a5fe0',dusk:'#8f7aa8',down:'#e66781',rose:'#ff8fa3',low:'#ff4d6a'};
const css=`
.ct{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding-block:8px}
.ct button{font:500 14px Inter,system-ui,sans-serif;min-height:44px;padding:0 14px;border-radius:8px}
.ct .seg{display:flex}.ct .seg button{border-radius:0;margin-left:-1px}.ct .seg button:first-child{border-radius:8px 0 0 8px;margin:0}.ct .seg button:last-child{border-radius:0 8px 8px 0}
.ct button[aria-pressed=true]{background:var(--ink);color:var(--bg);border-color:var(--ink);position:relative}
.ct .z{min-width:44px;padding:0;font-size:20px}
.cs{font-size:13px;color:var(--soft);padding-block:6px 2px;min-height:28px}
.cbox svg{cursor:crosshair;user-select:none;-webkit-user-select:none;overscroll-behavior:contain}
.cbox svg:focus:not(:focus-visible){outline:0}.cbox svg:focus-visible{outline-offset:-2px}
.ct button:disabled{opacity:.45;cursor:default}
.cbox.grab svg{cursor:grabbing}
.cbox .ruler{position:absolute;top:0;left:0;pointer-events:none;border-radius:8px;padding:6px 12px;font-size:13px;line-height:1.4;white-space:nowrap;text-align:center;background:var(--ink);color:var(--bg);visibility:hidden}
.cbox .ruler b{display:block;font-size:18px;font-weight:600}
@media(max-width:700px){.ct{gap:6px}.ct button{font-size:13px;padding:0 10px}.ct .z{min-width:40px;padding:0}}`;
document.head.append(Object.assign(document.createElement('style'),{textContent:css}));

const ema=(x,n)=>{const a=2/(n+1);let e=null;return x.map(v=>e=e==null?v:a*v+(1-a)*e)};
const sma=(x,n)=>{let t=0;return x.map((v,i)=>{t+=v;if(i>=n)t-=x[i-n];return i>=n-1?t/n:null})};
const monday=d=>{const t=new Date(d+'T12:00Z');t.setUTCDate(t.getUTCDate()-(t.getUTCDay()+6)%7);return t.toISOString().slice(0,10)};

/* Daily candles to weekly ones. `old` holds the weeks before the first day. Days after `end` are left out, so a hidden future stays hidden.
   at[i] = the week that day i ended up in. */
const weekly=(q,old,end=q.c.length-1)=>{const S={d:[],o:[],h:[],l:[],c:[],v:[],rs:[]},at=[];let wk='';
 const add=(d,o,h,l,c,v,r)=>{const k=monday(d),j=S.c.length-1;
  if(k===wk){S.d[j]=d;S.h[j]=Math.max(S.h[j],h);S.l[j]=Math.min(S.l[j],l);S.c[j]=c;S.v[j]+=v;S.rs[j]=r}
  else{wk=k;S.d.push(d);S.o.push(o);S.h.push(h);S.l.push(l);S.c.push(c);S.v.push(v);S.rs.push(r)}};
 old?.d.forEach((d,i)=>add(d,old.o[i],old.h[i],old.l[i],old.c[i],old.v[i],old.rs[i]));
 for(let i=0;i<=end;i++){add(q.d[i],q.o[i],q.h[i],q.l[i],q.c[i],q.v[i],q.rs?.[i]);at[i]=S.c.length-1}
 if(!q.rs)S.rs=null;
 S.dot=S.rs?S.rs.map((v,i)=>{const y=S.rs.slice(Math.max(0,i-51),i+1);return i<12?0:v>=Math.max(...y)?1:v<=Math.min(...y)?-1:0}):[];
 return{S:Object.assign(S,{e10:ema(S.c,10),e21:ema(S.c,21),m50:sma(S.c,10),av:sma(S.v,10),unit:'week'}),at}};

/* 65-minute candles as they come from the server. f scales prices, `last` = the last date to include. */
const minutes=(h,f=1,last='9')=>{let n=h.t.findIndex(t=>h.days[t/10|0]>last);if(n<0)n=h.t.length;const cut=(a,g=1)=>a.slice(0,n).map(v=>v*g);
 const S={d:h.t.slice(0,n).map(t=>h.days[t/10|0]),slot:h.t.slice(0,n).map(t=>t%10),day:h.t.slice(0,n).map(t=>t/10|0),o:cut(h.o,f),h:cut(h.h,f),l:cut(h.l,f),c:cut(h.c,f),v:cut(h.v),rs:h.rs?cut(h.rs):null,dot:[],unit:'min'};
 return Object.assign(S,{e10:ema(S.c,10),e21:ema(S.c,21),m50:sma(S.c,50),av:sma(S.v,50)})};
const clock=s=>{const m=570+65*s;return`${m/60|0}:${String(m%60).padStart(2,'0')}`};
const NAMES={day:['50-day average','50 days'],week:['10-week average','10 weeks'],min:['50-candle average','50 candles']};

/* p: box, svg, tip, tools, say (status line), legend, tf (candle size at the start), onTf(tf), tip text(S,i), gap(a,b) = price difference in words */
/* highs and lows of the RS line as they come with the daily candles: 1 = new one-year high, -1 = new one-year low */
const dots=(q,last=1e9)=>{const d=[];for(const i of q.rh||[])if(i<=last)d[i]=1;for(const i of q.rl||[])if(i<=last)d[i]=-1;return d};
const make=p=>{
 const {svg,box}=p,ruler=document.createElement('div');ruler.className='ruler';box.classList.add('cbox');box.append(ruler);
 let M=null,V=null,V0=null,G=null,hover=-1,tf=p.tf||'day',R=null,press=null,drag=null,pinch=null,arm=false,q=0,moved=0;const ptr=new Map();
 p.tools.insertAdjacentHTML('afterbegin','<span class="seg" role="group" aria-label="Candle size"><button data-tf="min">65 min</button><button data-tf="day">Day</button><button data-tf="week">Week</button></span><button class="z" data-z="out" aria-label="Zoom out">−</button><button class="z" data-z="in" aria-label="Zoom in">+</button><button data-z="rule" aria-pressed="false">Measure</button><button data-z="all" disabled>Reset</button>');
 const $$=k=>p.tools.querySelector(k),touch=matchMedia('(hover:none)').matches;
 const HINT=touch?'Press Measure and drag between two points. Pinch to zoom, drag sideways to move.':'Hold Shift and drag to measure. Pinch or press + to zoom, drag to move.';
 const say=t=>{p.say.textContent=t||HINT};say();
 const label=()=>{for(const b of p.tools.querySelectorAll('[data-tf]'))b.setAttribute('aria-pressed',b.dataset.tf===tf);
  if(p.legend)p.legend.innerHTML=`<span><i class="box" style="background:#fff"></i>Up</span><span><i class="box" style="background:${COL.down}"></i>Down</span><span><i style="border-color:${COL.ema}"></i>10 EMA</span><span><i style="border-color:${COL.ema};border-top-style:dashed"></i>21 EMA</span><span><i style="border-color:${COL.sma}"></i>${NAMES[tf][0]}</span><span><i style="border-color:${COL.dusk}"></i>Average volume, ${NAMES[tf][1]}</span><span><i style="border-color:#fff"></i>RS line</span>${[[COL.ema,'high'],[COL.low,'low']].map(([c,t])=>`<span><i class="box" style="background:${c};width:12px;height:12px;border-radius:50%"></i>RS at a new one-year ${t}</span>`).join('')}`};

 const most=()=>Math.max(M.S.c.length+M.pad,V0.n),fit=()=>{const N=M.S.c.length+M.pad;V.n=Math.round(Math.max(12,Math.min(most(),V.n)));const e=N-V.n;V.a=Math.round(Math.max(Math.min(0,e),Math.min(e,V.a)))};
 const zoom=(f,x)=>{if(!G)return;const w=G.W-G.R-G.P,u=(x-G.P)/w,i=V.a+u*V.n;V.n=Math.max(12,Math.min(most(),V.n*f));V.a=i-u*V.n;fit();draw()};
 const soon=()=>{q||=setTimeout(()=>{q=0;draw()},16)};

 const draw=()=>{const W=svg.clientWidth;if(!M||!W)return;
  const S=M.S,N=S.c.length,small=W<560,RR=small?M.right?.[0]??52:M.right?.[1]??64,P=small?8:16,rs=S.rs&&N>1;
  const H=Math.round(Math.max(rs?400:340,Math.min(580,W*.46))),vb=H-28,top=24,mid=vb*(rs?.66:.8),r0=vb*.7,r1=vb*.83,vt=vb*(rs?.87:.84);
  const step=(W-RR-P)/V.n,X=i=>P+(i-V.a+.5)*step,i0=Math.max(0,V.a),i1=Math.min(N,V.a+V.n)-1,idx=[];for(let i=i0;i<=i1;i++)idx.push(i);
  const see=i=>i>=i0&&i<=i1,ex=(M.lines||[]).filter(v=>v!=null);
  let lo=1e12,hi=0,vm=1e-9;for(const i of idx){lo=Math.min(lo,S.l[i]);hi=Math.max(hi,S.h[i]);vm=Math.max(vm,S.v[i])}
  lo=Math.min(lo,...ex)*.985;hi=Math.max(hi,...ex)*1.015;
  const Y=v=>top+(mid-top)*(1-Math.log(v/lo)/Math.log(hi/lo)),back=y=>lo*(hi/lo)**(1-(y-top)/(mid-top)),VY=v=>vb-(vb-vt)*Math.min(v,vm)/vm;
  const bw=step<2.6?step*.75:Math.max(1.6,Math.min(14,step-(step<5?1:2)));
  G={W,H,R:RR,P,top,mid,vt,vb,step,X,Y,VY,back,bw,idx,i0,i1,lo,hi,small,see,S,right:W-RR};
  let s=`<defs><clipPath id="cp"><rect x="0" y="0" width="${W-RR}" height="${vb}"/></clipPath><clipPath id="cq"><rect x="0" y="${top-8}" width="${W-RR}" height="${mid-top+14}"/></clipPath></defs><g clip-path="url(#cp)">${M.under?.(G)||''}</g>`;
  /* price axis */
  const pc=M.axis==='pct',raw=(hi-lo)/5,mag=10**Math.floor(Math.log10(raw)),st=[1,2,2.5,5,10].map(m=>m*mag).find(v=>v>=raw),b=pc?100:0,dec=Math.max(0,Math.min(4,-Math.floor(Math.log10(st)+1e-9)+(st/mag===2.5?1:0)));
  const busy=M.busy?.(G)||[];
  /* a stock that moved a lot gets 1, 2, 5, 10, 20 and so on, or the lower half would have no labels */
  const wide=!pc&&hi/lo>3,marks=[];if(wide)for(let e=Math.floor(Math.log10(lo));10**e<hi;e++)for(const m of[1,2,5]){const v=m*10**e;if(v>lo&&v<hi)marks.push([v,1])}
  else for(let k=Math.ceil((lo-b)/st);b+k*st<hi;k++)marks.push([b+k*st,k]);
  for(const[v,k]of marks){const y=Y(v);if(v<=0)continue;
   s+=`<line x1="0" x2="${W-RR}" y1="${y}" y2="${y}" stroke="${pc&&!k?'#6b5577':'#35243d'}"/>`;
   if(busy.every(t=>Math.abs(t-y)>28))s+=`<text x="${W-RR+(small?6:8)}" y="${y+4}">${pc?(k>0?'+':k<0?'−':'')+Math.abs(+(k*st).toFixed(1))+'%':wide?+v.toFixed(4):v.toFixed(dec)}</text>`}
  /* time axis */
  let lx=-99;for(const i of idx){const t=M.tick(i,step,G),x=X(i);if(t&&x-lx>(M.space||60)&&x>20&&x<W-RR-14){lx=x;s+=`<text x="${x}" y="${H-8}" text-anchor="middle">${t}</text>`}}
  /* candles and volume, one path per colour so that zooming stays quick */
  const C=[['','',''],['','','']],f=v=>v.toFixed(1);
  for(const i of idx){const k=C[S.c[i]>=S.o[i]?0:1],x=X(i),a=Y(Math.max(S.o[i],S.c[i])),z=Y(Math.min(S.o[i],S.c[i])),y=VY(S.v[i]);
   k[0]+=`M${f(x)} ${f(Y(S.h[i]))}V${f(Y(S.l[i]))}`;k[1]+=`M${f(x-bw/2)} ${f(a)}h${f(bw)}v${f(Math.max(1.5,z-a))}h${f(-bw)}z`;k[2]+=`M${f(x-bw/2)} ${f(y)}h${f(bw)}V${f(vb)}h${f(-bw)}z`}
  s+=C.map(([w,o,v],j)=>{const c=j?COL.down:'#fff';return`<path d="${w}" stroke="${c}" stroke-width="${step<3?.7:1}"/><path d="${o}" fill="${c}"/><path d="${v}" fill="${c}" opacity=".75"/>`}).join('');
  const path=(a,g,m)=>{let t='';for(const i of idx)if(a[i]!=null)t+=(t?'L':'M')+f(X(i))+' '+f(g(m?Math.max(lo*.8,Math.min(hi*1.3,a[i])):a[i]));return t};
  s+=`<g fill="none" stroke-width="2"><g clip-path="url(#cq)"><path d="${path(S.m50,Y,1)}" stroke="${COL.sma}"/><path d="${path(S.e21,Y,1)}" stroke="${COL.ema}" stroke-dasharray="5 4"/><path d="${path(S.e10,Y,1)}" stroke="${COL.ema}"/></g><path d="${path(S.av,VY)}" stroke="${COL.dusk}"/></g>`;
  /* RS line in its own strip */
  if(rs){const v=idx.map(i=>S.rs[i]).filter(z=>z>0),a=Math.min(...v),z=Math.max(...v),RY=u=>r1-(r1-r0-8)*(z>a?Math.log(u/a)/Math.log(z/a):.5);
   s+=`<line x1="0" x2="${W-RR}" y1="${r0-8}" y2="${r0-8}" stroke="#35243d"/><line x1="0" x2="${W-RR}" y1="${r1+8}" y2="${r1+8}" stroke="#35243d"/>${[[1,COL.ema],[-1,COL.low]].map(([k,c])=>`<g fill="${c}" opacity=".8">${idx.filter(i=>S.dot[i]===k).map(i=>`<circle cx="${f(X(i))}" cy="${f(RY(S.rs[i]))}" r="${small?5.5:7}"/>`).join('')}</g>`).join('')}<path d="${path(S.rs,RY)}" fill="none" stroke="#fff" stroke-width="1.75"/><text x="${W-RR+(small?6:8)}" y="${(r0+r1)/2+4}" style="fill:#fff">RS line</text>`}
  s+=`<g>${M.over?.(G)||''}</g><g id="rul"></g><line id="cross" y1="${top}" y2="${vb}" stroke="#c9bbd3" visibility="hidden"/>`;
  svg.setAttribute('height',H);svg.setAttribute('viewBox',`0 0 ${W} ${H}`);svg.innerHTML=s;svg.setAttribute('aria-label',M.name||'Price chart');
  $$('[data-z=all]').disabled=V.n===V0.n&&V.a===V0.a;$$('[data-z=in]').disabled=V.n<=12;$$('[data-z=out]').disabled=V.n>=most();
  show(hover);measure()};

 const show=i=>{const t=p.tip,x=svg.querySelector('#cross');hover=i;if(!G||!x||!G.see(i)||R?.on||drag?.go||pinch){t.style.visibility='hidden';x?.setAttribute('visibility','hidden');return}
  const u=G.X(i);x.setAttribute('x1',u);x.setAttribute('x2',u);x.setAttribute('visibility','visible');t.innerHTML=p.text(M.S,i)+(M.S.dot[i]?`<br>RS line at a new one-year ${M.S.dot[i]>0?'high':'low'}`:'');
  const w=t.offsetWidth;t.style.transform=`translate(${Math.max(4,Math.min(G.W-w-4,u+w+20>G.right?u-w-12:u+12))}px,28px)`;t.style.visibility='visible'};

 /* Measuring. Both ends stick to a candle and a price, so they stay put when you zoom. */
 const point=(x,y)=>[Math.max(0,Math.min(M.S.c.length-1,Math.floor((x-G.P)/G.step)+V.a)),G.back(Math.max(G.top-20,Math.min(G.mid+10,y)))];
 const measure=()=>{const g=svg.querySelector('#rul');if(!g)return;if(!R||!G){g.innerHTML='';ruler.style.visibility='hidden';return}
  const [i,v]=R.a,[j,w]=R.b,x=G.X(i),z=G.X(j),y=G.Y(v),u=G.Y(w),up=w>=v,c=up?COL.ema:COL.rose,l=Math.min(x,z),t=Math.min(y,u),n=Math.abs(j-i),S=M.S;
  g.innerHTML=`<g clip-path="url(#cp)"><rect x="${l}" y="${t}" width="${Math.max(1,Math.abs(z-x))}" height="${Math.max(1,Math.abs(u-y))}" fill="${c}" opacity=".22"/><path d="M${l} ${y}H${Math.max(x,z)}M${l} ${u}H${Math.max(x,z)}M${(x+z)/2} ${y}V${u}" stroke="${c}" stroke-width="1.5" fill="none"/><circle cx="${x}" cy="${y}" r="4" fill="${c}"/><circle cx="${z}" cy="${u}" r="4" fill="${c}"/></g>`;
  const d=(w/v-1)*100,many=(k,o)=>`${k} ${o}${k===1?'':'s'}`,len=S.unit==='week'?many(n,'week'):S.unit==='min'?`${many(n,'candle')}, ${many(Math.abs(S.day[j]-S.day[i]),'day')}`:many(n,'trading day'),gap=p.gap?.(v,w);
  ruler.innerHTML=`<b>${d>0?'+':d<0?'−':''}${Math.abs(d).toFixed(Math.abs(d)<100?1:0)}%</b>${gap?gap+', ':''}${len}`;
  const rw=ruler.offsetWidth,rh=ruler.offsetHeight,cy=up?Math.max(2,t-rh-10):Math.min(G.vb-rh,Math.max(y,u)+10);
  ruler.style.transform=`translate(${Math.max(4,Math.min(G.W-rw-4,(x+z)/2-rw/2))}px,${cy}px)`;ruler.style.visibility='visible'};
 const armed=v=>{arm=v;$$('[data-z=rule]').setAttribute('aria-pressed',v);svg.style.touchAction=v?'none':'pan-y'};armed(false);
 const clear=()=>{R=null;press=null;measure()};

 const at=e=>{const b=svg.getBoundingClientRect();return[e.clientX-b.left,e.clientY-b.top]},over=x=>Math.max(G.i0,Math.min(G.i1,Math.floor((x-G.P)/G.step)+V.a));
 svg.addEventListener('pointerdown',e=>{if(e.button||!G)return;const[x,y]=at(e);ptr.set(e.pointerId,[x,y]);moved=0;try{svg.setPointerCapture(e.pointerId)}catch{}
  if(ptr.size===2){const[a,b]=[...ptr.values()];pinch=Math.max(20,Math.hypot(a[0]-b[0],a[1]-b[1]));drag=press=null;if(R?.on)clear();show(-1);return}
  if(e.shiftKey||arm){e.preventDefault();svg.focus({preventScroll:true});if(R?.on){R.b=point(x,y);R.on=false;press=null;armed(false);measure();return}const a=point(x,y);R={a,b:a,on:true};press=[x,y];show(-1);measure();return}
  if(R)clear();drag={x,a:V.a};show(over(x))});
 svg.addEventListener('pointermove',e=>{if(!G)return;const[x,y]=at(e);if(ptr.has(e.pointerId))ptr.set(e.pointerId,[x,y]);
  if(pinch&&ptr.size===2){const[a,b]=[...ptr.values()],d=Math.max(20,Math.hypot(a[0]-b[0],a[1]-b[1]));zoom(pinch/d,(a[0]+b[0])/2);pinch=d;return}
  if(R?.on){R.b=point(x,y);measure();return}
  if(drag){const d=x-drag.x;if(!drag.go&&Math.abs(d)>4&&(V.n<most())){drag.go=true;box.classList.add('grab');show(-1)}if(drag.go){const a=V.a;V.a=drag.a-d/G.step;fit();if(V.a!==a)soon();return}}
  show(over(x))});
 const up=e=>{const[x,y]=at(e);ptr.delete(e.pointerId);if(ptr.size<2)pinch=null;
  if(R?.on&&press&&Math.hypot(x-press[0],y-press[1])>8&&e.type==='pointerup'){R.b=point(x,y);R.on=false;press=null;armed(false);measure()}else if(R?.on&&e.type==='pointercancel')clear();
  drag=null;box.classList.remove('grab')};
 svg.addEventListener('pointerup',up);svg.addEventListener('pointercancel',up);
 svg.addEventListener('pointerleave',()=>{if(!drag)show(-1)});svg.addEventListener('blur',()=>show(-1));
 svg.addEventListener('wheel',e=>{if(!G)return;if(e.ctrlKey||e.metaKey){e.preventDefault();V.f=(V.f||0)+e.deltaY;const f=Math.exp(Math.max(-60,Math.min(60,V.f))*.012);if(Math.abs(Math.round(V.n*f)-V.n)>=1){V.f=0;zoom(f,at(e)[0])}}
  else if(Math.abs(e.deltaX)>Math.abs(e.deltaY)&&V.n<most()){e.preventDefault();moved+=e.deltaX/G.step;const d=Math.trunc(moved);if(d){moved-=d;V.a+=d;fit();soon()}}},{passive:false});
 const mid=()=>{const i=M.anchor??M.S.c.length-1;return G.see(i)?G.X(i):G.P+(G.right-G.P)/2};
 svg.addEventListener('keydown',e=>{if(!G||e.metaKey||e.ctrlKey||e.altKey)return;const d={ArrowLeft:-1,ArrowRight:1}[e.key];
  if(d){e.preventDefault();const i=hover<0?M.anchor??G.i1:Math.max(0,Math.min(M.S.c.length-1,hover+d));if(i<G.i0||i>G.i1){V.a+=i<G.i0?i-G.i0:i-G.i1;fit();hover=i;draw()}else show(i)}
  else if(e.key==='+'||e.key==='=')zoom(.7,mid());else if(e.key==='-')zoom(1/.7,mid());else if(e.key==='0'){V={...V0};draw()}});
 addEventListener('keydown',e=>{if(e.key==='Escape'&&(R||arm)){armed(false);clear()}});
 p.tools.addEventListener('click',e=>{const b=e.target.closest('[data-z],[data-tf]');if(!b||!M)return;const z=b.dataset.z;
  if(b.dataset.tf){if(b.dataset.tf!==tf)p.onTf(b.dataset.tf);return}
  if(z==='in')zoom(.7,mid());else if(z==='out')zoom(1/.7,mid());else if(z==='all'){V={...V0};draw()}else{clear();armed(!arm)}});
 new ResizeObserver(()=>{if(M)p.resize?p.resize():draw()}).observe(box);

 /* model: S, view {a,n}, pad (empty slots to the right), tick, axis, lines, under, over, busy, anchor, name. keep = same chart as before, so keep zoom and ruler */
 return{set:(m,size,keep)=>{const same=keep&&M&&size===tf,still=same&&V&&V.n===V0.n&&V.a===V0.a;tf=size;M=m;V0={...m.view};if(!same||!V){V={...m.view};R=null;press=null;armed(false)}label();const z=V;V=V0;fit();V0=V;V=same&&!still?z:{...V0};fit();hover=same?hover:-1;draw()},
  show,say,clear,redraw:draw,get tf(){return tf},get geo(){return G},get view(){return{...V}}}};
return{make,dots,weekly,minutes,clock,monday,COL}})();
