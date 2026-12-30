// The photos used on the site, in one place.
//
// How to add a photo:
//   1. Put the picture in  frontend/public/images/  using the name below.
//      The extension can be .jpg, .jpeg, .png, .webp or .avif: the site
//      finds it by itself. (port.jpg, ship.png and so on.)
//   2. If the photo's licence asks for a credit, write it in "credit".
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
  vessels: { file: 'ship', credit: '' },

  // the picture beside the Book a berth form (Berth schedule page)
  berthSide: { file: 'ocean', credit: '' },

  // the picture beside the Gate out form (Gate page)
  gateSide: { file: 'gallery4', credit: '' },

  // up to three photos in a row between the page and the footer.
  // "caption" is the short label written on the photo (leave '' for none).
  gallery1: { file: 'berth', caption: 'Berths', credit: '' },
  gallery2: { file: 'gallery2', caption: '', credit: '' },
  gallery3: { file: 'gallery3', caption: '', credit: '' },

  // a faint picture behind the whole page, so the empty areas are not plain
  backdrop: { file: 'ocean', credit: '' },

  // the picture behind the footer (a dark photo works best)
  footer: { file: 'night', credit: '' },
} 