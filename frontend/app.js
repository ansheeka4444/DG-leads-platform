const API = "";
let currentOffset = 0;
const PAGE_SIZE = 100;
let currentTotal = 0;
let currentJobId = null;
let toastTimer;

const $ = id => document.getElementById(id);
const escapeHTML = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const showToast = message => {
  const el = $("toast"); el.textContent = message; el.classList.add("show");
  clearTimeout(toastTimer); toastTimer = setTimeout(() => el.classList.remove("show"), 3000);
};
async function api(path, options={}) {
  const headers = new Headers(options.headers || {});
  if (!(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(API + path, {...options, headers});
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try { const data = await response.json(); message = data.detail || message; } catch {}
    throw new Error(message);
  }
  const type = response.headers.get("content-type") || "";
  return type.includes("application/json") ? response.json() : response.blob();
}
function setConnection(ok) {
  $("connectionDot").className = "status-dot " + (ok ? "online" : "offline");
  $("connectionText").textContent = ok ? "API connected" : "API unavailable";
}
function tierClass(tier) {
  const value = String(tier || "LOW").toUpperCase();
  return value === "HIGH" ? "tier-high" : value === "MEDIUM" ? "tier-medium" : "tier-low";
}
function scoreMarkup(lead) {
  const tier = lead.buyer_fit_tier || "LOW";
  return `<span class="score-pill ${tierClass(tier)}">${escapeHTML(lead.buyer_fit_score ?? 0)} · ${escapeHTML(tier)}</span>`;
}
function contactMarkup(lead) {
  const phone = lead.phone ? escapeHTML(lead.phone) : "";
  const email = lead.email ? escapeHTML(lead.email) : "";
  return `${phone || "—"}${email ? `<span class="subtext">${email}</span>` : ""}`;
}
function leadRow(lead, detailed=false) {
  const name = escapeHTML(lead.business_name || "Unnamed business");
  const id = Number(lead.id);

  if (detailed) return `<tr>
    <td><button class="business-link" data-lead="${id}">${name}</button><span class="subtext">ID: ${id}</span></td>
    <td>${escapeHTML(lead.category || "?")}</td><td>${escapeHTML(lead.city || "?")}</td>
    <td>${scoreMarkup(lead)}</td><td>${contactMarkup(lead)}</td><td>${escapeHTML(lead.source_name || "?")}</td>
    <td>${
      !lead.phone
        ? '<span class="subtext">No Phone</span>'
        : lead.consent_status === "OPTED_IN"
          ? `<button class="secondary-button wa-lead-send" data-wa-send="${id}">Send Image</button>`
          : `<button class="secondary-button" disabled>${lead.consent_status === "OPTED_OUT" ? "Opted Out" : "Consent Required"}</button>`
    }</td>
    <td>${
      lead.email && /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(lead.email).trim())
        ? `<button class="secondary-button email-lead-send" data-email="${escapeHTML(String(lead.email).trim())}" data-business="${name}">Send Email</button>`
        : '<button class="secondary-button" disabled>No Email</button>'
    }</td>
  </tr>`;

  return `<tr><td><button class="business-link" data-lead="${id}">${name}</button><span class="subtext">ID: ${id}</span></td>
    <td>${escapeHTML(lead.category || "?")}</td><td>${escapeHTML(lead.city || "?")}</td>
    <td>${scoreMarkup(lead)}</td><td>${contactMarkup(lead)}</td></tr>`;
}

function bindLeadButtons(root=document) {
  root.querySelectorAll("[data-lead]").forEach(button =>
    button.addEventListener("click", () => openLead(button.dataset.lead))
  );

  root.querySelectorAll("[data-wa-send]").forEach(button => {
    button.addEventListener("click", async () => {
      const leadId = button.dataset.waSend;
      if (!leadId || button.disabled) return;

      const originalText = button.textContent;
      button.disabled = true;
      button.textContent = "Sending...";

      try {
        const result = await api(`/whatsapp/leads/${leadId}/send-image`, {
          method: "POST"
        });
        showToast(result.message || "WhatsApp request completed.");
      } catch (error) {
        showToast(error.message);
      } finally {
        button.disabled = false;
        button.textContent = originalText;
      }
    });
  });

  root.querySelectorAll("[data-email]").forEach(button => {
    button.addEventListener("click", () => {
      const email = button.dataset.email;
      const business = button.dataset.business || "Team";

      if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
        showToast("This lead does not have a valid email address.");
        return;
      }

      const subject = "Together, We Grow | Introducing Dhampur Green";
      const body = `Dear ${business} Team,

Greetings from Dhampur Green!

At Dhampur Green, we believe every step towards a better tomorrow begins with people.

From supporting farmers in the fields to empowering women and nurturing communities, we believe growth is meaningful when it creates value for everyone.

We would love to introduce our work and explore how we could connect with your business.

Together, We Grow.

Growing Goodness. Creating Impact. Together.

Regards,
Team Dhampur Green
care@dhampurgreen.com`;

      const gmailComposeURL =
        `https://mail.google.com/mail/?view=cm&fs=1` +
        `&to=${encodeURIComponent(email)}` +
        `&su=${encodeURIComponent(subject)}` +
        `&body=${encodeURIComponent(body)}` +
        `&authuser=${encodeURIComponent("care@dhampurgreen.com")}`;

      window.open(gmailComposeURL, "_blank", "noopener");
    });
  });
}

