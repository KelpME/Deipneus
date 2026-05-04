const state = {items:[],breadcrumb:[],parentId:null,mode:'browse',searchResults:[],searchQuery:'',currentTab:'inventory'};
const recipeState = {recipes:[],currentRecipe:null,view:'list',wcmResults:[],grouped:[],wcmMap:{},collapsedCats:{},activeTags:[],hasIngredientsFilter:false,detailVariants:[]};
let pendingPhotoFile=null;

async function api(path,opts={}){
  const res=await fetch('/api'+path,{headers:{'Content-Type':'application/json'},...opts,
    body:opts.body?JSON.stringify(opts.body):undefined});
  if(!res.ok){const err=await res.json().catch(()=>({}));throw new Error(err.detail||res.statusText);}
  return res.json();
}

async function loadBrowse(parentId=null){
  state.mode='browse';state.parentId=parentId;
  const p=parentId!==null?'?parent_id='+parentId:'';
  const data=await api('/items'+p);
  state.items=data.items;state.breadcrumb=data.breadcrumb;render();
}
function navigateTo(id){loadBrowse(id);}
function goBack(){
  if(state.mode==='search'){state.mode='browse';document.getElementById('search').value='';loadBrowse(state.parentId);return;}
  if(state.breadcrumb.length>1)loadBrowse(state.breadcrumb[state.breadcrumb.length-2].id);
  else loadBrowse(null);
}

function render(){renderBreadcrumb();renderContent();updateBackButton();updateBottomBar();}
function updateBottomBar(){
  const isInv=state.currentTab==='inventory';
  const isBook=state.currentTab==='books';
  const isRecipe=state.currentTab==='recipes';
  const isRecipeDetail=isRecipe&&recipeState.view==='detail';
  const inSection=isBook&&bookState.view==='section';
  const sectionHasContent=inSection&&bookState.currentSection?.status==='done'&&bookState.currentSection?.content;

  document.getElementById('bottomBarInventory').style.display=isInv?'':'none';
  document.getElementById('bottomBarBooks').style.display=(isBook&&!inSection)?'':'none';
  document.getElementById('bottomBarSection').style.display=inSection?'':'none';
  document.getElementById('bottomBarRecipes').style.display=(isRecipe&&!isRecipeDetail)?'':'none';
  document.getElementById('bottomBarRecipeDetail').style.display=isRecipeDetail?'':'none';
  // Inventory: show scan button only when inside a container
  if(isInv){
    document.getElementById('barScan').style.display=state.parentId!==null&&state.mode==='browse'?'':'none';
  }
  // Books: hide bottom bar buttons when inside a section
  if(isBook){
    document.getElementById('barAddBook').style.display='none';
    document.getElementById('barAddSection').style.display='none';
    document.getElementById('barExtractRecipes').disabled=!sectionHasContent;
  }
  // Recipe detail: show variation bar
  if(isRecipeDetail){
    renderVariationBar();
  }
}
function switchTab(tab){
  state.currentTab=tab;
  document.getElementById('tabInventory').classList.toggle('active',tab==='inventory');
  document.getElementById('tabBooks').classList.toggle('active',tab==='books');
  document.getElementById('tabRecipes').classList.toggle('active',tab==='recipes');
  updateBottomBar();

  // Crossfade transition (350ms fade through transition frame)
  if(window.animateHeaderBanners){
    animateHeaderBanners(tab);
  }

  // Render instantly from cached data, then refresh in background
  if(tab==='inventory'){
    const hi=document.getElementById('headerIcon');
    if(hi)hi.textContent='';
    document.getElementById('search').placeholder='Search…';
    state.mode='browse';
    render();              // instant: cached items
    loadBrowse(state.parentId); // background refresh
  }else if(tab==='books'){
    const hi=document.getElementById('headerIcon');
    if(hi)hi.textContent='';
    document.getElementById('search').placeholder='Search books…';
    bookState.view='list';
    renderBooks();         // instant: cached books
    loadBooks();           // background refresh
  }else{
    const hi=document.getElementById('headerIcon');
    if(hi)hi.textContent='';
    document.getElementById('search').placeholder='Search recipes…';
    recipeState.view='list';
    renderRecipesFromCache();   // instant: cached recipes
    loadRecipes();              // background refresh
  }
}

// Header banner crossfade animation
const BANNER_MAP={inventory:'bannerInventory',books:'bannerBooks',recipes:'bannerRecipes'};
let prevTab='inventory';
let bannerAnimTimer=null;
function animateHeaderBanners(tab){
  if(tab===prevTab)return;
  // Cancel any in-flight animation
  if(bannerAnimTimer!==null){clearTimeout(bannerAnimTimer);bannerAnimTimer=null;}
  const fromEl=document.getElementById(BANNER_MAP[prevTab]);
  const toEl=document.getElementById(BANNER_MAP[tab]);
  const transEl=document.getElementById('bannerTransition');
  if(!fromEl||!toEl||!transEl)return;
  // Force all banners hidden except 'from', then show transition
  Object.values(BANNER_MAP).forEach(id=>{const e=document.getElementById(id);if(e)e.style.opacity='0';});
  transEl.style.opacity='1';
  fromEl.style.opacity='0';
  bannerAnimTimer=setTimeout(()=>{
    transEl.style.opacity='0';
    toEl.style.opacity='1';
    bannerAnimTimer=null;
  },600);
  prevTab=tab;
}
window.animateHeaderBanners=animateHeaderBanners;

function renderBreadcrumb(){
  const el=document.getElementById('breadcrumb');
  if(!el)return;  // breadcrumb removed from layout
  if(state.mode==='search'){el.innerHTML='<span class="crumb current">Search Results</span>';return;}
  let html='<span class="crumb'+(state.breadcrumb.length===0?' current':'')+'" onclick="loadBrowse(null)">All</span>';
  state.breadcrumb.forEach((c,i)=>{
    html+='<span class="sep">›</span>';
    html+='<span class="crumb'+(i===state.breadcrumb.length-1?' current':'')+'" onclick="navigateTo('+c.id+')">'+esc(c.name)+'</span>';
  });
  el.innerHTML=html;
}

function updateBackButton(){
  document.getElementById('backBtn').style.display=(state.breadcrumb.length>0||state.mode==='search')?'inline-block':'none';
}

function renderContent(){
  const el=document.getElementById('content');
  if(state.mode==='search'){renderSearchResults(el);return;}
  const containers=state.items.filter(i=>i.is_container);
  const items=state.items.filter(i=>!i.is_container);
  if(!containers.length&&!items.length){
    el.innerHTML='<div class="empty"><div class="empty-icon"></div><div class="empty-text">Nothing here yet<br>Tap + to get started</div></div>';
    return;
  }
  let html='';
  if(containers.length){
    html+='<div class="section-label">Containers</div>';
    html+='<div class="cards-grid">';
    containers.forEach(c=>{html+=renderCard(c,true);});
    html+='</div>';
  }
  if(items.length){
    html+='<div class="section-label">Items</div>';
    html+='<div class="cards-grid">';
    items.forEach(i=>{html+=renderCard(i,false);});
    html+='</div>';
  }
  el.innerHTML=html;
}

function renderCard(item,isContainer){
  const emoji=isContainer?'':'';
  const icon=item.has_icon?'<img src="/api/items/'+item.id+'/icon" alt="" loading="lazy">':emoji;
  const meta=[];
  if(item.description)meta.push(esc(item.description));
  if(item.quantity>1)meta.push('×'+item.quantity);
  if(item.tags)meta.push(esc(item.tags));
  const badge=isContainer?'<span class="card-count">'+item.child_count+'</span>':'';
  const arrow=isContainer?'<span class="card-arrow">›</span>':'';
  return '<div class="card" data-id="'+item.id+'" data-container="'+isContainer+'">'+
    '<div class="card-inner" onclick="handleCardClick('+item.id+','+isContainer+')">'+
      '<div class="card-icon">'+icon+'</div>'+
      '<div class="card-body">'+
        '<div class="card-name">'+esc(item.name)+'</div>'+
        (meta.length?'<div class="card-meta">'+meta.join(' · ')+'</div>':'')+
      '</div>'+badge+arrow+
    '</div>'+
    '<div class="card-actions">'+
      '<button class="edit" onclick="event.stopPropagation();openEditModal('+item.id+')">Edit</button>'+
      '<button class="delete" onclick="event.stopPropagation();confirmDelete('+item.id+',\''+esc(item.name)+'\')">Delete</button>'+
    '</div></div>';
}

function renderSearchResults(el){
  if(!state.searchResults.length){
    el.innerHTML='<div class="empty"><div class="empty-icon"></div><div class="empty-text">No results for "'+esc(state.searchQuery)+'"</div></div>';
    return;
  }
  let html='<div class="section-label">'+state.searchResults.length+' result'+(state.searchResults.length!==1?'s':'')+'</div>';
  html+='<div class="cards-grid">';
  state.searchResults.forEach(item=>{
    const isC=item.child_count>0;
    html+='<div class="card" data-id="'+item.id+'">'+
      '<div class="card-inner" onclick="navigateTo('+(item.parent_id||'null')+')">'+
        '<div class="card-icon">'+(item.has_icon?'<img src="/api/items/'+item.id+'/icon" alt="" loading="lazy">':(isC?'':''))+'</div>'+
        '<div class="card-body">'+
          '<div class="card-name">'+esc(item.name)+'</div>'+
          '<div class="card-meta">'+esc(item.path_string||'Root')+(item.quantity>1?' · ×'+item.quantity:'')+'</div>'+
        '</div>'+
      '</div>'+
      '<div class="card-actions">'+
        '<button class="edit" onclick="event.stopPropagation();openEditModal('+item.id+')">Edit</button>'+
        '<button class="delete" onclick="event.stopPropagation();confirmDelete('+item.id+',\''+esc(item.name)+'\')">Delete</button>'+
      '</div></div>';
  });
  html+='</div>';
  el.innerHTML=html;
}

function handleCardClick(id,isContainer){if(isContainer)navigateTo(id);}
function esc(s){const d=document.createElement('div');d.textContent=s||'';return d.innerHTML;}

async function performMove(itemId,newParentId){
  try{await api('/items/'+itemId+'/move',{method:'PUT',body:{parent_id:newParentId}});loadBrowse(state.parentId);closeModal();}
  catch(err){alert('Move failed: '+err.message);}
}

