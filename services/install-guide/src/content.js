export const INSTALL_SOURCE =
  "https://github.com/ERerGB/skills-auditor/blob/main/docs/install.md";
export const NOTICE =
  "This optional guide records HTTP request facts and coarse automation hints. It does not record IP addresses, raw user agents, query strings, local paths or GitHub identities. A request does not prove reading or installation. Journey linking begins only after your consent, lasts 24 hours without renewal, and reports are voluntary, unverified self-reports. Missing reports remain unknown.";
export const STAGES = ["install", "demo", "actual_audit", "repair"];
export const SCRIPT = `
const consent = document.querySelector('#consent');
const report = document.querySelector('#report');
const status = document.querySelector('#status');
let pending = null;
function consentId() {
  let entry;
  try { entry = JSON.parse(sessionStorage.getItem('guide_consent_retry')); } catch {}
  if (!entry || entry.expires_at <= Date.now()) {
    entry = {id: crypto.randomUUID(), expires_at: Date.now() + 86400000};
    sessionStorage.setItem('guide_consent_retry', JSON.stringify(entry));
  }
  return entry.id;
}
async function submit(path, payload) {
  const response = await fetch(path, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload)});
  const data = await response.json();
  if (!response.ok) {
    if (response.status === 410) {
      sessionStorage.removeItem('guide_consent_retry');
    }
    throw Error(data.error || 'Service unavailable');
  }
  return data;
}
consent?.addEventListener('submit', async event => {
  event.preventDefault();
  if (!consent.elements.consent.checked) return;
  try {
    const journey = await submit('/api/v1/journeys', {consent: true, first_actual_audit: consent.elements.first_actual_audit.value, request_id: consentId()});
    const confirmed = journey.created_at + '/' + journey.expires_at;
    if (sessionStorage.getItem('guide_confirmed_journey') !== confirmed) {
      pending = null;
      sessionStorage.removeItem('guide_report_retry');
      sessionStorage.setItem('guide_confirmed_journey', confirmed);
    }
    status.textContent = 'Voluntary journey linking enabled for 24 hours. Reports below are never automatic.';
  } catch (error) { status.textContent = error.message; }
});
report?.addEventListener('submit', async event => {
  event.preventDefault();
  const data = {stage: report.elements.stage.value, outcome: report.elements.outcome.value, package_version: report.elements.package_version.value};
  const fingerprint = JSON.stringify(data);
  if (!pending) { try { pending = JSON.parse(sessionStorage.getItem('guide_report_retry')); } catch {} }
  if (!pending || pending.fingerprint !== fingerprint) pending = {fingerprint, report_id: crypto.randomUUID()};
  sessionStorage.setItem('guide_report_retry', JSON.stringify(pending));
  try {
    await submit('/api/v1/reports', {...data, report_id: pending.report_id});
    status.textContent = 'Self-report recorded; not independently verified. You can report another stage or start another attempt.';
  } catch (error) { status.textContent = error.message + ' Retrying the same form preserves its report ID.'; }
});
document.querySelector('#new-attempt')?.addEventListener('click', () => {
  pending = null;
  sessionStorage.removeItem('guide_report_retry');
  status.textContent = 'The next submission will be recorded as a new attempt.';
});
`;
export function resource(revision) {
  return {
    resource_id: "skills-auditor-install-guide",
    content_revision: revision,
    source_url: INSTALL_SOURCE,
    requirements: "Python 3.9+ and pipx",
    installation: [
      "pipx install git+https://github.com/ERerGB/skills-auditor.git",
      "skills-audit --version",
    ],
    next_url: "/next",
    stages: STAGES,
    reporting: {
      automatic: false,
      evidence: "voluntary_self_report",
      consent_endpoint: "/api/v1/journeys",
      report_endpoint: "/api/v1/reports",
      credential_header: "X-Journey-Token",
      consent_request_id:
        "UUID v4, secret body-only retry key; reuse for an identical consent retry",
      lifetime_hours: 24,
      consent_body: {
        consent: true,
        request_id: "new UUID v4; reuse on retry",
        first_actual_audit: "yes | no | unknown",
      },
      report_body: {
        report_id: "new UUID v4; reuse on retry",
        stage: "install | demo | actual_audit | repair",
        outcome: "complete | failed | skipped | not_needed (repair only)",
        package_version: "CLI version, max32 characters",
      },
    },
    measurement_notice: NOTICE,
  };
}
const esc = (s) =>
  String(s).replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
