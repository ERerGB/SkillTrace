import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash } from "node:crypto";
import { DatabaseSync } from "node:sqlite";
import worker, { DESTINATION, canonical, validReport } from "./worker-core.mjs";
import { InboxStore } from "./inbox.mjs";

const fixtureWire = readFileSync(new URL("./fixture.json", import.meta.url), "utf8");
const fixture = JSON.parse(fixtureWire);
const digest = text => createHash("sha256").update(text).digest("hex");
const seal = report => ({ destination: DESTINATION, report,
  report_id: digest(canonical({ destination: DESTINATION, report })) });
function setup() {
  const db = new DatabaseSync(":memory:");
  const storage = {
    sql: { exec(statement, ...params) {
      const query = db.prepare(statement);
      const rows = query.columns().length ? query.all(...params) : (query.run(...params), []);
      return { toArray: () => rows };
    }},
    transactionSync(callback) {
      db.exec("BEGIN IMMEDIATE");
      try {
        const result = callback();
        db.exec("COMMIT");
        return result;
      } catch (error) { db.exec("ROLLBACK"); throw error; }
    },
  };
  const inbox = new InboxStore(storage);
  const env = { FEEDBACK_ENABLED: "1", FEEDBACK_RATE_KEY: "1".repeat(64),
    FEEDBACK_ADMIN_KEY: "2".repeat(64), INBOX: {
      getByName(name) { assert.equal(name, "feedback-inbox-v1"); return inbox; },
    },
  };
  const rows = table => db.prepare("SELECT * FROM " + table).all();
  function post(body, { source = "192.0.2.3", headers = {}, url = DESTINATION, override = {} } = {}) {
    return worker.fetch(new Request(url, {
      method:"POST", body:typeof body === "string" ? body : canonical(body),
      headers:{ "Content-Type":"application/json", ...(source ? {"CF-Connecting-IP":source}:{}), ...headers },
    }), { ...env, ...override });
  }
  function admin(token, query = "", override = {}) {
    return worker.fetch(new Request("https://feedback.skilltrace.workers.dev/v1/admin/reports"+query, {
      headers: token ? {Authorization:"Bearer "+token}: {},
    }),{...env,...override});
  }
  return { db, storage, inbox, env, rows, post, admin };
}

test("Python-produced wire parity, review ID and receipt idempotency", async () => {
  const { db, rows, post, admin, env } = setup();
  assert.equal(await validReport(fixture, fixtureWire), true);
  const first = await post(fixtureWire);
  assert.equal(first.status,201);
  const a = await first.json();
  assert.equal(a.report_id,fixture.report_id);
  assert.equal(a.status,"accepted");
  const again = await post(fixtureWire);
  assert.equal(again.status,200);
  assert.deepEqual(await again.json(),{...a,status:"already_received"});
  assert.equal(rows("reports").length,1);
  assert.equal(rows("daily_limits").length,2);
  assert.ok(rows("daily_limits").every(row=>row.used===1));
  const saved = rows("reports")[0];
  assert.deepEqual(JSON.parse(saved.report_json),fixture.report);
  assert.ok(!JSON.stringify(rows("reports")).includes("192.0.2.3"));
  assert.ok(!JSON.stringify(rows("daily_limits")).includes("192.0.2.3"));
  assert.equal((await admin(null)).status,401);
  assert.equal((await admin("3".repeat(64))).status,401);
  assert.equal((await admin(env.FEEDBACK_RATE_KEY)).status,401);
  const aRead = await admin(env.FEEDBACK_ADMIN_KEY);
  assert.equal(aRead.status,200);
  assert.equal(aRead.headers.get("Cache-Control"),"no-store");
  const listed = await aRead.json();
  assert.deepEqual(listed.reports,[{report_id:a.report_id,received_at:a.received_at, report:fixture.report}]);
  assert.equal(listed.next_cursor,null);
  // Turning admissions off preserves admin inspection and prior state.
  assert.equal((await post(fixture,{override:{FEEDBACK_ENABLED:"0"}})).status,503);
  assert.equal((await admin(env.FEEDBACK_ADMIN_KEY,"",{FEEDBACK_ENABLED:"0"})).status,200);
  db.close();
});

