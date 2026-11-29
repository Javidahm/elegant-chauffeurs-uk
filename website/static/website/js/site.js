(function(){var d=document;d.documentElement.classList.add('uec-js');
var p=location.pathname;d.querySelectorAll('.uec-menu>li>a').forEach(function(a){var h=a.getAttribute('href');if((h==='/'&&p==='/')||(h!=='/'&&p.indexOf(h)===0))a.classList.add('is-on')});
d.addEventListener('DOMContentLoaded',function(){
var els=d.querySelectorAll('.uec-sec .uec-head,.uec-card,.uec-pcard,.uec-tile,.uec-steps>div,.uec-feat,.uec-split>*,.uec-ev,.uec-faq details,.uec-cta .uec-wrap,.uec-mapapp,.uec-wiz>*');
if('IntersectionObserver' in window){var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){var t=e.target;t.classList.add('in');io.unobserve(t);setTimeout(function(){t.classList.remove('uec-rv','in');t.style.transitionDelay=''},1100)}})},{threshold:.06});els.forEach(function(el,i){el.classList.add('uec-rv');el.style.transitionDelay=(i%4)*70+'ms';io.observe(el)})}
d.querySelectorAll('input[data-uec-ac]').forEach(ac);
d.querySelectorAll('form[data-uec-quick]').forEach(function(f){var dt=f.querySelector('input[type=date]');if(dt){dt.min=new Date().toISOString().slice(0,10)}f.addEventListener('submit',function(e){e.preventDefault();var o={};new FormData(f).forEach(function(v,k){o[k]=v});f.querySelectorAll('input[data-uec-ac]').forEach(function(i){if(i.dataset.lat){o[i.name+'_ll']=[+i.dataset.lat,+i.dataset.lng]}});try{sessionStorage.setItem('uecBook',JSON.stringify(o))}catch(x){}location.href='/contact/#book'})});
});
var PRE=[['Heathrow Airport (LHR)','Terminals 2, 3, 4 & 5',51.47,-0.4543,'a'],['Gatwick Airport (LGW)','North & South Terminals',51.1537,-0.1821,'a'],['Stansted Airport (STN)','Essex',51.886,0.2389,'a'],['Luton Airport (LTN)','Bedfordshire',51.8747,-0.3683,'a'],['London City Airport (LCY)','Royal Docks',51.5048,0.0495,'a'],['Southend Airport (SEN)','Essex',51.5703,0.6933,'a'],['St Pancras International','Eurostar & rail, London N1',51.5314,-0.1261,'s'],['Kings Cross Station','London N1',51.5308,-0.1238,'s'],['Euston Station','London NW1',51.5282,-0.1337,'s'],['Paddington Station','London W2',51.5154,-0.1755,'s'],['Victoria Station','London SW1',51.4952,-0.1441,'s'],['Waterloo Station','London SE1',51.5031,-0.1132,'s'],['Liverpool Street Station','London EC2',51.5178,-0.0823,'s'],['Southampton Cruise Port','Hampshire',50.8998,-1.4136,'s'],['Dover Cruise Port','Kent',51.1136,1.3145,'s'],['Wembley Stadium','London HA9',51.556,-0.2796,'v'],['The O2 Arena','Greenwich, London SE10',51.503,0.0032,'v'],['Ascot Racecourse','Berkshire',51.4107,-0.6787,'v'],['Wimbledon, All England Club','London SW19',51.4343,-0.2145,'v']];
function ac(inp){var box=d.createElement('div');box.className='uec-ac';inp.parentNode.appendChild(box);inp.setAttribute('autocomplete','off');var t,seq=0,hi=-1;
function pick(it){inp.value=it.t+(it.s?', '+it.s:'');inp.dataset.lat=it.la;inp.dataset.lng=it.ln;box.classList.remove('on');inp.dispatchEvent(new CustomEvent('uec:pick',{bubbles:true,detail:it}))}
function render(items){box.innerHTML='';hi=-1;if(!items.length){box.classList.remove('on');return}items.forEach(function(it){var b=d.createElement('button');b.type='button';var ic=d.createElement('i');ic.textContent=it.k==='a'?'✈':it.k==='pc'?'⌖':it.k==='s'?'◆':'●';var w=d.createElement('span');w.textContent=it.t;var sm=d.createElement('small');sm.textContent=it.s||'';w.appendChild(sm);b.appendChild(ic);b.appendChild(w);b.addEventListener('mousedown',function(e){e.preventDefault();pick(it)});b._it=it;box.appendChild(b)});box.classList.add('on')}
function go(){var q=inp.value.trim();delete inp.dataset.lat;delete inp.dataset.lng;if(q.length<2){render([]);return}var ql=q.toLowerCase();var loc=PRE.filter(function(x){return x[0].toLowerCase().indexOf(ql)>-1}).slice(0,4).map(function(x){return{t:x[0],s:x[1],la:x[2],ln:x[3],k:x[4]}});var isPc=/^[a-z]{1,2}\d/i.test(q);var my=++seq;render(loc);
fetch('https://api.postcodes.io/'+(isPc?'postcodes':'places')+'?limit=8&q='+encodeURIComponent(q)).then(function(r){return r.json()}).then(function(j){if(my!==seq)return;var res=(j.result||[]).map(function(r){return isPc?{t:r.postcode,s:[r.admin_ward,r.admin_district].filter(Boolean).join(', '),la:r.latitude,ln:r.longitude,k:'pc'}:{t:r.name_1,s:[r.district_borough||r.county_unitary,r.county_unitary&&r.county_unitary!==r.district_borough?r.county_unitary:r.region].filter(Boolean).join(', '),la:r.latitude,ln:r.longitude,k:'pl',lon:r.region==='London'?0:1}});if(!isPc){res.sort(function(a,b){return a.lon-b.lon})}if(d.activeElement===inp)render(loc.concat(res))}).catch(function(){})}
inp.addEventListener('input',function(){clearTimeout(t);t=setTimeout(go,200)});
inp.addEventListener('focus',function(){if(inp.value.trim().length>=2&&!inp.dataset.lat)go()});
inp.addEventListener('blur',function(){setTimeout(function(){box.classList.remove('on')},160)});
inp.addEventListener('keydown',function(e){var bs=box.querySelectorAll('button');if(!box.classList.contains('on')||!bs.length)return;if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();hi=(hi+(e.key==='ArrowDown'?1:-1)+bs.length)%bs.length;bs.forEach(function(b,i){b.classList.toggle('hi',i===hi)});bs[hi].scrollIntoView({block:'nearest'})}else if(e.key==='Enter'){e.preventDefault();pick(bs[hi<0?0:hi]._it)}else if(e.key==='Escape'){box.classList.remove('on')}})}
window.uecAC=ac;
window.uecMiles=function(a,b){var R=3958.8,r=Math.PI/180,x=(b[0]-a[0])*r,y=(b[1]-a[1])*r,h=Math.sin(x/2)*Math.sin(x/2)+Math.cos(a[0]*r)*Math.cos(b[0]*r)*Math.sin(y/2)*Math.sin(y/2);return 2*R*Math.asin(Math.sqrt(h))};
})();

