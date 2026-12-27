package com.newsblur.util;

import java.io.File;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.WeakHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import android.app.Activity;
import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.os.Process;
import android.view.View;
import android.widget.ImageView;
import android.widget.RemoteViews;

import com.newsblur.R;
import com.newsblur.network.APIConstants;
import com.newsblur.view.StoryLeadImageView;
import com.newsblur.view.StoryThumbnailView;

import dagger.hilt.android.internal.managers.FragmentComponentManager;

public class ImageLoader {

	private final MemoryCache memoryCache;
	private final FileCache fileCache;
	private final ExecutorService executorService;
    private final int emptyRID;
    private final int minImgHeight;
    private final boolean hideMissing;

    // some image loads can happen after the imageview in question is already reused for some other image. keep
    // track of what image each view wants so that when it comes time to load them, they aren't stale
	private final Map<ImageView, String> imageViewMappings = Collections.synchronizedMap(new WeakHashMap<ImageView, String>());

    // ImageLoader.java caches original source pixel dimensions (before power-of-two downsampling) so
    // StoryLeadImageView.kt / ReadingStoryHeader.kt can enforce the 250x120 minimum hero image rule accurately.
    private final Map<String, int[]> sourceDimensions = Collections.synchronizedMap(
            new LinkedHashMap<String, int[]>(64, 0.75f, true) {
                @Override
                protected boolean removeEldestEntry(Map.Entry<String, int[]> eldest) {
                    return size() > 256;
                }
            }
    );

	private ImageLoader(FileCache fileCache, int emptyRID, int minImgHeight, boolean hideMissing, long memoryCacheSize) {
        this.memoryCache = new MemoryCache(memoryCacheSize);
		this.fileCache = fileCache;
        this.emptyRID = emptyRID;
        this.minImgHeight = minImgHeight;
        this.hideMissing = hideMissing;

        int threadCount = Runtime.getRuntime().availableProcessors() - 2;
        if (threadCount < 1) threadCount = 1;
		executorService = Executors.newFixedThreadPool(threadCount);
	}

    public static ImageLoader asIconLoader(Context context, FileCache iconCache) {
        return new ImageLoader(iconCache, R.drawable.ic_world, UIUtils.dp2px(context, 4), false, (Runtime.getRuntime().maxMemory()/20));
    }

    public static ImageLoader asThumbnailLoader(Context context, FileCache chainedCache) {
        return new ImageLoader(chainedCache, android.R.color.transparent, UIUtils.dp2px(context, 32), false, (Runtime.getRuntime().maxMemory()/8));
    }

    /**
     * ImageLoader.java dedicated to Story Detail hero images (ReadingStoryHeader.kt): uses an isolated memory
     * cache so small story-list/cluster thumbnails don't alias hero images, and passes every decoded image
     * through to StoryLeadImageView.kt so ReadingStoryHeader.kt enforces the 250x120 pixel threshold uniformly
     * across screen densities.
     */
    public static ImageLoader asLeadImageLoader(Context context, FileCache chainedCache) {
        return new ImageLoader(chainedCache, android.R.color.transparent, 1, false, (Runtime.getRuntime().maxMemory()/8));
    }
	
    public PhotoToLoad displayImage(String url, ImageView imageView) {
        // ImageLoader.java shows an icon already in memory at once. A list that rebinds its rows,
        // like the tablet's feed list swapping its remembered folders for fresh ones, would
        // otherwise blank every icon for a moment while each one is posted back.
        if (url != null && !(imageView instanceof StoryThumbnailView)) {
            String fullUrl = buildUrlIfNeeded(url);
            Bitmap cached = memoryCache.get(fullUrl);
            if (cached != null && cached.getHeight() >= minImgHeight) {
                imageViewMappings.put(imageView, fullUrl);
                imageView.setVisibility(View.VISIBLE);
                deliverBitmap(imageView, fullUrl, cached);
                PhotoToLoad shown = new PhotoToLoad(fullUrl, imageView, imageView.getHeight(), false);
                shown.cancel = true;
                return shown;
            }
        }
        return displayImage(url, imageView, imageView.getHeight(), false);
    }