test("reject malformed, unreviewed, oversized, unsafe and alternate destinations before storage", async () => {
  const { db, rows, post, env } = setup();
  const bad = [
    "{}",
    fixtureWire+" ",
    fixtureWire.replace('"code":"unsupported_platform"','"code":"other","code":"unsupported_platform"'),
    canonical({...fixture,destination:"https://attacker.invalid"}),
    canonical({...fixture,report_id:"0".repeat(64)}),
    canonical(seal({...fixture.report,extra:"private"})),
    canonical(seal({...fixture.report,domain:"private"})),
    canonical(seal({...fixture.report,previous_version:"0.15.0\n"})),
    canonical(seal({...fixture.report,nonce:"1".repeat(32)+"\n"})),
    canonical(seal({...fixture.report,note:"raw /tmp/private"})),
    canonical(seal({...fixture.report,note:"token=private"})),
    canonical(seal({...fixture.report,note:"secret\u00a0=private"})),
    canonical(seal({...fixture.report,note:"note\ufefftext"})),
    canonical(seal({...fixture.report,note:"person@example.test"})),
    canonical(seal({...fixture.report,note:"a".repeat(32)})),
    canonical(seal({...fixture.report,note:"汉字".repeat(100)})),
  ];
  for (const body of bad) assert.equal((await post(body)).status,400,body.slice(0,100));
  assert.equal((await post("x".repeat(4097))).status,413);
  assert.equal((await post(fixture,{headers:{"Content-Length":"4097"}})).status,413);
  assert.equal((await post(fixture,{source:null})).status,429);
  assert.equal((await post(fixture,{source:"bad.invalid"})).status,429);
  assert.equal((await post(fixture,{headers:{"Authorization":"Bearer private"}})).status,400);
  assert.equal((await post(fixture,{headers:{"Cookie":"private"}})).status,400);
  assert.equal((await post(fixture,{headers:{"Content-Type":"text/plain"}})).status,400);
  assert.equal((await post(fixture,{url:DESTINATION+"?extra=1"})).status,404);
  assert.equal((await post(fixture,{url:"https://attacker.invalid/v1/reports"})).status,404);
  assert.equal((await worker.fetch(new Request(DESTINATION), env)).status,405);
  assert.equal((await post(fixture,{override:{FEEDBACK_ENABLED:"true"}})).status,503);
  assert.equal((await post(fixture,{override:{FEEDBACK_RATE_KEY:"missing"}})).status,503);
  assert.equal((await post(fixture,{override:{FEEDBACK_ADMIN_KEY:undefined}})).status,503);
  assert.equal((await post(fixture,{override:{FEEDBACK_ADMIN_KEY:env.FEEDBACK_RATE_KEY}})).status,503);
  assert.equal((await post(fixture,{override:{FEEDBACK_ADMIN_KEY:"invalid"}})).status,503);
  assert.deepEqual(rows("reports"),[]);
  assert.deepEqual(rows("daily_limits"),[]);
  db.close();
});

test("daily source and global caps, pagination, retention, no raw IP storage", async () => {
  const { db, rows, post, admin, env } = setup();
  let reportIndex=10;
  const next = () => seal({...fixture.report,nonce:(++reportIndex).toString(16).padStart(32,"0")});
  for (let i=0;i<5;i++) assert.equal((await post(next())).status,201);
  assert.equal((await post(next())).status,429);
  // Exactly 100/day across independent sources; a duplicate consumes no further slot.
  let final;
  for (let i=0;i<95;i++) {
    final=next();
    assert.equal((await post(final,{source:"198.51.100."+(i+1)})).status,201);
  }
  assert.equal(rows("reports").length,100);
  assert.equal((await post(next(),{source:"203.0.113.10"})).status,429);
  assert.equal((await post(final,{source:"203.0.113.10"})).status,200);
  assert.equal(rows("reports").length,100);
  const retrieved=new Set();
  let cursor=null;
  do {
    const result=await (await admin(env.FEEDBACK_ADMIN_KEY,cursor?"?before="+cursor:"")).json();
    assert.ok(result.reports.length<=20);
    for (const row of result.reports) {
      assert.ok(!retrieved.has(row.report_id));
      retrieved.add(row.report_id);
      assert.ok(!Object.hasOwn(row,"rate_tag"));
    }
    cursor=result.next_cursor;
  } while (cursor);
  assert.equal(retrieved.size,100);
  assert.equal((await admin(env.FEEDBACK_ADMIN_KEY,"?extra=1")).status,400);
  assert.equal((await (await admin(env.FEEDBACK_ADMIN_KEY,"?before="+"0".repeat(64))).json()).status,"cursor_missing");
  assert.ok(!JSON.stringify(rows("reports")).includes("198.51.100."));
  db.exec("UPDATE reports SET received_at='2000-01-01T00:00:00Z'; UPDATE daily_limits SET day='2000-01-01'");
  await worker.scheduled({scheduledTime:Date.now()}, {...env,FEEDBACK_ENABLED:"0"});
  assert.deepEqual(rows("reports"),[]);
  assert.deepEqual(rows("daily_limits"),[]);
  db.close();
});

test("transaction failure leaves neither dangling report nor consumed quota", async () => {
  const { db, storage, rows, post } = setup();
  const original=storage.sql.exec;
  storage.sql.exec=(sql,...args)=>{
    if (sql.startsWith("INSERT INTO daily_limits")) throw Error("simulated write failure");
    return original(sql,...args);
  };
  assert.equal((await post(fixture)).status,503);
  assert.deepEqual(rows("reports"),[]);
  assert.deepEqual(rows("daily_limits"),[]);
  storage.sql.exec=original;
  assert.equal((await post(fixture)).status,201);
  db.close();
});
