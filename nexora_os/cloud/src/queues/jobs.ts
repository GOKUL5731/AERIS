import type { Env } from "../types";

export async function handleQueue(batch: MessageBatch, _env: Env): Promise<void> {
  for (const message of batch.messages) {
    message.ack();
  }
}

