// Stock photo libraries: their public pictures carry a watermark, so none is
// ever shown, also not from a plan saved earlier. Same list as the backend's
// services/image_rules.py (image_rules' test compares the two).

const BRANDS = [
  'agefotostock', 'alamy', 'bigstock', 'bridgemanimages', 'canstockphoto', 'colourbox', 'crushpixel',
  'depositphotos', 'dreamstime', 'featurepics', 'focusedcollection', 'fotolia', 'fotosearch', 'freepik',
  'gettyimages', 'gograph', 'imago-images', 'istockphoto', 'masterfile', 'mauritius-images', 'photocase',
  'photoshelter', 'picfair', 'pixtastock', 'plainpicture', 'robertharding', 'sciencephoto', 'shutterstock',
  'stockfood', 'stockfresh', 'stocklib', 'stockphoto', 'stocksy', 'superstock', 'vectorstock', 'vecteezy',
  'westend61',
]
const DOMAINS = [
  '123rf.com', '500px.com', '500px.org', 'adobestock.com', 'apimages.com', 'dissolve.com', 'epa.eu', 'eyeem.com',
  'fineartamerica.com', 'ftcdn.net', 'lookphotos.com', 'offset.com', 'photo-ac.com', 'pixels.com', 'pond5.com',
  'reutersconnect.com', 'stock.adobe.com', 'viewbug.com',
]

/** Whether an absolute URL is on a stock library's site. */
export function isStockUrl(value) {
  let host
  try { host = new URL(value).hostname.toLowerCase().replace(/\.$/, '') } catch { return false }
  return BRANDS.some(b => host.includes(b)) || DOMAINS.some(d => host === d || host.endsWith(`.${d}`))
}
