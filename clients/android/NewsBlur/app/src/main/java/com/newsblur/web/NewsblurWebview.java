package com.newsblur.web;

import android.annotation.SuppressLint;
import android.content.Context;
import android.net.Uri;
import android.util.AttributeSet;
import android.view.ActionMode;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;

import androidx.annotation.NonNull;
import androidx.webkit.WebViewAssetLoader;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import com.newsblur.R;
import com.newsblur.BuildConfig;
import com.newsblur.activity.Reading;
import com.newsblur.fragment.ReadingItemFragment;
import com.newsblur.preference.PrefsRepo;
import com.newsblur.util.UIUtils;

import javax.annotation.Nullable;

public class NewsblurWebview extends WebView {

    private final NewsblurWebChromeClient webChromeClient;
    private boolean isCustomViewShowing;
    private long activeVisualStateRequestId;
    private long completedVisualStateRequestId = -1L;
    private long pendingVisualStateRequestId = -1L;
    private boolean hasCommittedDocument;

    public ReadingItemFragment fragment;
    // we need the less-abstract activity class in order to manipulate the overlay widgets
    public Reading activity;

    private PrefsRepo prefsRepo;
    private WebViewAssetLoader assetLoader;

    @Nullable
    private WebviewActionDelegate webviewActionDelegate;

    @SuppressLint("SetJavaScriptEnabled")
    public NewsblurWebview(Context context, AttributeSet attrs) {
        super(context, attrs);

        setVerticalScrollBarEnabled(false);
        setHorizontalScrollBarEnabled(false);
        getSettings().setJavaScriptEnabled(true);
        getSettings().setLoadWithOverviewMode(true);
        getSettings().setCacheMode(WebSettings.LOAD_CACHE_ELSE_NETWORK);
        getSettings().setDomStorageEnabled(true);
        getSettings().setSupportZoom(true);
        // NewsblurWebview.java: stories load from the https appassets host through WebViewAssetLoader, and the
        // file:///android_res fonts in Font.java stay reachable with file access off.
        getSettings().setAllowFileAccess(false);

        // Remove default web search and share to accommodate the custom contextual menu
        getSettings().setDisabledActionModeMenuItems(WebSettings.MENU_ITEM_WEB_SEARCH);
        getSettings().setDisabledActionModeMenuItems(WebSettings.MENU_ITEM_SHARE);

        this.setScrollBarStyle(SCROLLBARS_INSIDE_OVERLAY);

        // handle links, loading progress, and error callbacks
        setWebViewClient(new NewsblurWebViewClient());

        // do the minimum handling of view swapping so that fullscreen HTML5 works, for videos.
        webChromeClient = new NewsblurWebChromeClient();
        setWebChromeClient(webChromeClient);
        if (WebViewFeature.isFeatureSupported(WebViewFeature.WEB_MESSAGE_LISTENER)) {
            WebViewCompat.addWebMessageListener(this, "NewsBlurImages",
                    java.util.Collections.singleton("https://appassets.androidplatform.net"),
                    (view, message, origin, mainFrame, reply) -> {
                        if (mainFrame && fragment != null && message.getData() != null) {
                            fragment.openStoryImage(this, message.getData());
                        }
                    });
            // NewsblurWebview.java passes listenFollowAlong.js paragraph taps to ListenStoryFollower.kt.
            WebViewCompat.addWebMessageListener(this, "NewsBlurListen",
                    java.util.Collections.singleton("https://appassets.androidplatform.net"),
                    (view, message, origin, mainFrame, reply) -> {
                        if (mainFrame && fragment != null && message.getData() != null) {
                            fragment.onListenMessage(this, message.getData());
                        }
                    });
            // NewsblurWebview.java passes storyMedia.js's audio card taps to ReadingItemFragment.kt, which plays the
            // file in Listen's player.
            WebViewCompat.addWebMessageListener(this, "NewsBlurMedia",
                    java.util.Collections.singleton("https://appassets.androidplatform.net"),
                    (view, message, origin, mainFrame, reply) -> {
                        if (mainFrame && fragment != null && message.getData() != null) {
                            fragment.onMediaMessage(this, message.getData());
                        }
                    });
            // NewsblurWebview.java passes storyHighlights.js highlight taps to ReadingItemFragment.kt.
            WebViewCompat.addWebMessageListener(this, "NewsBlurHighlights",
                    java.util.Collections.singleton("https://appassets.androidplatform.net"),
                    (view, message, origin, mainFrame, reply) -> {
                        if (mainFrame && fragment != null && message.getData() != null) {
                            fragment.onHighlightMessage(this, message.getData());
                        }
                    });
        }
    }

