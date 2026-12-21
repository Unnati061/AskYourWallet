import {test} from 'node:test';
import assert from 'node:assert/strict';
import {retryStartup, shouldInvalidateSession, ServerUnavailableError} from '../src/lib/startup.ts';

function clock() {
  let time = 0; const delays = [];
  return {delays, now: () => time, sleep: async ms => {delays.push(ms); time += ms;}};
}
const failed = (status, extra = {}) => ({response: {status, ...extra}});

test('successful request runs once without waiting', async () => {
  const c = clock(); let calls = 0;
  assert.equal(await retryStartup(async () => {calls++; return 'session';}, c), 'session');
  assert.equal(calls, 1); assert.deepEqual(c.delays, []);
});

test('cold-start network failure, 429 and 503 recover without throwing login away', async () => {
  const c = clock(); let waits = 0; const errors = [{code: 'ERR_NETWORK'}, failed(429), failed(503)];
  const value = await retryStartup(async () => {if (errors.length) throw errors.shift(); return 'signed-in';}, {...c, onWait: () => waits++});
  assert.equal(value, 'signed-in'); assert.equal(waits, 3); assert.deepEqual(c.delays, [2000,4000,6000]);
});

for (const status of [400,401,403,404,409,422,500]) {
  test(`HTTP ${status} is not retried`, async () => {
    const c = clock(); const error = failed(status); let calls = 0;
    await assert.rejects(retryStartup(async () => {calls++; throw error;}, c), value => value === error);
    assert.equal(calls,1); assert.deepEqual(c.delays,[]);
  });
}

test('cancelled requests are not retried', async () => {
  const c = clock(); const error = {code: 'ERR_CANCELED'};
  await assert.rejects(retryStartup(async () => {throw error;}, c), value => value === error);
  assert.deepEqual(c.delays,[]);
});

test('Retry-After seconds are respected', async () => {
  const c = clock(); let calls = 0;
  await retryStartup(async () => {if (!calls++) throw failed(429,{headers:{'retry-after':'9'}}); return true;}, c);
  assert.deepEqual(c.delays,[9000]);
});

test('Retry-After date beyond the budget fails without retrying early', async () => {
  const c = clock();
  await assert.rejects(retryStartup(async () => {throw failed(429,{headers:{'retry-after':new Date(120000).toUTCString()}});}, c), ServerUnavailableError);
  assert.deepEqual(c.delays,[]);
});

test('retries have a finite deadline and expose a recoverable error', async () => {
  const c = clock(); let calls = 0;
  await assert.rejects(retryStartup(async remaining => {assert.ok(remaining > 0);calls++;throw failed(503);}, {...c,budgetMs:6000}), ServerUnavailableError);
  assert.equal(calls,2); assert.deepEqual(c.delays,[2000]);
});

const sessionFailure = (status, token = 'saved', url = '/auth/me') => ({response:{status},config:{url,headers:{Authorization:`Bearer ${token}`}}});
test('only a 401 rejecting the currently stored token invalidates the session', () => {
  assert.equal(shouldInvalidateSession(sessionFailure(401), 'saved'),true);
  for (const status of [429,500,502,503,504]) assert.equal(shouldInvalidateSession(sessionFailure(status),'saved'),false);
  assert.equal(shouldInvalidateSession({code:'ERR_NETWORK'},'saved'),false);
  assert.equal(shouldInvalidateSession(sessionFailure(401,'old'),'new'),false);
  assert.equal(shouldInvalidateSession(failed(401),'saved'),false);
  assert.equal(shouldInvalidateSession(sessionFailure(401),null),false);
});

test('wrong login passwords and provider credentials cannot erase an existing valid session', () => {
  for (const url of ['/auth/login','/auth/signup','/auth/google','/auth/google/challenge']) {
    assert.equal(shouldInvalidateSession(sessionFailure(401,'saved',url),'saved'),false);
  }
});