// Search
let searchTimer=null;
document.getElementById('search').addEventListener('input',e=>{
  clearTimeout(searchTimer);const q=e.target.value.trim();
  if(!q){if(state.currentTab==='inventory'&&state.mode==='search')loadBrowse(state.parentId);
    else if(state.currentTab==='recipes')loadRecipes();return;}
  searchTimer=setTimeout(async()=>{
    if(state.currentTab==='inventory'){state.mode='search';state.searchQuery=q;
      const data=await api('/search?q='+encodeURIComponent(q));state.searchResults=data.results;render();}
    else{recipeState.view='search';recipeState.searchQuery=q;
      const data=await api('/recipes/search?q='+encodeURIComponent(q));
      recipeState.recipes=data.recipes||[];renderRecipes();}
  },250);
});

// Add / Edit
let editingId=null,addType='item';

function openAddModal(type){
  addType=type;editingId=null;
  if(type==='container')showModal('New Container','Containers hold other items and containers',{name:'',description:'',tags:'',quantity:1,item_type:'container'},true);
  else showModal('New Item','A single item or group of identical items',{name:'',description:'',tags:'',quantity:1,item_type:'item'},false);
}

async function openEditModal(id){
  editingId=id;
  let item=state.items.find(i=>i.id===id)||state.searchResults.find(i=>i.id===id);
  if(!item){const data=await api('/items/'+id);item=data;}
  const isC=item.child_count>0;
  showModal('Edit '+(isC?'Container':'Item'),null,item,isC);
}

function showModal(title,subtitle,data,hideQty){
  const o=document.createElement('div');o.className='modal-overlay';o.id='modal';
  let html='<div class="modal"><h2>'+title+'</h2>' +
    (subtitle?'<div class="subtitle">'+subtitle+'</div>':'') +
    '<input type="hidden" id="f-type" value="'+(data.item_type||'item')+'">' +
    '<div class="form-group"><label>Name</label><input id="f-name" value="'+esc(data.name||'')+'" placeholder="'+(hideQty?'e.g. Fridge, Pantry, Freezer…':'e.g. Flour, Eggs, Vanilla Extract…')+'"></div>' +
    '<div class="form-group"><label>Description</label><textarea id="f-desc" placeholder="Optional notes…">'+esc(data.description||'')+'</textarea></div>';
  if(!hideQty){
    html+='<div class="form-row"><div class="form-group"><label>Quantity</label><input id="f-qty" type="number" min="1" value="'+(data.quantity||1)+'"></div>' +
      '<div class="form-group"><label>Tags</label><input id="f-tags" value="'+esc(data.tags||'')+'" placeholder="comma,separated"></div></div>';
  } else {
    html+='<div class="form-group"><label>Tags</label><input id="f-tags" value="'+esc(data.tags||'')+'" placeholder="comma,separated"></div>';
  }
  html+='<div class="photo-upload-area"><label>Photo</label>' +
    '<div class="photo-preview" id="photoPreview">' +
      (data.has_icon?'<img src="/api/items/'+data.id+'/icon" alt="Current photo">':'') +
      '<div class="photo-actions">' +
        '<button class="photo-upload-btn" onclick="document.getElementById(\'f-photo\')' + '.click()">'+(data.has_icon?'Change':'Add Photo')+'</button>' +
        (data.has_icon?'<button class="photo-rotate-btn" onclick="rotatePhoto()">↻ Rotate</button>':'') +
        (data.has_icon?'<button class="photo-remove-btn" onclick="removeIconPhoto()">Remove</button>':'') +
      '</div>' +
    '</div>' +
    '<div class="photo-drop" id="photoDrop" onclick="document.getElementById(\'f-photo\')' + '.click()">' +
      '<span>Drop an image here, or click to browse</span>' +
      '<input type="file" id="f-photo" accept="image/*" onchange="previewPhoto(this)" style="position:absolute;width:0;height:0;overflow:hidden">' +
    '</div>' +
  '</div>';
  if(editingId){
    html+='<div class="move-section" id="moveSection"><h3>Move to…</h3>' +
      '<div class="move-loading" style="color:var(--fg-tertiary);font-family:\'Courier New\',monospace;font-size:11px">Loading containers…</div>' +
      '<div class="move-row">' +
        '<select id="moveTarget" class="move-select">' +
          '<option value="">Top Level</option>' +
        '</select>' +
      '</div></div>';
  }
  html+='<div class="modal-actions"><button class="btn-cancel" onclick="closeModal()">Cancel</button><button class="btn-save" onclick="saveItem()">Save</button></div></div>';
  o.innerHTML=html;
  document.body.appendChild(o);
  o.addEventListener('click',e=>{if(e.target===o)closeModal();});
  document.getElementById('f-name').focus();
  if(editingId)populateMoveOptions(data.id);
}

function closeModal(){const m=document.getElementById('modal');if(m)m.remove();}

async function saveItem(){
  const name=document.getElementById('f-name').value.trim();
  if(!name){alert('Name is required');return;}
  const body={name};
  const desc=document.getElementById('f-desc');if(desc)body.description=desc.value.trim();
  const it=document.getElementById('f-type');if(it)body.item_type=it.value;
  const tags=document.getElementById('f-tags');if(tags)body.tags=tags.value.trim();
  const qty=document.getElementById('f-qty');body.quantity=qty?(parseInt(qty.value)||1):1;
  try{
    let savedId=editingId;
    if(editingId){
      await api('/items/'+editingId,{method:'PUT',body});
      const moveSel=document.getElementById('moveTarget');
      if(moveSel&&moveSel.value!==''){
        await api('/items/'+editingId+'/move',{method:'PUT',body:{parent_id:parseInt(moveSel.value)}});
      }else if(moveSel&&moveSel.value===''){
        await api('/items/'+editingId+'/move',{method:'PUT',body:{parent_id:null}});
      }
    }
    else{body.parent_id=state.parentId;const res=await api('/items',{method:'POST',body});savedId=res.id;}
    if(pendingPhotoFile&&savedId){
      const fd=new FormData();fd.append('file',pendingPhotoFile);
      await fetch('/api/items/'+savedId+'/icon',{method:'POST',body:fd});
      pendingPhotoFile=null;
    }
    closeModal();refreshView();
  }catch(err){alert('Save failed: '+err.message);}
}

// Move
async function populateMoveOptions(itemId){
  const sel=document.getElementById('moveTarget');
  const loading=document.querySelector('.move-loading');
  if(!sel)return;
  try{
    const allData=await api('/containers');
    if(loading)loading.remove();
    allData.containers.forEach(c=>{
      if(c.id===itemId)return;
      const opt=document.createElement('option');
      opt.value=c.id;
      opt.textContent=c.name+(c.path_string?' ('+c.path_string+')':'');
      sel.appendChild(opt);
    });
  }catch(err){
    if(loading)loading.textContent='Failed to load containers';
  }
}

// Delete
async function confirmDelete(id,name){
  let item=state.items.find(i=>i.id===id)||state.searchResults.find(i=>i.id===id);
  const hasChildren=item&&item.child_count>0;
  if(!hasChildren){
    if(!confirm('Delete "'+name+'"?'))return;
    try{await api('/items/'+id,{method:'DELETE'});refreshView();}
    catch(err){alert('Delete failed: '+err.message);}
    return;
  }
  const o=document.createElement('div');o.className='modal-overlay';o.id='delete-modal';
  const cw=item.child_count===1?'item':'items';
  o.innerHTML='<div class="modal"><h2>Delete "'+esc(name)+'"?</h2>'+
    '<div class="subtitle">This container has '+item.child_count+' '+cw+' inside.</div>'+
    '<div class="modal-actions" style="flex-direction:column">'+
      '<button class="btn-save" onclick="doDelete('+id+',false)">Move children up</button>'+
      '<button class="btn-danger" onclick="doDelete('+id+',true)">Delete everything inside</button>'+
      '<button class="btn-cancel" onclick="closeDeleteModal()">Cancel</button></div></div>';
  o.addEventListener('click',e=>{if(e.target===o)closeDeleteModal();});
  document.body.appendChild(o);
}

async function doDelete(id,cascade){
  closeDeleteModal();
  try{await api('/items/'+id+(cascade?'?cascade=true':''),{method:'DELETE'});refreshView();}
  catch(err){alert('Delete failed: '+err.message);}
}
function closeDeleteModal(){const m=document.getElementById('delete-modal');if(m)m.remove();}
function refreshView(){if(state.mode==='search')document.getElementById('search').dispatchEvent(new Event('input'));else loadBrowse(state.parentId);}

// Convert type
async function convertType(){
  if(!editingId)return;
  const isC=state.items.find(i=>i.id===editingId)?.is_container||
    state.searchResults.find(i=>i.id===editingId)?.is_container;
  if(isC){
    // Container → Item: check for children
    let item=state.items.find(i=>i.id===editingId)||state.searchResults.find(i=>i.id===editingId);
    if(!item){const data=await api('/items/'+editingId);item=data;}
    if(item.child_count>0){
      const ok=confirm('This container has '+item.child_count+' item'+(item.child_count!==1?'s':'')+' inside. Converting to an item will move them up to the parent. Continue?');
      if(!ok)return;
      // Move children up
      const children=await api('/items?parent_id='+editingId);
      for(const child of children.items){
        await api('/items/'+child.id+'/move',{method:'PUT',body:{parent_id:item.parent_id}});
      }
    }
    await api('/items/'+editingId,{method:'PUT',body:{item_type:'item'}});
  } else {
    await api('/items/'+editingId,{method:'PUT',body:{item_type:'container'}});
  }
  closeModal();refreshView();
}

// Analyze — send image to Hermes vision_analyze
var pendingThumbnail=null,pendingSourceImage=null;
async function analyzeImage(input){
  if(!input.files||!input.files[0]||!state.parentId)return;
  const file=input.files[0];
  input.value='';
  const btn=document.getElementById('barScan');
  btn.disabled=true;btn.textContent=' Analyzing...';
  pendingThumbnail=null;pendingSourceImage=null;
  try{
    const fd=new FormData();fd.append('file',file);
    const res=await fetch('/api/items/'+state.parentId+'/analyze',{method:'POST',body:fd});
    if(!res.ok){const err=await res.json().catch(()=>({}));throw new Error(err.detail||res.statusText);}
    const data=await res.json();
    if(data.thumbnail)pendingThumbnail=data.thumbnail;
    if(data.source_image)pendingSourceImage=data.source_image;
    if(data.items&&data.items.length){showReviewModal(data.items);}
    else{alert('No items detected in the image.');}
  }catch(err){alert('Analysis failed: '+err.message);}
  finally{btn.disabled=false;btn.textContent=' Scan & Add';}
}

