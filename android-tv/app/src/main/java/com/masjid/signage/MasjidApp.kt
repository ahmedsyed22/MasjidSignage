package com.masjid.signage

import android.app.Application
import coil.ImageLoader
import coil.ImageLoaderFactory
import coil.disk.DiskCache
import coil.memory.MemoryCache

/**
 * Configures Coil so flyer images are kept on disk and shown even with no internet.
 * Flyer file names contain a content hash, so cached copies never go stale.
 */
class MasjidApp :
    Application(),
    ImageLoaderFactory {
    override fun newImageLoader(): ImageLoader =
        ImageLoader
            .Builder(this)
            .memoryCache { MemoryCache.Builder(this).maxSizePercent(0.20).build() }
            .diskCache {
                DiskCache
                    .Builder()
                    .directory(filesDir.resolve("flyer_cache"))
                    .maxSizeBytes(300L * 1024 * 1024)
                    .build()
            }.respectCacheHeaders(false)
            .build()
}
