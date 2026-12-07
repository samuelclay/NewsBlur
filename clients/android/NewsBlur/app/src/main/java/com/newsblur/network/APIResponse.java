package com.newsblur.network;

import android.text.TextUtils;
import android.util.Log;

import com.google.gson.Gson;
import com.newsblur.di.ApiOkHttpClient;
import com.newsblur.network.domain.NewsBlurResponse;
import com.newsblur.util.AppConstants;

import java.io.IOException;
import java.net.HttpURLConnection;

import okhttp3.OkHttpClient;
import okhttp3.Request;
import okhttp3.Response;

/**
 * A JSON-encoded response from the API servers.  This class encodes the possible outcomes of
 * an attempted API call, including total failure, online failures, and successful responses.
 * In the latter case, the GSON reader used to look for errors is left open so that the expected
 * response can be read.
 */
public class APIResponse {

    private boolean isError;
    private String cookie;
    private String responseBody;
    public long connectTime;
    public long readTime;
    // APIResponse.java: the HTTP status the server answered with, or 0 when none came, so a caller can tell an older
    // server's 404 from no answer (team/TeamNotifyYoursSource.kt).
    public int statusCode;

    // APIResponse.java also accepts responses from NetworkClientImpl.kt's cancellable request path.
    public APIResponse(Response response, long connectTime) throws IOException {
        this.connectTime = connectTime;
        this.statusCode = response.code();
        this.isError = response.code() != HttpURLConnection.HTTP_OK;
        if (this.isError) return;
        this.cookie = response.header("Set-Cookie");
        long started = System.currentTimeMillis();
        this.responseBody = response.body().string();
        this.readTime = System.currentTimeMillis() - started;
    }

    /**
     * Construct an online response.  Will test the response for errors and extract all the
     * info we might need.
     */
    public APIResponse(@ApiOkHttpClient OkHttpClient httpClient, Request request) {
        long startTime = System.currentTimeMillis();
        try (Response response = httpClient.newCall(request).execute()) {
            connectTime = System.currentTimeMillis() - startTime;
            int responseCode = response.code();
            this.statusCode = responseCode;

            if (responseCode != HttpURLConnection.HTTP_OK) {
                com.newsblur.util.Log.e(this.getClass().getName(), "API returned error code " + response.code() + " calling " + request.url() + " - expected " + HttpURLConnection.HTTP_OK);
                this.isError = true;
                return;
            }

            this.cookie = response.header("Set-Cookie");

            try {
                startTime = System.currentTimeMillis();
                this.responseBody = response.body().string();
                readTime = System.currentTimeMillis() - startTime;
            } catch (Exception e) {
                com.newsblur.util.Log.e(this.getClass().getName(), e.getClass().getName() + " (" + e.getMessage() + ") reading " + request.url(), e);
                this.isError = true;
                return;
            }

            if (AppConstants.VERBOSE_LOG_NET) {
                // the default kernel truncates log lines. split by something we probably have, like a json delim
                if (responseBody.length() < 2048) {
                    Log.d(this.getClass().getName(), "API response: \n" + this.responseBody);
                } else {
                    Log.d(this.getClass().getName(), "API response: ");
                    for (String s : TextUtils.split(responseBody, "\\}")) {
                        Log.d(this.getClass().getName(), s + "}");
                    }
                }
            }

            com.newsblur.util.Log.d(this.getClass().getName(), String.format("called %s in %dms and %dms to read %dB", request.url(), connectTime, readTime, responseBody.length()));

        } catch (IOException ioe) {
            com.newsblur.util.Log.e(this.getClass().getName(), "Error (" + ioe.getMessage() + ") calling " + request.url(), ioe);
            this.isError = true;
        } catch (Exception e) {
            // OkHttp's Kotlin code can surface a raw InterruptedException (or a runtime
            // CancellationException) when the caller thread is torn down mid-request, which
            // happens when the widget's RemoteViewsFactory is destroyed while fetching stories.
            // Treat it as a soft error instead of letting it crash the widget binder thread.
            // See Play crash id 402bcc2d9ef25f7b1879e8be72c02323.
            if (e instanceof InterruptedException || e.getCause() instanceof InterruptedException) {
                com.newsblur.util.Log.w(this.getClass().getName(), "API call interrupted for " + request.url());
                Thread.currentThread().interrupt();
                this.isError = true;
            } else if (e instanceof RuntimeException) {
                throw (RuntimeException) e;
            } else {
                com.newsblur.util.Log.e(this.getClass().getName(), "Unexpected error (" + e.getMessage() + ") calling " + request.url(), e);
                this.isError = true;
            }
        }
    }

    /**
     * Construct and empty/offline response.  Signals that the call was not made.
     */
    public APIResponse() {
        com.newsblur.util.Log.w(this.getClass().getName(), "failing an offline API response");
        this.isError = true;
    }

    public boolean isError() {
        return this.isError;
    }

    /**
     * Get the response object from this call.  A specific subclass of NewsBlurResponse
     * may be used for calls that return data, or the parent class may be used if no
     * return data are expected.
     */
    public <T extends NewsBlurResponse> T getResponse(Gson gson, Class<T> classOfT) {
        if (this.isError) {
            // if we encountered an error, make a generic response type and populate
            // it's message field
            try {
                T response = classOfT.newInstance();
                response.isProtocolError = true;
                return response;
            } catch (Exception e) {
                // this should never fail unless the constructor of the base response bean fails
                Log.wtf(this.getClass().getName(), "Failed to load class: " + classOfT);
                return null;
            }
        } else {
            // otherwise, parse the response as the expected class and defer error detection
            // to the NewsBlurResponse parent class
            T response = gson.fromJson(this.responseBody, classOfT);
            response.readTime = readTime;
            return response;
        }
    }

    public String getResponseBody() {
        return this.responseBody;
    }

    public String getCookie() {
        return this.cookie;
    }

}
