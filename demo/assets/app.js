"use strict";
const views=[
  ["overview","Executive Overview","◈"],["intake","Document Upload","↥"],["inspector","Extraction Workspace","◫"],
  ["validation","Validation and Reconciliation","▤"],["review","Human Review Queue","✓"],["duplicates","Duplicate Detection","⧉"],
  ["analytics","Analytics","▥"],["evaluation","Model Evaluation","⌁"],["audit","Audit History","↧"]
];
const $=id=>document.getElementById(id);
const labels={document_type:"Document type",reference:"Reference",date:"Invoice date",currency:"Currency",
  subtotal:"Subtotal",tax:"Tax amount",discount:"Discount",shipping:"Additional charges",total:"Total",vendor:"Vendor token",buyer_token:"Buyer token",supplier_name_token:"Supplier name token",seller_address_token:"Supplier address token",
  description:"Description",quantity:"Quantity",unit_price:"Unit price",tax_rate:"Tax rate"};
const text=name=>labels[name]||String(name).split("_").join(" ").replace(/^./,v=>v.toUpperCase());
const esc=v=>String(v??"").replace(/[&<>"']/g,m=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m]));
const demo=Boolean(document.querySelector('meta[name="static-replay"]'));
let db={documents:[],counts:{}}, chosen="", current=null, selectedField="", page=1, health={}, reports=[], staticData;
const fieldKeys=Object.keys(labels).slice(0,10);
const rowKeys=["description","quantity","unit_price","tax_rate","discount","total"];
const pct=q=>q?.value==null?"Unavailable":(100*q.value).toFixed(1)+"%";
const fraction=q=>q?.denominator?(q.numerator+"/"+q.denominator):"No observations";
const heading=(name,body,category)=>`<header class="heading"><div class="eyebrow">${category}</div><h1>${name}</h1><p>${body}</p></header>`;
const panel=(name,body)=>`<section class="panel"><h2>${name}</h2>${body}</section>`;
const tile=(name,value,detail="")=>`<div class="tile"><span>${esc(name)}</span><strong>${esc(value)}</strong><small>${esc(detail)}</small></div>`;
const tiles=list=>`<div class="tiles">${list.join("")}</div>`;
const table=(names,rows)=>`<div class="scroll" tabindex="0" role="region" aria-label="Scrollable table"><table><thead><tr>${names.map(name=>"<th scope='col'>"+esc(name)+"</th>").join("")}</tr></thead><tbody>${rows.map(row=>"<tr>"+row.map(cell=>"<td>"+cell+"</td>").join("")+"</tr>").join("")}</tbody></table></div>`;
const button=(name,id,cls="")=>`<button type="button" id="${id}" class="${cls}">${name}</button>`;
const empty=message=>`<div class="empty">${message}</div>`;
const chip=state=>`<span class="chip ${state?.includes("failed")?"error":state?.includes("required")||state?.includes("awaiting")?"pending":""}">${esc(text(state))}</span>`;
const count=key=>db.counts[key]||0;
const reasonSelect=()=>'<label>Correction reason<select id="reason"><option value="verified_source">Verified source</option><option value="ocr_error">OCR error</option><option value="incorrect_field">Incorrect field</option><option value="incorrect_line">Incorrect line item</option><option value="missing_value">Missing value</option></select></label>';
const editable=()=>health.mode==="local"&&current?.effective;

async function api(path,options){
  if(demo){
    if(!staticData) staticData=fetch("fixture.json").then(res=>{if(!res.ok)throw Error("Fixture unavailable");return res.json();});
    const data=await staticData;
    if(options||!Object.prototype.hasOwnProperty.call(data,path))throw Error("Read-only demonstration");
    return data[path];
  }
  const response=await fetch("./api/"+path,options);
  const body=await response.json();
  if(!response.ok)throw Error(typeof body.detail==="string"?text(body.detail):"Check the submitted values");
  return body;
}

function selector(){
  return db.documents.length?`<div class="controls"><label class="control-fit">Document<select id="document-select">${db.documents.map(doc=>`<option value="${esc(doc.id)}" ${doc.id===chosen?"selected":""}>${esc(doc.id.slice(0,12))} · ${esc(text(doc.state))}</option>`).join("")}</select></label></div>`:"";
}

function collection(rows){
  return rows.length?table(["Document","Format","Pages","Status","Updated"],rows.map(doc=>[
    `<a href="#inspector" data-doc="${esc(doc.id)}">${esc(doc.id.slice(0,12))}</a>`,
    esc(doc.format.toUpperCase()),esc(doc.pages),chip(doc.state),esc(doc.updated.slice(0,10))
  ])):empty("No documents registered.");
}

function intro(){
  const total=Object.values(db.counts).reduce((sum,value)=>sum+value,0);
  return heading("Executive Overview","Follow documents from intake to extraction review and structured export.","Workspace")+
    tiles([tile("Documents",total),tile("Awaiting or processing",count("awaiting_processing")+count("processing")),
           tile("Review required",count("review_required")),tile("Reviewed for export",count("reviewed_for_export")),
           tile("Processing failures",count("processing_failed"))])+
    panel("Recent documents",collection(db.documents));
}

function intake(){
  return heading("Document Upload","Register local files and follow the processing queue.","Intake")+
    panel("Upload documents",health.mode==="read_only"?empty("Uploads are disabled in this aggregate replay."):
      '<form id="upload"><div class="controls"><label>PDF, PNG, JPEG or TIFF<input required type="file" name="files" multiple accept=".pdf,.png,.jpeg,.jpg,.tiff,.tif"></label><button class="primary" type="submit">Register and queue</button></div><p class="muted">Up to 24 MiB per file, 48 MiB per request, and 30 pages per document.</p><p id="feedback" aria-live="polite"></p></form>')+
    panel("Processing queue",collection(db.documents));
}

function sheet(prediction){
  const regions=Object.entries(prediction.fields).filter(([,value])=>value.region?.page===page);
  return panel("Source layout",`<div class="controls"><label>Page<select id="pages">${Array.from({length:prediction.pages},(_,i)=>`<option ${i+1===page?"selected":""} value="${i+1}">${i+1}</option>`).join("")}</select></label></div>
    <div class="document" style="--paper-ratio:${Math.max(.55,Math.min(.85,current.width/current.height))}">${demo?'<img class="fixture-page" src="assets/synthetic-invoice.png" alt="Synthetic invoice fixture with overlaid evidence">':""}${regions.map(([key,v])=>`<button type="button" title="${esc(text(key))}" aria-label="Evidence for ${esc(text(key))}" data-region="${key}" class="overlay ${selectedField===key?"active":""}" style="left:${v.region.x*100}%;top:${v.region.y*100}%;width:${v.region.w*100}%;height:${v.region.h*100}%"></button>`).join("")}</div>
    <p class="document-note">${demo?"Synthetic fixture. Select an evidence region to inspect its field.":"Source text is masked. Select an evidence region to inspect its field."}</p>`);
}

function inspector(){
  const header=heading("Extraction Workspace","Review extracted values, field-level source coordinates and original predictions.","Extraction")+selector()+
    '<div class="controls"><a class="button" href="#lines">Review line items</a></div>';
  if(!current?.effective)return header+panel("Extraction evidence",empty(current?.error?esc(text(current.error)):"Select a completed document."));
  const val=current.effective;
  const edit=fieldKeys.map(k=>`<label>${esc(text(k))}<input id="field-${k}" data-field="${k}" value="${esc(val.fields[k]?.value)}" maxlength="120" ${editable()?"":"readonly"}><span class="muted">${val.fields[k]?.confidence!=null?Math.round(val.fields[k].confidence)+"% OCR confidence":val.fields[k]?.value?"Confidence unavailable":"No extraction"}</span></label>`).join("");
  const f=selectedField&&val.fields[selectedField];
  const original=selectedField&&current.original?.fields[selectedField];
  const evidence=f?`<p><strong>${esc(text(selectedField))}</strong> · ${f.region?"Page "+f.region.page+" · "+(f.confidence==null?"confidence unavailable":f.confidence.toFixed(0)+"% OCR confidence"):"Reviewer-entered value"} · Original ${esc(original?.value||"missing")}</p>`:"<p>Select a field or box to view source details.</p>";
  return header+`<div class="split">${sheet(val)}${panel("Header fields",`<div id="field-detail">${evidence}</div><div class="field-list">${edit}</div>${editable()?`<div class="controls">${reasonSelect()}${button("Save corrections","save-header","primary")}</div>`:""}<p id="feedback" aria-live="polite"></p>`)}</div>`;
}

function itemsTable(items){
  const values=items.length?items:[];
  return `<div class="scroll" tabindex="0"><table class="item-table"><thead><tr>${rowKeys.map(k=>"<th>"+esc(text(k))+"</th>").join("")}<th>Evidence</th><th></th></tr></thead><tbody id="item-body">${values.map(itemRow).join("")}</tbody></table></div>`;
}
function itemRow(item,i){
  return `<tr data-item-index="${i}">${rowKeys.map(k=>`<td><input aria-label="${esc(text(k))}, line ${i+1}" data-item-field="${k}" value="${esc(item[k])}" ${editable()?"":"readonly"}></td>`).join("")}<td>${[...new Set(Object.values(item.regions||{}).map(r=>r.page))].map(p=>"Page "+p).join(", ")||"—"}</td><td>${editable()?'<button type="button" data-remove>Remove</button>':""}</td></tr>`;
}
function lineItems(){
  return heading("Line-Item Review","Review table rows and supporting page references. The source benchmark provides header annotations only.","Extraction")+selector()+
    panel("Line items",current?.effective?itemsTable(current.effective.items)+
     (editable()?`<div class="controls">${reasonSelect()}${button("Add line","add-item")}${button("Save line items","save-items","primary")}</div><p id="feedback" aria-live="polite"></p>`:""):
     empty("Select a completed extraction."));
}

function taxBasis(){
  const basis=current.effective.tax_basis||"unknown";
  return '<label>Confirmed tax basis<select id="tax-basis">'+[["unknown","Unknown"],["exclusive","Tax exclusive"],["inclusive","Tax inclusive"]].map(([value,label])=>'<option value="'+value+'"'+(basis===value?" selected":"")+'>'+label+'</option>').join("")+'</select></label>';
}
function review(){
  const queue=db.documents.filter(doc=>["review_required","extraction_corrected","processing_failed","review_rejected"].includes(doc.state));
  return heading("Human Review Queue","Review field errors and unresolved arithmetic before approving the extraction for export.","Review")+
    panel("Needs attention",collection(queue))+selector()+
    panel("Validation findings",current?`<div class="controls">${chip(current.state)}${editable()?`${reasonSelect()}${taxBasis()}${button("Save basis","save-basis")}${button("Reject extraction","reject")}${button("Mark reviewed for export","finalize","primary")}`:current.state==="processing_failed"&&health.mode==="local"?button("Retry processing","retry"):""}</div>
      ${current.findings.length?table(["Severity","Field","Finding"],current.findings.map(f=>[chip(f.severity),esc(text(f.field)),esc(f.message)])):empty("No findings recorded for this extraction.")}<p id="feedback" aria-live="polite"></p>`:empty("Select an extraction to see its findings."));
}

function validation(){
  return heading("Validation and Reconciliation","Review structured arithmetic and evidence before sign-off.","Control")+selector()+
    panel("Document findings",current?.findings?.length?table(["Severity","Field","Finding"],current.findings.map(v=>[chip(v.severity),esc(text(v.field)),esc(v.message)])):empty("No findings are available for this selection."));
}
function duplicates(){
  const list=db.duplicates||[];
  return heading("Duplicate Detection","Check content-hash intake and references matched within a vendor scope.","Control")+
    tiles([tile("Scoped reference matches",list.length),tile("Tracked documents",Object.values(db.counts).reduce((a,b)=>a+b,0))])+
    panel("Possible duplicate references",list.length?table(["Document","Review state"],list.map(d=>[
      '<a href="#inspector" data-doc="'+esc(d.id)+'">'+esc(d.id.slice(0,12))+'</a>',chip(d.state)])):
      empty("No vendor-scoped duplicate references recorded."));
}
function analytics(){
  const phase3=reports.find(entry=>entry.report==="phase3-final.json")?.data;
  const rows=phase3?Object.entries(phase3.results).map(([key,v])=>[esc(text(key)),
    esc((v.latency_ms.median/1000).toFixed(2)+" s"),esc((v.latency_ms.p95/1000).toFixed(2)+" s"),
    esc(fraction(v.review_required)),esc(fraction(v.failed))]):[];
  return heading("Analytics","Track document status and measured benchmark execution cost.","Operations")+
    panel("Work queue status",Object.keys(db.counts).length?table(["Status","Documents"],Object.entries(db.counts).map(([key,n])=>[chip(key),n])):empty("No documents are registered."))+
    panel("Measured final-sample execution",rows.length?table(["Configuration","Median","P95","Review flags","Failures"],rows):empty("No Phase 3 benchmark report is available."));
}
function evaluation(){
  const phase3=reports.find(entry=>entry.report==="phase3-final.json")?.data;
  const p3Rows=phase3?Object.entries(phase3.results).map(([k,v])=>[esc(text(k)),esc(fraction(v.micro_exact)),esc(pct(v.micro_exact)),
    esc(fraction(v.field_metrics.total.exact)),esc(fraction(v.ocr_recovery)),esc(fraction(v.complete))]):[];
  const held=reports.find(entry=>entry.report==="heldout.json")?.data;
  const profile=reports.find(entry=>entry.report==="dataset-profile.json")?.data;
  const dev=reports.find(entry=>entry.report==="development.json")?.data;
  const integrated=reports.find(entry=>entry.report==="integration.json")?.data;
  const run=held?.runs.slice(-1)[0]?.results;
  const finalRun=reports.find(entry=>entry.report==="phase2-final.json")?.data;
  const phaseTwo=finalRun?Object.entries(finalRun.results).map(([name,run])=>[
    esc(text(name)),esc(fraction(run.micro_exact)),esc(pct(run.micro_exact)),esc(fraction(run.field_metrics.total.exact)),
    esc(fraction(run.complete)),esc(fraction(run.review_required))]):[];
  const resultRows=(held?.runs||[]).map(r=>[esc(r.configuration.method),esc(r.configuration.profile),
    esc(pct(r.results.micro_exact)),esc(fraction(r.results.micro_exact)),esc(pct(r.results.complete)),
    esc((r.results.latency_ms.median/1000).toFixed(2)+" s")]);
  const details=(run?Object.entries(run.field_metrics):[]).map(([key,result])=>[esc(text(key)),esc(fraction(result.exact)),esc(pct(result.f1_labelled)),esc(result.counts.wrong||0),esc(result.counts.missing||0)]);
  return heading("Model Evaluation","Compare actual offline executions on locked Portuguese invoice and receipt references.","Benchmark")+
    (p3Rows.length?panel("Phase 3 reserved invoice and receipt sample",table(["Configuration","Correct fields","Field accuracy","Correct totals","OCR recovery","Complete"],p3Rows)):"")+
    (phaseTwo.length?panel("Phase 2 reserved-sample comparison",table(["Configuration","Correct fields","Field accuracy","Correct totals","Complete","Needs review"],phaseTwo)):"")+
    (run?tiles([tile("Held-out documents",held.cases),tile("Field exact match",pct(run.micro_exact),fraction(run.micro_exact)),tile("Complete document",pct(run.complete),fraction(run.complete)),tile("Processing failures",fraction(run.failed))]):"")+
    panel("Held-out comparison",resultRows.length?table(["Method","OCR profile","Exact match","Fields","Complete","Median"],resultRows):empty("Held-out execution report is not available."))+
    (details.length?panel("Selected method by field",table(["Field","Correct / labelled","F1","Wrong","Missing"],details)):"")+
    (profile?panel("Source coverage",`<p>${profile.paired} paired images and annotations. Annotations cover header fields. Source: Cruz and Castelli, <a href="https://doi.org/10.5281/zenodo.6371710">Zenodo 6371710</a>.</p><p>${dev?.cases||0} development cases used to choose an OCR and extraction configuration.</p>`):"")+
    (integrated?panel("Observability integration",`<p>${integrated.cases} documents executed through the platform adapter. ${integrated.controls.length} explicit fault controls exercised the quality gates.</p>`):"");
}

function audit(){
  return heading("Audit History","Download reviewed structured results and inspect changes to the extraction.","Review")+selector()+
    panel("Structured export",current?.state==="reviewed_for_export"&&!demo?`<div class="controls"><a class="button primary" href="./api/documents/${chosen}/export?format=csv">Excel-compatible CSV</a><a class="button" href="./api/documents/${chosen}/export?format=json">JSON</a></div><p>Exports omit reference numbers, vendor tokens, item descriptions and source text.</p>`:empty("Export is available after local extraction review."))+
    panel("Review history",current?.audit.length?table(["Revision","Time","Reason","Changed fields","Decision"],current.audit.map(a=>[a.revision,esc(a.time),esc(text(a.reason)),esc(a.fields.map(text).join(", ")),esc(text(a.decision||(a.final?"approved":"corrected")))])):empty("No review events recorded for this document."))+
    panel("Evaluation reports",reports.length?`<ul>${reports.map(entry=>`<li><a href="${demo?"fixture.json":"./api/evaluation"}">${esc(entry.report)}</a></li>`).join("")}</ul>`:empty("No evaluation reports are available."));
}

const pages={overview:intro,intake,inspector,lines:lineItems,validation,review,duplicates,analytics,evaluation,audit};
function feedback(message,error=false){
  const target=$("feedback");
  if(target){target.textContent=message;if(error)target.setAttribute("role","alert");else target.removeAttribute("role");}
}
async function reviewPost(data){
  try{
    await api(`documents/${chosen}/review`,{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({...data,reason:$("reason")?.value||"verified_source",revision:current.revision})});
    await render();
    feedback("Review saved.");
  }catch(error){feedback(error.message,true);}
}
function bind(){
  $("document-select")?.addEventListener("change",event=>{chosen=event.target.value;page=1;selectedField="";render();});
  $("pages")?.addEventListener("change",event=>{page=Number(event.target.value);render();});
  document.querySelectorAll("[data-doc]").forEach(el=>el.addEventListener("click",event=>{
    event.preventDefault();
    chosen=el.dataset.doc;page=1;selectedField="";
    if(location.hash==="#inspector")render();else location.hash="#inspector";
  }));
  document.querySelectorAll("[data-region]").forEach(el=>el.addEventListener("click",()=>selectField(el.dataset.region)));
  document.querySelectorAll("[data-field]").forEach(el=>el.addEventListener("focus",()=>selectField(el.dataset.field)));
  $("upload")?.addEventListener("submit",async event=>{
    event.preventDefault();const submit=event.currentTarget.querySelector("button");submit.disabled=true;
    try{
      const result=await api("documents/upload",{method:"POST",body:new FormData(event.currentTarget)});
      await render();feedback(`${result.length} files registered · ${result.filter(x=>x.duplicate).length} already present.`);
    }catch(error){feedback(error.message,true);}finally{submit.disabled=false;}
  });
  $("save-header")?.addEventListener("click",()=>reviewPost({fields:Object.fromEntries([...document.querySelectorAll("[data-field]")].map(el=>[el.dataset.field,el.value||null]))}));
  $("reject")?.addEventListener("click",()=>reviewPost({reject:true}));
  $("finalize")?.addEventListener("click",()=>reviewPost({finalize:true,tax_basis:$("tax-basis").value}));
  $("save-basis")?.addEventListener("click",()=>reviewPost({tax_basis:$("tax-basis").value}));
  $("retry")?.addEventListener("click",async()=>{
    try{await api("documents/process",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({ids:[chosen],retry:true})});await render();}
    catch(error){feedback(error.message,true);}
  });
  $("add-item")?.addEventListener("click",()=>{
    $("item-body").insertAdjacentHTML("beforeend",itemRow({},-1));bindRemovals();
  });
  bindRemovals();
  $("save-items")?.addEventListener("click",()=>{
    const items=[...document.querySelectorAll("#item-body tr")].map(row=>{
      const value=Object.fromEntries([...row.querySelectorAll("input")].map(el=>[el.dataset.itemField,el.value||null]));
      const original=current.effective.items[Number(row.dataset.itemIndex)];
      return {...value,regions:original?.regions||{}};
    });
    reviewPost({items});
  });
}
function selectField(key){
  selectedField=key;
  const f=current.effective.fields[key], original=current.original?.fields[key];
  document.querySelectorAll("[data-region]").forEach(box=>box.classList.toggle("active",box.dataset.region===key));
  if($("field-detail"))$("field-detail").textContent=f?`${text(key)} · ${f.region?"Page "+f.region.page:"Reviewer value"} · Original ${original?.value||"missing"}`:`${text(key)} · No source evidence`;
}
function bindRemovals(){
  document.querySelectorAll("[data-remove]").forEach(el=>el.onclick=()=>el.closest("tr").remove());
}
let generation=0;
async function render(){
  const call=++generation;
  const name=location.hash.slice(1);
  const active=Object.prototype.hasOwnProperty.call(pages,name)?name:"overview";
  try{
    const list=await api("documents");
    const id=list.documents.some(doc=>doc.id===chosen)?chosen:list.documents[0]?.id||"";
    const detail=id&&["inspector","lines","validation","review","audit"].includes(active)?await api("documents/"+id):null;
    if(call!==generation)return;
    db=list;chosen=id;current=detail;
    $("navigation").innerHTML=views.map(([key,label,mark])=>`<a href="#${key}" ${active===key?'aria-current="page"':""}><b aria-hidden="true">${mark}</b>${esc(label)}</a>`).join("");
    $("content").innerHTML=(health.mode==="read_only"?'<p class="callout">Read-only replay · sample invoice is an explicitly labelled fixture.</p>':"")+pages[active]();
    bind();
  }catch(error){$("content").innerHTML=panel("Workspace unavailable",`<p role="alert">${esc(error.message)}</p>`);}
}
(async()=>{
  try{
    [health,{reports}]=await Promise.all([api("health"),api("evaluation")]);
    $("health").textContent=health.mode==="local"?"Local workspace":"Read-only demonstration";
    $("mode").textContent=health.mode==="local"?"Local OCR · private review":"Reviewed aggregate replay";
    window.addEventListener("hashchange",render);
    render();
    if(!demo&&health.mode==="local")setInterval(()=>{
      const view=location.hash.slice(1)||"overview";
      const awaiting=current&&["awaiting_processing","processing"].includes(current.state);
      if((["overview","intake"].includes(view)||awaiting)&&!document.querySelector('input[type="file"]:focus')&&!$("upload")?.querySelector("button:disabled"))render();
    },8000);
  }catch(error){$("content").innerHTML=panel("Workspace unavailable",`<p role="alert">${esc(error.message)}</p>`);}
})();