    /**
     * Synchronously check a URL/View pair to ensure the view isn't showing a stale mapping.  Useful for
     * legacy listviews that aren't smart enough to un-map a child before re-using it.
     */ 
    public void preCheck(String url, ImageView imageView) {
        String latestMappedUrl = imageViewMappings.get(imageView);
        if ( (latestMappedUrl != null) && (!latestMappedUrl.equals(url)) ) {
            imageView.setImageResource(emptyRID);
        }
    }

    /**
     * ImageLoader.java drops any pending mapping for [imageView] so an in-flight load will not
     * reveal or overwrite a view after it is hidden or recycled for a layout without an icon.
     */
    public void cancel(ImageView imageView) {
        if (imageView != null) {
            imageViewMappings.remove(imageView);
        }
    }

    /**
     * Synchronous background call coming from app widget on home screen
     */
    public void displayWidgetImage(String url, int imageViewId, int maxDimPX, RemoteViews remoteViews) {
        if (url == null) {
            remoteViews.setViewVisibility(imageViewId, View.GONE);
            return;
        }

        url = buildUrlIfNeeded(url);

        // try from memory
        Bitmap bitmap = memoryCache.get(url);
        if (bitmap != null) {
            remoteViews.setImageViewBitmap(imageViewId, bitmap);
            remoteViews.setViewVisibility(imageViewId, View.VISIBLE);
            return;
        }

        // try from disk
        bitmap = getImageFromDisk(url, maxDimPX);
        if (bitmap == null) {
            // try for network
            bitmap = getImageFromNetwork(url, maxDimPX);
        }

        if (bitmap != null) {
            memoryCache.put(url, bitmap);
            remoteViews.setImageViewBitmap(imageViewId, bitmap);
            remoteViews.setViewVisibility(imageViewId, View.VISIBLE);
        } else {
            remoteViews.setViewVisibility(imageViewId, View.GONE);
        }
    }

	public PhotoToLoad displayImage(String url, ImageView imageView, int maxDimPX, boolean allowDelay) {
        if (url == null) {
            imageViewMappings.remove(imageView);
			imageView.setImageResource(emptyRID);
            return null;
        }

        url = buildUrlIfNeeded(url);

		imageViewMappings.put(imageView, url);
        PhotoToLoad photoToLoad = new PhotoToLoad(url, imageView, maxDimPX, allowDelay);

        executorService.submit(new PhotosLoader(photoToLoad));
        return photoToLoad;
	}

	public static class PhotoToLoad {
		public String url;
		public ImageView imageView;
        public int maxDimPX;
        public boolean allowDelay;
        public volatile boolean cancel;
		public PhotoToLoad(final String url, final ImageView imageView, int maxDimPX, boolean allowDelay) {
			PhotoToLoad.this.url = url; 
			PhotoToLoad.this.imageView = imageView;
            PhotoToLoad.this.maxDimPX = maxDimPX;
            PhotoToLoad.this.allowDelay = allowDelay;
            PhotoToLoad.this.cancel = false;
		}
	}

	private class PhotosLoader implements Runnable {
		PhotoToLoad photoToLoad;

		public PhotosLoader(PhotoToLoad photoToLoad) {
			this.photoToLoad = photoToLoad;
		}

		@Override
		public void run() {
            Process.setThreadPriority(Process.THREAD_PRIORITY_DEFAULT + Process.THREAD_PRIORITY_LESS_FAVORABLE);
            if (photoToLoad.cancel) return;

            // try from memory
            Bitmap bitmap = memoryCache.get(photoToLoad.url);

            if (bitmap != null) {
                setViewImage(bitmap, photoToLoad);
                return;
            }

            // this not only sets a theoretical cap on how frequently we will churn against memory, storage, CPU,
            // and the UI handler, it also ensures that if the loader gets very behind (as happens during fast
            // scrolling, the caller has a few cycles to raise the cancellation flag, saving many resources.
            if (photoToLoad.allowDelay) {
                try {
                    Thread.sleep(20);
                } catch (InterruptedException ie) {
                    return;
                }
            }

            if (photoToLoad.cancel) return;

            // ensure this imageview even still wants this image
            if (!isUrlMapped(photoToLoad.imageView, photoToLoad.url)) return;

            // callers frequently might botch this due to lazy view measuring
            // limit max dimensions to 800px
            if (photoToLoad.maxDimPX < 1) {
                photoToLoad.maxDimPX = 800;
            }
            
            // try from disk
            bitmap = getImageFromDisk(photoToLoad.url, photoToLoad.maxDimPX);
            if (bitmap == null) {
                // try for network
                if (photoToLoad.cancel) return;
                bitmap = getImageFromNetwork(photoToLoad.url, photoToLoad.maxDimPX);
            }

            if (bitmap != null) {
                memoryCache.put(photoToLoad.url, bitmap);
            }
            if (photoToLoad.cancel) return;
            setViewImage(bitmap, photoToLoad);
		}
	}

