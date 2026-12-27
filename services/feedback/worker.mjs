import { DurableObject } from "cloudflare:workers";
import worker from "./worker-core.mjs";
import { InboxStore } from "./inbox.mjs";

export class FeedbackInbox extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    // Schema setup is synchronous and occurs each time the object is instantiated.
    this.inbox = new InboxStore(ctx.storage);
  }
  admit(...args) { return this.inbox.admit(...args); }
  list(before) { return this.inbox.list(before); }
  prune(time) { this.inbox.prune(time); }
}
export default worker;