    public void setWebviewActionDelegate(@NonNull WebviewActionDelegate webviewActionDelegate) {
        this.webviewActionDelegate = webviewActionDelegate;
    }

    @Override
    public ActionMode startActionMode(ActionMode.Callback callback) {
        return super.startActionMode(wrap(callback));
    }

    @Override
    public ActionMode startActionMode(ActionMode.Callback callback, int type) {
        return super.startActionMode(wrap(callback), type);
    }

    private ActionMode.Callback wrap(@Nullable ActionMode.Callback original) {
        long generation = getDocumentGeneration();
        return new WebviewActionModeWrapper(
                original,
                webviewActionDelegate,
                fragment != null && fragment.canHideSelectedText(),
                callback ->
                        evaluateJavascript(getContext().getString(R.string.js_get_selection), value -> {
                            callback.accept(generation == getDocumentGeneration()
                                    ? WebviewActionKt.decodeWebviewSelection(value) : "");
                        })
        );
    }

    public void setTextSize(float textSize) {
        String script = "javascript:document.body.style.fontSize='" + textSize + "em';";
        evaluateJavascript(script, null);
    }

    /**
     * If HTML5 views (like fullscreen video) are to work, we need a container in which to put them.
     * If the activity using this webview creates a hidden layout under/over this webview, we can
     * use it to show things.
     */
    public void setCustomViewLayout(ViewGroup customViewLayout) {
        this.webChromeClient.customViewLayout = customViewLayout;
    }

    /**
     * In order to replace the view using this webview to show HTML5 content, we need to know which
     * view to replace it with.
     */
    public void setWebviewWrapperLayout(View webviewWrapperLayout) {
        this.webChromeClient.webviewWrapperLayout = webviewWrapperLayout;
    }

    public void setPrefsRepo(PrefsRepo prefsRepo) {
        this.prefsRepo = prefsRepo;
    }

    public void setAssetLoader(WebViewAssetLoader assetLoader) {
        this.assetLoader = assetLoader;
    }

    @Override
    public void loadDataWithBaseURL(String baseUrl, String data, String mimeType, String encoding, String historyUrl) {
        activeVisualStateRequestId++;
        completedVisualStateRequestId = -1L;
        pendingVisualStateRequestId = -1L;
        hasCommittedDocument = false;
        if (BuildConfig.DEBUG) {
            android.util.Log.d("NB.Reader", "load_html view=" + System.identityHashCode(this)
                    + " request=" + activeVisualStateRequestId + " chars=" + data.length());
        }
        // NewsblurWebview.java rejects image messages from an article replaced during asynchronous loading.
        String tagged = data.replaceFirst("<head>", "<head><meta name=\"newsblur-image-generation\" content=\""
                + activeVisualStateRequestId + "\">");
        super.loadDataWithBaseURL(baseUrl, tagged, mimeType, encoding, historyUrl);
    }

    public long getDocumentGeneration() { return activeVisualStateRequestId; }

    private void requestVisualState() {
        if (activeVisualStateRequestId == 0L) return;
        hasCommittedDocument = true;
        final long requestId = activeVisualStateRequestId;
        if (completedVisualStateRequestId == requestId || pendingVisualStateRequestId == requestId) return;
        // NewsblurWebview.java's wrap-content height can still be zero when WebKit commits the document.
        // Wait for Android layout, then ask the compositor for a frame with that usable geometry.
        if (getWidth() <= 0 || getHeight() <= 0 || !isLaidOut() || isLayoutRequested()) return;
        pendingVisualStateRequestId = requestId;
        postVisualStateCallback(requestId, new VisualStateCallback() {
            @Override
            public void onComplete(long completedRequestId) {
                if (completedRequestId != activeVisualStateRequestId) return;
                pendingVisualStateRequestId = -1L;
                if (completedVisualStateRequestId == completedRequestId) return;
                if (getWidth() <= 0 || getHeight() <= 0 || !isLaidOut() || isLayoutRequested()) return;
                completedVisualStateRequestId = completedRequestId;
                if (BuildConfig.DEBUG) {
                    android.util.Log.d("NB.Reader", "visual_callback view=" + System.identityHashCode(NewsblurWebview.this)
                            + " request=" + completedRequestId + " width=" + getWidth() + " height=" + getHeight());
                }
                if (fragment != null) fragment.onWebVisualStateReady();
            }
        });
    }

