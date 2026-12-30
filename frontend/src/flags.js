// Turns the country name typed in the admin ("Kenya") into the two-letter
// code of its flag ("ke"). The pictures come from the flag-icons package.
// A name that is not in this list simply shows without a picture.
// To add a country: add one line, with the name in lower case.

const FLAG_CODES = {
  // East Africa
  kenya: 'ke',
  tanzania: 'tz',
  'united republic of tanzania': 'tz',
  uganda: 'ug',
  rwanda: 'rw',
  burundi: 'bi',
  'south sudan': 'ss',
  'democratic republic of the congo': 'cd',
  'dr congo': 'cd',
  drc: 'cd',
  somalia: 'so',
  ethiopia: 'et',
  djibouti: 'dj',
  eritrea: 'er',
  // The rest of the region and the Indian Ocean
  mozambique: 'mz',
  comoros: 'km',
  madagascar: 'mg',
  mauritius: 'mu',
  seychelles: 'sc',
  'south africa': 'za',
  egypt: 'eg',
  // Countries whose flag many cargo ships fly
  panama: 'pa',
  liberia: 'lr',
  'marshall islands': 'mh',
  singapore: 'sg',
  'hong kong': 'hk',
  malta: 'mt',
  bahamas: 'bs',
  cyprus: 'cy',
  greece: 'gr',
  china: 'cn',
  india: 'in',
  japan: 'jp',
  'south korea': 'kr',
  denmark: 'dk',
  norway: 'no',
  germany: 'de',
  netherlands: 'nl',
  france: 'fr',
  italy: 'it',
  'united kingdom': 'gb',
  uk: 'gb',
  'united states': 'us',
  usa: 'us',
  'united arab emirates': 'ae',
  uae: 'ae',
  'saudi arabia': 'sa',
  turkey: 'tr',
  'antigua and barbuda': 'ag',
  'saint kitts and nevis': 'kn',
  bermuda: 'bm',
  'cayman islands': 'ky',
  'isle of man': 'im',
  belgium: 'be',
  spain: 'es',
  portugal: 'pt',
  russia: 'ru',
  indonesia: 'id',
  malaysia: 'my',
  vietnam: 'vn',
  pakistan: 'pk',
  oman: 'om',
}

// The code for a flag name, or null when there is no picture for it.
export function flagCode(name) {
  if (!name) return null
  return FLAG_CODES[name.trim().toLowerCase().replace(/\s+/g, ' ')] ?? null
} 