async function loadDashboard() {
  try {
    const data = await api("/leads?limit=500&offset=0");
    setConnection(true);
    const leads = data.items || [];
    $("totalLeads").textContent = Number(data.total || 0).toLocaleString();
    const high = leads.filter(x => String(x.buyer_fit_tier).toUpperCase() === "HIGH").length;
    const medium = leads.filter(x => String(x.buyer_fit_tier).toUpperCase() === "MEDIUM").length;
    const low = leads.length - high - medium;
    const contacts = leads.filter(x => x.phone || x.email).length;
    $("highFit").textContent = high.toLocaleString();
    $("mediumFit").textContent = medium.toLocaleString();
    $("contactCount").textContent = contacts.toLocaleString();
    const total = leads.length || 1;
    [["high",high],["medium",medium],["low",low]].forEach(([key,count]) => {
      const pct = Math.round(count / total * 100);
      $(`${key}Bar`).style.width = pct + "%";
      $(`${key}Percent`).textContent = pct + "%";
    });
    $("distributionNote").textContent = `Distribution calculated from ${leads.length} loaded records. Total database leads: ${data.total}.`;
    $("recentLeads").innerHTML = leads.slice(0,7).map(x => leadRow(x)).join("") || `<tr><td colspan="5" class="empty">No leads found in database.</td></tr>`;
    bindLeadButtons($("recentLeads"));
  } catch (error) { setConnection(false); showToast(error.message); }
}
async function loadLeads(reset=false) {
  if (reset) currentOffset = 0;
  const params = new URLSearchParams({limit:PAGE_SIZE,offset:currentOffset});
  if ($("searchCity").value.trim()) params.set("city",$("searchCity").value.trim());
  if ($("searchCategory").value.trim()) params.set("category",$("searchCategory").value.trim());
  if ($("minScore").value) params.set("min_score",$("minScore").value);
  $("leadsTable").innerHTML = `<tr><td colspan="7" class="empty">Loading...</td></tr>`;
  try {
    const data = await api("/leads?" + params.toString());
    currentTotal = data.total || 0;
    $("leadResults").textContent = `${currentTotal.toLocaleString()} matching leads`;
    $("pageInfo").textContent = `Showing ${currentTotal ? currentOffset+1 : 0}–${Math.min(currentOffset+(data.items||[]).length,currentTotal)}`;
    $("leadsTable").innerHTML = (data.items||[]).map(x => leadRow(x,true)).join("") || `<tr><td colspan="7" class="empty">No matching leads found.</td></tr>`;
    $("prevPage").disabled = currentOffset <= 0;
    $("nextPage").disabled = currentOffset + PAGE_SIZE >= currentTotal;
    bindLeadButtons($("leadsTable"));
    setConnection(true);
  } catch(error) { $("leadsTable").innerHTML = `<tr><td colspan="7" class="empty">${escapeHTML(error.message)}</td></tr>`; }
}
async function openLead(id) {
  try {
    const [lead, evidenceData] = await Promise.all([api(`/leads/${id}`),api(`/leads/${id}/evidence`)]);
    $("modalBusiness").textContent = lead.business_name || "Business details";
    const fields = [
      ["Business name",lead.business_name],["Category",lead.category],["City",lead.city],["Address",lead.address],
      ["Phone",lead.phone],["Email",lead.email],["Website",lead.website],["Source",lead.source_name],
      ["Buyer-fit score",`${lead.buyer_fit_score ?? 0} / 100`],["Buyer-fit tier",lead.buyer_fit_tier],
      ["Confidence",lead.confidence],["OSM ID",lead.osm_id],["Latitude",lead.latitude],["Longitude",lead.longitude]
    ];
    const details = fields.map(([label,value]) => `<div class="detail-item"><small>${escapeHTML(label)}</small><strong>${escapeHTML(value || "Not available")}</strong></div>`).join("");
    const evidence = evidenceData.evidence || [];
    const evidenceHTML = evidence.map(item => `<div class="evidence-item"><strong>${escapeHTML(item.contact_type)}: ${escapeHTML(item.contact_value)}</strong><p>Status: ${escapeHTML(item.status)} · Source type: ${escapeHTML(item.source_type)}</p><p>${escapeHTML(item.context || "")}</p><a href="${escapeHTML(item.source_url || "#")}" target="_blank" rel="noopener">Open evidence source ↗</a></div>`).join("") || `<p class="muted">No contact evidence recorded.</p>`;
    $("modalBody").innerHTML = `<div class="detail-grid">${details}</div><div class="evidence-list"><h3>Contact Evidence (${evidence.length})</h3>${evidenceHTML}</div>`;
    $("leadModal").classList.remove("hidden");
  } catch(error) { showToast(error.message); }
}
function navigate(page) {
  document.querySelectorAll(".page").forEach(el => el.classList.remove("active"));
  document.querySelectorAll(".nav-link[data-page]").forEach(el => el.classList.toggle("active",el.dataset.page===page));
  $(`${page}Page`).classList.add("active");
  $("pageTitle").textContent = page === "dashboard" ? "Overview" : page === "leads" ? "All Leads" : page === "whatsapp" ? "WhatsApp Campaigns" : "Lead Discovery";
  if (page === "leads") loadLeads(true);
  if (page === "dashboard") loadDashboard();
  if (page === "whatsapp") loadWhatsApp();
}
document.querySelectorAll(".nav-link[data-page]").forEach(button => button.addEventListener("click",()=>navigate(button.dataset.page)));
document.querySelectorAll("[data-goto]").forEach(button => button.addEventListener("click",()=>navigate(button.dataset.goto)));
$("refreshButton").addEventListener("click",()=>{loadDashboard(); if($("leadsPage").classList.contains("active"))loadLeads();showToast("Refreshing data...");});
$("leadsRefresh").addEventListener("click",()=>loadLeads());
$("applyFilters").addEventListener("click",()=>loadLeads(true));
$("clearFilters").addEventListener("click",()=>{$("searchCity").value="";$("searchCategory").value="";$("minScore").value="";loadLeads(true);});
$("prevPage").addEventListener("click",()=>{currentOffset=Math.max(0,currentOffset-PAGE_SIZE);loadLeads();});
$("nextPage").addEventListener("click",()=>{if(currentOffset+PAGE_SIZE<currentTotal){currentOffset+=PAGE_SIZE;loadLeads();}});
$("closeModal").addEventListener("click",()=>$("leadModal").classList.add("hidden"));
$("leadModal").addEventListener("click",e=>{if(e.target===$("leadModal"))$("leadModal").classList.add("hidden");});

