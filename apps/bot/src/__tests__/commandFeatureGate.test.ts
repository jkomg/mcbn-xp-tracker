import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { isCommandFeatureEnabled } from '../services/commandGating';

vi.mock('../config', () => ({ config: { botToken: '', clientId: '' } }));
vi.mock('../logger', () => ({ logEvent: vi.fn(), errorToMessage: String }));

import { loadCommands } from '../registerCommands';

describe('isCommandFeatureEnabled', () => {
  it('is on for a command with no flag', () => {
    expect(isCommandFeatureEnabled({})).toBe(true);
  });

  it('follows the flag, read each time', () => {
    let on = false;
    const command = { enabled: () => on };
    expect(isCommandFeatureEnabled(command)).toBe(false);
    on = true;
    expect(isCommandFeatureEnabled(command)).toBe(true);
  });
});

describe('loadCommands (the registry)', () => {
  let dir: string;
  beforeEach(() => {
    dir = fs.mkdtempSync(path.join(os.tmpdir(), 'cmds-'));
  });
  afterEach(() => {
    fs.rmSync(dir, { recursive: true, force: true });
  });

  function writeCommand(file: string, name: string, enabledBody?: string) {
    const enabled = enabledBody ? `exports.enabled = () => ${enabledBody};\n` : '';
    fs.writeFileSync(
      path.join(dir, file),
      `exports.name = '${name}';\nexports.data = { toJSON: () => ({ name: '${name}' }) };\nexports.execute = async () => {};\n${enabled}`,
    );
  }

  it('leaves out a command whose flag is off and reports it as skipped', () => {
    writeCommand('always.js', 'always');
    writeCommand('gated.js', 'gated', 'false');
    const { loaded, skipped } = loadCommands(dir);
    expect(loaded.map((c) => c.name)).toEqual(['always']);
    expect(skipped).toEqual(['gated']);
  });

  it('includes a gated command once its flag is on', () => {
    writeCommand('gated.js', 'gated', 'true');
    const { loaded, skipped } = loadCommands(dir);
    expect(loaded.map((c) => c.name)).toEqual(['gated']);
    expect(skipped).toEqual([]);
  });

  it('still ignores files that are not commands', () => {
    fs.writeFileSync(path.join(dir, 'helper.js'), 'exports.value = 1;\n');
    fs.writeFileSync(path.join(dir, 'notes.md'), 'x');
    expect(loadCommands(dir)).toEqual({ loaded: [], skipped: [] });
  });
});