export function html(revision) {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Skills Auditor installation guide</title><style>body{max-width:52rem;margin:3rem auto;padding:0 1.25rem;font:17px/1.65 system-ui;color:#172c2a;background:#fafbf9}h1{line-height:1.2}pre{padding:1rem;background:#eaf0ed;overflow:auto}fieldset{margin:1.5rem 0;padding:1rem;border:1px solid #a4b5ac}label{display:block;margin:.7rem 0}button,select,input{font:inherit}button{padding:.5rem 1rem}aside{font-size:.9rem;border-top:1px solid #a4b5ac;margin-top:2rem}a{color:#14594a}#status{min-height:2rem}</style><script src="/assets/guide.js" defer></script></head><body><h1>Install Skills Auditor</h1><p>Inspect your AI skills, understand the findings, then choose whether to make changes.</p><p>Requires Python 3.9+ and pipx.</p><pre>pipx install git+https://github.com/ERerGB/skills-auditor.git\nskills-audit --version</pre><p>The command follows the upstream default branch. Guide revision: <code>${esc(revision)}</code>.</p><p><a href="/next">Continue to the installation reference (measured request)</a> · <a href="${INSTALL_SOURCE}">Direct GitHub instructions</a> · <a href="/guide.json">JSON guide</a></p><h2>Your audit journey</h2><ol><li><strong>Install:</strong> install the CLI and confirm the version command works.</li><li><strong>Try a demonstration:</strong> follow the <a href="https://github.com/ERerGB/skills-auditor/tree/main/experiments/first-audit#controlled-examples-and-assignment">self-contained demonstration audit</a> in an isolated directory.</li><li><strong>Audit your own skills:</strong> inspect your actual skill directory and interpret the findings using the <a href="https://github.com/ERerGB/skills-auditor/blob/main/docs/examples.md#inspect-one-install-root">audit recipe</a>. Finding a problem still counts as completing the audit.</li><li><strong>Repair if useful:</strong> review a plan, explicitly approve only your chosen changes, apply that plan and verify the receipt. <a href="https://github.com/ERerGB/skills-auditor/blob/main/docs/getting-started.md#quickstart">Read the reviewed-plan workflow</a>. No repair needed is a valid result.</li></ol><p>You may skip stages. Nothing here runs a command or sends an audit result automatically.</p><h2>Optional feedback</h2><form id="consent"><fieldset><legend>Link only this guide journey for 24 hours</legend><label><input type="checkbox" name="consent" required> I agree to associate my later requests and voluntary reports within this guide for 24 hours.</label><label>Have you not yet completed a real audit and intend to try your first?<select name="first_actual_audit"><option value="unknown">Prefer not to say / unsure</option><option value="yes">Yes</option><option value="no">No</option></select></label><button>Enable voluntary journey linking</button></fieldset></form><form id="report"><fieldset><legend>Report a stage after you have tried it</legend><label>Stage<select name="stage"><option value="install">Installation and version check</option><option value="demo">Demonstration audit</option><option value="actual_audit">Audit of my own skills and interpretation</option><option value="repair">Reviewed repair and verification</option></select></label><label>Result<select name="outcome"><option value="complete">Completed</option><option value="failed">Could not complete</option><option value="skipped">Skipped</option><option value="not_needed">No repair needed (repair stage only)</option></select></label><label>CLI version<input name="package_version" maxlength="32" pattern="[A-Za-z0-9.+_-]{1,32}" required placeholder="e.g. 0.10.2"></label><button>Send this self-report</button> <button type="button" id="new-attempt">Start another attempt</button></fieldset></form><p id="status" role="status"></p><noscript>Feedback forms require JavaScript. The guide works without it; the JSON guide describes the explicit reporting API.</noscript><aside><h2>Measurement notice</h2><p>${NOTICE}</p><p>Raw observations are retained for 30 full UTC days; aggregated counts for 13 months. Expired credentials are removed within 24 hours. Browser cookies are Secure, HttpOnly, SameSite=Strict and never renewed by browsing.</p></aside></body></html>`;
}