async function downloadExport(kind) {
  try {
    const blob = await api(`/leads/export.${kind}`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href=url; a.download=`dhampur_green_leads.${kind}`;
    document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
    showToast(`${kind.toUpperCase()} export downloaded.`);
  } catch(error) { showToast(error.message); }
}
$("exportCsv").addEventListener("click",()=>downloadExport("csv"));
$("exportExcel").addEventListener("click",()=>downloadExport("xlsx"));

async function loadStates() {
  try {
    const data = await api("/discovery/plan?batch_size=10");
    const states = Array.isArray(data.states) ? data.states : [];

    $("stateSelect").innerHTML =
      `<option value="">All India</option>` +
      states.map(s =>
        `<option value="${escapeHTML(s)}">${escapeHTML(s)}</option>`
      ).join("");

    $("stateSelect").dataset.locations = data.total_locations;
  } catch(error) {
    showToast("Could not load discovery configuration: " + error.message);
  }
}

async function previewPlan() {
  const customLocation = $("customLocation").value.trim();
  const state = $("stateSelect").value;
  const size = $("batchSize").value;
  const params = new URLSearchParams({batch_size: size});

  if (customLocation) {
    params.set("custom_location", customLocation);
  } else if (state) {
    params.set("state", state);
  }

  try {
    const plan = await api("/discovery/plan?" + params.toString());
    const customMode = plan.mode === "custom_location";

    $("batchIndex").max = Math.max(1, plan.total_batches);

    if (customMode) {
      $("batchIndex").value = "1";
    }

    const selectedIndex = customMode ? 1 : Number($("batchIndex").value);
    const batch = plan.batches.find(x => x.batch_index === selectedIndex);
    const heading = plan.custom_location || plan.state || "ALL INDIA";

    $("planResult").classList.remove("hidden");
    $("planResult").innerHTML =
      `<strong>${escapeHTML(heading)}</strong><br>` +
      `${plan.total_locations} locations ? ${plan.total_batches} batches` +
      `<br><br><strong>Selected ${customMode ? "location" : "batch"}:</strong> ` +
      `${batch ? batch.locations.map(escapeHTML).join(" ? ") : "Batch number outside available range."}`;

    return plan;
  } catch(error) {
    showToast(error.message);
    return null;
  }
}

$("planButton").addEventListener("click", previewPlan);

$("customLocation").addEventListener("input", () => {
  const customMode = $("customLocation").value.trim().length > 0;

  $("stateSelect").disabled = customMode;
  $("batchSize").disabled = customMode;
  $("batchIndex").disabled = customMode;

  if (customMode) {
    $("batchIndex").value = "1";
  }
});

$("discoveryForm").addEventListener("submit", async event => {
  event.preventDefault();

  const customLocation = $("customLocation").value.trim();

  const payload = {
    state: customLocation ? null : ($("stateSelect").value || null),
    custom_location: customLocation || null,
    batch_size: customLocation ? 1 : Number($("batchSize").value),
    batch_index: customLocation ? 1 : Number($("batchIndex").value),
    delay: Number($("delay").value),
    force: $("forceRun").checked
  };

  try {
    const result = await api("/discovery/run", {
      method: "POST",
      body: JSON.stringify(payload)
    });

    currentJobId = result.job_id;
    $("jobPlaceholder").classList.add("hidden");
    $("jobDetails").classList.remove("hidden");
    $("jobId").textContent = result.job_id;
    $("jobStatus").textContent = result.status;
    $("jobState").textContent = result.state;
    $("jobProgress").textContent = `${result.total_locations} locations queued`;
    $("jobError").textContent = "None";

    showToast("Discovery job accepted by backend.");
    checkJob();
  } catch(error) {
    showToast(error.message);
  }
});

async function checkJob() {
  if(!currentJobId)return;
  try {
    const job=await api(`/discovery/jobs/${encodeURIComponent(currentJobId)}`);
    $("jobStatus").textContent=job.status || "Unknown";
    $("jobState").textContent=job.state || "—";
    const progress = job.processed_locations ?? job.completed_locations ?? job.progress ?? "—";
    $("jobProgress").textContent=typeof progress==="number"?`${progress} processed` : String(progress);
    $("jobError").textContent=job.error_message || "None";
    if(["COMPLETED","FAILED"].includes(String(job.status).toUpperCase())) {
      showToast(`Discovery job ${String(job.status).toLowerCase()}.`);
      loadDashboard();
    }
  } catch(error) { showToast(error.message); }
}
$("checkJob").addEventListener("click",checkJob);

loadDashboard();
loadStates();



// WhatsApp campaign interface
let activeWhatsAppCampaignId = null;
let waSelectedLeadIds = new Set();
let waContacts = [];
let waCampaigns = [];
let waProviderReady = false;
let waConsentContacts = [];

function updateWhatsAppButtons() {
  const campaign = waCampaigns.find(x => Number(x.id) === Number(activeWhatsAppCampaignId));
  const isDraft = campaign && campaign.status === "DRAFT";
  const isQueued = campaign && campaign.status === "QUEUED";

  $("waSelectedCount").textContent = `${waSelectedLeadIds.size} selected`;
  $("waQueueButton").disabled = !(isDraft && waSelectedLeadIds.size > 0);
  $("waSendButton").disabled = !(isQueued && waProviderReady);
  $("waSelectAll").disabled = !(isDraft && waContacts.length > 0);
}

function renderWhatsAppContacts() {
  const container = $("waContactsList");

  if (!waContacts.length) {
    container.innerHTML = '<p class="empty-state">No contacts have documented WhatsApp marketing opt-in yet.</p>';
    updateWhatsAppButtons();
    return;
  }

  container.innerHTML = waContacts.map(contact => `
    <label class="wa-contact">
      <input type="checkbox" data-wa-lead="${Number(contact.id)}"
        ${waSelectedLeadIds.has(Number(contact.id)) ? "checked" : ""}>
      <span>
        <strong>${escapeHTML(contact.business_name || "Unnamed business")}</strong>
        <small>${escapeHTML(contact.city || "?")} ? ${escapeHTML(contact.category || "?")}</small>
        <small>${escapeHTML(contact.phone || "")}</small>
        <small>Consent: ${escapeHTML(contact.consent_source || "Recorded")}</small>
      </span>
    </label>
  `).join("");

  updateWhatsAppButtons();
}

function renderWhatsAppHistory() {
  const container = $("waCampaignHistory");

  if (!waCampaigns.length) {
    container.innerHTML = '<p class="empty-state">No campaigns created yet.</p>';
    return;
  }

  container.innerHTML = waCampaigns.map(campaign => `
    <div class="wa-campaign-row">
      <img
        class="wa-history-thumb"
        src="/whatsapp/campaigns/${Number(campaign.id)}/image"
        alt="${escapeHTML(campaign.campaign_name || "Campaign image")}"
        loading="lazy"
        onerror="this.style.display='none'"
      >
      <div>
        <strong>${escapeHTML(campaign.campaign_name || "Untitled campaign")}</strong>
        <small>ID: ${Number(campaign.id)} | ${escapeHTML(campaign.created_at ? new Date(campaign.created_at).toLocaleString("en-IN", {day:"2-digit", month:"short", year:"numeric", hour:"2-digit", minute:"2-digit"}) : "Date unavailable")}</small>
        <small>Status: ${escapeHTML(campaign.status || "Unknown")} | Recipients: ${Number(campaign.total_recipients || 0)}</small>
      </div>
      <button type="button" class="secondary-button" data-wa-campaign="${Number(campaign.id)}">
        ${Number(campaign.id) === Number(activeWhatsAppCampaignId) ? "Selected" : "View"}
      </button>
    </div>
  `).join("");
}


function renderConsentManagement() {
  const container = $("waConsentList");
  if (!container) return;

  const search = String($("waConsentSearch").value || "").trim().toLowerCase();
  const filter = $("waConsentFilter").value || "ALL";

  const filtered = waConsentContacts.filter(contact => {
    const status = String(contact.consent_status || "NOT_RECORDED");
    const searchable = [
      contact.business_name, contact.city, contact.phone, contact.category
    ].join(" ").toLowerCase();

    return (filter === "ALL" || status === filter) && searchable.includes(search);
  });

  $("waConsentTotal").textContent =
    `${waConsentContacts.length.toLocaleString()} contacts`;

  if (!filtered.length) {
    container.innerHTML = '<p class="empty-state">No matching contacts found.</p>';
    return;
  }

  container.innerHTML = filtered.map(contact => {
    const id = Number(contact.id);
    const status = String(contact.consent_status || "NOT_RECORDED");
    const statusLabel = status.replaceAll("_", " ");

    return `
      <article class="wa-consent-card" data-consent-card="${id}">
        <div class="wa-consent-heading">
          <div>
            <strong>${escapeHTML(contact.business_name || "Unnamed business")}</strong>
            <small>${escapeHTML(contact.city || "City unavailable")} ? ${escapeHTML(contact.category || "Category unavailable")}</small>
            <small>${escapeHTML(contact.phone || "")}</small>
          </div>
          <span class="wa-consent-status">${escapeHTML(statusLabel)}</span>
        </div>

        <div class="wa-consent-fields">
          <input type="text" data-consent-source
            maxlength="150" placeholder="Consent source (e.g. WhatsApp form)"
            value="${escapeHTML(contact.consent_source || "")}">
          <textarea data-consent-evidence rows="2" maxlength="1000"
            placeholder="Evidence/reference (e.g. form submission ID or dated record)">${escapeHTML(contact.consent_evidence || "")}</textarea>
        </div>

        <label class="wa-consent-confirm">
          <input type="checkbox" data-consent-confirm>
          I confirm explicit WhatsApp marketing opt-in is documented for this contact.
        </label>

        <div class="button-row wa-consent-actions">
          <button type="button" class="primary-button"
            data-consent-action="OPTED_IN" data-consent-id="${id}">
            Record opt-in
          </button>
          <button type="button" class="secondary-button"
            data-consent-action="OPTED_OUT" data-consent-id="${id}">
            Record opt-out
          </button>
        </div>
      </article>
    `;
  }).join("");
}

async function loadConsentManagement() {
  try {
    const result = await api("/whatsapp/consent-contacts?limit=500&offset=0");
    waConsentContacts = result.items || [];
    renderConsentManagement();
  } catch (error) {
    $("waConsentList").innerHTML =
      `<p class="empty-state">Could not load consent records: ${escapeHTML(error.message)}</p>`;
  }
}

async function selectWhatsAppCampaign(campaignId) {
  activeWhatsAppCampaignId = Number(campaignId);
  const campaign = waCampaigns.find(x => Number(x.id) === activeWhatsAppCampaignId);

  if (!campaign) return;

  $("waActiveCampaign").innerHTML = `
    <div class="wa-active-preview">
      <img
        src="/whatsapp/campaigns/${Number(campaign.id)}/image"
        alt="${escapeHTML(campaign.campaign_name || "Campaign image")}"
        onerror="this.style.display='none'"
      >
    </div>
    <div class="wa-active-details">
      <strong>${escapeHTML(campaign.campaign_name || "Untitled campaign")}</strong>
      <p>Status: ${escapeHTML(campaign.status || "?")}</p>
      <p>Recipients: ${Number(campaign.total_recipients || 0)}</p>
      <p>Mode: ${escapeHTML(campaign.mode || "mock")}</p>
      <p>Created: ${escapeHTML(campaign.created_at ? new Date(campaign.created_at).toLocaleString("en-IN", {day:"2-digit", month:"short", year:"numeric", hour:"2-digit", minute:"2-digit"}) : "Date unavailable")}</p>
    </div>
    <div id="waMessageStatuses"><p class="muted">Loading recipient statuses...</p></div>
  `;

  renderWhatsAppHistory();
  updateWhatsAppButtons();

  try {
    const result = await api(`/whatsapp/campaigns/${activeWhatsAppCampaignId}/messages`);
    const target = $("waMessageStatuses");
    if (!target) return;

    const messages = result.items || [];
    target.innerHTML = messages.length
      ? `<p><strong>Recipient statuses</strong></p>` + messages.map(item => `
          <div class="wa-status">
            ${escapeHTML(item.business_name || item.phone || "Recipient")}
            <span>${escapeHTML(item.status || "?")}</span>
          </div>
        `).join("")
      : '<p class="muted">No recipients queued for this campaign.</p>';
  } catch (error) {
    const target = $("waMessageStatuses");
    if (target) target.textContent = error.message;
  }
}

async function loadWhatsApp() {
  try {
    const [status, contacts, campaigns, consentRecords] = await Promise.all([
      api("/whatsapp/status"),
      api("/whatsapp/contacts?limit=500&offset=0"),
      api("/whatsapp/campaigns"),
      api("/whatsapp/consent-contacts?limit=500&offset=0")
    ]);

    const provider = status.provider || {};
    waProviderReady = Boolean(provider.ready);
    waContacts = contacts.items || [];
    waCampaigns = campaigns.items || [];
    waConsentContacts = consentRecords.items || [];

    $("waEligibleCount").textContent = Number(status.eligible_contacts || contacts.total || 0).toLocaleString();
    $("waCampaignCount").textContent = waCampaigns.length.toLocaleString();
    $("waMode").textContent = String(provider.mode || "unknown").toUpperCase();
    $("waProviderStatus").textContent = provider.message || "Provider status unavailable";

    renderWhatsAppContacts();
    renderConsentManagement();

    if (activeWhatsAppCampaignId && !waCampaigns.some(x => Number(x.id) === Number(activeWhatsAppCampaignId))) {
      activeWhatsAppCampaignId = null;
    }

    if (!activeWhatsAppCampaignId && waCampaigns.length) {
      activeWhatsAppCampaignId = Number(waCampaigns[0].id);
    }

    renderWhatsAppHistory();

    if (activeWhatsAppCampaignId) {
      await selectWhatsAppCampaign(activeWhatsAppCampaignId);
    } else {
      $("waActiveCampaign").innerHTML = '<p class="empty-state">Create a campaign draft to get started.</p>';
      updateWhatsAppButtons();
    }
  } catch (error) {
    $("waProviderStatus").textContent = "Could not load WhatsApp data";
    showToast(error.message);
  }
}

let waPreviewObjectUrl = null;
$("waCampaignImage").addEventListener("change", event => {
  const file = event.target.files[0];
  if (waPreviewObjectUrl) URL.revokeObjectURL(waPreviewObjectUrl);
  waPreviewObjectUrl = null;
  if (!file) {
    $("waImagePreview").classList.add("hidden");
    return;
  }
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 5 * 1024 * 1024) {
    $("waImagePreview").classList.add("hidden");
    showToast("Choose a JPEG, PNG or WEBP image up to 5 MB.");
    event.target.value = "";
    return;
  }
  waPreviewObjectUrl = URL.createObjectURL(file);
  $("waPreviewImg").src = waPreviewObjectUrl;
  $("waPreviewName").textContent = `${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
  $("waImagePreview").classList.remove("hidden");
});
$("waCampaignForm").addEventListener("submit", async event => {
  event.preventDefault();

  const file = $("waCampaignImage").files[0];
  const name = $("waCampaignName").value.trim();

  if (!file || !name) {
    showToast("Enter a campaign name and select an image.");
    return;
  }

  if (file.size > 5 * 1024 * 1024) {
    showToast("Image must be 5 MB or smaller.");
    return;
  }

  const formData = new FormData();
  formData.append("campaign_name", name);
  formData.append("image", file);

  $("waCreateButton").disabled = true;

  try {
    const result = await api("/whatsapp/campaigns", {
      method: "POST",
      body: formData
    });

    $("waCreateResult").classList.remove("hidden");
    $("waCreateResult").textContent = `${result.message} Campaign ID: ${result.campaign_id}`;
    activeWhatsAppCampaignId = Number(result.campaign_id);
    waSelectedLeadIds.clear();
    $("waCampaignForm").reset();
    await loadWhatsApp();
    showToast("Campaign draft created.");
  } catch (error) {
    showToast(error.message);
  } finally {
    $("waCreateButton").disabled = false;
  }
});

$("waContactsList").addEventListener("change", event => {
  const checkbox = event.target.closest("[data-wa-lead]");
  if (!checkbox) return;

  const leadId = Number(checkbox.dataset.waLead);
  if (checkbox.checked) waSelectedLeadIds.add(leadId);
  else waSelectedLeadIds.delete(leadId);

  updateWhatsAppButtons();
});

$("waSelectAll").addEventListener("click", () => {
  const allSelected = waContacts.length > 0 && waContacts.every(x => waSelectedLeadIds.has(Number(x.id)));

  if (allSelected) waSelectedLeadIds.clear();
  else waContacts.forEach(x => waSelectedLeadIds.add(Number(x.id)));

  renderWhatsAppContacts();
});

$("waQueueButton").addEventListener("click", async () => {
  if (!activeWhatsAppCampaignId || !waSelectedLeadIds.size) return;

  $("waQueueButton").disabled = true;

  try {
    const result = await api(`/whatsapp/campaigns/${activeWhatsAppCampaignId}/queue`, {
      method: "POST",
      body: JSON.stringify({lead_ids: Array.from(waSelectedLeadIds)})
    });

    $("waSendResult").classList.remove("hidden");
    $("waSendResult").textContent = result.message;
    waSelectedLeadIds.clear();
    await loadWhatsApp();
    showToast(`${result.queued_recipients} recipients queued.`);
  } catch (error) {
    showToast(error.message);
    updateWhatsAppButtons();
  }
});

$("waSendButton").addEventListener("click", async () => {
  if (!activeWhatsAppCampaignId) return;

  const campaign = waCampaigns.find(x => Number(x.id) === Number(activeWhatsAppCampaignId));
  if (!campaign || campaign.status !== "QUEUED") return;

  const isMock = String(campaign.mode || "").toLowerCase() === "mock";
  const confirmation = isMock
    ? "Mock mode is active. No real WhatsApp messages will be sent. Run the simulated campaign?"
    : "Send this campaign through the WhatsApp Business API to currently opted-in recipients?";

  if (!window.confirm(confirmation)) return;

  $("waSendButton").disabled = true;

  try {
    const result = await api(`/whatsapp/campaigns/${activeWhatsAppCampaignId}/send`, {
      method: "POST"
    });

    $("waSendResult").classList.remove("hidden");
    $("waSendResult").textContent = result.message;
    await loadWhatsApp();
    showToast(result.message || "Campaign processing completed.");
  } catch (error) {
    showToast(error.message);
    updateWhatsAppButtons();
  }
});

$("waCampaignHistory").addEventListener("click", event => {
  const button = event.target.closest("[data-wa-campaign]");
  if (!button) return;
  selectWhatsAppCampaign(Number(button.dataset.waCampaign));
});

$("refreshWhatsApp").addEventListener("click", loadWhatsApp);

$("waConsentSearch").addEventListener("input", renderConsentManagement);
$("waConsentFilter").addEventListener("change", renderConsentManagement);

$("waConsentList").addEventListener("click", async event => {
  const button = event.target.closest("[data-consent-action]");
  if (!button) return;

  const leadId = Number(button.dataset.consentId);
  const action = button.dataset.consentAction;
  const card = button.closest("[data-consent-card]");
  if (!card || !leadId) return;

  const source = card.querySelector("[data-consent-source]").value.trim();
  const evidence = card.querySelector("[data-consent-evidence]").value.trim();
  const confirmed = card.querySelector("[data-consent-confirm]").checked;

  if (source.length < 3) {
    showToast("Enter a consent source (at least 3 characters).");
    return;
  }

  if (action === "OPTED_IN" && !evidence) {
    showToast("Evidence/reference is required before recording opt-in.");
    return;
  }

  if (action === "OPTED_IN" && !confirmed) {
    showToast("Confirm documented marketing consent before opting in.");
    return;
  }

  const promptMessage = action === "OPTED_IN"
    ? "Confirm that this contact has explicitly agreed to receive WhatsApp marketing messages?"
    : "Record this contact as opted out of WhatsApp marketing messages?";

  if (!window.confirm(promptMessage)) return;

  button.disabled = true;

  try {
    const result = await api(`/whatsapp/consent/${leadId}`, {
      method: "POST",
      body: JSON.stringify({
        consent_status: action,
        consent_source: source,
        consent_evidence: evidence || null,
        consent_confirmed: action === "OPTED_IN" && confirmed
      })
    });

    showToast(result.message || "Consent record updated.");
    await loadWhatsApp();
  } catch (error) {
    showToast(error.message);
    button.disabled = false;
  }
});