(function(){
document.querySelectorAll("form[data-uec-quick]").forEach(function(f){
var dro=f.elements["Dropoff"],vs=f.elements["Vehicle"],tm=f.elements["Time"];if(!dro||!vs)return;
var wrap=dro.parentNode,lab=wrap.querySelector("label"),oLab=lab?lab.textContent:"Drop-off",oPh=dro.placeholder;
var vw=vs.parentNode,hw=vw.cloneNode(true);hw.style.display="none";
var hs=hw.querySelector("select");hs.name="Hours";hs.required=false;hs.disabled=true;hs.setAttribute("aria-label","Hours");hs.innerHTML="";
["3","4","5","6","7","8","10","12"].forEach(function(n){var o=document.createElement("option");o.value=n+" hours";o.textContent=n+" hours"+(n==="3"?" (minimum)":"");hs.appendChild(o);});
var hl=hw.querySelector("label");if(hl)hl.textContent="How many hours? (minimum 3)";
var hsv=hw.querySelector("svg"),tsv=tm&&tm.parentNode.querySelector("svg");if(hsv&&tsv)hsv.parentNode.replaceChild(tsv.cloneNode(true),hsv);
wrap.parentNode.insertBefore(hw,wrap.nextSibling);
for(var k=vs.options.length-1;k>=0;k--){if(/any|economy/i.test(vs.options[k].value))vs.removeChild(vs.options[k]);}
var ph=document.createElement("option");ph.value="";ph.textContent="Choose your vehicle";vs.insertBefore(ph,vs.firstChild);vs.required=true;vs.selectedIndex=0;
function sync(){var c=f.querySelector('input[name="Trip"]:checked');var h=!!c&&c.value.toLowerCase().indexOf("hour")>-1;
hw.style.display=h?"":"none";hs.disabled=!h;
if(lab)lab.textContent=h?"Final drop-off (optional)":oLab;
dro.placeholder=h?"Leave blank if not sure":oPh;
dro.required=!h;}
f.addEventListener("change",function(e){if(e.target&&e.target.name==="Trip")sync();});
sync();
});
})();


