package io.github.hugolopezgon.ideascrapper;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.os.Bundle;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.webkit.WebViewAssetLoader;

/**
 * Thin native shell. The interface itself is loaded from GitHub Pages, so every change to
 * the app UI reaches the phone on the next open — no reinstall. If the phone is offline,
 * the copy bundled in the APK is shown instead. The GitHub tokens live only on this phone.
 */
public class MainActivity extends Activity {
    private static final String REMOTE_HOST = "hugolopezgon.github.io";
    private static final String REMOTE_URL = "https://" + REMOTE_HOST + "/IdeaScrapper/index.html";
    private static final String LOCAL_HOST = "appassets.androidplatform.net";
    private static final String LOCAL_URL = "https://" + LOCAL_HOST + "/assets/index.html";
    private WebView web;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        final WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                .addPathHandler("/assets/", new WebViewAssetLoader.AssetsPathHandler(this))
                .build();
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setCacheMode(WebSettings.LOAD_NO_CACHE);                 // always the latest published UI
        s.setUserAgentString(s.getUserAgentString() + " IdeaScrapperApp/" + versionCode());
        web.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                return loader.shouldInterceptRequest(request.getUrl());
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                if (isOurs(url)) return false;
                startActivity(new Intent(Intent.ACTION_VIEW, url));   // GitHub links, APK downloads → browser
                return true;
            }

            @Override
            public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                // Offline or Pages unavailable: fall back to the copy bundled in the APK.
                if (request.isForMainFrame() && REMOTE_HOST.equals(request.getUrl().getHost())) view.loadUrl(LOCAL_URL);
            }
        });
        // Only our own pages are ever loaded here (anything else opens in the browser), so the
        // bridge is reachable only from the app itself. It can copy, share and report the version.
        web.addJavascriptInterface(new Bridge(), "IdeaAndroid");
        setContentView(web);
        if (savedInstanceState != null) web.restoreState(savedInstanceState);
        else web.loadUrl(REMOTE_URL);
    }

    private static boolean isOurs(Uri url) {
        String host = url.getHost();
        return LOCAL_HOST.equals(host) || (REMOTE_HOST.equals(host) && String.valueOf(url.getPath()).startsWith("/IdeaScrapper/"));
    }

    @SuppressWarnings("deprecation")
    private int versionCode() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionCode;
        } catch (PackageManager.NameNotFoundException e) {
            return 0;
        }
    }

    /** Copy / share a report (e.g. into the Claude app) and expose the installed version. */
    private class Bridge {
        @JavascriptInterface
        public void copy(String text) {
            ClipboardManager cm = (ClipboardManager) getSystemService(Context.CLIPBOARD_SERVICE);
            cm.setPrimaryClip(ClipData.newPlainText("IdeaScrapper", text));
        }

        @JavascriptInterface
        public void share(String text) {
            Intent send = new Intent(Intent.ACTION_SEND);
            send.setType("text/plain");
            send.putExtra(Intent.EXTRA_TEXT, text);
            runOnUiThread(() -> startActivity(Intent.createChooser(send, "Compartir informe")));
        }

        @JavascriptInterface
        public int version() {
            return versionCode();
        }
    }

    @Override
    protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        web.saveState(out);
    }

    @Override
    public void onBackPressed() {
        if (web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }
}
