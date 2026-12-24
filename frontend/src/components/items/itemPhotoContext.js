import { createContext } from 'react'

/**
 * Where ItemHero gets a photo for a card that has none:
 * `{ ready, request({category, destination, item, failedUrls}) -> Promise<image|null> }`.
 * Null outside an <ItemPhotoProvider>: then only the item's own photo is shown.
 */
export const ItemPhotoContext = createContext(null)