function showReviewModal(detectedItems){
  const o=document.createElement('div');o.className='modal-overlay';o.id='review-modal';
  let rows='';
  detectedItems.forEach((item,i)=>{
    rows+='<div class="review-row" data-idx="'+i+'">'+
      '<input class="review-name" value="'+esc(item.name)+'" placeholder="Item name">'+
      '<input class="review-qty" type="number" min="1" value="'+item.quantity+'">'+
      '<button class="review-norm" onclick="normalizeRow(this)" title="Normalize name"></button>'+
      '<button class="review-remove" onclick="this.parentElement.remove()">×</button>'+
      '</div>';
  });
  let iconOption='';
  if(pendingThumbnail){
    iconOption='<div class="icon-option" style="display:flex;align-items:center;gap:10px;margin:12px 0;padding:10px;background:#f5f5f5;border-radius:8px">'+
      '<img src="data:image/jpeg;base64,'+pendingThumbnail+'" style="width:48px;height:48px;border-radius:6px;object-fit:cover">'+
      '<label style="flex:1;cursor:pointer">'+
      '<input type="checkbox" id="setIconCb" style="margin-right:6px">'+
      'Set as container image</label></div>';
  }
  o.innerHTML='<div class="modal"><h2> Detected Items</h2>'+
    '<div class="subtitle">Review, edit names/quantities, or remove items before adding</div>'+
    '<div style="margin:8px 0"><button class="btn-norm-all" onclick="normalizeAllRows()"> Normalize All</button></div>'+
    '<div class="review-list" id="reviewList">'+rows+'</div>'+
    '<button class="review-add" onclick="addReviewRow()">+ Add Item</button>'+
    iconOption+
    '<div class="modal-actions">'+
    '<button class="btn-cancel" onclick="closeReviewModal()">Cancel</button>'+
    '<button class="btn-save" onclick="confirmReview()">Add All</button>'+
    '</div></div>';
  o.addEventListener('click',e=>{if(e.target===o)closeReviewModal();});
  document.body.appendChild(o);
}

function addReviewRow(){
  const list=document.getElementById('reviewList');
  const idx=list.children.length;
  const row=document.createElement('div');row.className='review-row';row.dataset.idx=idx;
  row.innerHTML='<input class="review-name" value="" placeholder="Item name">'+
    '<input class="review-qty" type="number" min="1" value="1">'+
    '<button class="review-norm" onclick="normalizeRow(this)" title="Normalize name"></button>'+
    '<button class="review-remove" onclick="this.parentElement.remove()">×</button>';
  list.appendChild(row);
  row.querySelector('.review-name').focus();
}

async function normalizeRow(btn){
  const row=btn.closest('.review-row');
  const input=row.querySelector('.review-name');
  const raw=input.value.trim();
  if(!raw)return;
  btn.disabled=true;btn.textContent='';
  try{
    const res=await fetch('/api/normalize',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({names:[raw]})
    });
    const data=await res.json();
    const normed=data.results[0].normalized;
    if(normed!==raw.toLowerCase().trim()){
      input.dataset.scannedName=raw;
    }
    input.value=normed;
    btn.textContent='';
  }catch(e){
    btn.textContent='';btn.disabled=false;
    console.error('Normalize failed:',e);
  }
}

async function normalizeAllRows(){
  const rows=document.querySelectorAll('#reviewList .review-row');
  const names=[];
  const rowMap=[];
  rows.forEach(row=>{
    const btn=row.querySelector('.review-norm');
    const input=row.querySelector('.review-name');
    if(btn&&!btn.disabled&&input.value.trim()){
      names.push(input.value.trim());
      rowMap.push({row,btn,input});
    }
  });
  if(!names.length)return;
  // Disable all buttons
  rowMap.forEach(r=>{r.btn.disabled=true;r.btn.textContent='';});
  try{
    const res=await fetch('/api/normalize',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({names})
    });
    const data=await res.json();
    data.results.forEach((r,i)=>{
      const{input,btn}=rowMap[i];
      if(r.normalized!==r.original.toLowerCase().trim()){
        input.dataset.scannedName=r.original;
      }
      input.value=r.normalized;
      btn.textContent='';
    });
  }catch(e){
    rowMap.forEach(r=>{r.btn.textContent='';r.btn.disabled=false;});
    console.error('Normalize all failed:',e);
  }
}

async function confirmReview(){
  const rows=document.querySelectorAll('#reviewList .review-row');
  const items=[];
  rows.forEach(row=>{
    const name=row.querySelector('.review-name').value.trim();
    const qty=parseInt(row.querySelector('.review-qty').value)||1;
    if(name)items.push({name,quantity:qty});
  });
  if(!items.length){alert('No items to add');return;}
  const setIcon=document.getElementById('setIconCb')&&document.getElementById('setIconCb').checked;
  closeReviewModal();
  // Set container icon if checked
  if(setIcon&&pendingThumbnail){
    try{
      await fetch('/api/items/'+state.parentId+'/icon/base64',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({image_b64:pendingThumbnail})
      });
    }catch(e){console.error('Failed to set icon:',e);}
  }
  // Create all items — use scanned_name only if user normalized
  const createdItems=[];
  for(const item of items){
    const input=document.querySelector('.review-row .review-name[value="'+esc(item.name)+'"]')||
      Array.from(document.querySelectorAll('.review-row .review-name')).find(i=>i.value===item.name);
    const scannedName=input&&input.dataset.scannedName?input.dataset.scannedName:null;
    const body={name:item.name,parent_id:state.parentId,quantity:item.quantity,item_type:'item'};
    if(scannedName)body.scanned_name=scannedName;
    const res=await api('/items',{method:'POST',body});
    createdItems.push({name:item.name,db_id:res.id});
  }
  // Auto-detect and set icons from source image
  if(pendingSourceImage&&createdItems.length){
    try{
      const detRes=await fetch('/api/vision/detect-icons',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({source_image:pendingSourceImage,items:createdItems})
      });
      if(detRes.ok){
        const detData=await detRes.json();
        for(const icon of detData.icons||[]){
          if(icon.icon_b64){
            await fetch('/api/items/'+icon.db_id+'/icon/base64',{
              method:'POST',headers:{'Content-Type':'application/json'},
              body:JSON.stringify({image_b64:icon.icon_b64})
            });
          }
          if(icon.ocr_text){
            // Update item description with OCR text
            await api('/items/'+icon.db_id,{method:'PUT',body:{description:icon.ocr_text}});
          }
        }
      }
    }catch(e){console.error('Icon detection failed:',e);}
  }
  pendingThumbnail=null;pendingSourceImage=null;
  refreshView();
}

function closeReviewModal(){const m=document.getElementById('review-modal');if(m)m.remove();}

// Photo handling
function previewPhoto(input){
  if(!input.files||!input.files[0])return;
  pendingPhotoFile=input.files[0];
  const preview=document.getElementById('photoPreview');
  const reader=new FileReader();
  reader.onload=e=>{
    preview.innerHTML='<img src="'+e.target.result+'" alt="Preview">'+
      '<div class="photo-actions">'+
        '<button class="photo-upload-btn" onclick="document.getElementById(\'f-photo\').click()">Change</button>'+
        '<button class="photo-remove-btn" onclick="cancelPhotoPreview()">Cancel</button>'+
      '</div>';
  };
  reader.readAsDataURL(pendingPhotoFile);
}
function cancelPhotoPreview(){
  pendingPhotoFile=null;
  const preview=document.getElementById('photoPreview');
  const hasExisting=editingId&&preview.querySelector('img[src*="/api/items/"]');
  preview.innerHTML=hasExisting?
    '<img src="/api/items/'+editingId+'/icon" alt="Current photo">'+
    '<div class="photo-actions">'+
      '<button class="photo-upload-btn" onclick="document.getElementById(\'f-photo\').click()">Change</button>'+
      '<button class="photo-remove-btn" onclick="removeIconPhoto()">Remove</button>'+
    '</div>':
    '<div class="photo-actions">'+
      '<button class="photo-upload-btn" onclick="document.getElementById(\'f-photo\').click()">Add Photo</button>'+
    '</div>';
}
async function rotatePhoto(){
  if(!editingId)return;
  try{await api('/items/'+editingId+'/icon/rotate',{method:'POST'});}
  catch(err){alert('Rotate failed: '+err.message);return;}
  // Refresh the preview image with cache bust
  const preview=document.getElementById('photoPreview');
  const img=preview.querySelector('img');
  if(img)img.src='/api/items/'+editingId+'/icon?t='+Date.now();
}
async function removeIconPhoto(){
  if(!editingId)return;
  try{await api('/items/'+editingId+'/icon',{method:'DELETE'});}
  catch(err){alert('Remove failed: '+err.message);return;}
  const preview=document.getElementById('photoPreview');
  preview.innerHTML='<div class="photo-actions"><button class="photo-upload-btn" onclick="document.getElementById(\'f-photo\').click()">Add Photo</button></div>';
}
// Setup drop zone
setTimeout(()=>{
  const dz=document.getElementById('photoDrop');
  if(!dz)return;
  dz.addEventListener('dragover',e=>{e.preventDefault();dz.classList.add('drag-active');});
  dz.addEventListener('dragleave',()=>dz.classList.remove('drag-active'));
  dz.addEventListener('drop',e=>{e.preventDefault();dz.classList.remove('drag-active');
    if(e.dataTransfer.files&&e.dataTransfer.files[0]){pendingPhotoFile=e.dataTransfer.files[0];
      const inp=document.getElementById('f-photo');inp.files=e.dataTransfer.files;previewPhoto(inp);}});
},100);

// ════════════════════════════════════════════════════════════════════════════
// ── Recipes ─────────────────────────────────────────────────────────────────
// ════════════════════════════════════════════════════════════════════════════

