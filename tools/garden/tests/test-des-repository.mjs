import assert from 'node:assert/strict';
import {test} from 'node:test';
import {DES_API, DES_ID, DES_LOCATOR, isDesActions, isDesRepository,
        requireRepository} from '../des-repository.mjs';

const repo = {id: DES_ID, full_name: DES_LOCATOR, private: false};

test('identità della repo pubblica', async () => {
  assert.ok(isDesRepository(repo));
  assert.equal(isDesRepository({...repo, id: DES_ID + 1}), false);
  assert.equal(isDesRepository({...repo, full_name: 'other/Digital-EcoSystem'}), false);
  assert.equal(isDesRepository({full_name: DES_LOCATOR}), false);
  assert.ok(isDesActions({GITHUB_REPOSITORY: DES_LOCATOR, GITHUB_REPOSITORY_ID: String(DES_ID)}));
  assert.equal(isDesActions({GITHUB_REPOSITORY: DES_LOCATOR, GITHUB_REPOSITORY_ID: '999'}), false);
  assert.deepEqual(await requireRepository(async (url, options) => {
    assert.equal(url, DES_API);
    assert.deepEqual(options, {method: 'GET', redirect: 'error'});
    return Response.json(repo);
  }), repo);
});

test('la prova rifiuta corpo errato, ambiguo o rediretto', async () => {
  for (const body of [
    {...repo, id: DES_ID + 1}, {...repo, full_name: 'other/Digital-EcoSystem'},
    {...repo, private: true}, [repo], {full_name: DES_LOCATOR},
  ]) {
    await assert.rejects(requireRepository(async () => Response.json(body)), /identity mismatch/);
  }
  for (const redirect of [{redirected: true}, {url: 'https://api.github.com/repositories/1'}]) {
    const reply = {ok: true, status: 200, json: async () => repo, ...redirect};
    await assert.rejects(requireRepository(async () => reply), /response unavailable/);
  }
  await assert.rejects(requireRepository(async () => Response.json(repo), 'BeerBelgio/unknown'), /Unexpected/);
});
