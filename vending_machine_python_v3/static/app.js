const P=JSON.parse(document.getElementById('data').textContent),$=s=>document.querySelector(s);
const fmt=n=>'Rp '+Number(n).toLocaleString('id-ID');
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
let cart={},paid=0,busy=false;            // cart: id produk -> jumlah
const prod=id=>P.find(p=>p.id==id);
const total=()=>Object.entries(cart).reduce((t,[i,q])=>t+prod(i).price*q,0);
const count=()=>Object.values(cart).reduce((a,b)=>a+b,0);
function log(t){const l=$('#log'),li=document.createElement('li');li.textContent='• '+t;l.prepend(li);while(l.children.length>4)l.lastChild.remove()}
function shelf(){$('#shelf').innerHTML=P.map(p=>{const q=cart[p.id]||0,left=p.stock-q;
  return `<button type="button" class="item${q?' on':''}" data-id="${p.id}"${left<1?' disabled':''}><span class="c">${esc(p.code)}</span>${q?`<span class="q">×${q}</span>`:''}<span class="e">${esc(p.emoji)}</span><span class="n">${esc(p.name)}</span><span class="p">${fmt(p.price)}</span><span class="s ${left<1?'out':left<=3?'low':''}">${left<1?'Habis':left<=3?'Sisa '+left:'Stok '+left}</span></button>`}).join('')}
function say(t,k=''){const b=$('#big');b.textContent=t;b.className='big '+k}
function view(){
  const t=total(),n=count();let ok=false;
  $('#lItem').textContent=n?`${n} item · Total ${fmt(t)}`:'Pilih produk di etalase';
  $('#lAmt').textContent=fmt(paid);const st=$('#lSt');
  $('#cart').innerHTML=Object.entries(cart).map(([i,q])=>`<li><span>${esc(prod(i).name)}</span><button type="button" data-m="${i}" aria-label="Kurangi">−</button><b>${q}</b><button type="button" data-p="${i}" aria-label="Tambah">+</button><b>${fmt(prod(i).price*q)}</b></li>`).join('');
  if(!n){st.textContent=paid?'Pilih produk':'Masukkan uang';st.className='lcd-st';say(paid?'Uang masuk '+fmt(paid):'Pilih produk dan masukkan uang.')}
  else if(paid<t){st.textContent='Kurang '+fmt(t-paid);st.className='lcd-st bad';say('Kurang '+fmt(t-paid)+'. Tambah uang atau pilih produk lagi.','bad')}
  else{ok=true;st.textContent='Kembalian '+fmt(paid-t);st.className='lcd-st';say('Kembalian '+fmt(paid-t)+'. Tekan Bayar atau pilih produk lagi.','ok')}
  $('#pay').disabled=!ok||busy;shelf()}
function reset(){cart={};paid=0;view()}
function add(id){const p=prod(id);if((cart[id]||0)>=p.stock){say('Stok '+p.name+' habis','bad');return}cart[id]=(cart[id]||0)+1;log(`Dipilih ${p.name} (${p.code})`);view()}
$('#shelf').addEventListener('click',e=>{const b=e.target.closest('.item');if(b)add(b.dataset.id)});
$('#cart').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;
  if(b.dataset.p)add(b.dataset.p);else{const i=b.dataset.m;cart[i]--;if(cart[i]<1)delete cart[i];view()}});
$('#more').onclick=()=>{view();say('Silakan pilih produk lagi sebelum menekan Bayar.');$('#shelf').scrollIntoView({behavior:'smooth',block:'center'})};
document.querySelectorAll('[data-add]').forEach(b=>b.onclick=()=>{paid=Math.min(paid+ +b.dataset.add,9999999);view()});
document.querySelectorAll('[data-k]').forEach(b=>b.onclick=()=>{const k=b.dataset.k;paid=k==='del'?Math.floor(paid/10):Math.min(+(String(paid)+k),9999999);view()});
$('#cancel').onclick=()=>{if(paid)log('Dibatalkan, uang '+fmt(paid)+' dikembalikan');else if(count())log('Transaksi dibatalkan');reset()};
$('#pay').onclick=async()=>{if(!count()||busy)return;busy=true;view();
  try{const r=await fetch('/api/buy',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({items:Object.entries(cart).map(([id,qty])=>({id:+id,qty})),paid})}),d=await r.json();
    if(!r.ok){log('Gagal: '+d.error);busy=false;if(d.refund){reset()}else view();say(d.error,'bad');return}
    d.items.forEach(i=>{prod(i.id).stock=i.stock});
    $('#tray').innerHTML=d.items.slice(0,4).map(i=>`<span class="drop">${esc(i.emoji)}</span>`).join('');
    log(`${d.items.map(i=>i.name+' ×'+i.qty).join(', ')} keluar, kembalian ${fmt(d.change)}`);
    busy=false;reset();say(d.change?`Terima kasih. Ambil kembalian ${fmt(d.change)}.`:'Terima kasih. Silakan ambil produk.','ok');return
  }catch{say('Koneksi ke mesin gagal','bad')}
  busy=false;view()};
addEventListener('keydown',e=>{if(e.target.tagName==='INPUT')return;if(/^\d$/.test(e.key))document.querySelector(`[data-k="${e.key}"]`).click();else if(e.key==='Backspace')document.querySelector('[data-k=del]').click();else if(e.key==='Enter')$('#pay').click();else if(e.key==='Escape')$('#cancel').click()});
view();
