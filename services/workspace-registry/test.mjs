import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createHash, randomBytes } from "node:crypto";
import { DatabaseSync } from "node:sqlite";
import worker from "./worker.mjs";

test("private reads, immutable history and generation-checked rollback", async () => {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("./schema.sql", import.meta.url), "utf8"));
  const env = { DB: { prepare: sql => ({ bind: (...args) => ({ first: () => db.prepare(sql).get(...args) }) }) } };
  const token = randomBytes(32).toString("hex");
  const digest = value => createHash("sha256").update(value).digest("hex");
  db.prepare("INSERT INTO readers VALUES (?,?,?)").run(digest(token),"example","client");
  const request = (path, auth = token) => worker.fetch(new Request("https://example.test/v1/" + path,
    {headers: auth ? { Authorization: "Bearer " + auth } : {}}), env);
  for (const path of ["me", "example/current", "example/releases/" + "0".repeat(64) + "/0"]) {
    assert.equal((await request(path, "")).status, 401);
    assert.equal((await request(path, "0".repeat(64))).status, 401);
  }
  assert.equal((await request("wrong/current")).status, 403);
  assert.deepEqual(await (await request("me")).json(), {workspace: "example"});
  const create = text => {
    const bytes = Buffer.from(text), pin = digest(bytes);
    db.prepare("INSERT INTO chunks VALUES (?,?,0,?)").run("example", pin, bytes);
    assert.throws(() => db.prepare("INSERT INTO releases VALUES (?,?,2,?)").run("example",pin,bytes.length));
    db.prepare("INSERT INTO releases VALUES (?,?,1,?)").run("example",pin,bytes.length);
    return pin;
  };
  const first = create("first"), second = create("next");
  const publish = (gen, pin) => db.prepare("INSERT INTO promotions VALUES (?,?,?)").run("example",gen,pin);
  assert.equal((await request("example/releases/" + first)).status,404);
  publish(1,first);
  publish(2,second);
  assert.throws(() => publish(2,first));
  publish(3,first);
  assert.deepEqual(await (await request("example/current")).json(), {generation:3,digest:first});
  assert.equal(await (await request("example/releases/" + second + "/0")).text(),"next");
  assert.equal((await request("wrong/releases/" + second + "/0")).status,403);
  assert.throws(() => db.exec("UPDATE chunks SET part=1"));
  db.exec("DELETE FROM readers");
  assert.equal((await request("me")).status,401);
});

// The 0.13 release-only database/Worker has no account directory API. This
// reproduces the 0.14 client migration boundary without deploying anything.
test("legacy release-only registry preserves history but refuses account-directory routes", async () => {
  const db = new DatabaseSync(":memory:");
  db.exec(readFileSync(new URL("./schema.sql", import.meta.url), "utf8"));
  const env = { DB: { prepare: sql => ({ bind: (...args) => ({ first: () => db.prepare(sql).get(...args) }) }) } };
  const token = "1".repeat(64);
  const hash = value => createHash("sha256").update(value).digest("hex");
  db.prepare("INSERT INTO readers VALUES (?,?,?)").run(hash(token),"historical","client");
  const bytes = Buffer.from("retained catalog fixture"), pin=hash(bytes);
  db.prepare("INSERT INTO chunks VALUES (?,?,0,?)").run("historical",pin,bytes);
  db.prepare("INSERT INTO releases VALUES (?,?,1,?)").run("historical",pin,bytes.length);
  db.prepare("INSERT INTO promotions VALUES (?,?,?)").run("historical",1,pin);
  const request = (route, method="GET") => worker.fetch(new Request("https://example.test/v1/"+route,{method,headers:{Authorization:"Bearer "+token}}),env);
  assert.equal((await request("me")).status,200);
  assert.equal(await (await request("historical/releases/"+pin+"/0")).text(),bytes.toString());
  assert.equal((await request("historical/directory/"+pin)).status,404);
  assert.equal((await request("historical/subscriptions/00000000-0000-0000-0000-000000000001","PUT")).status,405);
  assert.deepEqual(await (await request("historical/current")).json(),{generation:1,digest:pin});
  for (const table of ["readers","releases","promotions","chunks"])
    assert.equal(db.prepare("SELECT COUNT(*) AS n FROM "+table).get().n,1);
  db.close();
});