function renderRecipes(){
  const el=document.getElementById('content');
  if(recipeState.view==='detail'){renderRecipeDetail(el);return;}
  if(recipeState.view==='wcm'){renderWhatCanIMake(el);return;}
  // grouped list
  const cats=recipeState.grouped;
  const isSearch=recipeState.view==='search';

  // Always render the tag filter bar + has-ingredients toggle
  const allTags=['gluten-free','dairy-free','egg-free','vegan'];
  let headerHtml='<div class="tag-filter-bar">';
  allTags.forEach(t=>{
    const active=recipeState.activeTags.includes(t);
    headerHtml+='<button class="tag-filter-btn'+(active?' active':'')+'" onclick="toggleTag(\''+t+'\')">'+t+'</button>';
  });
  if(recipeState.hasIngredientsFilter){
    headerHtml+='<button class="tag-filter-btn active" onclick="toggleHasIngredients()" style="border-color:#4caf50;color:#4caf50">Has ingredients</button>';
  } else {
    headerHtml+='<button class="tag-filter-btn" onclick="toggleHasIngredients()">Has ingredients</button>';
  }
  if(recipeState.activeTags.length || recipeState.hasIngredientsFilter){
    headerHtml+='<button class="tag-filter-btn tag-clear" onclick="clearTags()">× clear</button>';
  }
  headerHtml+='</div>';

  if(!cats.length){
    el.innerHTML=headerHtml+'<div class="empty"><div class="empty-icon">'+(isSearch?'':'')+'</div><div class="empty-text">'+
      (isSearch?'No recipes match "'+esc(recipeState.searchQuery)+'"':'No recipes yet<br>Tap to add one or to scan a photo')+'</div></div>';
    return;
  }
  let html=headerHtml;
  cats.forEach(cat=>{
    const catId=cat.category.replace(/\s+/g,'-');
    const collapsed=recipeState.collapsedCats[catId]!==undefined?recipeState.collapsedCats[catId]:true;
    const catLower=cat.category.toLowerCase();
    html+='<div class="recipe-category">';
    html+='<div class="recipe-cat-header" onclick="toggleCat(\''+catId+'\')">';
    html+='<span class="recipe-cat-chevron">'+(collapsed?'▸':'▾')+'</span>';
    html+='<span class="recipe-cat-name">'+esc(cat.category)+'</span>';
    html+='<span class="recipe-cat-count">'+cat.total+'</span>';
    html+='</div>';
    if(!collapsed){
      cat.groups.forEach(g=>{
        const activeIdx=g._activeVariant||0;
        const activeV=g.variants[activeIdx];
        const dietLabel=activeV.diet;
        html+='<div class="recipe-card" onclick="loadRecipeDetail('+activeV.id+')">';
        html+='<div class="recipe-card-inner">';
        html+='<div class="recipe-card-top">';
        html+='<div class="recipe-card-name">'+esc(g.base_name)+'</div>';
        if(g.variants.length>1){
          html+='<select class="diet-select" onclick="event.stopPropagation()" onchange="changeDiet(\''+g.base_name+'\',this.value)">';
          g.variants.forEach((v,i)=>{
            html+='<option value="'+i+'"'+(i===activeIdx?' selected':'')+'>'+esc(v.diet)+(v.diet_tags?' ('+v.diet_tags+')':'')+'</option>';
          });
          html+='</select>';
        }else{
          // Hide "Regular" — too much clutter
          if(dietLabel!=='Regular'){
            html+='<span class="recipe-card-badge badge-other">'+esc(dietLabel)+'</span>';
          }
        }
        // Show tags for active variant
        if(activeV.diet_tags){
          const tags=activeV.diet_tags.split(',').filter(t=>t);
          tags.forEach(t=>{html+='<span class="tag-badge tag-'+t+'">'+t+'</span>';});
        }
        html+='</div>';
        const meta=[];
        if(g.cook_time)meta.push('Cook: '+esc(g.cook_time));
        if(g.cook_temp)meta.push('Temp: '+esc(g.cook_temp));
        if(g.servings)meta.push('Serves: '+esc(g.servings));
        if(meta.length)html+='<div class="recipe-card-meta">'+meta.map(m=>'<span>'+m+'</span>').join('')+'</div>';
        html+='</div></div>';
      });
    }
    html+='</div>';
  });
  el.innerHTML=html;
}

function toggleCat(catId){
  recipeState.collapsedCats[catId]=!recipeState.collapsedCats[catId];
  renderRecipes();
}

function changeDiet(baseName,idx){
  // Find the group and update its active variant
  for(const cat of recipeState.grouped){
    for(const g of cat.groups){
      if(g.base_name===baseName){g._activeVariant=parseInt(idx);renderRecipes();return;}
    }
  }
}

function toggleTag(tag){
  const i=recipeState.activeTags.indexOf(tag);
  if(i>=0)recipeState.activeTags.splice(i,1);
  else recipeState.activeTags.push(tag);
  loadRecipes();
}

function toggleHasIngredients(){
  recipeState.hasIngredientsFilter=!recipeState.hasIngredientsFilter;
  loadRecipes();
}

function clearTags(){
  recipeState.activeTags=[];
  recipeState.hasIngredientsFilter=false;
  loadRecipes();
}

function renderRecipesFromCache(){
  recipeState.view='list';
  renderRecipes();updateBottomBar();
}

async function loadRecipes(){
  recipeState.view='list';
  const tagParam=recipeState.activeTags&&recipeState.activeTags.length?'?tags='+recipeState.activeTags.join(','):'';
  let data=await api('/recipes/grouped'+tagParam);
  let grouped=data.categories;
  // If has-ingredients filter is active, fetch WCM and filter to completions
  if(recipeState.hasIngredientsFilter){
    try{
      const wcm=await api('/recipes/what-can-i-make');
      const complete=new Set((wcm.results||[]).filter(r=>r.can_make).map(r=>r.recipe_id));
      // Fetch unfiltered grouped, then prune groups with no complete variants
      const unfiltered=await api('/recipes/grouped'+(recipeState.activeTags.length?'?tags='+recipeState.activeTags.join(','):''));
      const filteredCats=[];
      for(const cat of (unfiltered.categories||[])){
        const filteredGroups=(cat.groups||[]).filter(g=>(g.variants||[]).some(v=>complete.has(v.id)));
        if(filteredGroups.length){
          filteredCats.push({...cat,groups:filteredGroups,total:filteredGroups.length});
        }
      }
      grouped=filteredCats;
    }catch(e){console.error('WCM filter failed:',e);}
  }
  recipeState.grouped=grouped;
  // Also keep flat list for search
  const flat=await api('/recipes');
  recipeState.recipes=flat.recipes;
  renderRecipes();updateBottomBar();
}

async function loadRecipeDetail(id){
  const data=await api('/recipes/'+id);
  recipeState.currentRecipe=data;
  // Fetch sibling variants in background
  recipeState.detailVariants=[];
  api('/recipes/'+id+'/variants').then(v=>{recipeState.detailVariants=v.variants;renderVariationBar();}).catch(()=>{});
  recipeState.view='detail';
  renderRecipes();updateBottomBar();
}

function renderRecipeDetail(el){
  const r=recipeState.currentRecipe;if(!r){loadRecipes();return;}
  const cat=r.category?.toLowerCase()||'';
  const badgeCls=cat.includes('bak')?'badge-baking':cat.includes('cook')?'badge-cooking':'badge-other';
  let html='<div class="recipe-detail">';
  html+='<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:8px">';
  html+='<h2>'+esc(r.name)+'</h2>';
  html+='<button class="btn-convert" onclick="openRecipeModal(recipeState.currentRecipe)">Edit</button>';
  html+='</div>';
  // Badges
  html+='<div class="recipe-badges">';
  if(r.category)html+='<span class="'+badgeCls+'">'+esc(r.category)+'</span>';
  html+='</div>';
  // Meta grid
  const metaFields=[['Prep',r.prep_time],['Cook',r.cook_time],['Temp',r.cook_temp],['Servings',r.servings]];
  const hasMeta=metaFields.some(f=>f[1]);
  if(hasMeta){
    html+='<div class="recipe-meta-grid">';
    metaFields.forEach(([lbl,val])=>{if(val)html+='<div class="recipe-meta-item"><div class="label">'+esc(lbl)+'</div><div class="value">'+esc(val)+'</div></div>';});
    html+='</div>';
  }
  // Ingredients — only show old list if no instructions (instructions contain full ingredient table)
  if((!r.instructions||!r.instructions.trim())&&r.ingredients&&r.ingredients.length){
    html+='<div class="recipe-section"><h3>Ingredients</h3><ul class="ingredient-list">';
    r.ingredients.forEach(ing=>{
      const qty=[ing.quantity,ing.unit].filter(Boolean).join(' ');
      // Replace comma-space prep states with hyphen so they don't look like separate ingredients
      const displayName = esc(ing.name).replace(/,\s*/g, ' — ');
      html+='<li>'+(qty?'<span class="ing-qty">'+esc(qty)+'</span>':'')+
        '<span class="ing-name">'+displayName+'</span>'+
        (ing.optional?'<span class="ing-optional">optional</span>':'')+'</li>';
    });
    html+='</ul></div>';
  }
  // Instructions — render as markdown
  if(r.instructions){
    html+='<div class="recipe-section"><h3> Instructions</h3>';
    html+='<div class="synth-content">'+renderMarkdown(r.instructions)+'</div></div>';
  }
  // Notes
  if(r.notes){
    html+='<div class="recipe-section"><h3>Notes</h3>';
    html+='<div class="recipe-notes">'+esc(r.notes)+'</div></div>';
  }
  html+='</div>';
  el.innerHTML=html;
}

function renderVariationBar(){
  const el=document.getElementById('bottomBarRecipeDetail');
  if(!el)return;
  const r=recipeState.currentRecipe;
  if(!r||recipeState.view!=='detail'){el.innerHTML='';return;}
  const DIETS=['Regular','Gluten-free','Dairy-free','GF+DF','Egg-free','Vegan','GF Vegan'];
  const currentId=r.id;
  // Build a lookup of existing variant IDs by diet
  const existingMap={};
  recipeState.detailVariants.forEach(v=>{existingMap[v.diet]={id:v.id,name:v.name};});
  // Also try to detect current diet from recipe name
  let currentDiet='Regular';
  const dietMatch=r.name.match(/\\((Gluten-free|Dairy-free|Egg-free|GF\\+DF|Vegan|GF Vegan)\\)/);
  if(dietMatch)currentDiet=dietMatch[1];
  
  let html='';
  DIETS.forEach(diet=>{
    const isCurrent=diet===currentDiet;
    const exists=existingMap[diet];
    if(isCurrent&&!exists){
      // Current one isn't in variants list yet — treat it as existing
      existingMap[diet]={id:currentId,name:r.name};
    }
    if(isCurrent){
      html+='<button class="bar-btn bar-active" disabled>'+esc(diet)+'</button>';
    }else if(exists){
      html+='<button class="bar-btn bar-view" onclick="loadRecipeDetail('+exists.id+')">'+esc(diet)+'</button>';
    }else{
      html+='<button class="bar-btn bar-create" onclick="createVariantFromDetail(\''+diet+'\')">+ '+esc(diet)+'</button>';
    }
  });
  el.innerHTML=html;
}

async function createVariantFromDetail(targetDiet){
  const r=recipeState.currentRecipe;
  if(!r)return;
  const confirmed=confirm('Create a '+targetDiet+' version of "'+r.name.replace(/\s*\(.*\)\s*$/,'')+'"? This will auto-convert ingredients using baking science rules.');
  if(!confirmed)return;
  try{
    const result=await api('/recipes/'+r.id+'/create-variant',{method:'POST',body:{target_diet:targetDiet}});
    if(result.id){
      alert(result.message+'\n'+result.name+'\n\nChanges:\n'+result.changes.join('\n'));
      // Refresh variants and navigate to new recipe
      const v=await api('/recipes/'+r.id+'/variants');
      recipeState.detailVariants=v.variants;
      loadRecipeDetail(result.id);
    }
  }catch(err){
    alert('Failed to create variant: '+err.message);
  }
}

