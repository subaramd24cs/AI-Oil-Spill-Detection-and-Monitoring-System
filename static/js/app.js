document.addEventListener("DOMContentLoaded",()=>{
 const sidebar=document.getElementById("sidebar"),backdrop=document.getElementById("sidebarBackdrop");
 document.getElementById("menuToggle")?.addEventListener("click",()=>{sidebar?.classList.add("open");backdrop?.classList.add("show")});
 backdrop?.addEventListener("click",()=>{sidebar?.classList.remove("open");backdrop?.classList.remove("show")});
 const toggle=document.getElementById("togglePassword");
 toggle?.addEventListener("click",()=>{const input=document.getElementById("password");input.type=input.type==="password"?"text":"password";toggle.innerHTML=`<i class="bi ${input.type==="password"?"bi-eye":"bi-eye-slash"}"></i>`});

 if(window.Chart){
  Chart.defaults.color="#a8c8c2";Chart.defaults.borderColor="#ffffff12";
  if(document.getElementById("trendChart")){
   const data=(window.dashboardData||[]).map(d=>d.created_at?.slice(0,10)).filter(Boolean);
   const counts={};data.forEach(d=>counts[d]=(counts[d]||0)+1);
   new Chart(document.getElementById("trendChart"),{type:"line",data:{labels:Object.keys(counts),datasets:[{data:Object.values(counts),borderColor:"#00c9b7",backgroundColor:"#00c9b722",fill:true,tension:.35}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{y:{beginAtZero:true,ticks:{precision:0}}}}});
   const spills=(window.dashboardData||[]).filter(d=>d.status==="Potential spill").length,noSpills=(window.dashboardData||[]).filter(d=>d.status==="No spill").length;
   new Chart(document.getElementById("distributionChart"),{type:"doughnut",data:{labels:["Potential spill","No spill"],datasets:[{data:[spills,noSpills],backgroundColor:["#ff5c6c","#35d39a"],borderWidth:0}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{position:"bottom"}}}});
  }
  if(document.getElementById("dailyChart")){
   const records=window.analyticsData||[];
   const dateKey=d=>d.date||d.created_at?.slice(0,10);
   const data=records.map(dateKey).filter(Boolean),counts={};data.forEach(d=>counts[d]=(counts[d]||0)+1);
   new Chart(document.getElementById("dailyChart"),{type:"bar",data:{labels:Object.keys(counts).sort(),datasets:[{data:Object.keys(counts).sort().map(k=>counts[k]),backgroundColor:"#00c9b7",borderRadius:5}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{y:{beginAtZero:true,ticks:{precision:0}}}}});
   const severity={High:0,Medium:0,Low:0};records.forEach(d=>{if(severity[d.severity]!=null)severity[d.severity]++});
   new Chart(document.getElementById("severityChart"),{type:"doughnut",data:{labels:Object.keys(severity),datasets:[{data:Object.values(severity),backgroundColor:["#ff5c6c","#f0b44c","#35d39a"],borderWidth:0}]},options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{position:"bottom"}}}});
   const spills=records.filter(d=>d.status==="Potential spill"||d.status==="POSSIBLE").length;
   const area=records.reduce((sum,d)=>sum+(Number(d.affected_area)||0),0);
   document.getElementById("analyticsSpillCount").textContent=spills;
   document.getElementById("analyticsArea").textContent=`${area.toFixed(2)} km²`;
  }
 }

 const upload=document.getElementById("uploadForm");
 upload?.addEventListener("submit",async e=>{
  e.preventDefault();const form=new FormData(upload),progress=document.getElementById("uploadProgress"),bar=progress?.querySelector(".progress-bar");
  progress?.classList.remove("d-none");if(bar)bar.style.width="35%";
  const csrf=document.querySelector('meta[name="csrf-token"]')?.content;
  const response=await fetch("/api/images",{method:"POST",headers:{"X-CSRFToken":csrf||""},body:form});const result=await response.json();
  if(bar)bar.style.width="100%";if(response.ok){location.reload()}else alert(result.error||"Upload failed.");
 });

 document.getElementById("runDetection")?.addEventListener("click",async()=>{
  const id=document.getElementById("detectionImage").value,result=document.getElementById("detectionResult");
  if(!id){alert("Select an uploaded satellite image.");return}if(result)result.innerHTML='<div class="alert alert-warning">Checking configured model integration...</div>';
  const csrf=document.querySelector('meta[name="csrf-token"]')?.content;
  const response=await fetch("/api/detect",{method:"POST",headers:{"Content-Type":"application/json","X-CSRFToken":csrf||""},body:JSON.stringify({image_id:id})});const data=await response.json();
  if(result)result.innerHTML=`<div class="alert alert-${response.ok?"success":"warning"}">${data.error||"Detection complete"}${data.details?"<br>"+data.details:""}</div>`;
 });

 if(window.L&&document.getElementById("detectionMap")){
  const map=L.map("detectionMap").setView([20,70],3);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{attribution:"&copy; OpenStreetMap"}).addTo(map);
  let markers=[];
  const severity=document.getElementById("mapSeverity"),date=document.getElementById("mapDate");
  function renderMap(){
   markers.forEach(m=>map.removeLayer(m));markers=[];
   (window.detections||[]).forEach(d=>{
    if(d.latitude==null||d.longitude==null)return;
    if(severity?.value&&d.severity!==severity.value)return;
    const recordDate=d.date||(d.created_at||"").slice(0,10);
    if(date?.value&&recordDate!==date.value)return;
    const demo=d.data_origin==="SYNTHETIC DEMO DATA";
    const popup=`<b>${d.status||"Detection"}${demo?" — DEMO DATA":""}</b><br>Location: ${d.latitude}, ${d.longitude}<br>Date: ${recordDate||"Unavailable"}<br>Severity: ${d.severity||"Unavailable"}<br>Affected area: ${d.affected_area!=null?d.affected_area+" km²":"Unavailable"}`;
    const marker=L.marker([d.latitude,d.longitude]).addTo(map).bindPopup(popup);markers.push(marker);
    if(Array.isArray(d.boundary)&&d.boundary.length>2)markers.push(L.polygon(d.boundary,{color:"#00c9b7",weight:2,fillOpacity:.18}).addTo(map).bindPopup(popup));
   });
   if(markers.length){
    const points=markers.map(m=>m.getLatLng?m.getLatLng():null).filter(Boolean);
    if(points.length)map.fitBounds(L.latLngBounds(points),{maxZoom:7});
   }
  }
  severity?.addEventListener("change",renderMap);date?.addEventListener("change",renderMap);
  document.getElementById("clearMapFilters")?.addEventListener("click",()=>{if(severity)severity.value="";if(date)date.value="";renderMap()});
  renderMap();
 }

 const csrf=document.querySelector('meta[name="csrf-token"]')?.content;
 async function demoAction(url,button,label){
  if(button)button.disabled=true;
  const status=document.getElementById("demoStatus");
  if(status)status.textContent=`${label}...`;
  try{
   const response=await fetch(url,{method:"POST",headers:{"X-CSRFToken":csrf||""}});
   const data=await response.json();
   if(status)status.textContent=data.message||data.error||"Demo operation complete.";
   if(!response.ok)throw new Error(data.error||"Demo operation failed.");
   if(url.includes("/load")||url.includes("/reset"))setTimeout(()=>location.reload(),600);
  }catch(error){if(status)status.textContent=error.message}
  finally{if(button)button.disabled=false}
 }
 document.getElementById("loadDemoData")?.addEventListener("click",e=>demoAction("/api/demo/load",e.currentTarget,"Loading demo dataset"));
 document.getElementById("resetDemoData")?.addEventListener("click",e=>{if(confirm("Reset synthetic demo records?"))demoAction("/api/demo/reset",e.currentTarget,"Resetting demo data")});
 document.getElementById("runDemoDetection")?.addEventListener("click",async e=>{
  const button=e.currentTarget;
  button.disabled=true;
  const status=document.getElementById("demoStatus");
  if(status)status.textContent="Loading demo records...";
  try{
   const imagesResponse=await fetch("/api/demo/images",{headers:{"X-CSRFToken":csrf||""}});
   const images=await imagesResponse.json();const candidate=images.find(i=>i.label==="OIL_SPILL_LIKE")||images[0];
   if(!candidate)throw new Error("No demo image available.");
   if(status)status.textContent="Starting sample AI detection...";
   const response=await fetch("/api/demo/jobs",{method:"POST",headers:{"Content-Type":"application/json","X-CSRFToken":csrf||""},body:JSON.stringify({image_id:candidate.image_id})});
   const job=await response.json();if(!response.ok)throw new Error(job.error||"Sample detection failed.");
   if(status)status.textContent=`Sample AI detection started (${job.status}). Processing...`;
   const poll=async()=>{
    const check=await fetch(`/api/jobs/${job.id}`,{headers:{"X-CSRFToken":csrf||""}});const current=await check.json();
    if(status)status.textContent=`Sample AI detection: ${current.status} (${current.progress||0}%${current.result?", "+current.result.status:""})`;
    if(current.status==="COMPLETED"){setTimeout(()=>location.reload(),800)}else setTimeout(poll,700);
   };setTimeout(poll,700);
  }catch(error){if(status)status.textContent=error.message}
  finally{button.disabled=false}
 });

 const search=document.getElementById("historySearch"),status=document.getElementById("historyStatus");
 function filterHistory(){document.querySelectorAll("#historyTable tbody tr").forEach(row=>{const text=row.textContent.toLowerCase(),okText=!search?.value||text.includes(search.value.toLowerCase()),okStatus=!status?.value||row.dataset.status===status.value;row.style.display=okText&&okStatus?"":"none"})}
 search?.addEventListener("input",filterHistory);status?.addEventListener("change",filterHistory);
 document.querySelectorAll(".delete-detection").forEach(button=>button.addEventListener("click",async()=>{
  if(!confirm("Delete this detection record?"))return;const csrf=document.querySelector('meta[name="csrf-token"]')?.content;const response=await fetch(`/api/detections/${button.dataset.id}`,{method:"DELETE",headers:{"X-CSRFToken":csrf||""}});if(response.ok)location.reload();else alert("Delete failed.");
 }));
});