    private void setViewImage(Bitmap bitmap, PhotoToLoad photoToLoad) {
        BitmapDisplayer bitmapDisplayer = new BitmapDisplayer(bitmap, photoToLoad);
        FragmentComponentManager.findActivity(photoToLoad.imageView.getContext());
        Activity a = (Activity) FragmentComponentManager.findActivity(photoToLoad.imageView.getContext());
        a.runOnUiThread(bitmapDisplayer);
    }

	private class BitmapDisplayer implements Runnable {
		Bitmap bitmap;
		PhotoToLoad photoToLoad;

		public BitmapDisplayer(Bitmap b, PhotoToLoad p) {
			bitmap = b;
			photoToLoad = p;
		}
		public void run() {
            if (photoToLoad.cancel) return;

            // ensure this imageview even still wants this image
            if (!isUrlMapped(photoToLoad.imageView, photoToLoad.url)) return;

            boolean hideStoryThumbnail = (photoToLoad.imageView instanceof StoryThumbnailView);
            if ((bitmap == null) || (bitmap.getHeight() < minImgHeight)) {
                if (hideMissing || hideStoryThumbnail) {
                    photoToLoad.imageView.setVisibility(View.GONE);
                } else {
                    photoToLoad.imageView.setImageResource(emptyRID);
                }
            } else {
                photoToLoad.imageView.setVisibility(View.VISIBLE);
                deliverBitmap(photoToLoad.imageView, photoToLoad.url, bitmap);
			}
		}
	}

    private void deliverBitmap(ImageView view, String url, Bitmap bitmap) {
        if (view instanceof StoryLeadImageView) {
            int[] dims = sourceDimensions.get(url);
            int sourceWidth = (dims != null && dims.length == 2) ? dims[0] : bitmap.getWidth();
            int sourceHeight = (dims != null && dims.length == 2) ? dims[1] : bitmap.getHeight();
            ((StoryLeadImageView) view).setImageBitmap(bitmap, sourceWidth, sourceHeight);
        } else {
            view.setImageBitmap(bitmap);
        }
    }

    /**
     * Directly access a previously cached image's bitmap.  This method is *not* for use
     * in foreground UI methods; it was designed for low-priority background use for
     * creating notifications.
     */
    public static Bitmap getCachedImageSynchro(FileCache fileCache, String url) {
        if (url.startsWith("/")) {
            url = APIConstants.buildUrl(url);
        }
        File f = fileCache.getCachedFile(url);
        if (!f.exists()) return null;
        try {
            return BitmapFactory.decodeFile(f.getAbsolutePath());
        } catch (Exception e) {
            return null;
        }
    }

    public boolean isUrlMapped(ImageView view, String url) {
        String latestMappedUrl = imageViewMappings.get(view);
        if (latestMappedUrl == null || !latestMappedUrl.equals(url)) return false;
        return true;
    }

    private String buildUrlIfNeeded(String url) {
        if (url.startsWith("/")) {
            url = APIConstants.buildUrl(url);
        }
        return url;
    }

    private Bitmap getImageFromDisk(String url, int maxDimPX) {
        // the only reliable way to check a cached file is to try decoding it. the util method will
        // return null if it fails
        File f = fileCache.getCachedFile(url);
        recordSourceDimensions(url, f);
        return UIUtils.decodeImage(f, maxDimPX);
    }

    private Bitmap getImageFromNetwork(String url, int maxDimPX) {
        fileCache.cacheFile(url);
        File f = fileCache.getCachedFile(url);
        recordSourceDimensions(url, f);
        return UIUtils.decodeImage(f, maxDimPX);
    }

    private void recordSourceDimensions(String url, File f) {
        int[] dims = UIUtils.decodeImageBounds(f);
        if (dims != null) {
            sourceDimensions.put(url, dims);
        }
    }
}