// Recipe add/edit modal
let editingRecipeId=null;
function openRecipeModal(recipe){
  editingRecipeId=recipe?recipe.id:null;
  const d=recipe||{name:'',category:'',prep_time:'',cook_time:'',cook_temp:'',servings:'',instructions:'',notes:'',ingredients:[]};
  const o=document.createElement('div');o.className='modal-overlay';o.id='modal';
  let ingRows='';
  const ings=d.ingredients||[];
  ings.forEach(ing=>{ingRows+=makeIngRow(ing.name,ing.quantity,ing.unit,ing.optional);});
  if(!ings.length) ingRows+=makeIngRow();
  const title=recipe?'Edit Recipe':'New Recipe';
  const subtitle=recipe?'Update recipe details':'Add a new recipe or edit the extracted data';
  o.innerHTML='<div class="modal" style="max-height:90vh;overflow-y:auto"><h2>'+esc(title)+'</h2>'
    +'<div class="subtitle">'+esc(subtitle)+'</div>'
    +'<div class="form-group"><label>Name</label><input id="r-name" value="'+esc(d.name)+'" placeholder="e.g. Grandma\'s Banana Bread"></div>'
    +'<div class="form-row"><div class="form-group"><label>Category</label><input id="r-category" value="'+esc(d.category)+'" placeholder="baking, cooking…"></div>'
    +'<div class="form-group"><label>Servings</label><input id="r-servings" value="'+esc(d.servings)+'" placeholder="8 servings"></div></div>'
    +'<div class="form-row"><div class="form-group"><label>Prep Time</label><input id="r-prep" value="'+esc(d.prep_time)+'" placeholder="15 min"></div>'
    +'<div class="form-group"><label>Cook Time</label><input id="r-cook" value="'+esc(d.cook_time)+'" placeholder="1 hour"></div>'
    +'<div class="form-group"><label>Temp</label><input id="r-temp" value="'+esc(d.cook_temp)+'" placeholder="350°F"></div></div>'
    +'<div class="form-group"><label>Ingredients</label><div id="ingList">'+ingRows+'</div>'
    +'<button class="add-ing-btn" onclick="addIngRow()">+ Add Ingredient</button></div>'
    +'<div class="form-group"><label>Instructions</label><textarea id="r-instructions" rows="5" placeholder="Step by step…">'+esc(d.instructions)+'</textarea></div>'
    +'<div class="form-group"><label>Notes</label><input id="r-notes" value="'+esc(d.notes)+'" placeholder="Optional notes"></div>'
    +'<div class="modal-actions">'
    +(recipe?'<button type="button" class="btn-danger" onclick="deleteRecipe('+d.id+',\''+esc(d.name)+'\')">Delete</button>':'')
    +'<button class="btn-cancel" onclick="closeModal()">Cancel</button>'
    +'<button class="btn-save" onclick="saveRecipe()">'+(recipe?'Update':'Create')+'</button></div></div>';
  document.body.appendChild(o);
  o.addEventListener('click',e=>{if(e.target===o)closeModal();});
  document.getElementById('r-name').focus();
}

function makeIngRow(name,qty,unit,opt){
  return '<div class="ing-row"><input class="ing-name-input" value="'+esc(name||'')+'" placeholder="Ingredient">'+
    '<input class="ing-qty-input" value="'+esc(qty||'')+'" placeholder="Qty">'+
    '<input class="ing-unit-input" value="'+esc(unit||'')+'" placeholder="Unit">'+
    '<label class="ing-opt-cb"><input type="checkbox" '+(opt?'checked':'')+'> opt</label>'+
    '<button class="ing-del" onclick="this.parentElement.remove()">×</button></div>';
}
function addIngRow(){document.getElementById('ingList').insertAdjacentHTML('beforeend',makeIngRow());}

async function saveRecipe(){
  const name=document.getElementById('r-name').value.trim();
  if(!name){alert('Name is required');return;}
  const ingredients=[];
  document.querySelectorAll('#ingList .ing-row').forEach(row=>{
    const n=row.querySelector('.ing-name-input').value.trim();
    if(!n)return;
    ingredients.push({name:n,quantity:row.querySelector('.ing-qty-input').value.trim(),
      unit:row.querySelector('.ing-unit-input').value.trim(),
      optional:row.querySelector('.ing-opt-cb input').checked});
  });
  const body={name,category:document.getElementById('r-category').value.trim(),
    prep_time:document.getElementById('r-prep').value.trim(),
    cook_time:document.getElementById('r-cook').value.trim(),
    cook_temp:document.getElementById('r-temp').value.trim(),
    servings:document.getElementById('r-servings').value.trim(),
    instructions:document.getElementById('r-instructions').value.trim(),
    notes:document.getElementById('r-notes').value.trim(),ingredients};
  try{
    if(editingRecipeId)await api('/recipes/'+editingRecipeId,{method:'PUT',body});
    else await api('/recipes',{method:'POST',body});
    closeModal();
    if(editingRecipeId){loadRecipeDetail(editingRecipeId);}else{loadRecipes();}
  }catch(err){alert('Save failed: '+err.message);}
}

async function deleteRecipe(id,name){
  if(!confirm('Delete "'+name+'"?'))return;
  try{await api('/recipes/'+id,{method:'DELETE'});loadRecipes();}
  catch(err){alert('Delete failed: '+err.message);}
}

// What Can I Make
async function loadWhatCanIMake(){
  recipeState.view='wcm';
  const data=await api('/recipes/what-can-i-make');
  recipeState.wcmResults=data;
  renderRecipes();updateBottomBar();
}

function renderWhatCanIMake(el){
  const data=recipeState.wcmResults;
  const results=data.results||[];
  if(!results.length){
    el.innerHTML='<div class="empty"><p>No recipes yet. Add recipes to see what you can make!</p></div>';
    return;
  }
  const [complete,partial]=[results.filter(r=>r.can_make),results.filter(r=>!r.can_make)];
  let html='';
  if(results.filter(r=>r.can_make).length>0){
    html+='<div class="wcm-group"><div class="wcm-group-header">✓ Ready to Make — <span>'+complete.length+'</span></div>';
    complete.forEach(r=>{html+=wcmItemHTML(r);});
    html+='</div>';
  }
  if(partial.length>0){
    html+='<div class="wcm-group"><div class="wcm-group-header">× Missing Ingredients — <span>'+partial.length+'</span></div>';
    partial.forEach(r=>{html+=wcmItemHTML(r);});
    html+='</div>';
  }
  el.innerHTML=html;
}

function wcmItemHTML(r){
  const missing=r.missing.length?'<div class="wcm-missing">Missing: <span>'+r.missing.map(n=>esc(n).replace(/,\s*/g,'— ')).join(', ')+'</span></div>':'';
  return '<div class="wcm-item" onclick="loadRecipeDetail('+r.recipe_id+')">'+
    '<div class="wcm-item-top">'+
    '<div class="wcm-item-name">'+esc(r.name)+'</div>'+
    '<div class="wcm-item-count">'+r.matched+'/'+r.total_required+'</div>'+
    '</div>'+
    '<div class="wcm-bar"><div class="wcm-bar-fill wcm-'+(r.can_make?'complete':'partial')+'" style="width:'+r.percent_complete+'%"></div></div>'+
    missing+'</div>';
}

