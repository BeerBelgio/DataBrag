// Identità e trasporto della repo DES PUBBLICA. Indipendente dai nomi di prova
// persistiti. Portato dal Garden privato il 22/12/2026.
export const DES_LOGICAL = 'BeerBelgio/Digital-EcoSystem';
export const DES_LOCATOR = 'BeerBelgio/Digital-EcoSystem';
export const DES_ID = 1478953693;
export const DES_API = 'https://api.github.com/repos/' + DES_LOCATOR;
export const SOURCE_IDS = Object.freeze({
  [DES_LOCATOR]: DES_ID,
  'BeerBelgio/index-html': 1383674086,
  'BeerBelgio/b4-m4l': 1427040556,
  'BeerBelgio/beerbelgio.github.io': 1366402920,
});

export function isDesRepository(repo) {
  return repo?.id === DES_ID && repo.full_name === DES_LOCATOR;
}

export function isDesActions(env) {
  return env.GITHUB_REPOSITORY === DES_LOCATOR &&
    env.GITHUB_REPOSITORY_ID === String(DES_ID);
}

export async function requireRepository(fetcher, locator = DES_LOCATOR) {
  const id = Object.hasOwn(SOURCE_IDS, locator) && SOURCE_IDS[locator];
  if (!id) throw Error('Unexpected GitHub repository locator');
  const url = 'https://api.github.com/repos/' + locator;
  const response = await fetcher(url, {method: 'GET', redirect: 'error'});
  if (response?.status !== 200 || response.ok !== true ||
      response.redirected || (response.url && response.url !== url))
    throw Error('GitHub repository identity response unavailable');
  const repo = await response.json();
  if (repo?.id !== id || repo?.full_name !== locator || repo?.private !== false)
    throw Error('GitHub repository identity mismatch');
  return repo;
}
