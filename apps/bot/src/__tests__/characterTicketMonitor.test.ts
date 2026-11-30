import { EventEmitter } from 'node:events';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ChannelType } from 'discord.js';
import {
  resetWelcomedTicketChannelsForTests,
  startCharacterTicketMonitor,
} from '../services/characterTicketMonitor';

vi.mock('../logger', () => ({
  logEvent: vi.fn(),
  errorToMessage: (err: unknown) => String(err),
}));
vi.mock('../liveConfig', () => ({
  liveConfig: { ccTicketMonitorEnabled: true, ccTicketCategoryIds: new Set(['tickets']) },
}));

function ticket(id: string, send: ReturnType<typeof vi.fn>, parentId = 'tickets') {
  return {
    id, name: `ticket-${id}`, type: ChannelType.GuildText,
    guild: { id: 'g' }, parent: { id: parentId, name: 'Awaiting Resolution' }, send,
  };
}

const flush = () => new Promise((r) => setImmediate(r));

describe('character ticket monitor', () => {
  afterEach(() => {
    resetWelcomedTicketChannelsForTests();
    vi.clearAllMocks();
  });

  it('welcomes a new ticket once even if channelCreate arrives twice', async () => {
    const client = new EventEmitter();
    startCharacterTicketMonitor(client as never, { webBaseUrl: 'https://x.test' });
    const send = vi.fn(async () => {});
    const ch = ticket('1', send);
    client.emit('channelCreate', ch);
    client.emit('channelCreate', ch);
    await flush();
    expect(send).toHaveBeenCalledTimes(1);
  });

  it('does not retry after a failed send (the message may exist)', async () => {
    const client = new EventEmitter();
    startCharacterTicketMonitor(client as never, { webBaseUrl: 'https://x.test' });
    const send = vi.fn().mockRejectedValueOnce(new Error('Missing Access')).mockResolvedValue(undefined);
    const ch = ticket('2', send);
    client.emit('channelCreate', ch);
    await flush();
    client.emit('channelCreate', ch);
    await flush();
    expect(send).toHaveBeenCalledTimes(1);
  });

  it('sends with an enforced per-channel nonce', async () => {
    const client = new EventEmitter();
    startCharacterTicketMonitor(client as never, { webBaseUrl: 'https://x.test' });
    const send = vi.fn(async () => {});
    client.emit('channelCreate', ticket('1234567890123456789', send));
    await flush();
    expect(send).toHaveBeenCalledWith(expect.objectContaining({ nonce: 'w1234567890123456789', enforceNonce: true }));
  });

  it('ignores channels outside the ticket category', async () => {
    const client = new EventEmitter();
    startCharacterTicketMonitor(client as never, { webBaseUrl: 'https://x.test' });
    const send = vi.fn(async () => {});
    client.emit('channelCreate', ticket('3', send, 'elsewhere'));
    await flush();
    expect(send).not.toHaveBeenCalled();
  });
});
