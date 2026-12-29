// The photos used on the site, in one place.
//
// How to add a photo:
//   1. Put the picture in  frontend/public/images/  (all lowercase).
//   2. Write its name below WITHOUT the ending:
//        the file port.jpg   ->   file: 'port'
//        the file ship.png   ->   file: 'ship'
//      The ending can be .jpg, .jpeg, .png, .webp or .avif: the site
//      finds it by itself.
//   3. If the photo's licence asks for a credit, write it in "credit".
//      It then appears in the footer under "Photos".
//
// A slot with no picture in the folder simply stays as it was:
// the drawn banner, no strip, no picture on the login card.
//
// Keep each picture under about 400 KB (about 1600 pixels wide).
// Large files make the pages slow.

export const PHOTOS = {
  // the banner behind the title, on every page
  hero: { file: 'port', credit: '' },
  // the picture at the top of the login card
  login: { file: 'ship', credit: '' },
  // the wide strip at the top of each page
  containers: { file: 'containers', credit: '' },
  berths: { file: 'ocean', credit: '' },
  gate: { file: 'truck', credit: '' },
  map: { file: 'port-aerial', credit: '' },
} 