    @Override
    protected void onLayout(boolean changed, int left, int top, int right, int bottom) {
        super.onLayout(changed, left, top, right, bottom);
        if (hasCommittedDocument && completedVisualStateRequestId != activeVisualStateRequestId) {
            post(this::requestVisualState);
        }
    }

    class NewsblurWebViewClient extends WebViewClient {

        @Override
        public void onPageCommitVisible(WebView view, String url) {
            // NewsblurWebview.java can reveal the local article without waiting for every remote image.
            requestVisualState();
        }

        @Nullable
        @Override
        public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
            return assetLoader.shouldInterceptRequest(request.getUrl());
        }

        /**
         * @noinspection deprecation
         */
        @Override
        public boolean shouldOverrideUrlLoading(WebView view, String url) {
            UIUtils.handleUri(getContext(), prefsRepo, Uri.parse(url));
            return true;
        }

        @Override
        public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
            UIUtils.handleUri(getContext(), prefsRepo, request.getUrl());
            return true;
        }

        @Override
        public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
            com.newsblur.util.Log.w(this, "WebView Error (" + error.getErrorCode() + "): " + error.getDescription());
        }
    }

    // this WCC implements the bare minimum callbacks to get HTML5 fullscreen video working
    class NewsblurWebChromeClient extends WebChromeClient {
        public View customView;
        public ViewGroup customViewLayout;
        public View webviewWrapperLayout;
        public WebChromeClient.CustomViewCallback customViewCallback;

        @Override
        public void onShowCustomView(View view, WebChromeClient.CustomViewCallback callback) {
            if (customViewLayout == null) {
                com.newsblur.util.Log.w(this, "can't show HTML5 custom view, no container set");
                return;
            }
            if (webviewWrapperLayout == null) {
                com.newsblur.util.Log.w(this, "can't show HTML5 custom view, no wrapper set");
                return;
            }
            // some devices like to try and stick other things in here. we know we used a FrameLayout
            // in fragment_readingitem.xml, so require it to prevent weirdness.
            if (!(view instanceof FrameLayout)) {
                com.newsblur.util.Log.w(this, "custom view wasn't a FrameLayout");
                // return;
            }
            if (customView != null) {
                // only allow one custom view at a time
                callback.onCustomViewHidden();
                return;
            }
            isCustomViewShowing = true;
            customView = view;
            webviewWrapperLayout.setVisibility(View.GONE);
            customViewLayout.setVisibility(View.VISIBLE);
            customViewLayout.addView(view, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
            if (activity != null) activity.disableOverlays();
            customViewCallback = callback;
        }

        @Override
        public void onHideCustomView() {
            if (customViewLayout == null) return;
            if (customView == null) return;
            customViewLayout.setVisibility(View.GONE);
            customView.setVisibility(View.GONE);
            customViewLayout.removeView(customView);
            webviewWrapperLayout.setVisibility(View.VISIBLE);
            if (activity != null) activity.enableOverlays();
            // the callback is mandatory on pre-L devices, but crashes some post-L devices. fun.
            if ((customViewCallback != null) && (!customViewCallback.getClass().getName().contains(".chromium."))) {
                customViewCallback.onCustomViewHidden();
            }
            customView = null;
            isCustomViewShowing = false;
        }

        @Override
        public void onProgressChanged(WebView view, int newProgress) {
            if (newProgress == 100) {
                if (fragment != null) {
                    fragment.onWebLoadFinished();
                }

                requestVisualState();
            }
        }
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        // if we are showing HTML5 custom content, the back key should exit that first
        // before exiting the entire activity.
        if (keyCode == KeyEvent.KEYCODE_BACK) {
            if (isCustomViewShowing) {
                webChromeClient.onHideCustomView();
                return true;
            }
        }
        return super.onKeyDown(keyCode, event);
    }
}