// Recipe tab "From Photo" → create Recipe Book, section, upload photo, go to Books tab
async function recipePhotoToBook(input){
  if(!input.files||!input.files[0])return;
  const file=input.files[0];input.value='';

  try{
    // 1. Find or create "Recipe Book"
    const booksRes=await api('/books');
    let recipeBook=(booksRes.books||[]).find(b=>(b.name||'').toLowerCase()==='recipe book');
    let bookId;
    if(recipeBook){
      bookId=recipeBook.id;
      // Fetch full book to get current sections count
      const full=await api('/books/'+bookId);
      recipeBook=full;
    }else{
      const created=await api('/books',{method:'POST',body:{name:'Recipe Book',description:'Recipes scanned from photos'}});
      bookId=created.id;
      recipeBook={sections:[]};
    }
    const pos=recipeBook.sections?recipeBook.sections.length:0;

    // 2. Create a new section for this recipe
    const secName='New Recipe '+(new Date().toLocaleDateString())+' '+(new Date().toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'}));
    const secRes=await api('/books/'+bookId+'/sections',{method:'POST',body:{name:secName,position:pos}});
    const sectionId=secRes.id;

    // 3. Upload photo to the section
    const b64=await fileToBase64(file);
    await api('/sections/'+sectionId+'/photos',{method:'POST',body:{images:[b64]}});

    // 4. Navigate to Books tab and open the new section
    switchTab('books');
    const updatedBook=await api('/books/'+bookId);
    bookState.currentBook=updatedBook;
    bookState.currentSection=updatedBook.sections.find(s=>s.id===sectionId);
    const photos=await api('/sections/'+sectionId+'/photos');
    bookState.sectionPhotos=(photos.photos||[]).map(p=>p.id);
    bookState.uploadQueue=[];
    bookState.uploading=false;bookState.view='detail';renderBookDetail();updateBottomBar();
  }catch(e){alert('Setup failed: '+e.message);}
}

// Update goBack to handle recipe views
const _origGoBack=goBack;
goBack=function(){
  if(state.currentTab==='recipes'){
    if(recipeState.view==='detail'||recipeState.view==='wcm'){loadRecipes();return;}
    if(recipeState.view==='search'){recipeState.view='list';document.getElementById('search').value='';loadRecipes();return;}
    return;
  }
  _origGoBack();
};

// Update breadcrumb for recipes
const _origRenderBreadcrumb=renderBreadcrumb;
renderBreadcrumb=function(){
  if(state.currentTab==='recipes'){
    const el=document.getElementById('breadcrumb');
    if(recipeState.view==='list')el.innerHTML='<span class="crumb current">All Recipes</span>';
    else if(recipeState.view==='detail'&&recipeState.currentRecipe)
      el.innerHTML='<span class="crumb" onclick="loadRecipes()">Recipes</span><span class="sep">›</span><span class="crumb current">'+esc(recipeState.currentRecipe.name)+'</span>';
    else if(recipeState.view==='wcm')el.innerHTML='<span class="crumb" onclick="loadRecipes()">Recipes</span><span class="sep">›</span><span class="crumb current">What Can I Make</span>';
    else if(recipeState.view==='search')el.innerHTML='<span class="crumb" onclick="loadRecipes()">Recipes</span><span class="sep">›</span><span class="crumb current">Search</span>';
    else el.innerHTML='<span class="crumb current">Recipes</span>';
    return;
  }
  _origRenderBreadcrumb();
};

// Update back button for recipes
const _origUpdateBackButton=updateBackButton;
updateBackButton=function(){
  if(state.currentTab==='recipes'){
    document.getElementById('backBtn').style.display=(recipeState.view!=='list')?'inline-block':'none';
    return;
  }
  _origUpdateBackButton();
};


function fileToBase64(file){return new Promise((res,rej)=>{const r=new FileReader();r.onload=()=>{const s=r.result;res(s.includes(',')?s.split(',')[1]:s);};r.onerror=rej;r.readAsDataURL(file);});}

// -- Books --
const bookState={view:'list',books:[],currentBook:null,sectionPhotos:[],uploadQueue:[],uploading:false,nextSeq:1,currentSection:null};

async function loadBooks(){
  try{const data=await api('/books');bookState.books=data.books||[];renderBooks();updateBottomBar();}catch(e){console.error(e);}
}

function renderBooks(){
  const el=document.getElementById('content');
  if(!bookState.books.length){
    el.innerHTML='<div class="empty"><div class="empty-icon"></div><div class="empty-text">No books yet<br>Tap + to create one</div></div>';
    return;
  }
  let html='<div class="cards-grid">';
  bookState.books.forEach(b=>{
    const meta=[];
    if(b.section_count)meta.push(b.section_count+' section'+(b.section_count!==1?'s':''));
    if(b.done_count&&b.done_count>0)meta.push(b.done_count+' done');
    html+='<div class="book-card" onclick="openBook('+b.id+')"><div class="book-card-inner">'+
      '<div class="book-card-name">'+esc(b.name)+'</div>'+
      '<div class="book-card-meta">'+meta.map(m=>'<span>'+esc(m)+'</span>').join('')+'</div>'+
      '</div></div>';
  });
  html+='</div>';
  el.innerHTML=html;
}

async function openBook(id){
  bookState.currentSection=null;
  bookState.view='detail';
  try{
    const data=await api('/books/'+id);
    bookState.currentBook=data;bookState.view='detail';
    renderBookDetail();updateBottomBar();
  }catch(e){alert('Failed to load book');}
}

function renderBookDetail(){
  const el=document.getElementById('content');
  const b=bookState.currentBook;if(!b){loadBooks();return;}
  let html='<div class="book-detail">';
  html+='<div style="display:flex;align-items:center;justify-content:space-between;margin-bottom:4px">';
  html+='<h2>'+esc(b.name)+'</h2>';
  html+='<button class="btn-convert" onclick="openEditBookModal()">Edit</button>';
  html+='</div>';
  if(b.description)html+='<div class="book-desc">'+esc(b.description)+'</div>';
  html+='<div style="display:flex;align-items:center;justify-content:space-between;margin:12px 0 8px">';
  html+='<span style="font-weight:600;font-size:14px">Sections</span>';
  html+='<button class="btn-convert" onclick="openAddSectionModal()">+ Add Section</button>';
  html+='</div>';
  if(!b.sections||!b.sections.length){
    html+='<div class="empty" style="padding:20px"><div class="empty-text">No sections yet<br>Add photos to start</div></div>';
  }else{
    b.sections.forEach(s=>{
      const statusCls='status-'+(s.status||'pending');
      const statusLabel=s.status==='done'?'Done':s.status==='processing'?'Processing':'Pending';
      html+='<div class="section-card" onclick="openSection('+s.id+')">';
      html+='<button class="btn-del-section" onclick="event.stopPropagation();deleteSection('+s.id+',\''+esc(s.name)+'\')">&times;</button>';
      html+='<div class="section-card-inner">';
      html+='<div class="section-card-left"><div class="section-card-name">'+esc(s.name)+'</div>';
      html+='<div class="section-card-meta"><span>'+s.photo_count+' photo'+(s.photo_count!==1?'s':'')+'</span>';
      html+='<span class="section-status '+statusCls+'">'+statusLabel+'</span></div></div>';
      html+='</div></div>';
    });
  }
  // Show synthesized content
  const doneSections=(b.sections||[]).filter(s=>s.status==='done'&&s.content);
  if(doneSections.length){
    html+='<div style="margin-top:16px"><span style="font-weight:600;font-size:14px">Content</span></div>';
    doneSections.forEach(s=>{
      html+='<div style="margin:8px 0"><div style="font-size:12px;color:var(--text3);margin-bottom:4px">'+esc(s.name)+'</div>';
      html+='<div class="synth-content">'+renderMarkdown(s.content)+'</div></div>';
    });
  }
  html+='</div>';
  el.innerHTML=html;
}

async function openSection(id){
  bookState.currentSection=bookState.currentBook?.sections?.find(s=>s.id===id)||null;
  bookState.view='section';
  try{
    const data=await api('/sections/'+id+'/photos');
    bookState.sectionPhotos=data.photos||[];
    renderSectionView(id);
    updateBottomBar();
  }catch(e){console.error(e);}
}

function renderSectionView(sectionId){
  const el=document.getElementById('content');
  const b=bookState.currentBook;
  const s=b?.sections?.find(x=>x.id===sectionId);
  if(!s){openBook(b?.id);return;}
  if(!bookState.collapsedPhotos)bookState.collapsedPhotos={};
  let html='<div class="book-detail">';
  html+='<div style="display:flex;align-items:center;gap:8px;margin-bottom:12px">';
  html+='<button class="btn-convert" onclick="openBook('+b.id+')">\u2190 Back</button>';
  html+='<h2 style="margin:0">'+esc(s.name)+'</h2></div>';
  bookState.photos=(bookState.sectionPhotos||[]).slice();
  const photoCollapsed=bookState.collapsedPhotos[sectionId]!==undefined?bookState.collapsedPhotos[sectionId]:true;
  // Photos group — collapsible, default collapsed
  // Always show photo area even with 0 photos so there's an upload target
  html+='<div class="photo-section-group">';
  html+='<div class="photo-section-header" onclick="togglePhoto('+sectionId+')">';
  html+='<span class="recipe-cat-chevron">'+(photoCollapsed?'\u25b8':'\u25be')+'</span>';
  html+='<span class="photo-section-label">Photos ('+bookState.photos.length+')</span>';
  html+='</div>';
  html+='<div class="photo-section-content"'+(photoCollapsed?' style="display:none"':'')+'>';
  bookState.photos.forEach(p=>{
      html+='<div class="photo-item" draggable="true" data-photo-id="'+p.id+'" '
        +'ondragstart="photoDragStart(event)" ondragover="photoDragOver(event)" '
        +'ondragleave="photoDragLeave(event)" ondrop="photoDrop(event,'+sectionId+')" '
        +'ontouchstart="photoTouchStart(event)" ontouchmove="photoTouchMove(event)" '
        +'ontouchend="photoTouchEnd(event)">';
      html+='<img src="/api/photos/'+p.id+'/image" alt="">';
    html+='<button class="photo-magnify" onclick="event.stopPropagation();openPhotoLB('+p.id+')">\ud83d\udd0d</button>';
    html+='<button class="photo-synth" id="synth-btn-'+p.id+'" onclick="event.stopPropagation();synthesizePhoto('+p.id+','+sectionId+')">\ud83d\udd2c</button>';
    html+='<button class="photo-remove" onclick="removePhoto('+p.id+','+sectionId+')">\u00d7</button>';
    html+='<div class="drag-handle">\u2630</div>';
    html+='<label class="photo-insert photo-insert-before" onclick="setInsertCtx('+p.id+','+sectionId+',\'before\')"><input type="file" accept="image/*" capture="environment" style="display:none" onchange="handleInsertPhoto(this)">\uff0b</label>';
    html+='<label class="photo-insert photo-insert-after" onclick="setInsertCtx('+p.id+','+sectionId+',\'after\')"><input type="file" accept="image/*" capture="environment" style="display:none" onchange="handleInsertPhoto(this)">\uff0b</label></div>';
    });
    // upload slot inside the photo grid
    html+='<div class="photo-slot" onclick="document.getElementById(\'sectionPhotoInput\').click()">+</div>';
    html+='</div></div>';
  // Show queued uploads for this section
  const queue=bookState.uploadQueue||[];
  queue.filter(u=>u.sectionId===sectionId).forEach(u=>{
    html+='<div class="photo-uploading" style="position:relative">';
    html+='<div class="upload-spinner"></div>';
    html+='<img src="'+u.dataUrl+'" alt="uploading">';
    html+='</div>';
  });
  html+='<input type="file" id="sectionPhotoInput" accept="image/*" capture="environment" multiple style="display:none" onchange="addSectionPhotos(this,'+sectionId+')">';
  if(s.status==='done'&&s.content){
    html+='<div style="margin-top:16px"><div class="synth-content">'+renderMarkdown(s.content)+'</div></div>';
  }
  html+='<div style="display:flex;gap:6px;margin-top:12px">';
  const synthLabel=(s.status==='done'&&s.content)?'\ud83d\udd04 Re-synthesize':'\ud83d\udd2c Synthesize';
  html+='<button class="btn-save" onclick="synthesizeSection('+sectionId+')">'+synthLabel+'</button>';
  html+='</div>';
  html+='</div>';
  el.innerHTML=html;
}

function togglePhoto(sectionId){
  bookState.collapsedPhotos[sectionId]=!bookState.collapsedPhotos[sectionId];
  renderSectionView(sectionId);
}

async function addSectionPhotos(input,sectionId){
  if(!input.files||!input.files.length)return;
  const files=[];
  for(const f of input.files){
    const b64=await fileToBase64(f);
    files.push({dataUrl:'data:'+f.type+';base64,'+b64,imageData:b64});
  }
  // Queue each photo with sequence number for ordering
  files.forEach(f=>{
    bookState.uploadQueue.push({
      sectionId:sectionId,
      imageData:f.imageData,
      dataUrl:f.dataUrl,
      seq:bookState.nextSeq++,
      status:'pending'
    });
  });
  input.value='';
  renderSectionView(sectionId);
  // Start processing queue (non-blocking)
  processUploadQueue();
}

async function processUploadQueue(){
  if(bookState.uploading)return;
  bookState.uploading=true;
  while(bookState.uploadQueue.length>0){
    // Sort by sequence number to maintain upload order
    bookState.uploadQueue.sort((a,b)=>a.seq-b.seq);
    const batch=bookState.uploadQueue.splice(0);
    // Group by section for server efficiency
    const bySection={};
    batch.forEach(item=>{
      if(!bySection[item.sectionId])bySection[item.sectionId]=[];
      bySection[item.sectionId].push(item);
    });
    // Upload each section's batch in order
    for(const [sid,items] of Object.entries(bySection)){
      const images=items.map(i=>i.imageData);
      try{
        await api('/sections/'+sid+'/photos',{method:'POST',body:{images}});
      }catch(e){
        // On failure, re-queue items at front with same sequence numbers
        items.forEach(i=>bookState.uploadQueue.unshift(i));
        console.error('Upload failed:',e);
      }
      // Refresh this section's photos from server
      try{
        const data=await api('/sections/'+sid+'/photos');
        bookState.sectionPhotos=data.photos||[];
      }catch(e){console.error(e);}
      // Re-render if still viewing this section
      if(bookState.currentSection===parseInt(sid)){
        renderSectionView(parseInt(sid));
      }
    }
  }
  bookState.uploading=false;
}

async function removePhoto(photoId,sectionId){
  await api('/photos/'+photoId,{method:'DELETE'}).catch(()=>{});
  // Refresh book data so section status updates
  if(bookState.currentBook){
    const data=await api('/books/'+bookState.currentBook.id);
    bookState.currentBook=data;
  }
  openSection(sectionId);
}

let dragPhotoId=null;
function photoDragStart(e){
  if(!e.target.closest('.drag-handle')){e.preventDefault();return;}
  dragPhotoId=parseInt(e.currentTarget.dataset.photoId);
  e.currentTarget.classList.add('dragging');
  e.dataTransfer.effectAllowed='move';
  e.dataTransfer.setData('text/plain',dragPhotoId);
}
function photoDragOver(e){
  e.preventDefault();
  e.dataTransfer.dropEffect='move';
  e.currentTarget.classList.add('drag-over');
}
function photoDragLeave(e){
  e.currentTarget.classList.remove('drag-over');
}
async function photoDrop(e,sectionId){
  e.preventDefault();
  e.currentTarget.classList.remove('drag-over');
  const targetId=parseInt(e.currentTarget.dataset.photoId);
  if(!dragPhotoId||dragPhotoId===targetId)return;
  reorderPhotos(dragPhotoId,targetId,sectionId);
  dragPhotoId=null;
}
// Touch support for mobile
let touchPhotoId=null,touchEl=null;
function photoTouchStart(e){
  if(!e.target.closest('.drag-handle'))return;
  const el=e.currentTarget;
  touchPhotoId=parseInt(el.dataset.photoId);
  touchEl=el;
  el.classList.add('dragging');
  // Prevent scroll while dragging
  e.currentTarget.style.touchAction='none';
}
function photoTouchMove(e){
  e.preventDefault();
  if(!touchPhotoId)return;
  const touch=e.touches[0];
  const el=document.elementFromPoint(touch.clientX,touch.clientY);
  document.querySelectorAll('.photo-item').forEach(p=>p.classList.remove('drag-over'));
  if(el){const item=el.closest('.photo-item');if(item)item.classList.add('drag-over');}
}
function photoTouchEnd(e){
  if(!touchPhotoId)return;
  const touch=e.changedTouches[0];
  const el=document.elementFromPoint(touch.clientX,touch.clientY);
  document.querySelectorAll('.photo-item').forEach(p=>{p.classList.remove('drag-over');p.classList.remove('dragging');});
  if(el){
    const target=el.closest('.photo-item');
    if(target){
      const targetId=parseInt(target.dataset.photoId);
      if(targetId!==touchPhotoId){
        const sid=bookState.currentSection;
        reorderPhotos(touchPhotoId,targetId,sid);
      }
    }
  }
  touchPhotoId=null;touchEl=null;
}
async function reorderPhotos(fromId,toId,sectionId){
  const photos=bookState.sectionPhotos;
  const fromIdx=photos.findIndex(p=>p.id===fromId);
  const toIdx=photos.findIndex(p=>p.id===toId);
  if(fromIdx<0||toIdx<0)return;
  const moved=photos.splice(fromIdx,1)[0];
  photos.splice(toIdx,0,moved);
  renderSectionView(sectionId);
  await api('/photos/reorder',{method:'PUT',body:{order:photos.map(p=>p.id)}});
}

let insertContext=null;
function setInsertCtx(refPhotoId,sectionId,position){
  insertContext={refPhotoId,sectionId,position};
}
async function handleInsertPhoto(input){
  console.log('handleInsertPhoto called, files:', input.files?.length, 'context:', JSON.stringify(insertContext));
  if(!input.files||!input.files.length||!insertContext){console.log('bailing: no files or no context');return;}
  const{refPhotoId,sectionId,position}=insertContext;
  insertContext=null;
  const f=input.files[0];
  console.log('File:', f.name, f.type, f.size, 'section:', sectionId, 'refPhoto:', refPhotoId, 'pos:', position);
  const b64=await fileToBase64(f);
  console.log('Base64 length:', b64.length);
  input.value='';
  try{
    const photos=bookState.sectionPhotos;
    const refIdx=photos.findIndex(p=>p.id===refPhotoId);
    const insertIdx=position==='before'?refIdx:refIdx+1;
    console.log('Uploading to position:', insertIdx, 'of', photos.length, 'photos');
    const result=await api('/sections/'+sectionId+'/photos',{method:'POST',body:{images:[b64],position:insertIdx}});
    console.log('Upload OK:', JSON.stringify(result));
    // Use same proven pattern as processUploadQueue
    const data=await api('/sections/'+sectionId+'/photos');
    bookState.sectionPhotos=data.photos||[];
    console.log('Fetched', bookState.sectionPhotos.length, 'photos, re-rendering section', sectionId);
    renderSectionView(sectionId);
    console.log('renderSectionView done');
  }catch(e){console.error('Insert failed:', e);alert('Insert failed: '+e.message);}
}

let lbPhotos=[],lbIndex=0;
function openPhotoLB(photoId){
  lbPhotos=bookState.sectionPhotos||[];
  lbIndex=lbPhotos.findIndex(p=>p.id===photoId);
  if(lbIndex<0)lbIndex=0;
  showLB();
}
function showLB(){
  if(!lbPhotos.length)return;
  const p=lbPhotos[lbIndex];
  let existing=document.querySelector('.photo-lightbox');
  if(existing)existing.remove();
  const d=document.createElement('div');
  d.className='photo-lightbox';
  d.innerHTML='<img src="/api/photos/'+p.id+'/image" alt="">'
    +'<button class="lb-close">\u00d7</button>';
  if(lbPhotos.length>1){
    d.innerHTML+='<button class="lb-nav lb-prev">\u2039</button>'
      +'<button class="lb-nav lb-next">\u203a</button>';
  }
  d.addEventListener('click',e=>{
    if(e.target===d||e.target.classList.contains('lb-close')){d.remove();return;}
    if(e.target.classList.contains('lb-prev')){lbIndex=(lbIndex-1+lbPhotos.length)%lbPhotos.length;showLB();}
    if(e.target.classList.contains('lb-next')){lbIndex=(lbIndex+1)%lbPhotos.length;showLB();}
  });
  document.body.appendChild(d);
}
document.addEventListener('keydown',e=>{
  const lb=document.querySelector('.photo-lightbox');
  if(!lb)return;
  if(e.key==='Escape')lb.remove();
  if(e.key==='ArrowLeft'&&lbPhotos.length>1){lbIndex=(lbIndex-1+lbPhotos.length)%lbPhotos.length;showLB();}
  if(e.key==='ArrowRight'&&lbPhotos.length>1){lbIndex=(lbIndex+1)%lbPhotos.length;showLB();}
});

async function synthesizeSection(id){
  const btn=event?.target;
  const bookId=bookState.currentBook?bookState.currentBook.id:null;
  const sectName=bookState.currentSection?bookState.currentSection.name:'';

  // Blocking spinner modal
  const overlay=document.createElement('div');
  overlay.className='modal-overlay';overlay.id='synth-overlay';
  overlay.innerHTML='<div class="modal" style="text-align:center;padding:40px 24px">'
    +'<div class="spinner" style="display:inline-block;width:40px;height:40px;border:4px solid var(--border1);border-top-color:var(--accent);border-radius:50%;animation:spin 1s linear infinite"></div>'
    +'<style>@keyframes spin{to{transform:rotate(360deg)}}</style>'
    +'<h3 style="margin:16px 0 8px">Synthesizing "'+esc(sectName)+'"…</h3>'
    +'<p style="color:var(--text2);font-size:14px">Hermes is reading the pages. This may take a couple minutes. Please wait.</p>'
    +'<p style="color:var(--text3);font-size:12px">⚠ Do not leave this page</p></div>';
  document.body.appendChild(overlay);
  // Prevent back navigation
  history.pushState({synthesizing:true}, '');

  try{
    await api('/sections/'+id+'/synthesize',{method:'POST'});
    // Refresh
    if(bookId){const data=await api('/books/'+bookId);bookState.currentBook=data;}
    renderBookDetail();

    // Extraction prompt in same modal
    overlay.querySelector('.modal').innerHTML=
      '<h3 style="margin-bottom:8px">✦ Synthesis Complete</h3>'
      +'<p style="color:var(--text2);font-size:14px;margin-bottom:20px">Would you like to extract recipes from this section?</p>'
      +'<div style="display:flex;gap:8px;justify-content:center">'
      +'<button class="btn-save" id="extract-yes">Extract Recipes</button>'
      +'<button class="btn-cancel" id="extract-no">Not Now</button></div>';

    document.getElementById('extract-yes').onclick=async()=>{
      const rBtn=document.getElementById('extract-yes');
      rBtn.disabled=true;rBtn.textContent='Extracting…';
      try{
        const result=await api('/sections/'+id+'/extract-recipes',{method:'POST'});
        overlay.remove();
        if(result.count>0){
          switchTab('recipes');
          if(result.count===1&&result.recipes&&result.recipes.length>0){
            const r=result.recipes[0];
            openRecipeModal({name:r.name,category:'baking',prep_time:r.prep_time||'',cook_time:r.cook_time||'',cook_temp:r.cook_temp||'',servings:r.servings||'',instructions:r.instructions||'',notes:r.notes||'',ingredients:r.ingredients||[]});
          }
        }else{
          alert('No extractable recipes found in this section. The content may be methodology text rather than recipes.');
        }
      }catch(e){
        overlay.remove();
        alert('Extraction failed: '+e.message);
      }
    };
    document.getElementById('extract-no').onclick=()=>{overlay.remove();};
  }catch(e){
    overlay.remove();
    alert('Synthesis failed: '+e.message);
  }finally{
    if(btn){btn.disabled=false;btn.textContent=' Synthesize';}
    // Allow back navigation
    window.onpopstate=null;
  }
}

async function synthesizePhoto(photoId,sectionId){
  const btn=document.getElementById('synth-btn-'+photoId);
  if(btn){btn.classList.add('synthing');btn.disabled=true;}
  try{
    await api('/photos/'+photoId+'/synthesize',{method:'POST'});
    // Refresh book data
    if(bookState.currentBook){
      const data=await api('/books/'+bookState.currentBook.id);
      bookState.currentBook=data;
    }
    // Refresh section photos
    const photos=await api('/sections/'+sectionId+'/photos');
    bookState.sectionPhotos=photos.photos||[];
    renderBookDetail();
  }catch(e){
    alert('Re-synthesis failed: '+e.message);
  }finally{
    if(btn){btn.classList.remove('synthing');btn.disabled=false;}
  }
}

async function extractRecipesFromSection(){
  const s=bookState.currentSection;
  if(!s)return;
  const overlay=document.createElement('div');
  overlay.className='modal-overlay';
  overlay.innerHTML='<div class="modal" style="text-align:center;padding:40px 24px">'
    +'<div class="spinner" style="display:inline-block;width:40px;height:40px;border:4px solid var(--border1);border-top-color:var(--accent);border-radius:50%;animation:spin 1s linear infinite"></div>'
    +'<style>@keyframes spin{to{transform:rotate(360deg)}}</style>'
    +'<h3 style="margin:16px 0 8px">Extracting recipes from "'+esc(s.name)+'"...</h3>'
    +'<p style="color:var(--text2);font-size:14px">LLM is parsing the markdown. Please wait.</p>'
    +'<p style="color:var(--text3);font-size:12px">Do not leave this page</p></div>';
  document.body.appendChild(overlay);
  history.pushState({extracting:true},'');
  try{
    const result=await api('/sections/'+s.id+'/extract-recipes',{method:'POST'});
    overlay.remove();
    if(result.count>0){
      // Switch to recipes tab first
      switchTab('recipes');
      // If there's only one recipe, open its edit modal for review before saving
      if(result.count===1 && result.recipes && result.recipes.length>0){
        const r=result.recipes[0];
        const recipeData={
          name:r.name,
          category:'baking',
          prep_time:r.prep_time||'',
          cook_time:r.cook_time||'',
          cook_temp:r.cook_temp||'',
          servings:r.servings||'',
          instructions:r.instructions||'',
          notes:r.notes||'',
          ingredients:r.ingredients||[]
        };
        openRecipeModal(recipeData);
      }
    }else{
      alert('No extractable recipes found. The content may be methodology text rather than recipes.');
    }
  }catch(e){
    overlay.remove();
    alert('Extraction failed: '+e.message);
  }finally{
    window.onpopstate=null;
  }
}

function openAddBookModal(){
  const o=document.createElement('div');o.className='modal-overlay';o.id='modal';
  o.innerHTML='<div class="modal"><h2>New Book</h2>'+
    '<div class="subtitle">Create a book to collect synthesized documentation</div>'+
    '<div class="form-group"><label>Name</label><input id="b-name" placeholder="e.g. Shop Manual"></div>'+
    '<div class="form-group"><label>Description</label><input id="b-desc" placeholder="Optional description"></div>'+
    '<div class="modal-actions"><button class="btn-cancel" onclick="closeModal()">Cancel</button>'+
    '<button class="btn-save" onclick="saveBook()">Create</button></div></div>';
  document.body.appendChild(o);
  o.addEventListener('click',e=>{if(e.target===o)closeModal();});
  document.getElementById('b-name').focus();
}

async function saveBook(){
  const name=document.getElementById('b-name').value.trim();
  if(!name){alert('Name required');return;}
  const desc=document.getElementById('b-desc')?.value?.trim()||'';
  try{
    await api('/books',{method:'POST',body:{name,description:desc}});
    closeModal();loadBooks();
  }catch(e){alert('Save failed: '+e.message);}
}

function openEditBookModal(){
  const b=bookState.currentBook;if(!b)return;
  const o=document.createElement('div');o.className='modal-overlay';o.id='modal';
  o.innerHTML='<div class="modal"><h2>Edit Book</h2>'+
    '<div class="form-group"><label>Name</label><input id="b-name" value="'+esc(b.name)+'"></div>'+
    '<div class="form-group"><label>Description</label><input id="b-desc" value="'+esc(b.description||'')+'"></div>'+
    '<div class="modal-actions">'+
    '<button type="button" class="btn-danger" onclick="deleteBook('+b.id+',\''+esc(b.name)+'\')">Delete</button>'+
    '<button class="btn-cancel" onclick="closeModal()">Cancel</button>'+
    '<button class="btn-save" onclick="updateBook('+b.id+')">Save</button></div></div>';
  document.body.appendChild(o);
  o.addEventListener('click',e=>{if(e.target===o)closeModal();});
}

async function updateBook(id){
  const name=document.getElementById('b-name').value.trim();
  const desc=document.getElementById('b-desc')?.value?.trim()||'';
  try{
    await api('/books/'+id,{method:'PUT',body:{name,description:desc}});
    closeModal();
    const data=await api('/books/'+id);bookState.currentBook=data;
    renderBookDetail();
  }catch(e){alert('Save failed: '+e.message);}
}

async function deleteBook(id,name){
  if(!confirm('Delete "'+name+'"?'))return;
  try{
    await api('/books/'+id,{method:'DELETE'});
    bookState.view='list';loadBooks();
  }catch(e){alert('Delete failed: '+e.message);}
}

function openAddSectionModal(){
  const b=bookState.currentBook;if(!b){alert('Open a book first');return;}
  const o=document.createElement('div');o.className='modal-overlay';o.id='modal';
  o.innerHTML='<div class="modal"><h2>New Section</h2>'+
    '<div class="subtitle">Name this section and add photos</div>'+
    '<div class="form-group"><label>Name</label><input id="s-name" placeholder="e.g. Chapter 1 - Getting Started"></div>'+
    '<div class="modal-actions"><button class="btn-cancel" onclick="closeModal()">Cancel</button>'+
    '<button class="btn-save" onclick="saveSection()">Create</button></div></div>';
  document.body.appendChild(o);
  o.addEventListener('click',e=>{if(e.target===o)closeModal();});
  document.getElementById('s-name').focus();
}

async function saveSection(){
  const b=bookState.currentBook;if(!b)return;
  const name=document.getElementById('s-name').value.trim();
  if(!name){alert('Name required');return;}
  try{
    await api('/books/'+b.id+'/sections',{method:'POST',body:{name,position:(b.sections||[]).length}});
    closeModal();
    const data=await api('/books/'+b.id);bookState.currentBook=data;
    renderBookDetail();
  }catch(e){alert('Save failed: '+e.message);}
}

async function deleteSection(id,name){
  if(!confirm('Delete section "'+name+'"?'))return;
  try{
    await api('/sections/'+id,{method:'DELETE'});
    const b=bookState.currentBook;
    if(b){const data=await api('/books/'+b.id);bookState.currentBook=data;}
    renderBookDetail();
  }catch(e){alert('Delete failed: '+e.message);}
}

// Simple markdown renderer
function renderMarkdown(md){
  if(!md)return '';
  // Normalize: convert literal \n strings to real newlines
  let h=md.replace(/\\n/g,'\n');
  // Escape HTML FIRST (before any processing)
  h=esc(h);
  // Normalize footnote markers: strip trailing asterisks that are footnotes, not italic
  h=h.replace(/\*+([ /])/g,'$1').replace(/\*+$/gm,'');

  // ── Tables ──
  const lines=h.split('\n');
  const out=[];
  let i=0;
  while(i<lines.length){
    const l=lines[i];
    if(l.trim().startsWith('|')){
      const tbl=[];
      while(i<lines.length && lines[i].trim().startsWith('|')){
        tbl.push(lines[i]);i++;
      }
      if(tbl.length>=2){
        const hdr=tbl[0].split('|').slice(1,-1).map(c=>c.trim());
        const isSep=/^\s*\|[\s\-:|]+\|\s*$/.test(tbl[1]);
        const bodyStart=isSep?2:1;
        const bodyRows=tbl.slice(bodyStart).map(r=>r.split('|').slice(1,-1).map(c=>c.trim()));
        let t='<table><thead><tr>';
        hdr.forEach(c=>{t+='<th>'+c+'</th>';});
        t+='</tr></thead><tbody>';
        bodyRows.forEach(row=>{
          t+='<tr>';
          row.forEach(c=>{t+='<td>'+c+'</td>';});
          t+='</tr>';
        });
        t+='</tbody></table>';
        out.push(t);
      } else {
        tbl.forEach(r=>out.push(r));
      }
    } else {
      out.push(lines[i]);i++;
    }
  }
  h=out.join('\n');

  // Headers
  h=h.replace(/^### (.+)$/gm,'<h3>$1</h3>');
  h=h.replace(/^## (.+)$/gm,'<h2>$1</h2>');
  h=h.replace(/^# (.+)$/gm,'<h1>$1</h1>');
  // Bold/italic
  h=h.replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>');
  h=h.replace(/\*(.+?)\*/g,'<em>$1</em>');
  // Code blocks
  h=h.replace(/```[\s\S]*?```/g,function(m){
    return '<pre><code>'+m.slice(3,-3).replace(/^[\w]+\n/,'')+'</code></pre>';
  });
  h=h.replace(/`([^`]+)`/g,'<code>$1</code>');
  // Horizontal rules
  h=h.replace(/^---$/gm,'<hr>');
  // Blockquotes (before list processing)
  h=h.replace(/^&gt; (.+)$/gm,'<blockquote>$1</blockquote>');
  // Bullet lists
  h=h.replace(/^(\*|\-) (.+)$/gm,'<li>$2</li>');
  // Paragraphs (before numbered list fix)
  h=h.replace(/\n\n/g,'</p><p>');
  h=h.replace(/\n/g,'<br>');
  h='<p>'+h+'</p>';
  // Numbered lists: convert after paragraph processing
  // Match "N. text" inside paragraph content
  h=h.replace(/(\d+)\.\s+(.+?)(?=<br>|<\/p>|$)/g,'<li>$2</li>');
  // Strip <p> wrappers around <li> items
  h=h.replace(/<p>(\s*<li>)/g,'$1');
  h=h.replace(/(<\/li>\s*)<\/p>/g,'$1');
  // Strip ALL empty <p> tags (they break list grouping)
  h=h.replace(/<p><\/p>/g,'');
  // Wrap consecutive <li> in <ul>
  h=h.replace(/(<li>[\s\S]*?<\/li>(\s*<li>[\s\S]*?<\/li>)*)/g,'<ul>$1</ul>');
  return h;
}

// Delete a photo (simple — just call API, the section view re-renders)
// Note: need DELETE endpoint for photos

loadBrowse(null);