(function(){
function geocode(inp){return new Promise(function(res){var q=inp.value.trim();if(inp.dataset.lat||q.length<3){res();return;}
var tok=(inp._g=(inp._g||0)+1);
function done(la,ln){if(tok===inp._g&&inp.value.trim()===q){inp.dataset.lat=la;inp.dataset.lng=ln;inp.dispatchEvent(new Event("change",{bubbles:true}));}res();}
function nom(){fetch("https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=gb&q="+encodeURIComponent(q)).then(function(r){return r.json();}).then(function(j){if(j&&j[0])done(parseFloat(j[0].lat),parseFloat(j[0].lon));else res();}).catch(function(){res();});}
var pc=/^[A-Za-z]{1,2}\d[A-Za-z\d]?\s*\d[A-Za-z]{2}$/.test(q);
if(pc){fetch("https://api.postcodes.io/postcodes/"+encodeURIComponent(q.replace(/\s+/g,""))).then(function(r){return r.json();}).then(function(j){if(j&&j.result)done(j.result.latitude,j.result.longitude);else nom();}).catch(nom);}else nom();
setTimeout(res,6000);});}
window.uecGeocode=geocode;
document.querySelectorAll("input[data-uec-ac]").forEach(function(inp){inp.addEventListener("blur",function(){setTimeout(function(){geocode(inp);},300);});});
function lonNow(){var s=new Date().toLocaleString("sv-SE",{timeZone:"Europe/London"});var m=/(\d+)-(\d+)-(\d+)[ T](\d+):(\d+)/.exec(s);return m?Date.UTC(+m[1],+m[2]-1,+m[3],+m[4],+m[5]):0;}
function mkTime(inp,lt){if(!inp||inp.dataset.uecT)return;inp.dataset.uecT="1";
var w=inp.parentNode,cs=getComputedStyle(inp);var box=document.createElement("div");box.className="uec-tsel";box.style.font=cs.font;box.style.color=cs.color;
var hh=document.createElement("select"),mm=document.createElement("select");
[hh,mm].forEach(function(s){s.style.font="inherit";s.style.color="inherit";});
hh.setAttribute("aria-label",lt+" hour");mm.setAttribute("aria-label",lt+" minutes");
function opt(s,val,t){var o=document.createElement("option");o.value=val;o.textContent=t;s.appendChild(o);}
opt(hh,"","HH");opt(mm,"","MM");
for(var h=0;h<24;h++){var hs=(h<10?"0":"")+h;opt(hh,hs,hs);}
for(var m=0;m<60;m+=5){var ms=(m<10?"0":"")+m;opt(mm,ms,ms);}
var sep=document.createElement("span");sep.textContent=":";
box.appendChild(hh);box.appendChild(sep);box.appendChild(mm);
["padding","border","borderRadius","background","boxShadow","boxSizing","minHeight","height"].forEach(function(k){box.style[k]=cs[k];});box.style.width="100%";
inp.required=false;hh.required=true;inp.style.display="none";w.appendChild(box);
function push(){if(hh.value&&!mm.value)mm.value="00";inp.value=hh.value?hh.value+":"+mm.value:"";inp.dispatchEvent(new Event("input",{bubbles:true}));inp.dispatchEvent(new Event("change",{bubbles:true}));}
hh.addEventListener("change",push);mm.addEventListener("change",push);}
document.querySelectorAll("form[data-uec-quick]").forEach(function(f){
var tm=f.elements["Time"],dt=f.elements["Date"],pu=f.elements["Pickup"],dr=f.elements["Dropoff"];if(!tm||!dt||!pu||!dr)return;
var st=document.createElement("style");st.textContent=".uec-tsel{display:flex;align-items:center;gap:6px;width:100%}.uec-tsel select{flex:1;min-width:0;border:0;background:transparent;padding:2px 0;outline:0;cursor:pointer}.uec-tsel span{opacity:.6}";document.head.appendChild(st);
var l1=dt.parentNode.querySelector("label");if(l1)l1.textContent="Pickup date";
var l2=tm.parentNode.querySelector("label");if(l2)l2.textContent="Pickup time";
mkTime(tm,"Pickup time");
var row=dt.parentNode.parentNode;if(row===f)row=dt.parentNode;
function msg(txt){var d=document.createElement("div");d.setAttribute("role","alert");d.style.cssText="display:none;color:#c0392b;font-size:13px;margin:8px 2px 0;line-height:1.4";d.textContent=txt;row.parentNode.insertBefore(d,row.nextSibling);return d;}
var nt=msg("Bookings need at least 4 hours' notice. Please choose a later pickup time.");
var ne=msg("");
function soon(){var d=dt.value,t=tm.value;if(!d||!t)return false;var a=/^(\d+)-(\d+)-(\d+)$/.exec(d),b=/^(\d+):(\d+)/.exec(t);if(!a||!b)return false;return Date.UTC(+a[1],+a[2]-1,+a[3],+b[1],+b[2])<lonNow()+4*3600000;}
f.addEventListener("change",function(e){if(e.target&&(e.target.name==="Date"||e.target.name==="Time"))nt.style.display=soon()?"block":"none";});
f.addEventListener("submit",function(e){
if(soon()){e.preventDefault();e.stopImmediatePropagation();nt.style.display="block";nt.scrollIntoView({behavior:"smooth",block:"center"});return;}
var c=f.querySelector('input[name="Trip"]:checked'),isH=!!c&&c.value.toLowerCase().indexOf("hour")>-1;
var need=[pu];if(!isH)need.push(dr);var miss=need.filter(function(x){return !x.dataset.lat;});if(!miss.length)return;
e.preventDefault();e.stopImmediatePropagation();ne.textContent="Checking your addresses...";ne.style.display="block";
Promise.all(miss.map(geocode)).then(function(){var still=need.some(function(x){return !x.dataset.lat;});if(still){ne.textContent="We could not find that address. Please choose it from the suggestions list.";}else{ne.style.display="none";f.requestSubmit();}});
},true);
});
})();
