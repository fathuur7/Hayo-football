package org.efootballrevival.runtimeprobe;

import android.app.Activity;
import android.app.Dialog;
import android.content.ClipData;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.net.Uri;
import android.os.Build;
import android.text.TextUtils;
import android.util.AtomicFile;
import android.util.Base64;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.animation.DecelerateInterpolator;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.HashMap;
import java.util.Iterator;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * DIY Card Designer studio dialog.
 * Styled with the Matchday Editorial / Tactical Dark palette aligned with BootScreenUi,
 * with full EN/ID localization across native chrome, WebView assets, and Python bridge responses.
 */
public final class CardDesignerPanel {
    private static final String ASSETS = "card-designer/";
    private static final String HOST = "card-designer.local";
    private static final int LIMIT = 40000000;
    private static final int PICK_IMAGE = 16901;
    private static final int SAVE_PROJECT = 16902;

    // UCL / EA FC 25 Broadcast palette (BootScreenUi canonical tokens)
    private static final int BG_CANVAS = 0xFF040A18;
    private static final int SURFACE_PRIMARY = 0xFF0B1730;
    private static final int SURFACE_INSET = 0xFF071124;
    private static final int SURFACE_ELEVATED = 0xFF102242;
    private static final int SURFACE_PRESSED = 0xFF18315C;
    private static final int BORDER_HAIRLINE = 0xFF254170;
    private static final int BORDER_SUBTLE = 0xFF1A3056;
    private static final int BORDER_GOLD_SUBTLE = 0xFF1E568A;
    private static final int ACCENT_GOLD = 0xFF00D4FF;
    private static final int ACCENT_GOLD_LIGHT = 0xFF38BDF8;
    private static final int ACCENT_GOLD_TINT = 0xFF09223B;
    private static final int INK_PRIMARY = 0xFFEEF5FF;
    private static final int INK_SECONDARY = 0xFF94B4DA;
    private static final int RIPPLE_DARK_SURFACE = 0x24FFFFFF;

    private static final int ICON_ARROW_LEFT = 1;
    private static final int ICON_CARD_FRAME = 2;

    private static CardDesignerPanel active;

    private final Activity activity;
    private final float density;
    private final File folder;
    private ValueCallback<Uri[]> chooser;
    private boolean closed;
    private Dialog dialog;
    private byte[] pendingDownload;
    private JSONObject suiteCatalog;
    private WebView web;

    private CardDesignerPanel(Activity activity) {
        this.activity = activity;
        this.density = Math.max(1.0f, activity.getResources().getDisplayMetrics().density);
        this.folder = new File(activity.getFilesDir(), "card-designer");
    }

    public static void show(Activity activity) {
        if (activity == null || activity.isFinishing()) {
            return;
        }
        CardDesignerPanel prev = active;
        if (prev != null) {
            if (prev.activity == activity) {
                return;
            }
            if (prev.dialog != null) {
                prev.dialog.dismiss();
            }
        }
        CardDesignerPanel panel = new CardDesignerPanel(activity);
        active = panel;
        panel.open();
    }

    public static void destroy(Activity activity) {
        CardDesignerPanel prev = active;
        if (prev == null || prev.activity != activity) {
            return;
        }
        if (prev.dialog != null) {
            prev.dialog.dismiss();
        }
    }

    public static boolean onActivityResult(Activity activity, int requestCode, int resultCode, Intent intent) {
        if (requestCode != PICK_IMAGE && requestCode != SAVE_PROJECT) {
            return false;
        }
        CardDesignerPanel cur = active;
        if (cur == null || cur.activity != activity) {
            return true;
        }
        cur.result(requestCode, resultCode, intent);
        return true;
    }

    private int dp(int value) {
        return Math.round(value * this.density);
    }

    private void toast(final String message) {
        final String localized = UiStrings.t(message);
        this.activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                Toast.makeText(CardDesignerPanel.this.activity, localized, Toast.LENGTH_LONG).show();
            }
        });
    }

    private void open() {
        final boolean en = UiStrings.isEnglish();
        this.dialog = new Dialog(this.activity, android.R.style.Theme_Material_NoActionBar);

        final LinearLayout root = new LinearLayout(this.activity);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG_CANVAS);

        // Native Studio Header Bar (Matchday Editorial)
        final LinearLayout topBarWrap = new LinearLayout(this.activity);
        topBarWrap.setOrientation(LinearLayout.VERTICAL);
        topBarWrap.setBackgroundColor(SURFACE_PRIMARY);

        final int baseBarH = dp(12);
        final int baseBarV = dp(8);
        final LinearLayout topBar = new LinearLayout(this.activity);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);
        topBar.setMinimumHeight(dp(50));
        topBar.setPadding(baseBarH, baseBarV, baseBarH, baseBarV);

        // Left: Tactile Back Chip matching BootScreenUi.buildManagerTopBar
        LinearLayout backChip = new LinearLayout(this.activity);
        backChip.setOrientation(LinearLayout.HORIZONTAL);
        backChip.setGravity(Gravity.CENTER_VERTICAL);
        backChip.setPadding(dp(10), dp(7), dp(12), dp(7));
        backChip.setMinimumHeight(dp(34));
        backChip.setBackground(makeInteractiveBackground(SURFACE_ELEVATED, BORDER_HAIRLINE, SURFACE_INSET, dp(8), RIPPLE_DARK_SURFACE));

        ImageView arrowIv = new ImageView(this.activity);
        arrowIv.setImageDrawable(new StudioIconDrawable(ICON_ARROW_LEFT, INK_PRIMARY));
        backChip.addView(arrowIv, marginLp(dp(14), dp(14), 0, 0, dp(6), 0));

        TextView backTv = new TextView(this.activity);
        backTv.setText(UiStrings.t("\u8fd4\u56de"));
        backTv.setTextSize(12.5f);
        backTv.setTextColor(INK_PRIMARY);
        backTv.setTypeface(makeTypeface(600));
        backTv.setSingleLine(true);
        backChip.addView(backTv);

        wireTactile(backChip, new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                close();
            }
        });
        topBar.addView(backChip, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, dp(10), 0));

        // Center-Left: Gold-tinted Card Studio Icon Well + Editorial Title Block
        FrameLayout iconWell = new FrameLayout(this.activity);
        iconWell.setBackground(roundedRect(ACCENT_GOLD_TINT, BORDER_GOLD_SUBTLE, dp(8), Math.max(1, dp(1))));
        ImageView cardIcon = new ImageView(this.activity);
        cardIcon.setImageDrawable(new StudioIconDrawable(ICON_CARD_FRAME, ACCENT_GOLD_LIGHT));
        iconWell.addView(cardIcon, new FrameLayout.LayoutParams(dp(16), dp(16), Gravity.CENTER));
        topBar.addView(iconWell, marginLp(dp(30), dp(30), 0, 0, dp(9), 0));

        LinearLayout titleCol = new LinearLayout(this.activity);
        titleCol.setOrientation(LinearLayout.VERTICAL);
        titleCol.setGravity(Gravity.CENTER_VERTICAL);

        TextView titleTv = new TextView(this.activity);
        titleTv.setText(en ? "Card Designer" : "DIY \u5236\u5361\u5de5\u574a");
        titleTv.setTextSize(14.5f);
        titleTv.setTextColor(INK_PRIMARY);
        titleTv.setTypeface(makeTypeface(600));
        titleTv.setLetterSpacing(-0.02f);
        titleTv.setSingleLine(true);
        titleTv.setEllipsize(TextUtils.TruncateAt.END);
        titleCol.addView(titleTv);

        TextView subTv = new TextView(this.activity);
        subTv.setText(en ? "LOCAL STUDIO \u00b7 512\u00d7720" : "\u672c\u5730\u5de5\u7a0b \u00b7 512\u00d7720");
        subTv.setTextSize(9.5f);
        subTv.setTextColor(INK_SECONDARY);
        subTv.setTypeface(makeTypeface(500));
        subTv.setLetterSpacing(0.06f);
        subTv.setFontFeatureSettings("tnum");
        subTv.setSingleLine(true);
        subTv.setEllipsize(TextUtils.TruncateAt.END);
        titleCol.addView(subTv);

        topBar.addView(titleCol, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        // Right: Restrained Gold Micro-Badge
        TextView diyTag = new TextView(this.activity);
        diyTag.setText("DIY");
        diyTag.setTextSize(9.5f);
        diyTag.setTextColor(ACCENT_GOLD_LIGHT);
        diyTag.setTypeface(makeTypeface(600));
        diyTag.setFontFeatureSettings("tnum");
        diyTag.setLetterSpacing(0.08f);
        diyTag.setPadding(dp(7), dp(3), dp(7), dp(3));
        diyTag.setBackground(roundedRect(ACCENT_GOLD_TINT, BORDER_GOLD_SUBTLE, dp(5), Math.max(1, dp(1))));
        topBar.addView(diyTag, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(8), 0, 0, 0));

        topBarWrap.addView(topBar, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        View topRule = new View(this.activity);
        topRule.setBackgroundColor(BORDER_HAIRLINE);
        topBarWrap.addView(topRule, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(1))));

        root.addView(topBarWrap, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        // WebView Workspace
        WebView webView = new WebView(this.activity);
        this.web = webView;
        webView.setBackgroundColor(BG_CANVAS);
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(true);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        settings.setSupportZoom(false);
        settings.setLoadWithOverviewMode(true);
        settings.setUseWideViewPort(true);
        webView.addJavascriptInterface(new Bridge(), "AndroidCardDesigner");

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                return !HOST.equals(request.getUrl().getHost());
            }

            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri url = request.getUrl();
                String path = url.getPath();
                if (!HOST.equals(url.getHost()) || path == null || path.contains("..") || path.contains("\\")) {
                    return response("text/plain", 404, "Not found".getBytes(StandardCharsets.UTF_8));
                }
                if (path.equals("/")) {
                    path = "/index.html";
                }
                try {
                    byte[] raw = read(CardDesignerPanel.this.activity.getAssets().open(ASSETS + path.substring(1)), LIMIT);
                    String mime;
                    if (path.endsWith(".html")) {
                        mime = "text/html";
                        String localized = localizeWebAsset(path, new String(raw, StandardCharsets.UTF_8), UiStrings.isEnglish());
                        raw = localized.getBytes(StandardCharsets.UTF_8);
                    } else if (path.endsWith(".js")) {
                        mime = "application/javascript";
                        String localized = localizeWebAsset(path, new String(raw, StandardCharsets.UTF_8), UiStrings.isEnglish());
                        raw = localized.getBytes(StandardCharsets.UTF_8);
                    } else if (path.endsWith(".css")) {
                        mime = "text/css";
                        String themed = themeWebCss(new String(raw, StandardCharsets.UTF_8));
                        raw = themed.getBytes(StandardCharsets.UTF_8);
                    } else if (path.endsWith(".json")) {
                        mime = "application/json";
                    } else if (path.endsWith(".png")) {
                        mime = "image/png";
                    } else {
                        mime = path.endsWith(".webm") ? "video/webm" : "application/octet-stream";
                    }
                    return response(mime, 200, raw);
                } catch (IOException e) {
                    return response("text/plain", 404, "Not found".getBytes(StandardCharsets.UTF_8));
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView view, ValueCallback<Uri[]> filePathCallback, WebChromeClient.FileChooserParams params) {
                if (CardDesignerPanel.this.chooser != null) {
                    CardDesignerPanel.this.chooser.onReceiveValue(null);
                }
                CardDesignerPanel.this.chooser = filePathCallback;
                Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                String[] acceptTypes = params.getAcceptTypes();
                String first = (acceptTypes != null && acceptTypes.length > 0 && acceptTypes[0] != null) ? acceptTypes[0] : "";
                intent.setType(first.contains("image") ? "image/*" : "*/*");
                intent.putExtra(Intent.EXTRA_ALLOW_MULTIPLE, params.getMode() == WebChromeClient.FileChooserParams.MODE_OPEN_MULTIPLE);
                try {
                    CardDesignerPanel.this.activity.startActivityForResult(intent, PICK_IMAGE);
                } catch (Exception e) {
                    CardDesignerPanel.this.chooser.onReceiveValue(null);
                    CardDesignerPanel.this.chooser = null;
                    CardDesignerPanel.this.toast("\u8bf7\u542f\u7528\u7cfb\u7edf\u6587\u4ef6\u9009\u62e9\u5668");
                }
                return true;
            }
        });

        root.addView(webView, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1.0f));

        // Edge-to-edge WindowInsets handling (API 30+, minSdkVersion=31 safe)
        if (Build.VERSION.SDK_INT >= 30) {
            root.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
                @Override
                public WindowInsets onApplyWindowInsets(View v, WindowInsets insets) {
                    android.graphics.Insets bars = insets.getInsets(
                        WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout()
                    );
                    topBar.setPadding(
                        baseBarH + bars.left,
                        baseBarV + bars.top,
                        baseBarH + bars.right,
                        baseBarV
                    );
                    v.setPadding(0, 0, 0, bars.bottom);
                    return insets;
                }
            });
        }

        this.dialog.setContentView(root);
        this.dialog.setOnCancelListener(new DialogInterface.OnCancelListener() {
            @Override
            public void onCancel(DialogInterface d) {
            }
        });
        this.dialog.setCancelable(false);
        this.dialog.setOnKeyListener(new DialogInterface.OnKeyListener() {
            @Override
            public boolean onKey(DialogInterface d, int keyCode, KeyEvent event) {
                if (keyCode != KeyEvent.KEYCODE_BACK) {
                    return false;
                }
                if (event.getAction() == KeyEvent.ACTION_UP) {
                    close();
                }
                return true;
            }
        });
        this.dialog.setOnDismissListener(new DialogInterface.OnDismissListener() {
            @Override
            public void onDismiss(DialogInterface d) {
                if (!CardDesignerPanel.this.closed) {
                    dispose();
                }
            }
        });
        this.dialog.show();

        Window win = this.dialog.getWindow();
        if (win != null) {
            win.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT);
            try {
                win.setStatusBarColor(BG_CANVAS);
                win.setNavigationBarColor(BG_CANVAS);
            } catch (Throwable ignored) {
            }
            if (Build.VERSION.SDK_INT >= 30) {
                try {
                    WindowInsetsController controller = win.getInsetsController();
                    if (controller != null) {
                        int lightMask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                            | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                        controller.setSystemBarsAppearance(0, lightMask);
                    }
                } catch (Throwable ignored) {
                }
            }
        }
        root.requestApplyInsets();
        this.web.loadUrl("https://card-designer.local/index.html");
    }

    // =========================================================================
    // Pure WebView Asset Theming & Localization Helpers (unit-testable)
    // =========================================================================

    static String themeWebCss(String originalCss) {
        String base = originalCss == null ? "" : originalCss;
        return base + "\n" + STUDIO_THEME_CSS;
    }

    static String localizeWebAsset(String path, String content, boolean english) {
        if (content == null || path == null) {
            return content;
        }
        String out = content;
        if ("/index.html".equals(path)) {
            // Always replace purple canvas selection guide color with electric cyan
            out = out.replace("#c4b5fd", "#00D4FF");
            if (english) {
                out = applyPairs(out, INDEX_HTML_EN);
            }
            return out;
        }
        if (!english) {
            return out;
        }
        if ("/mobile-ui.js".equals(path)) {
            return applyPairs(out, MOBILE_UI_EN);
        }
        if ("/background-picker.js".equals(path)) {
            return applyPairs(out, BG_PICKER_EN);
        }
        if ("/card-suites.js".equals(path)) {
            return applyPairs(out, CARD_SUITES_EN);
        }
        if ("/card-package.js".equals(path)) {
            return applyPairs(out, CARD_PACKAGE_EN);
        }
        if ("/player-generation.js".equals(path)) {
            return applyPairs(out, PLAYER_GEN_EN);
        }
        return out;
    }

    private static String applyPairs(String src, String[][] pairs) {
        String out = src;
        for (int i = 0; i < pairs.length; i++) {
            out = out.replace(pairs[i][0], pairs[i][1]);
        }
        return out;
    }

    static String translateBridgeJson(String rawJson, boolean english) {
        if (!english || rawJson == null || rawJson.isEmpty()) {
            return rawJson;
        }
        String trimmed = rawJson.trim();
        if (!trimmed.startsWith("{")) {
            return rawJson;
        }
        try {
            JSONObject obj = new JSONObject(trimmed);
            translateJsonObjectFields(obj, 0);
            return obj.toString();
        } catch (Exception ignored) {
            return rawJson;
        }
    }

    private static void translateJsonObjectFields(JSONObject obj, int depth) throws JSONException {
        if (obj == null || depth > 4) {
            return;
        }
        String[] textKeys = new String[]{"error", "reason", "message", "output", "save", "path", "status", "warning"};
        for (int i = 0; i < textKeys.length; i++) {
            String k = textKeys[i];
            if (obj.has(k) && obj.opt(k) instanceof String) {
                obj.put(k, UiStrings.t(obj.getString(k)));
            }
        }
        if (obj.has("warnings") && obj.opt("warnings") instanceof JSONArray) {
            JSONArray arr = obj.getJSONArray("warnings");
            for (int i = 0; i < arr.length(); i++) {
                if (arr.opt(i) instanceof String) {
                    arr.put(i, UiStrings.t(arr.getString(i)));
                }
            }
        }
        if (obj.has("generation") && obj.opt("generation") instanceof JSONObject) {
            translateJsonObjectFields(obj.getJSONObject("generation"), depth + 1);
        }
    }

    // =========================================================================
    // I/O, Project Validation & Export Pipeline (100% feature parity)
    // =========================================================================

    private static WebResourceResponse response(String mime, int statusCode, byte[] body) {
        HashMap<String, String> headers = new HashMap<String, String>();
        headers.put("Cache-Control", "no-store");
        return new WebResourceResponse(mime, "UTF-8", statusCode, statusCode == 200 ? "OK" : "Not Found", headers, new ByteArrayInputStream(body));
    }

    private static byte[] read(InputStream inputStream, int limit) throws IOException {
        try {
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            try {
                byte[] buf = new byte[32768];
                int total = 0;
                while (true) {
                    int n = inputStream.read(buf);
                    if (n == -1) {
                        return baos.toByteArray();
                    }
                    total += n;
                    if (total > limit) {
                        throw new IOException(UiStrings.t("\u5de5\u7a0b\u8d85\u8fc740MB"));
                    }
                    baos.write(buf, 0, n);
                }
            } finally {
                baos.close();
            }
        } finally {
            if (inputStream != null) {
                inputStream.close();
            }
        }
    }

    private void atomic(File file, byte[] bytes) throws IOException {
        if (!this.folder.isDirectory() && !this.folder.mkdirs()) {
            throw new IOException(UiStrings.t("\u5de5\u7a0b\u76ee\u5f55\u521b\u5efa\u5931\u8d25"));
        }
        AtomicFile atomicFile = new AtomicFile(file);
        FileOutputStream fos = null;
        try {
            fos = atomicFile.startWrite();
            fos.write(bytes);
            atomicFile.finishWrite(fos);
        } catch (IOException e) {
            if (fos != null) {
                atomicFile.failWrite(fos);
            }
            throw e;
        }
    }

    private void validate(JSONObject root) throws JSONException {
        if (!"efootball-portrait-layout/v1".equals(root.getString("schema"))) {
            throw new JSONException(UiStrings.t("\u5de5\u7a0b\u7248\u672c\u4e0d\u5339\u914d"));
        }
        JSONArray canvas = root.getJSONArray("canvas");
        if (canvas.length() != 2 || canvas.getInt(0) != 512 || canvas.getInt(1) != 512) {
            throw new JSONException(UiStrings.t("\u753b\u5e03\u4e0d\u5339\u914d"));
        }
        JSONObject players = root.getJSONObject("players");
        JSONObject assets = root.getJSONObject("assets");
        Iterator<String> assetKeys = assets.keys();
        while (assetKeys.hasNext()) {
            String src = assets.getJSONObject(assetKeys.next()).getString("src");
            if (!src.startsWith("/assets/") && !src.startsWith("data:image/")) {
                throw new JSONException(UiStrings.t("\u7d20\u6750\u6765\u6e90\u9519\u8bef"));
            }
        }
        String[] slots = new String[]{"Ronaldo", "Zidane", "Henry"};
        for (int i = 0; i < slots.length; i++) {
            JSONObject slot = players.getJSONObject(slots[i]);
            if (slot.has("cardSuite")) {
                validateSuite(slot);
            }
            if (slot.has("diy")) {
                validateDiy(slot.getJSONObject("diy"));
            }
            int detailH = slot.optInt("detailCanvasHeight", 720);
            if (detailH != 720 && detailH != 512) {
                throw new JSONException(UiStrings.t("\u8be6\u60c5\u753b\u5e03\u4e0d\u5339\u914d"));
            }
            JSONObject appearance = slot.optJSONObject("appearance");
            if (appearance != null) {
                Iterator<String> sceneKeys = appearance.keys();
                while (sceneKeys.hasNext()) {
                    String sceneKey = sceneKeys.next();
                    if (!sceneKey.matches("small|detail")) {
                        throw new JSONException(UiStrings.t("\u80cc\u666f\u573a\u666f\u9519\u8bef"));
                    }
                    JSONObject cfg = appearance.getJSONObject(sceneKey);
                    Iterator<String> fieldKeys = cfg.keys();
                    while (fieldKeys.hasNext()) {
                        String fieldKey = fieldKeys.next();
                        if (!fieldKey.matches("background|frame")) {
                            throw new JSONException(UiStrings.t("\u80cc\u666f\u5b57\u6bb5\u9519\u8bef"));
                        }
                        String val = cfg.getString(fieldKey);
                        if (!val.isEmpty() && !val.matches("(0500|0501|0601)(_[0-9]+)?_[bfm][0-9]{2}")) {
                            throw new JSONException(UiStrings.t("\u80cc\u666f\u7c7b\u578b\u9519\u8bef"));
                        }
                    }
                }
            }
        }
        JSONArray bgLib = root.optJSONArray("backgroundLibrary");
        if (bgLib != null) {
            if (bgLib.length() > 12) {
                throw new JSONException(UiStrings.t("\u80cc\u666f\u56fe\u7247\u8fc7\u591a"));
            }
            for (int i = 0; i < bgLib.length(); i++) {
                JSONObject item = bgLib.getJSONObject(i);
                String src = item.getString("src");
                if (!item.getString("id").matches("(0500|0501|0601)(_[0-9]+)?_[bfm][0-9]{2}")
                    || !item.getString("series").matches("ST|BT|Epic")
                    || (!src.startsWith("/backgrounds/") && !src.startsWith("data:image/"))) {
                    throw new JSONException(UiStrings.t("\u80cc\u666f\u7d20\u6750\u9519\u8bef"));
                }
            }
        }
        String[] scenes = new String[]{"small", "detail"};
        for (int i = 0; i < slots.length; i++) {
            JSONObject slot = players.getJSONObject(slots[i]);
            for (int j = 0; j < scenes.length; j++) {
                JSONArray layerList = slot.getJSONArray(scenes[j]);
                if (layerList.length() < 1 || layerList.length() > 8) {
                    throw new JSONException(UiStrings.t("\u56fe\u5c42\u6570\u91cf\u9519\u8bef"));
                }
                for (int k = 0; k < layerList.length(); k++) {
                    JSONObject layer = layerList.getJSONObject(k);
                    if (layer.has("flipX") && !(layer.get("flipX") instanceof Boolean)) {
                        throw new JSONException(UiStrings.t("\u5de6\u53f3\u7ffb\u8f6c\u683c\u5f0f\u9519\u8bef"));
                    }
                    String asset = layer.getString("asset");
                    if (!asset.startsWith("/assets/") && !asset.startsWith("data:image/")) {
                        throw new JSONException(UiStrings.t("\u7d20\u6750\u6765\u6e90\u9519\u8bef"));
                    }
                    double w = layer.getDouble("width");
                    double r = layer.getDouble("ratio");
                    double op = layer.getDouble("opacity");
                    double x = layer.getDouble("x");
                    double y = layer.getDouble("y");
                    if (!Double.isFinite(w) || !Double.isFinite(r) || !Double.isFinite(op)
                        || !Double.isFinite(x) || !Double.isFinite(y)
                        || w < 1.0d || w > 4096.0d
                        || r <= 0.0d || r > 100.0d
                        || op < 0.0d || op > 1.0d
                        || Math.abs(x) > 4096.0d || Math.abs(y) > 4096.0d) {
                        throw new JSONException(UiStrings.t("\u5e03\u5c40\u6570\u503c\u8d85\u51fa\u8303\u56f4"));
                    }
                }
            }
        }
    }

    private void validateSuite(JSONObject slot) throws JSONException {
        try {
            JSONObject suite = slot.getJSONObject("cardSuite");
            if (this.suiteCatalog == null) {
                byte[] bytes = read(this.activity.getAssets().open("card-designer/card-suites.json"), LIMIT);
                this.suiteCatalog = new JSONObject(new String(bytes, StandardCharsets.UTF_8));
            }
            JSONArray suites = this.suiteCatalog.getJSONArray("suites");
            JSONObject matched = null;
            String wantId = suite.optString("id");
            for (int i = 0; i < suites.length(); i++) {
                JSONObject candidate = suites.getJSONObject(i);
                if (candidate.getString("id").equals(wantId)) {
                    matched = candidate;
                    break;
                }
            }
            if (matched == null) {
                throw new JSONException(UiStrings.t("\u5957\u88c5\u672a\u767b\u8bb0"));
            }
            matched.put("sourceVersion", this.suiteCatalog.getString("sourceVersion"));
            if (!sameJson(matched, suite) || !sameJson(matched.getJSONObject("appearance"), slot.getJSONObject("appearance"))) {
                throw new JSONException(UiStrings.t("\u5957\u88c5\u4e0e\u539f\u751f\u76ee\u5f55\u6216\u80cc\u666f\u9009\u62e9\u4e0d\u4e00\u81f4"));
            }
        } catch (IOException e) {
            throw new JSONException(UiStrings.t("\u5957\u88c5\u76ee\u5f55\u8bfb\u53d6\u5931\u8d25"));
        }
    }

    private static boolean sameJson(Object a, Object b) throws JSONException {
        if ((a instanceof JSONObject) && (b instanceof JSONObject)) {
            JSONObject oa = (JSONObject) a;
            JSONObject ob = (JSONObject) b;
            if (oa.length() != ob.length()) {
                return false;
            }
            Iterator<String> keys = oa.keys();
            while (keys.hasNext()) {
                String k = keys.next();
                if (!ob.has(k) || !sameJson(oa.get(k), ob.get(k))) {
                    return false;
                }
            }
            return true;
        }
        if ((a instanceof JSONArray) && (b instanceof JSONArray)) {
            JSONArray aa = (JSONArray) a;
            JSONArray ab = (JSONArray) b;
            if (aa.length() != ab.length()) {
                return false;
            }
            for (int i = 0; i < aa.length(); i++) {
                if (!sameJson(aa.get(i), ab.get(i))) {
                    return false;
                }
            }
            return true;
        }
        if ((a instanceof Number) && (b instanceof Number)) {
            return ((Number) a).doubleValue() == ((Number) b).doubleValue();
        }
        return a == null ? b == null : a.equals(b);
    }

    private static int whole(JSONObject obj, String key, int min, int max) throws JSONException {
        Object val = obj.get(key);
        if (!(val instanceof Number)) {
            throw new JSONException(UiStrings.t("\u6570\u503c\u683c\u5f0f\u9519\u8bef"));
        }
        double d = ((Number) val).doubleValue();
        if (!Double.isFinite(d) || d != Math.rint(d) || d < min || d > max) {
            throw new JSONException(UiStrings.t("\u6570\u503c\u8d85\u51fa\u8303\u56f4"));
        }
        return (int) d;
    }

    private static void validateDiy(JSONObject diy) throws JSONException {
        if (!diy.getString("uuid").matches("[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")) {
            throw new JSONException(UiStrings.t("\u4f5c\u54c1\u6807\u8bc6\u9519\u8bef"));
        }
        String name = diy.getString("name").trim();
        if (name.isEmpty() || name.length() > 40) {
            throw new JSONException(UiStrings.t("\u7403\u5458\u59d3\u540d\u5e94\u4e3a1\u201340\u5b57\u7b26"));
        }
        int maxLevel = whole(diy, "maxLevel", 1, 50);
        whole(diy, "initialLevel", 1, maxLevel);
        JSONObject model = diy.getJSONObject("model");
        if (!"11.1.1".equals(model.getString("version")) || !model.getString("playerId").matches("37576|9901397|88046312750111")) {
            throw new JSONException(UiStrings.t("\u6a21\u578b\u5f15\u7528\u672a\u767b\u8bb0"));
        }
        JSONObject abilities = diy.getJSONObject("abilities");
        if (abilities.length() != 26) {
            throw new JSONException(UiStrings.t("\u80fd\u529b\u9879\u6570\u91cf\u9519\u8bef"));
        }
        for (int i = 14; i <= 40; i++) {
            if (i != 33) {
                whole(abilities, Integer.toString(i), 40, 99);
            }
        }
    }

    private void download(final byte[] bytes, final String fileName, final String mimeType) {
        this.activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                if (CardDesignerPanel.this.closed) {
                    return;
                }
                if (CardDesignerPanel.this.pendingDownload != null) {
                    toast("\u8bf7\u5148\u5b8c\u6210\u5f53\u524d\u6587\u4ef6\u4fdd\u5b58");
                    return;
                }
                CardDesignerPanel.this.pendingDownload = bytes;
                Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
                intent.addCategory(Intent.CATEGORY_OPENABLE);
                intent.setType(mimeType);
                intent.putExtra(Intent.EXTRA_TITLE, fileName);
                try {
                    CardDesignerPanel.this.activity.startActivityForResult(intent, SAVE_PROJECT);
                } catch (Exception e) {
                    CardDesignerPanel.this.pendingDownload = null;
                    toast("\u8bf7\u542f\u7528\u7cfb\u7edf\u6587\u4ef6\u9009\u62e9\u5668");
                }
            }
        });
    }

    private void result(int requestCode, int resultCode, Intent intent) {
        final Uri data = (resultCode != Activity.RESULT_OK || intent == null) ? null : intent.getData();
        if (requestCode != PICK_IMAGE) {
            final byte[] bytes = this.pendingDownload;
            this.pendingDownload = null;
            if (data == null || bytes == null) {
                return;
            }
            new Thread(new Runnable() {
                @Override
                public void run() {
                    try {
                        OutputStream os = CardDesignerPanel.this.activity.getContentResolver().openOutputStream(data, "wt");
                        if (os == null) {
                            throw new IOException(UiStrings.t("\u4fdd\u5b58\u4f4d\u7f6e\u4e0d\u53ef\u5199"));
                        }
                        try {
                            os.write(bytes);
                        } finally {
                            os.close();
                        }
                        toast("\u6587\u4ef6\u5df2\u5bfc\u51fa");
                    } catch (IOException e) {
                        toast("\u5bfc\u51fa\u672a\u5b8c\u6210\uff0c\u8bf7\u91cd\u8bd5");
                    }
                }
            }, "card-project-export").start();
            return;
        }
        if (this.chooser != null) {
            ClipData clipData = (resultCode != Activity.RESULT_OK || intent == null) ? null : intent.getClipData();
            if (clipData != null) {
                int count = clipData.getItemCount();
                if (count > 2) {
                    this.chooser.onReceiveValue(null);
                    toast("\u6700\u591a\u9009\u62e9\u4e24\u5f20\u56fe\u7247");
                } else {
                    Uri[] uris = new Uri[count];
                    for (int i = 0; i < count; i++) {
                        uris[i] = clipData.getItemAt(i).getUri();
                    }
                    this.chooser.onReceiveValue(uris);
                }
            } else {
                this.chooser.onReceiveValue(data == null ? null : new Uri[]{data});
            }
            this.chooser = null;
        }
    }

    private void close() {
        if (this.closed) {
            return;
        }
        WebView webView = this.web;
        if (webView == null) {
            this.dialog.dismiss();
            return;
        }
        webView.evaluateJavascript(
            "(function(){try{if(typeof state==='undefined'||!state)return true;var r=JSON.parse(AndroidCardDesigner.request('POST','/api/save',JSON.stringify(state)));return !r.error;}catch(e){return false;}})()",
            new ValueCallback<String>() {
                @Override
                public void onReceiveValue(String value) {
                    if (CardDesignerPanel.this.closed) {
                        return;
                    }
                    if ("true".equals(value)) {
                        CardDesignerPanel.this.dialog.dismiss();
                    } else {
                        toast("\u5de5\u7a0b\u5c1a\u672a\u4fdd\u5b58\uff0c\u8bf7\u91cd\u8bd5\u540e\u8fd4\u56de");
                    }
                }
            }
        );
    }

    private void dispose() {
        this.closed = true;
        ValueCallback<Uri[]> cb = this.chooser;
        if (cb != null) {
            cb.onReceiveValue(null);
            this.chooser = null;
        }
        WebView webView = this.web;
        if (webView != null) {
            webView.removeJavascriptInterface("AndroidCardDesigner");
            webView.destroy();
            this.web = null;
        }
        this.pendingDownload = null;
        if (active == this) {
            active = null;
        }
    }

    // =========================================================================
    // JavaScript Bridge (with automatic Python response localization)
    // =========================================================================

    private final class Bridge {
        private Bridge() {
        }

        @JavascriptInterface
        public synchronized String request(String method, String path, String body) {
            try {
                if (CardDesignerPanel.this.closed) {
                    throw new IOException(UiStrings.t("\u7f16\u8f91\u5668\u5df2\u5173\u95ed"));
                }
                if ("GET".equals(method) && "/api/state".equals(path)) {
                    File file = new File(CardDesignerPanel.this.folder, "project.json");
                    InputStream is = (file.isFile() || new File(CardDesignerPanel.this.folder, "project.json.bak").isFile())
                        ? new AtomicFile(file).openRead()
                        : CardDesignerPanel.this.activity.getAssets().open("card-designer/default-state.json");
                    return new String(read(is, LIMIT), StandardCharsets.UTF_8);
                }
                if ("GET".equals(method) && "/api/info".equals(path)) {
                    JSONObject gen;
                    try {
                        String rawInfo = EmbeddedGateway.manage(CardDesignerPanel.this.activity, "diy_info", "");
                        gen = new JSONObject(translateBridgeJson(rawInfo, UiStrings.isEnglish()));
                    } catch (Exception e) {
                        gen = new JSONObject()
                            .put("enabled", false)
                            .put("gameReady", false)
                            .put("reason", UiStrings.t("\u6e38\u620f\u8d44\u6e90\u5c1a\u672a\u5c31\u7eea\uff0c\u8bf7\u5148\u5b8c\u6210\u8d44\u6e90\u51c6\u5907"));
                    }
                    return new JSONObject()
                        .put("output", UiStrings.t("\u624b\u673a\u672c\u5730 \u00b7 DIY\u5236\u5361\u5de5\u7a0b"))
                        .put("save", UiStrings.t("\u624b\u673a\u672c\u5730\u81ea\u52a8\u4fdd\u5b58"))
                        .put("generation", gen)
                        .toString();
                }
                if ("GET".equals(method) && "/api/generation".equals(path)) {
                    String rawList = EmbeddedGateway.manage(CardDesignerPanel.this.activity, "diy_list", "");
                    return translateBridgeJson(rawList, UiStrings.isEnglish());
                }
                if (!"POST".equals(method) || body == null || body.length() > LIMIT) {
                    throw new IOException(UiStrings.t("\u8bf7\u6c42\u683c\u5f0f\u9519\u8bef"));
                }
                JSONObject json = new JSONObject(body);
                if (path != null && path.startsWith("/api/generation/")) {
                    String op;
                    if (path.equals("/api/generation/preview")) {
                        op = "diy_preview";
                    } else if (path.equals("/api/generation/prepare")) {
                        op = "diy_prepare";
                    } else if (path.equals("/api/generation/resources")) {
                        op = "diy_resources";
                    } else {
                        op = null;
                    }
                    if (op == null) {
                        throw new IOException(UiStrings.t("\u751f\u6210\u63a5\u53e3\u4e0d\u5b58\u5728"));
                    }
                    if (body.getBytes(StandardCharsets.UTF_8).length > 33554432) {
                        throw new IOException(UiStrings.t("DIY\u8bf7\u6c42\u8d85\u8fc732MB"));
                    }
                    String rawResp = EmbeddedGateway.manage(CardDesignerPanel.this.activity, op, body);
                    return translateBridgeJson(rawResp, UiStrings.isEnglish());
                }
                if ("/api/save".equals(path)) {
                    CardDesignerPanel.this.validate(json);
                    CardDesignerPanel.this.atomic(new File(CardDesignerPanel.this.folder, "project.json"), body.getBytes(StandardCharsets.UTF_8));
                    return "{\"ok\":true}";
                }
                if ("/api/export".equals(path)) {
                    String who = json.getString("player");
                    String kind = json.getString("scene");
                    if (!who.matches("Ronaldo|Zidane|Henry") || !kind.matches("small|detail|calibration|back|front")) {
                        throw new IOException(UiStrings.t("\u5bfc\u51fa\u7c7b\u578b\u9519\u8bef"));
                    }
                    String png = json.getString("png");
                    if (!png.startsWith("data:image/png;base64,")) {
                        throw new IOException(UiStrings.t("\u9700\u8981PNG\u56fe\u7247"));
                    }
                    byte[] decoded = Base64.decode(png.substring(png.indexOf(',') + 1), Base64.DEFAULT);
                    if (decoded.length > 8388608) {
                        throw new IOException(UiStrings.t("\u56fe\u7247\u8fc7\u5927"));
                    }
                    String fileName = who + "-" + kind + ".png";
                    CardDesignerPanel.this.atomic(new File(CardDesignerPanel.this.folder, fileName), decoded);
                    return new JSONObject()
                        .put("ok", true)
                        .put("path", UiStrings.t("\u624b\u673a\u672c\u5730\u5236\u5361\u5de5\u7a0b / ") + fileName)
                        .toString();
                }
                throw new IOException(UiStrings.t("\u63a5\u53e3\u4e0d\u5b58\u5728"));
            } catch (Exception e) {
                String msg = e.getMessage();
                String localized = (msg == null || msg.isEmpty())
                    ? UiStrings.t("\u5de5\u7a0b\u5904\u7406\u5931\u8d25")
                    : UiStrings.t(msg);
                try {
                    return new JSONObject().put("error", localized).toString();
                } catch (JSONException ignored) {
                    return UiStrings.isEnglish()
                        ? "{\"error\":\"Project processing failed\"}"
                        : "{\"error\":\"\u5de5\u7a0b\u5904\u7406\u5931\u8d25\"}";
                }
            }
        }

        @JavascriptInterface
        public void download(String data, String name, String mimeType) {
            if (data == null || data.length() > LIMIT || name == null || name.length() > 105
                || name.indexOf('/') >= 0 || name.indexOf('\\') >= 0) {
                return;
            }
            if (name.endsWith(".json") || name.endsWith(".efcard")) {
                String expectedMime = name.endsWith(".efcard") ? "application/octet-stream" : "application/json";
                if (expectedMime.equals(mimeType)) {
                    CardDesignerPanel.this.download(data.getBytes(StandardCharsets.UTF_8), name, mimeType);
                }
            }
        }
    }

    // =========================================================================
    // Native UI Drawing Helpers (BootScreenUi-aligned)
    // =========================================================================

    private static Typeface makeTypeface(int weight) {
        if (Build.VERSION.SDK_INT >= 28) {
            return Typeface.create(Typeface.SANS_SERIF, weight, false);
        }
        return weight >= 600 ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT;
    }

    private static LinearLayout.LayoutParams marginLp(int w, int h, int l, int t, int r, int b) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(w, h);
        lp.setMargins(l, t, r, b);
        return lp;
    }

    private static GradientDrawable roundedRect(int fillColor, int strokeColor, int radiusPx, int strokePx) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(fillColor);
        gd.setCornerRadius(radiusPx);
        if (strokeColor != 0 && strokePx > 0) {
            gd.setStroke(strokePx, strokeColor);
        }
        return gd;
    }

    private Drawable makeInteractiveBackground(int normalFill, int borderColor, int disabledFill, int radiusPx, int rippleColor) {
        int stroke = Math.max(1, dp(1));
        StateListDrawable states = new StateListDrawable();
        states.addState(new int[]{-android.R.attr.state_enabled}, roundedRect(disabledFill, BORDER_SUBTLE, radiusPx, stroke));
        states.addState(new int[]{android.R.attr.state_pressed}, roundedRect(SURFACE_PRESSED, borderColor, radiusPx, stroke));
        states.addState(new int[0], roundedRect(normalFill, borderColor, radiusPx, stroke));
        GradientDrawable mask = roundedRect(0xFFFFFFFF, 0, radiusPx, 0);
        return new RippleDrawable(ColorStateList.valueOf(rippleColor), states, mask);
    }

    private static void wireTactile(View view, View.OnClickListener listener) {
        view.setClickable(true);
        view.setFocusable(true);
        view.setOnClickListener(listener);
        view.setOnTouchListener(new View.OnTouchListener() {
            @Override
            public boolean onTouch(View v, MotionEvent event) {
                int act = event.getActionMasked();
                if (act == MotionEvent.ACTION_DOWN) {
                    v.animate().scaleX(0.97f).scaleY(0.97f).setDuration(80L).start();
                } else if (act == MotionEvent.ACTION_UP || act == MotionEvent.ACTION_CANCEL) {
                    v.animate().scaleX(1.0f).scaleY(1.0f).setDuration(130L)
                        .setInterpolator(new DecelerateInterpolator()).start();
                }
                return false;
            }
        });
    }

    private static final class StudioIconDrawable extends Drawable {
        private final int iconId;
        private final Paint strokePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path path = new Path();

        StudioIconDrawable(int iconId, int color) {
            this.iconId = iconId;
            strokePaint.setColor(color);
            strokePaint.setStyle(Paint.Style.STROKE);
            strokePaint.setStrokeCap(Paint.Cap.ROUND);
            strokePaint.setStrokeJoin(Paint.Join.ROUND);
        }

        @Override
        public void draw(Canvas canvas) {
            Rect b = getBounds();
            float w = b.width();
            float h = b.height();
            if (w <= 0f || h <= 0f) {
                return;
            }
            float s = Math.min(w, h) / 24.0f;
            float ox = b.left + (w - 24.0f * s) * 0.5f;
            float oy = b.top + (h - 24.0f * s) * 0.5f;

            canvas.save();
            canvas.translate(ox, oy);
            canvas.scale(s, s);
            strokePaint.setStrokeWidth(1.85f);
            path.reset();

            if (iconId == ICON_ARROW_LEFT) {
                canvas.drawLine(19.0f, 12.0f, 5.5f, 12.0f, strokePaint);
                path.moveTo(11.0f, 6.5f);
                path.lineTo(5.5f, 12.0f);
                path.lineTo(11.0f, 17.5f);
                canvas.drawPath(path, strokePaint);
            } else if (iconId == ICON_CARD_FRAME) {
                path.moveTo(6.5f, 3.2f);
                path.lineTo(17.5f, 3.2f);
                path.lineTo(19.5f, 5.4f);
                path.lineTo(19.5f, 17.2f);
                path.lineTo(12.0f, 21.0f);
                path.lineTo(4.5f, 17.2f);
                path.lineTo(4.5f, 5.4f);
                path.close();
                canvas.drawPath(path, strokePaint);
                canvas.drawLine(7.5f, 14.8f, 16.5f, 14.8f, strokePaint);
                canvas.drawLine(7.8f, 8.0f, 10.6f, 8.0f, strokePaint);
                canvas.drawCircle(14.0f, 9.6f, 1.7f, strokePaint);
            }
            canvas.restore();
        }

        @Override
        public void setAlpha(int alpha) {
            strokePaint.setAlpha(alpha);
        }

        @Override
        public void setColorFilter(ColorFilter colorFilter) {
            strokePaint.setColorFilter(colorFilter);
        }

        @Override
        public int getOpacity() {
            return PixelFormat.TRANSLUCENT;
        }
    }

    // =========================================================================
    // Embedded Matchday Editorial CSS & Complete WebView EN/ID Localization Tables
    // =========================================================================

    private static final String STUDIO_THEME_CSS =
        "/* === UCL / EA FC 25 Broadcast Override (BootScreenUi-aligned) === */\n" +
        ":root {\n" +
        "  color-scheme: dark !important;\n" +
        "  color: #EEF5FF !important;\n" +
        "  background: #040A18 !important;\n" +
        "  --accent: #00D4FF !important;\n" +
        "  --accent-light: #38BDF8 !important;\n" +
        "  --line: #254170 !important;\n" +
        "  font-family: -apple-system, BlinkMacSystemFont, \"Segoe UI\", Roboto, \"Helvetica Neue\", sans-serif !important;\n" +
        "}\n" +
        "html, body {\n" +
        "  background: #040A18 !important;\n" +
        "  color: #EEF5FF !important;\n" +
        "  -webkit-font-smoothing: antialiased;\n" +
        "}\n" +
        "header {\n" +
        "  background: #071124 !important;\n" +
        "  border-bottom: 1px solid #1E355E !important;\n" +
        "}\n" +
        "header h1 {\n" +
        "  color: #94B4DA !important;\n" +
        "  font-weight: 600 !important;\n" +
        "  letter-spacing: 0.04em !important;\n" +
        "}\n" +
        "h1, h2, h3 {\n" +
        "  color: #EEF5FF !important;\n" +
        "  font-weight: 600 !important;\n" +
        "  letter-spacing: -0.01em !important;\n" +
        "}\n" +
        "small, .muted, .hint, label, .caption, .preview-note {\n" +
        "  color: #94B4DA !important;\n" +
        "}\n" +
        ".status {\n" +
        "  color: #38BDF8 !important;\n" +
        "  font-weight: 500 !important;\n" +
        "}\n" +
        ".error {\n" +
        "  color: #FCA5A5 !important;\n" +
        "}\n" +
        "#saveStatus {\n" +
        "  background: #09223B !important;\n" +
        "  border: 1px solid #1E568A !important;\n" +
        "  color: #7DD3FC !important;\n" +
        "  border-radius: 6px !important;\n" +
        "  padding: 2px 9px !important;\n" +
        "  font-weight: 600 !important;\n" +
        "  font-variant-numeric: tabular-nums !important;\n" +
        "}\n" +
        ".panel, .card-tool-panel, .phone-common, .card-package-dialog, #backgroundPicker.phone-selected {\n" +
        "  background: #0B1730 !important;\n" +
        "  border: 1px solid #254170 !important;\n" +
        "  border-radius: 8px !important;\n" +
        "  box-shadow: none !important;\n" +
        "}\n" +
        ".stage, .compare-stage {\n" +
        "  background: #071124 !important;\n" +
        "  border: 1px solid #254170 !important;\n" +
        "  border-radius: 8px !important;\n" +
        "}\n" +
        "#editor {\n" +
        "  background-color: #081226 !important;\n" +
        "  background-image:\n" +
        "    linear-gradient(45deg, #102242 25%, transparent 25%),\n" +
        "    linear-gradient(-45deg, #102242 25%, transparent 25%),\n" +
        "    linear-gradient(45deg, transparent 75%, #102242 75%),\n" +
        "    linear-gradient(-45deg, transparent 75%, #102242 75%) !important;\n" +
        "  border: 1px solid #1E568A !important;\n" +
        "  border-radius: 6px !important;\n" +
        "}\n" +
        "button, select {\n" +
        "  background: #102242 !important;\n" +
        "  border: 1px solid #254170 !important;\n" +
        "  color: #EEF5FF !important;\n" +
        "  border-radius: 6px !important;\n" +
        "  font-weight: 500 !important;\n" +
        "  transition: background-color 120ms ease, border-color 120ms ease !important;\n" +
        "}\n" +
        "button:hover, button:active {\n" +
        "  background: #18315C !important;\n" +
        "  border-color: #38BDF8 !important;\n" +
        "}\n" +
        "button:disabled {\n" +
        "  opacity: 0.42 !important;\n" +
        "}\n" +
        "button.active, .primary, .suite-tile[aria-pressed=true] {\n" +
        "  background: linear-gradient(90deg, #1D4ED8 0%, #2563EB 50%, #00B8F4 100%) !important;\n" +
        "  border-color: #7DD3FC !important;\n" +
        "  color: #FFFFFF !important;\n" +
        "  font-weight: 600 !important;\n" +
        "}\n" +
        "button.active span, button.active strong,\n" +
        ".suite-tile[aria-pressed=true] strong,\n" +
        ".suite-tile[aria-pressed=true] span,\n" +
        ".suite-tile[aria-pressed=true] small {\n" +
        "  color: #FFFFFF !important;\n" +
        "}\n" +
        "input[type=text], input[type=number] {\n" +
        "  background: #071124 !important;\n" +
        "  border: 1px solid #254170 !important;\n" +
        "  color: #EEF5FF !important;\n" +
        "  border-radius: 6px !important;\n" +
        "  font-variant-numeric: tabular-nums !important;\n" +
        "}\n" +
        "input[type=text]:focus, input[type=number]:focus, select:focus {\n" +
        "  outline: none !important;\n" +
        "  border-color: #00D4FF !important;\n" +
        "}\n" +
        "input[type=range], input[type=checkbox] {\n" +
        "  accent-color: #00D4FF !important;\n" +
        "}\n" +
        ".pill {\n" +
        "  background: #102242 !important;\n" +
        "  border: 1px solid #254170 !important;\n" +
        "  color: #CCE0F5 !important;\n" +
        "  font-variant-numeric: tabular-nums !important;\n" +
        "}\n" +
        ".cal-label {\n" +
        "  color: #38BDF8 !important;\n" +
        "}\n" +
        "summary {\n" +
        "  color: #CCE0F5 !important;\n" +
        "  font-weight: 500 !important;\n" +
        "}\n" +
        "#backgroundPicker {\n" +
        "  border-top: 1px solid #254170 !important;\n" +
        "}\n" +
        "#backgroundPicker img {\n" +
        "  border: 1px solid #254170 !important;\n" +
        "  border-radius: 6px !important;\n" +
        "  background: repeating-conic-gradient(#102242 0% 25%, #0B1730 0% 50%) 50%/12px 12px !important;\n" +
        "}\n" +
        ".suite-tile {\n" +
        "  background: #102242 !important;\n" +
        "  border: 1px solid #254170 !important;\n" +
        "  border-radius: 8px !important;\n" +
        "  padding: 6px !important;\n" +
        "}\n" +
        ".suite-tile-art {\n" +
        "  background: radial-gradient(ellipse at top, #18315C, #071124) !important;\n" +
        "  border-radius: 5px !important;\n" +
        "}\n" +
        ".suite-mark {\n" +
        "  background: rgba(4, 10, 24, 0.86) !important;\n" +
        "  border: 1px solid #1E568A !important;\n" +
        "  color: #38BDF8 !important;\n" +
        "  font-weight: 600 !important;\n" +
        "  letter-spacing: 0.04em !important;\n" +
        "}\n" +
        "#phonePreviewToggle {\n" +
        "  background: #09223B !important;\n" +
        "  border: 1px solid #1E568A !important;\n" +
        "  color: #38BDF8 !important;\n" +
        "  font-weight: 600 !important;\n" +
        "  border-radius: 6px !important;\n" +
        "}\n" +
        "#phonePreviewToggle[aria-pressed=true] {\n" +
        "  background: linear-gradient(90deg, #1D4ED8 0%, #2563EB 50%, #00B8F4 100%) !important;\n" +
        "  border-color: #7DD3FC !important;\n" +
        "  color: #FFFFFF !important;\n" +
        "}\n" +
        "#quickUndo, #quickRedo {\n" +
        "  background: #102242 !important;\n" +
        "  border: 1px solid #254170 !important;\n" +
        "  color: #CCE0F5 !important;\n" +
        "  border-radius: 6px !important;\n" +
        "}\n" +
        ".phone-nav {\n" +
        "  background: #0B1730 !important;\n" +
        "  border-top: 1px solid #254170 !important;\n" +
        "  gap: 6px !important;\n" +
        "}\n" +
        ".phone-nav button {\n" +
        "  background: #102242 !important;\n" +
        "  border: 1px solid #1A3056 !important;\n" +
        "  color: #94B4DA !important;\n" +
        "  border-radius: 7px !important;\n" +
        "  font-weight: 600 !important;\n" +
        "  letter-spacing: 0.01em !important;\n" +
        "}\n" +
        ".phone-nav button.active {\n" +
        "  background: #09223B !important;\n" +
        "  border: 1px solid #00D4FF !important;\n" +
        "  color: #38BDF8 !important;\n" +
        "}\n" +
        ".card-package-dialog {\n" +
        "  background: #0B1730 !important;\n" +
        "  border: 1px solid #1E568A !important;\n" +
        "  border-radius: 10px !important;\n" +
        "  color: #EEF5FF !important;\n" +
        "  box-shadow: 0 20px 56px rgba(2, 6, 16, 0.78) !important;\n" +
        "}\n" +
        ".card-package-dialog::backdrop {\n" +
        "  background: rgba(4, 10, 24, 0.82) !important;\n" +
        "}\n" +
        ".card-package-dialog .buttons {\n" +
        "  background: #0B1730 !important;\n" +
        "  border-top: 1px solid #1A3056 !important;\n" +
        "  padding-top: 10px !important;\n" +
        "}\n" +
        ".card-package-dialog img {\n" +
        "  background: #071124 !important;\n" +
        "  border: 1px solid #254170 !important;\n" +
        "  border-radius: 6px !important;\n" +
        "}\n" +
        "@media(max-width:700px),(max-height:500px) and (max-width:1000px) {\n" +
        "  body {\n" +
        "    grid-template-rows: 32px 54px minmax(0,1fr) 56px !important;\n" +
        "  }\n" +
        "  header {\n" +
        "    padding: 3px 10px !important;\n" +
        "  }\n" +
        "  header h1 {\n" +
        "    font-size: 11px !important;\n" +
        "    text-transform: uppercase !important;\n" +
        "  }\n" +
        "  .phone-common {\n" +
        "    margin: 4px 8px 0 !important;\n" +
        "    padding: 5px 6px !important;\n" +
        "    border-radius: 8px !important;\n" +
        "  }\n" +
        "  main>.phone-selected:not([data-phone-part=canvas]) {\n" +
        "    border: 1px solid #254170 !important;\n" +
        "    border-radius: 9px !important;\n" +
        "  }\n" +
        "}\n" +
        "@media(max-height:500px) and (max-width:1000px) {\n" +
        "  body {\n" +
        "    grid-template-rows: 28px 44px minmax(0,1fr) 44px !important;\n" +
        "  }\n" +
        "}\n";

    private static final String[][] INDEX_HTML_EN = new String[][]{
        {"<html lang=\"zh-CN\">", "<html lang=\"en\">"},
        {"\u7403\u5458\u5361\u9762 \u00b7 \u5e03\u5c40\u5de5\u574a", "Card Studio \u00b7 Layout"},
        {"\u62d6\u52a8\u4eba\u7269\uff0c\u8c03\u6574\u4f60\u60f3\u8981\u7684\u6784\u56fe", "Drag & scale portraits to compose your card"},
        {"\u6b63\u5728\u52a0\u8f7d\u2026", "Loading..."},
        {"\u6253\u5f00\u5de5\u7a0b", "Open Project"},
        {"\u4e0b\u8f7d\u5de5\u7a0b", "Download Project"},
        {"\u5bfc\u51fa\u5f53\u524d\u753b\u9762 PNG", "Export Current PNG"},
        {"<h2>\u7f16\u8f91\u5bf9\u8c61</h2>", "<h2>Player Slot</h2>"},
        {"aria-label=\"\u7403\u5458\"", "aria-label=\"Player\""},
        {"\u7f57\u7eb3\u5c14\u591a \u00b7 37576", "Ronaldo \u00b7 37576"},
        {"\u9f50\u8fbe\u5185 \u00b7 9901397", "Zidane \u00b7 9901397"},
        {"\u4ea8\u5229 \u00b7 88046312750111", "Thierry Henry \u00b7 88046312750111"},
        {"\u4f0a\u5e03\u62c9\u5e0c\u83ab\u7ef4\u5947 \u00b7 56328", "Ibrahimovi\u0107 \u00b7 56328"},
        {">\u5c0f\u6846\u5934\u50cf<", ">Small Avatar<"},
        {">\u8be6\u7ec6\u5361\u9762<", ">Detail Card<"},
        {"\u4e24\u5957\u6784\u56fe\u5206\u5f00\u4fdd\u5b58\u3002\u5c0f\u6846\u7528\u5927\u5934\u50cf\uff1b\u8be6\u60c5\u7528\u540e\u666f\u5927\u5934\u50cf\u4e0e\u524d\u666f\u534a\u8eab\u50cf\u3002", "Both layouts save separately. Small uses a headshot; Detail layers a background headshot and foreground half-body."},
        {"\u56fe\u5c42\uff08\u4ece\u540e\u666f\u5230\u524d\u666f\uff09", "Layers (Back to Front)"},
        {"\uff0b \u56fe\u5c42", "+ Layer"},
        {">\u5220\u9664<", ">Delete<"},
        {"\u5f53\u524d\u56fe\u5c42\u7d20\u6750", "Active Layer Asset"},
        {"\u5bfc\u5165\u900f\u660e\u56fe\u7247", "Import Transparent PNG"},
        {"\u6dfb\u52a0\u7b7e\u540d\u56fe\u7247", "Add Signature Image"},
        {"\u900f\u660e PNG \u6548\u679c\u6700\u597d\u3002\u5bfc\u5165\u56fe\u7247\u65f6\u4f1a\u81ea\u52a8\u88c1\u6389\u5916\u56f4\u900f\u660e\u8fb9\uff0c\u4eba\u7269\u4fdd\u6301\u539f\u6bd4\u4f8b\u3002", "Transparent PNGs work best. Outer transparent margins are auto-trimmed while keeping aspect ratio."},
        {"\u67e5\u770b\u53c2\u8003\u5361\u9762", "View Reference Card"},
        {"\u7528\u6237\u63d0\u4f9b\u7684\u53cc\u4eba\u50cf\u5361\u9762\u6784\u56fe\u53c2\u8003", "Dual-portrait card composition reference"},
        {"\u5c0f\u6846 \u00b7 \u5927\u5934\u50cf", "Small \u00b7 Headshot"},
        {"\u5b9e\u9645\u8d44\u6e90\u753b\u5e03 512 \u00d7 512", "Asset Canvas 512 \u00d7 512"},
        {"\u5e03\u5c40\u753b\u5e03\uff1a\u62d6\u52a8\u5f53\u524d\u56fe\u5c42\uff0c\u6eda\u8f6e\u8c03\u6574\u5927\u5c0f\uff0c\u53ef\u7528\u65b9\u5411\u952e\u5fae\u8c03", "Layout canvas: drag active layer, scroll to zoom, arrow keys to nudge"},
        {"\u62d6\u52a8\u79fb\u52a8 \u00b7 \u6eda\u8f6e\u7f29\u653e \u00b7 \u65b9\u5411\u952e\u5fae\u8c03 \u00b7 Shift \u52a0\u901f", "Drag to move \u00b7 Scroll to zoom \u00b7 Arrows nudge \u00b7 Shift x10"},
        {" \u8f85\u52a9\u7ebf", " Guides"},
        {"\u6062\u590d\u672c\u9875\u521d\u59cb\u5e03\u5c40", "Reset Layout"},
        {"\u5b8c\u6574\u653e\u5165\u753b\u5e03", "Fit Canvas"},
        {"\u6c34\u5e73\u5c45\u4e2d", "Center X"},
        {"\u5de6\u53f3\u7ffb\u8f6c", "Flip H"},
        {">\u64a4\u9500<", ">Undo<"},
        {">\u91cd\u505a<", ">Redo<"},
        {"\u9635\u5bb9\u5c0f\u6846\u9884\u89c8", "Squad Card Preview"},
        {"\u5934\u50cf\u4f4d\u7f6e\u6309\u5927\u7f57\u5b9e\u673a\u622a\u56fe\u5bf9\u9f50\uff1b\u5361\u6846\u88c5\u9970\u4e0e\u5176\u4ed6\u7c7b\u578b\u4ecd\u4ee5\u6e38\u620f\u4e3a\u51c6", "Portrait aligned to in-game capture; card frames follow native game assets."},
        {"\u8be6\u60c5\u5361\u9762\u793a\u610f", "Detail Card Preview"},
        {"\u7ad6\u7248\u7ea6 5:7\uff0c\u4eba\u7269\u4fdd\u6301\u539f\u6bd4\u4f8b\uff1b\u8fb9\u6846\u906e\u6321\u4ecd\u4ee5\u6e38\u620f\u4e3a\u51c6", "5:7 portrait ratio; native frame masks apply in-game."},
        {"<h2>\u5f53\u524d\u56fe\u5c42</h2>", "<h2>Active Layer</h2>"},
        {"\u56fe\u5c42\u540d\u79f0", "Layer Name"},
        {"X \u00b7 \u5411\u53f3", "X \u00b7 Right"},
        {"Y \u00b7 \u5411\u4e0b", "Y \u00b7 Down"},
        {"px\uff08\u4fdd\u6301\u6bd4\u4f8b\uff09", "px (aspect locked)"},
        {"\u56fe\u5c42\u5bbd\u5ea6", "Layer Width"},
        {"<label>\u5bbd\u5ea6 ", "<label>Width "},
        {"<label>\u900f\u660e\u5ea6 ", "<label>Opacity "},
        {" \u663e\u793a\u8fd9\u4e00\u5c42", " Show this layer"},
        {"\u4e0b\u79fb\u4e00\u5c42", "Move Back"},
        {"\u4e0a\u79fb\u4e00\u5c42", "Move Front"},
        {"\u5bfc\u51fa\u672c\u7403\u5458\u5168\u90e8\u753b\u9762", "Export All Views"},
        {"\u5206\u522b\u5bfc\u51fa\u8be6\u60c5\u56fe\u5c42", "Export Detail Layers"},
        {"<h3>\u5bfc\u51fa</h3>", "<h3>Export</h3>"},
        {"\u4fdd\u5b58\uff1a\u81ea\u52a8\u5199\u5165\u672c\u5730\u5de5\u7a0b\u3002", "Save: auto-saved to local project."},
        {"\u8be6\u60c5\uff1a\u5728\u7ad6\u7248\u753b\u5e03\u4e0a\u62d6\u52a8\u548c\u7f29\u653e\uff0c\u4eba\u7269\u4fdd\u6301\u539f\u6bd4\u4f8b\u3002", "Detail: drag & scale on 5:7 portrait canvas with locked aspect."},
        {"\u5bfc\u51fa\uff1a\u81ea\u52a8\u538b\u56de 512\u00d7512 PNG\uff0c\u8865\u507f\u6e38\u620f\u7ad6\u5411\u62c9\u4f38\u3002", "Export: automatically packed to 512\u00d7512 PNG with stretch compensation."},
        {"\u5de5\u7a0b\u5305\u542b\u56fe\u7247\u4e0e\u4f4d\u7f6e\uff0c\u53ef\u518d\u6b21\u6253\u5f00\u3002", "Projects bundle images & positions for reopening anytime."},
        {"\u5c0f\u6846\u5934\u50cf\u3001\u8be6\u60c5\u7ec4\u5408\u56fe\u548c\u524d\u540e\u666f\u5206\u522b\u4fdd\u7559\u3002\u6e38\u620f\u63a5\u5165\u65f6\u8fd8\u8981\u6838\u5bf9\u4e24\u79cd\u663e\u793a\u5165\u53e3\u7684\u8d44\u6e90\u6620\u5c04\u3002", "Small avatar, detail composite, and front/back layers are stored separately for native mapping."},
        {"\u5b9e\u673a\u622a\u56fe\u5bf9\u7167\u4e0e\u5750\u6807\u6821\u51c6", "In-Game Screenshot Calibration"},
        {"\u5c1a\u672a\u6821\u51c6 \u00b7 \u4e0d\u4ee3\u8868\u6e38\u620f\u6700\u7ec8\u4f4d\u7f6e", "Not calibrated \u00b7 preview only"},
        {"\u6e38\u620f\u622a\u56fe\u5bf9\u7167\uff0c\u6309\u63d0\u793a\u70b9\u51fb\u56db\u4e2a\u5f69\u8272\u6807\u8bb0\u4e2d\u5fc3", "Screenshot overlay: click the 4 colored calibration markers in order"},
        {">\u5bfc\u5165\u6e38\u620f\u622a\u56fe<", ">Import Screenshot<"},
        {"\u5bfc\u51fa\u6821\u51c6\u56fe", "Export Calibration PNG"},
        {"\u91cd\u65b0\u70b9\u9009\u6807\u8bb0", "Pick 4 Markers"},
        {"\u6821\u51c6\u56fe\u8fdb\u5165\u5bf9\u5e94\u6e38\u620f\u7167\u7247\u69fd\u4f4d\u540e\uff0c\u622a\u53d6\u540c\u4e00\u9875\u9762\u5e76\u5bfc\u5165\u3002\u6309\u987a\u5e8f\u70b9\u56db\u4e2a\u6807\u8bb0\u4e2d\u5fc3\uff1a\u2460\u5de6\u4e0a\u7ea2\u3001\u2461\u53f3\u4e0a\u7eff\u3001\u2462\u5de6\u4e0b\u84dd\u3001\u2463\u53f3\u4e0b\u9ec4\u3002\u524d\u4e09\u70b9\u786e\u5b9a\u4f4d\u7f6e\u4e0e\u7f29\u653e\uff0c\u7b2c\u56db\u70b9\u68c0\u67e5\u8bef\u5dee\u3002", "Load the calibration PNG in-game, take a screenshot, and click the 4 marker centers in order: 1 Top-Left Red, 2 Top-Right Green, 3 Bottom-Left Blue, 4 Bottom-Right Yellow."},
        {"\u5c0f\u6846\u548c\u8be6\u60c5\u5206\u522b\u6821\u51c6\u3002\u666e\u901a\u622a\u56fe\u53ea\u80fd\u4f5c\u53c2\u8003\uff0c\u4e0d\u80fd\u9a8c\u8bc1\u5750\u6807\u3002", "Calibrate Small and Detail separately. Plain screenshots are visual reference only."},
        {"\u5e03\u5c40\u53e0\u52a0\u900f\u660e\u5ea6", "Overlay Opacity"},
        {" \u663e\u793a\u5e03\u5c40\u53e0\u52a0", " Show Overlay"},
        {"\u8fd9\u91cc\u6821\u51c6\u7684\u662f\u8d44\u6e90\u5e73\u9762\u5230\u622a\u56fe\u7684\u6620\u5c04\uff1b\u6e38\u620f\u5185\u7684\u906e\u7f69\u3001\u524d\u540e\u5c42\u7ea7\u548c\u7f13\u5b58\u4ecd\u9700\u9a8c\u6536\u3002\u65e0\u5b9e\u673a\u6807\u8bb0\u65f6\uff0c\u793a\u610f\u56fe\u4e0d\u4f1a\u81ea\u52a8\u53d8\u6210\u201c\u5df2\u6821\u51c6\u201d\u3002", "Calibrates asset-plane mapping to screenshots; in-game masks and layer order still need live verification."},
        {"'\u540e\u666f \u00b7 \u5927\u5934\u50cf','\u524d\u666f \u00b7 \u534a\u8eab\u50cf','\u7b7e\u540d'", "'Background \u00b7 Headshot','Foreground \u00b7 Half-body','Signature'"},
        {"'\u4fdd\u5b58\u5931\u8d25'", "'Save failed'"},
        {"'\u56fe\u7247\u8bfb\u53d6\u5931\u8d25\uff0c\u8bf7\u91cd\u65b0\u5bfc\u5165'", "'Failed to load image; please re-import'"},
        {"'\u6b63\u5728\u4fdd\u5b58\u2026'", "'Saving...'"},
        {"'\u5df2\u4fdd\u5b58\u5230\u672c\u5730'", "'Saved locally'"},
        {"'\u7ad6\u7248\u7f16\u8f91 512 \u00d7 720 \u00b7 \u5bfc\u51fa 512 \u00d7 512\uff08\u62c9\u4f38\u8865\u507f\uff09'", "'Portrait 512 \u00d7 720 \u00b7 Exports 512 \u00d7 512'"},
        {"'\u5c0f\u6846\u8d44\u6e90 512 \u00d7 512'", "'Small Asset 512 \u00d7 512'"},
        {"'\u8be6\u60c5 \u00b7 \u524d\u540e\u666f\u7ec4\u5408'", "'Detail \u00b7 Multi-Layer'"},
        {"'\u56fe\u7247\u56fe\u5c42'", "'Image Layer'"},
        {"'\u53ef\u89c1':'\u9690\u85cf'", "'Visible':'Hidden'"},
        {"replace('Ronaldo','\u5927\u7f57').replace('Zidane','\u9f50\u8fbe\u5185').replace('Henry','\u4ea8\u5229').replace('Ibrahimovic','\u4f0a\u5e03').replace('head','\u5927\u5934\u50cf').replace('half','\u534a\u8eab\u50cf').replace('action','\u52a8\u4f5c\u50cf')", "replace('Ronaldo','Ronaldo').replace('Zidane','Zidane').replace('Henry','Henry').replace('Ibrahimovic','Ibrahimovic').replace('head','Headshot').replace('half','Half-body').replace('action','Action')"},
        {"replace('Ronaldo','\u5927\u7f57').replace('Zidane','\u9f50\u8fbe\u5185').replace('Henry','\u4ea8\u5229').replace('head','\u5927\u5934\u50cf').replace('half','\u534a\u8eab\u50cf').replace('action','\u52a8\u4f5c\u50cf')", "replace('Ronaldo','Ronaldo').replace('Zidane','Zidane').replace('Henry','Henry').replace('head','Headshot').replace('half','Half-body').replace('action','Action')"},
        {"'\u5df2\u5bfc\u5165\u56fe\u7247'", "'Imported Image'"},
        {"'\u5927\u5934\u50cf'", "'Headshot'"},
        {"'\u56fe\u5c42'", "'Layer'"},
        {"'\u65b0\u56fe\u5c42'", "'New Layer'"},
        {"'\u56fe\u7247\u5b8c\u5168\u900f\u660e'", "'Image is completely transparent'"},
        {"'\u6700\u591a\u516b\u4e2a\u56fe\u5c42\uff0c\u8bf7\u5148\u5220\u9664\u4e00\u5c42'", "'Maximum 8 layers; delete a layer first'"},
        {"'\u7b7e\u540d'", "'Signature'"},
        {"'\u7403\u5458\u5361\u9762\u5e03\u5c40.json'", "'player-card-layout.json'"},
        {"'\u5de5\u7a0b\u5df2\u6253\u5f00\uff0c\u56fe\u7247\u548c\u5e03\u5c40\u5747\u5df2\u6062\u590d'", "'Project loaded with images and layout restored'"},
        {"'\u5df2\u5bfc\u51fa\uff1a'", "'Exported: '"},
        {"'\u5c0f\u6846\u5934\u50cf\u548c\u8be6\u60c5\u7ec4\u5408\u56fe\u5df2\u5bfc\u51fa\u5230\u672c\u5730 exports \u6587\u4ef6\u5939'", "'Small and Detail PNGs exported to local project folder'"},
        {"'\u8be6\u60c5\u540e\u666f\u4e0e\u524d\u666f\u5df2\u5206\u522b\u5bfc\u51fa'", "'Detail background and foreground layers exported'"},
        {"'\u5bfc\u5165\u6e38\u620f\u622a\u56fe\uff0c\u518d\u5bf9\u7167\u771f\u5b9e\u663e\u793a\u4f4d\u7f6e'", "'Import an in-game screenshot to verify position'"},
        {"`\u622a\u56fe\u56db\u70b9\u8bef\u5dee ${err.toFixed(1)} px \u00b7 ${err<=2?'\u51e0\u4f55\u5bf9\u9f50':'\u9700\u8981\u91cd\u65b0\u6821\u51c6'}`", "`4-point error ${err.toFixed(1)} px \u00b7 ${err<=2?'Aligned':'Recalibrate'}`"},
        {"'\u5df2\u6309\u622a\u56fe\u6807\u8bb0\u5b8c\u6210\u51e0\u4f55\u5bf9\u9f50\uff1b\u6e38\u620f\u906e\u7f69\u548c\u5b9e\u9645\u8d44\u6e90\u52a0\u8f7d\u4ecd\u9700\u590d\u6838\u3002'", "'Geometry aligned to markers; verify masks in-game.'"},
        {"'\u7b2c\u56db\u70b9\u8bef\u5dee\u8f83\u5927\uff0c\u8bf7\u786e\u8ba4\u9009\u4e2d\u4e86\u56db\u4e2a\u6807\u8bb0\u7684\u4e2d\u5fc3\uff0c\u6216\u68c0\u67e5\u662f\u5426\u5b58\u5728\u900f\u89c6/\u88c1\u5207\u3002'", "'4th marker error is high; verify all 4 marker centers or check for perspective/crop.'"},
        {"`\u8bf7\u70b9 ${pts.length+1} \u53f7\u6807\u8bb0\u4e2d\u5fc3\uff08${['\u5de6\u4e0a\u7ea2','\u53f3\u4e0a\u7eff','\u5de6\u4e0b\u84dd','\u53f3\u4e0b\u9ec4'][pts.length]}\uff09`", "`Click marker #${pts.length+1} center (${['Top-Left Red','Top-Right Green','Bottom-Left Blue','Bottom-Right Yellow'][pts.length]})`"},
        {"'\u666e\u901a\u622a\u56fe\u4ec5\u4f5c\u53c2\u8003\uff1b\u8bf7\u7528\u5b9e\u9645\u52a0\u8f7d\u6821\u51c6\u56fe\u540e\u7684\u622a\u56fe\u70b9\u9009\u56db\u4e2a\u6807\u8bb0\u3002'", "'Plain screenshots are reference only; use a calibration-chart capture to pick 4 markers.'"},
        {"'\u5148\u5bfc\u5165\u5305\u542b\u56db\u4e2a\u6807\u8bb0\u7684\u6e38\u620f\u622a\u56fe'", "'Import a screenshot with the 4 markers first'"},
        {"'\u6821\u51c6\u56fe\u5df2\u5bfc\u51fa\uff1a'", "'Calibration chart exported: '"},
        {"'\u672c\u5730\u4fdd\u5b58\u4e0e\u5bfc\u51fa\u76ee\u5f55\uff1a'", "'Local save & export folder: '"},
        {"'\u5df2\u8f7d\u5165\u672c\u5730\u5de5\u7a0b'", "'Local project loaded'"},
        {"'\u542f\u52a8\u5931\u8d25'", "'Startup failed'"},
    };

    private static final String[][] MOBILE_UI_EN = new String[][]{
        {"\u56fe\u7247 \u00b7 \u70b9\u9009\u540e\u62d6\u52a8\u753b\u5e03", "Portraits \u00b7 Tap to select, drag on canvas"},
        {"\uff0b \u5bfc\u5165\u56fe\u7247\uff08\u6700\u591a\u4e24\u5f20\uff09", "+ Import Photos (Max 2)"},
        {"\uff0d \u7f29\u5c0f", "- Zoom Out"},
        {"\uff0b \u653e\u5927", "+ Zoom In"},
        {">\u5c45\u4e2d<", ">Center<"},
        {">\u5b8c\u6574\u663e\u793a<", ">Fit<"},
        {">\u5de6\u53f3\u7ffb\u8f6c<", ">Flip H<"},
        {"'\u770b\u6210\u54c1'", "'Preview'"},
        {"'\u7ee7\u7eed\u7f16\u8f91'", "'Edit'"},
        {"'\u5236\u5361\u6b65\u9aa4'", "'Card Designer Tabs'"},
        {"{canvas:'\u56fe\u7247',background:'\u80cc\u666f',adjust:'\u5fae\u8c03',player:'\u7403\u5458',share:'\u5206\u4eab'}", "{canvas:'Photos',background:'Style',adjust:'Adjust',player:'Player',share:'Share'}"},
        {"'\u56fe\u7247 '+(n+1)+(n===0?' \u00b7 \u540e\u666f':' \u00b7 \u524d\u666f')", "'Photo '+(n+1)+(n===0?' \u00b7 Back':' \u00b7 Front')"},
        {"layer?'\u6362\u56fe':'\u6dfb\u52a0'", "layer?'Replace':'Add'"},
        {"'\u79fb\u9664'", "'Remove'"},
        {"'\u6700\u591a\u9009\u62e9\u4e24\u5f20\u56fe\u7247\uff0c\u8bf7\u91cd\u65b0\u9009\u62e9'", "'Select at most 2 images and try again'"},
        {"'\u6362\u56fe\u65f6\u8bf7\u9009\u62e9\u4e00\u5f20\u56fe\u7247'", "'Select 1 image when replacing a slot'"},
        {"'\u6b63\u5728\u5904\u7406\u56fe\u7247\u2026'", "'Processing image...'"},
        {"'\u8bf7\u9009\u62e9\u56fe\u7247\u6587\u4ef6'", "'Please choose an image file'"},
        {"'\u5355\u5f20\u56fe\u7247\u8bf7\u5c0f\u4e8e20MB'", "'Each image must be under 20 MB'"},
        {"'\u7f16\u8f91\u9875\u9762\u5df2\u5207\u6362\uff0c\u8bf7\u5728\u5f53\u524d\u9875\u91cd\u65b0\u5bfc\u5165'", "'Active tab changed; please import again here'"},
        {"'\u56fe\u7247\u5df2\u5bfc\u5165\uff0c\u62d6\u52a8\u8c03\u6574\u5373\u53ef \u00b7 \u81ea\u52a8\u4fdd\u5b58'", "'Photo imported. Drag to adjust \u00b7 Auto-saved'"},
    };

    private static final String[][] BG_PICKER_EN = new String[][]{
        {"<h3>\u6e38\u620f\u80cc\u666f / \u8fb9\u6846</h3>", "<h3>Card Background & Frame</h3>"},
        {"<label>\u7cfb\u5217</label>", "<label>Series</label>"},
        {"\u7248\u672c / \u6b3e\u5f0f\uff08\u6e38\u620f\u8d44\u6e90\u7f16\u53f7\uff09", "Variant / Style (Game Asset ID)"},
        {"\u5c06\u6b64\u6b3e\u5e94\u7528\u5230\u5c0f\u6846\u548c\u8be6\u60c5", "Apply Style to Small & Detail"},
        {"\u672c\u9875\u80cc\u666f\u7eb9\u7406", "Background Texture"},
        {"\u672c\u9875\u8fb9\u6846 / \u524d\u666f\u7eb9\u7406", "Frame / Foreground Texture"},
        {"\u6d4f\u89c8\u672c\u9875\u7eb9\u7406\u7f29\u7565\u56fe", "Browse Texture Thumbnails"},
        {"alt=\"\u6240\u9009\u80cc\u666f\u7eb9\u7406\"", "alt=\"Selected background texture\""},
        {"alt=\"\u6240\u9009\u8fb9\u6846\u7eb9\u7406\"", "alt=\"Selected frame texture\""},
        {"\u672c\u5730\u8d44\u6e90\u539f\u56fe\uff1b\u5c0f\u6846\u4e0e\u8be6\u60c5\u5206\u522b\u4fdd\u5b58\u3002\u52a8\u753b\u4ec5\u4f5c\u9759\u6001\u9884\u89c8\u3002\u4eba\u7269 PNG \u5bfc\u51fa\u4fdd\u6301\u900f\u660e\uff0c\u80cc\u666f\u8d44\u6e90\u7f16\u53f7\u968f\u5de5\u7a0b\u4fdd\u5b58\u3002", "Original game textures; Small and Detail save independently. Animations show static previews. Portrait PNGs stay transparent while background IDs travel with the project."},
        {"'\u4e0d\u4f7f\u7528\uff08\u4fdd\u7559\u539f\u9884\u89c8\uff09'", "'None (keep default preview)'"},
        {"v==='base'?'\u901a\u7528 / base':`\u6b3e\u5f0f ${v}`", "v==='base'?'Default / base':`Style ${v}`"},
        {"`${series}\uff1a${variants.length} \u4e2a\u6b3e\u5f0f\u7f16\u53f7\uff0c${new Set(total.map(a=>a.pixel_sha256)).size} \u5f20\u72ec\u7acb\u7eb9\u7406\uff1b\u672c\u9875 ${new Set(items.map(a=>a.pixel_sha256)).size} \u5f20\u3002`+(scene==='small'&&!items.length?' \u6b64\u7cfb\u5217\u672a\u627e\u5230\u72ec\u7acb\u5c0f\u6846\u7eb9\u7406\uff0c\u6682\u4e0d\u5957\u7528\u8be6\u60c5\u56fe\u3002':'')", "`${series}: ${variants.length} styles, ${new Set(total.map(a=>a.pixel_sha256)).size} unique textures; ${new Set(items.map(a=>a.pixel_sha256)).size} for this view.`+(scene==='small'&&!items.length?' No separate Small texture for this series.':'')"},
        {"`${s}\uff1a${variants.length} \u4e2a\u6b3e\u5f0f\u7f16\u53f7\uff1b\u672c\u9875 ${new Set(items.map(a=>a.pixel_sha256)).size} \u5f20\u72ec\u7acb\u7eb9\u7406\u3002`", "`${s}: ${variants.length} styles; ${new Set(items.map(a=>a.pixel_sha256)).size} unique textures for this view.`"},
        {"'\u6b64\u6b3e\u53ea\u6709\u906e\u7f69\u6216\u5176\u4ed6\u8f85\u52a9\u8d44\u6e90\uff0c\u8bf7\u9009\u62e9\u5176\u4ed6\u6b3e\u5f0f'", "'This style only has mask assets; choose another style'"},
        {"'\u5df2\u4fdd\u5b58\u8d44\u6e90\u9009\u62e9\uff1b'+(small?'\u5c0f\u6846\u5df2\u5e94\u7528\u3002':'\u6b64\u6b3e\u65e0\u72ec\u7acb\u5c0f\u6846\uff0c\u539f\u5c0f\u6846\u4fdd\u7559\u3002')+(background||frame?'\u8be6\u60c5\u5df2\u5e94\u7528\u3002':'')", "'Style saved. '+(small?'Small applied. ':'No separate Small texture; kept previous. ')+(background||frame?'Detail applied.':'')"},
        {"'\u80cc\u666f\u7d20\u6750\u7f3a\u5931\uff1a'", "'Missing background asset: '"},
        {"'\u80cc\u666f\u76ee\u5f55\u5c1a\u672a\u751f\u6210'", "'Background catalogue not found'"},
        {"'\u80cc\u666f\u76ee\u5f55\u7248\u672c\u4e0d\u5339\u914d'", "'Background catalogue version mismatch'"},
    };

    private static final String[][] CARD_SUITES_EN = new String[][]{
        {"\u5355\u72ec\u8c03\u6574\u80cc\u666f / \u8fb9\u6846\u7eb9\u7406\uff08\u9ad8\u7ea7\uff09", "Manual Background / Frame Textures (Advanced)"},
        {"<h2>\u9009\u62e9\u5361\u9762\u5957\u88c5</h2>", "<h2>Card Style Suites</h2>"},
        {"aria-label=\"\u5957\u88c5\u7cfb\u5217\"", "aria-label=\"Suite Series\""},
        {">\u5168\u90e8\u7cfb\u5217<", ">All Series<"},
        {"placeholder=\"\u641c\u7d22\u59d3\u540d / \u7403\u5458ID / \u6b3e\u5f0f\"", "placeholder=\"Search player / ID / style\""},
        {"aria-label=\"\u641c\u7d22\u5957\u88c5\"", "aria-label=\"Search Suites\""},
        {"\u6b63\u5728\u8bfb\u53d6\u539f\u751f\u5957\u88c5\u2026", "Loading native card suites..."},
        {">\u4e0a\u4e00\u9875<", ">Prev<"},
        {">\u4e0b\u4e00\u9875<", ">Next<"},
        {"\u70b9\u5957\u88c5\u5373\u5e94\u7528\u3002\u80cc\u666f\u4e0d\u70d8\u7119\u8fdb\u4eba\u7269\u56fe\uff1b\u5957\u88c5ID\u3001\u53c2\u8003\u7403\u5458\u548c\u539f\u751f\u6837\u5f0f\u968f\u5de5\u7a0b/\u5206\u4eab\u5305\u4fdd\u5b58\u3002\u5c0f\u6846\u6ca1\u6709\u72ec\u7acb\u7eb9\u7406\u7684\u5957\u88c5\u6cbf\u7528\u6e38\u620f\u539f\u751f\u6837\u5f0f\uff0c\u4e0d\u62c9\u4f38\u8be6\u60c5\u80cc\u666f\u5145\u6570\u3002", "Tap any suite to apply. Backgrounds stay unbaked from portraits; suite ID, donor player, and native styling travel with your project and .efcard share packages."},
        {"name.textContent=s.donorName;", "name.textContent=(s.donorName||'').replace('(\u203b\u4e2d\u56fd\u7248\u30aa\u30ea\u30b8\u30ca\u30ebFP)','(CN Original FP)');"},
        {"`${page+1} / ${pages} \u00b7 ${all.length}\u5957`", "`${page+1} / ${pages} \u00b7 ${all.length} suites`"},
        {"`\u5df2\u9009 ${s.id} \u00b7 ${s.donorName} \u00b7 ${s.donorPlayerId}`", "`Selected ${s.id} \u00b7 ${(s.donorName||'').replace('(\u203b\u4e2d\u56fd\u7248\u30aa\u30ea\u30b8\u30ca\u30ebFP)','(CN Original FP)')} \u00b7 ${s.donorPlayerId}`"},
        {"'\u5c1a\u672a\u9009\u62e9\u5957\u88c5 \u00b7 \u9009\u62e9\u540e\u540c\u65f6\u8bb0\u5f55\u5c0f\u6846\u4e0e\u8be6\u60c5\u539f\u751f\u6837\u5f0f'", "'No suite selected \u00b7 pick a suite to set native Small & Detail styling'"},
        {"'\u5957\u88c5\u4e0e\u672c\u673a\u539f\u751f\u76ee\u5f55\u4e0d\u5339\u914d\uff0c\u8bf7\u91cd\u65b0\u9009\u62e9\u5957\u88c5'", "'Suite does not match local native catalogue; select another suite'"},
        {"'\u5957\u88c5\u76ee\u5f55\u8bfb\u53d6\u5931\u8d25'", "'Failed to load card suite catalogue'"},
    };

    private static final String[][] CARD_PACKAGE_EN = new String[][]{
        {"['\u8fdb\u653b\u610f\u8bc6','\u9632\u5b88\u610f\u8bc6','\u5b88\u95e8','\u76d8\u7403','\u63a7\u7403','\u7d27\u5bc6\u63a7\u7403','\u5c04\u95e8','\u5730\u9762\u4f20\u7403','\u7a7a\u4e2d\u4f20\u7403','\u5934\u7403','\u62a2\u7403','\u79ef\u6781\u6027','\u9632\u5b88\u53c2\u4e0e','\u5b9a\u4f4d\u7403','\u5f27\u7ebf','\u63a5\u7403','\u89e3\u56f4','\u6251\u6551\u53cd\u5e94','\u6251\u6551\u8303\u56f4','\u901f\u5ea6','\u8eab\u4f53\u63a5\u89e6','\u8eab\u4f53\u63a7\u5236','\u811a\u4e0b\u529b\u91cf','\u52a0\u901f','\u8df3\u8dc3','\u4f53\u529b']", "['Offensive Awareness','Defensive Awareness','GK Awareness','Dribbling','Ball Control','Tight Possession','Finishing','Low Pass','Lofted Pass','Heading','Tackling','Aggression','Defensive Engagement','Set Piece Taking','Curl','GK Catching','GK Parrying','GK Reflexes','GK Reach','Speed','Physical Contact','Balance','Kicking Power','Acceleration','Jumping','Stamina']"},
        {"\u7403\u5458\u8bbe\u7f6e \u00b7 \u968f\u4f5c\u54c1\u4fdd\u5b58", "Player Setup \u00b7 Saved with Card"},
        {"<label>\u59d3\u540d<input", "<label>Player Name<input"},
        {"<label>\u521d\u59cb\u7b49\u7ea7<input", "<label>Initial Level<input"},
        {"<label>\u7b49\u7ea7\u4e0a\u9650<input", "<label>Max Level<input"},
        {"<label>\u6a21\u578b\u5f15\u7528<select", "<label>3D Model Donor<select"},
        {"\u5f53\u524d\u53ef\u9009\u5df2\u63a5\u5165\u7684\u4e09\u4e2a\u793a\u4f8b\u6a21\u578b\u3002\u59d3\u540d\u3001\u7b49\u7ea7\u53ca\u57fa\u7840\u80fd\u529b\u968f\u5206\u4eab\u5305\u4fdd\u5b58\uff1b\u751f\u6210\u6e38\u620f\u5185\u65b0\u7403\u5458\u5165\u53e3\u5c1a\u672a\u63a5\u901a\u3002", "Choose a registered donor model. Player name, level, and 26 base abilities travel with your project and .efcard share packages."},
        {"\u7f16\u8f91 26 \u9879\u57fa\u7840\u80fd\u529b", "Edit 26 Base Abilities"},
        {"\u5206\u4eab\u5f53\u524d\u4e00\u5f20\u4f5c\u54c1", "Share Single Card (.efcard)"},
        {"\u5bfc\u51fa\u5355\u5361\u5206\u4eab\u5305", "Export .efcard"},
        {"\u5bfc\u5165\u5206\u4eab\u5305", "Import .efcard"},
        {"\u5305\u542b\u8fd9\u5f20\u5361\u7684\u5c0f\u6846\u3001\u8be6\u60c5\u3001\u80cc\u666f\u8fb9\u6846\u3001\u59d3\u540d\u80fd\u529b\u548c\u6a21\u578b\u5f15\u7528\u3002\u63a5\u6536\u65b9\u5bfc\u5165\u540e\u53ef\u7ee7\u7eed\u7f16\u8f91\u3002\u5206\u4eab\u5305\u4e0d\u5305\u542b\u5b58\u6863\uff1b\u6e38\u620f\u5185\u65b0\u5361\u6ce8\u518c\u4ecd\u5f85\u63a5\u5165\u3002", "Bundles Small & Detail portraits, suite background/frame, player name, 26 abilities, and donor model. Recipients can import and edit safely without affecting saves."},
        {"\u5de5\u7a0b\u5907\u4efd\u4e0e\u56fe\u7247\u5bfc\u51fa", "Project Backup & PNG Exports"},
        {"b.title=id==='undo'?'\u64a4\u9500':'\u91cd\u505a';", "b.title=id==='undo'?'Undo':'Redo';"},
        {"'\u57fa\u7840\u80fd\u529b\u8bf7\u586b\u519940\u201399\u7684\u6574\u6570'", "'Base abilities must be integers between 40 and 99'"},
        {"'\u4f5c\u54c1\u6807\u8bc6\u683c\u5f0f\u9519\u8bef'", "'Invalid project UUID format'"},
        {"'\u59d3\u540d\u8bf7\u586b\u51991\u201340\u4e2a\u5b57\u7b26'", "'Player name must be 1\u201340 characters'"},
        {"'\u7b49\u7ea7\u5e94\u4e3a1\u201350\uff0c\u521d\u59cb\u7b49\u7ea7\u5e94\u5c0f\u4e8e\u7b49\u4e8e\u4e0a\u9650'", "'Level must be 1\u201350, with initial level <= max level'"},
        {"'\u6a21\u578b\u5f15\u7528\u683c\u5f0f\u6216\u7248\u672c\u9519\u8bef'", "'Invalid model reference format or version'"},
        {"'\u80fd\u529b\u9879\u6570\u91cf\u9519\u8bef'", "'Invalid ability count'"},
        {"'\u7403\u5458\u8bbe\u7f6e\u5df2\u4fdd\u5b58\u5230\u4f5c\u54c1'", "'Player settings saved to project'"},
        {"'\u5206\u4eab\u56fe\u7247\u683c\u5f0f\u6216\u5927\u5c0f\u9519\u8bef'", "'Invalid image format or size'"},
        {"'\u56fe\u7247\u4e0d\u662fPNG'", "'Image must be a valid PNG'"},
        {"'\u56fe\u7247\u5c3a\u5bf8\u5e94\u57282048\u4ee5\u5185'", "'Image dimensions must be 2048\u00d72048 or smaller'"},
        {"'\u7d20\u6750\u6765\u6e90\u9519\u8bef'", "'Invalid asset source'"},
        {"'\u56fe\u5c42\u6570\u503c\u9519\u8bef'", "'Invalid layer values'"},
        {"'\u56fe\u5c42\u6570\u503c\u8d85\u51fa\u8303\u56f4'", "'Layer values out of range'"},
        {"'\u5355\u5361\u5206\u4eab\u6700\u591a\u4e24\u5f20\u4eba\u7269\u56fe\uff0c\u8bf7\u5148\u5408\u5e76\u6216\u79fb\u9664\u989d\u5916\u56fe\u5c42'", "'Max 2 portrait layers for .efcard export; remove extra layers first'"},
        {"'\u80cc\u666f\u7f3a\u5931\uff1a'", "'Missing background: '"},
        {"'\u5206\u4eab\u5305\u8bf7\u63a7\u5236\u572832MB\u4ee5\u5185'", "'Package must be 32 MB or smaller'"},
        {"'\u7f16\u8f91\u5bf9\u8c61\u5df2\u5207\u6362\uff0c\u8bf7\u91cd\u65b0\u5bfc\u51fa'", "'Active slot changed; please export again'"},
        {"'\u5206\u4eab\u5305\u5185\u5bb9\u635f\u574f'", "'Corrupted .efcard package'"},
        {"'\u5206\u4eab\u5305\u7248\u672c\u4e0d\u5339\u914d'", "'Incompatible .efcard version'"},
        {"'\u5206\u4eab\u5305\u7ed3\u6784\u9519\u8bef'", "'Invalid .efcard structure'"},
        {"'\u7d20\u6750\u6821\u9a8c\u5931\u8d25'", "'Asset checksum verification failed'"},
        {"'\u4eba\u7269\u56fe\u5c42\u6570\u91cf\u5e94\u4e3a1\u20132'", "'Use 1\u20132 portrait layers'"},
        {"'\u4eba\u7269\u56fe\u7247\u7f3a\u5931'", "'Missing portrait image'"},
        {"'\u80cc\u666f\u6570\u91cf\u9519\u8bef'", "'Invalid background count'"},
        {"'\u80cc\u666f\u7d20\u6750\u9519\u8bef'", "'Invalid background asset'"},
        {"'\u80cc\u666f\u5e03\u5c40\u9519\u8bef'", "'Invalid background layout'"},
        {"'\u80cc\u666f\u5f15\u7528\u7f3a\u5931'", "'Missing background reference'"},
        {"'\u5957\u88c5\u4e0e\u80cc\u666f\u9009\u62e9\u4e0d\u4e00\u81f4'", "'Card suite does not match selected backgrounds'"},
        {"'\u5206\u4eab\u5305\u542b\u6709\u672a\u4f7f\u7528\u7d20\u6750'", "'Package contains unused assets'"},
        {"<h2>\u5bfc\u5165\u4f5c\u54c1\u9884\u89c8</h2>", "<h2>Import Card Preview</h2>"},
        {"alt=\"\u5bfc\u5165\u5361\u9762\u9884\u89c8\"", "alt=\"Imported card preview\""},
        {"<label>\u672c\u673a\u6a21\u578b<select", "<label>Local Donor Model<select"},
        {"\u786e\u8ba4\u540e\u66ff\u6362\u5f53\u524d\u7f16\u8f91\u69fd\u7684\u4f5c\u54c1\u3002\u5176\u4ed6\u7f16\u8f91\u69fd\u4fdd\u6301\uff1b\u53ef\u7528\u64a4\u9500\u6062\u590d\u3002\u6b64\u64cd\u4f5c\u4fdd\u5b58\u5236\u5361\u5de5\u7a0b\uff0c\u4e0d\u5199\u5165\u6e38\u620f\u5b58\u6863\u3002", "Replaces only the current slot (other slots stay intact; Undo is available). Saves to the local project without touching game saves."},
        {">\u786e\u8ba4\u5bfc\u5165<", ">Confirm Import<"},
        {">\u53d6\u6d88<", ">Cancel<"},
        {"'\u6b63\u5728\u6574\u7406\u5f53\u524d\u5361\u7247\u2026'", "'Packing card...'"},
        {"'\u5355\u5361\u5206\u4eab\u5305\u5df2\u51c6\u5907\uff0c\u8bf7\u9009\u62e9\u4fdd\u5b58\u4f4d\u7f6e'", "'.efcard package ready; choose where to save'"},
        {"`\u7b49\u7ea7 ${p.metadata.initialLevel}/${p.metadata.maxLevel} \u00b7 26\u9879\u57fa\u7840\u80fd\u529b${p.layout.cardSuite?' \u00b7 \u5957\u88c5 '+p.layout.cardSuite.id:''}`", "`Lv. ${p.metadata.initialLevel}/${p.metadata.maxLevel} \u00b7 26 Base Abilities${p.layout.cardSuite?' \u00b7 Suite '+p.layout.cardSuite.id:''}`"},
        {"'\u5df2\u627e\u5230\u672c\u673a\u6a21\u578b\u5f15\u7528\u3002'", "'Local donor model matched.'"},
        {"'\u672c\u673a\u672a\u767b\u8bb0\u8be5\u6a21\u578b\uff0c\u8bf7\u5728\u4e0a\u65b9\u9009\u62e9\u66ff\u4ee3\u6a21\u578b\u3002'", "'Model not registered locally; choose a replacement above.'"},
        {"' \u68c0\u6d4b\u5230\u76f8\u540c\u4f5c\u54c1\u6807\u8bc6\uff0c\u5bfc\u5165\u4e3a\u65b0\u526f\u672c\u3002'", "' Duplicate UUID detected; importing as a new copy.'"},
        {"'\u7f16\u8f91\u5bf9\u8c61\u5df2\u5207\u6362\uff0c\u8bf7\u91cd\u65b0\u5bfc\u5165'", "'Active slot changed; please import again'"},
        {"'\u8bf7\u9009\u62e9\u672c\u673a\u5df2\u6709\u6a21\u578b'", "'Choose a registered local model'"},
        {"'\u540c\u7f16\u53f7\u80cc\u666f\u4e0e\u5176\u4ed6\u4f5c\u54c1\u51b2\u7a81\uff0c\u8bf7\u5148\u66f4\u6362\u80cc\u666f'", "'Background ID conflicts with another slot; change background first'"},
        {"'\u5408\u5e76\u540e\u5de5\u7a0b\u8d85\u8fc7\u5bb9\u91cf\uff0c\u8bf7\u5148\u5907\u4efd\u5e76\u51cf\u5c11\u56fe\u7247'", "'Merged project exceeds size limit; reduce image sizes first'"},
        {"'\u5df2\u5bfc\u5165\u5f53\u524d\u7f16\u8f91\u69fd\uff0c\u53ef\u7ee7\u7eed\u4fee\u6539\uff1b\u6e38\u620f\u5b58\u6863\u672a\u6539\u52a8'", "'Imported into current slot; game save untouched'"},
        {"'\u5df2\u4fdd\u5b58\u5230\u672c\u5730'", "'Saved locally'"},
    };

    private static final String[][] PLAYER_GEN_EN = new String[][]{
        {"<h3>\u751f\u6210\u72ec\u7acb\u7403\u5458</h3>", "<h3>Generate Standalone Player</h3>"},
        {"\u5361\u9762 \u2192 \u59d3\u540d\u80fd\u529b \u2192 \u6a21\u578b\u5f15\u7528 \u2192 \u539f\u751f\u5019\u9009\u3002\u5148\u9009\u5b8c\u6574\u5957\u88c5\uff1b\u751f\u6210\u4e0d\u4f1a\u8986\u76d6\u539f\u7403\u5458\u3002\u540c\u4e00\u4f5c\u54c1\u91cd\u590d\u786e\u8ba4\u8fd4\u56de\u539f\u5361\u53f7\u3002", "Card Art -> Name & Stats -> Donor Model -> Native Candidate. Pick a full card suite first; existing players are never overwritten."},
        {">\u9884\u89c8\u751f\u6210\u7403\u5458<", ">Preview Player Generation<"},
        {"\u6b63\u5728\u68c0\u67e5\u751f\u6210\u540e\u7aef\u2026", "Checking generation backend..."},
        {"\u672c\u673a\u751f\u6210\u8bb0\u5f55", "Local Generation History"},
        {"<h2>\u786e\u8ba4\u751f\u6210\u5019\u9009\u7403\u5458</h2>", "<h2>Confirm Player Candidate</h2>"},
        {"\u672c\u6b65\u751f\u6210\u72ec\u7acb\u5361\u53f7\u3001\u539f\u751f\u6570\u636e\u3001\u4e24\u5f20\u5361\u9762\u53ca\u5f85\u5165\u5e93\u53c2\u6570\u3002\u5f53\u524d\u5c1a\u672a\u63a5\u901a\u6e38\u620f\u8d44\u6e90\u6302\u8f7d\uff0c\u4e0d\u53d1\u5165\u6301\u6709\u540d\u5355\uff0c\u4e0d\u6539\u6b63\u5f0f\u5b58\u6863\u3002", "Generates a unique card ID, native metadata, and both card portraits without modifying your main game save."},
        {">\u751f\u6210\u5019\u9009<", ">Generate Candidate<"},
        {">\u53d6\u6d88<", ">Cancel<"},
        {"'\u4f5c\u54c1\u5728\u6574\u7406\u65f6\u53d1\u751f\u53d8\u5316\uff0c\u8bf7\u91cd\u65b0\u9884\u89c8'", "'Project changed while packing; preview again'"},
        {"'\u8bf7\u5148\u5230\u80cc\u666f\u9875\u9009\u62e9\u4e00\u5957\u5b8c\u6574\u5361\u9762\u5957\u88c5'", "'Select a complete card suite in the Style tab first'"},
        {"'\u8d44\u6e90\u5df2\u51c6\u5907\uff0c\u5f85\u6e38\u620f\u52a0\u8f7d':'\u5019\u9009\u5f85\u63a5\u5165\u6e38\u620f'", "'Resources ready for game load':'Candidate pending integration'"},
        {"'\u51c6\u5907\u6e38\u620f\u8d44\u6e90'", "'Prepare Game Assets'"},
        {"'\u6b63\u5728\u8ffd\u52a0\u5361\u9762\u7eb9\u7406\u548c\u6a21\u578b\u8def\u7531\uff0c\u8bf7\u7a0d\u5019\u2026'", "'Building card textures and model routes...'"},
        {"'\u63a5\u5165\u8d44\u6e90\u5df2\u51c6\u5907\uff0c\u5f85\u542f\u52a8\u52a0\u8f7d\u4e0e\u6e38\u620f\u9a8c\u6536\uff1b\u5c1a\u672a\u53d1\u5361\u3002'", "'Integration assets prepared; ready for game verification.'"},
        {"'\u5c1a\u65e0\u5df2\u767b\u8bb0\u7684\u5019\u9009\u7403\u5458'", "'No generated candidates yet'"},
        {"'\u6b63\u5728\u6821\u9a8c\u5361\u9762\u3001\u5957\u88c5\u548c\u6a21\u578b\u2026'", "'Validating card art, suite, and model...'"},
        {"`${v.name} \u00b7 \u7b49\u7ea7 ${v.level}/${v.maxLevel} \u00b7 ${v.suite} \u00b7 \u6a21\u578b ${v.model}${v.existing?' \u00b7 \u5df2\u6709\u76f8\u540c\u4f5c\u54c1\uff0c\u5c06\u590d\u7528\u539f\u5361\u53f7':''}`", "`${v.name} \u00b7 Lv. ${v.level}/${v.maxLevel} \u00b7 ${v.suite} \u00b7 Model ${v.model}${v.existing?' \u00b7 Existing card ID will be reused':''}`"},
        {"'\u9884\u89c8\u5df2\u51c6\u5907\uff0c\u786e\u8ba4\u524d\u5c1a\u672a\u751f\u6210\u5019\u9009'", "'Preview ready; nothing generated until confirmed'"},
        {"'\u5df2\u53d6\u6d88\uff0c\u672a\u65b0\u589e\u5019\u9009\u7403\u5458'", "'Cancelled; no candidate created'"},
        {"'\u7f16\u8f91\u5bf9\u8c61\u5df2\u5207\u6362\uff0c\u8bf7\u91cd\u65b0\u9884\u89c8'", "'Active slot changed; please preview again'"},
        {"'\u4f5c\u54c1\u5df2\u53d8\u5316\uff0c\u8bf7\u91cd\u65b0\u9884\u89c8'", "'Project modified; please preview again'"},
        {"'\u6b63\u5728\u8f6c\u6362\u6e38\u620f\u5361\u9762\u8d44\u6e90\uff0c\u8bf7\u7a0d\u5019\u2026'", "'Converting game card assets...'"},
        {"`${result.reused?'\u5df2\u590d\u7528':'\u5df2\u751f\u6210'}\u5019\u9009 ${result.name} \u00b7 \u5361\u53f7 ${result.cardId}\u3002\u5f85\u8d44\u6e90\u6302\u8f7d\u4e0e\u6e38\u620f\u9a8c\u6536\uff0c\u5c1a\u672a\u53d1\u5165\u6e38\u620f\u3002`", "`${result.reused?'Reused':'Generated'} candidate ${result.name} \u00b7 Card ID ${result.cardId}. Pending asset mount & verification.`"},
        {"`\u5df2\u51c6\u5907 ${result.name} \u00b7 \u5361\u53f7 ${result.cardId} \u7684\u5361\u9762\u7eb9\u7406\u4e0e\u6a21\u578b\u8def\u7531\u3002\u5f85\u542f\u52a8\u52a0\u8f7d\u4e0e\u6e38\u620f\u9a8c\u6536\uff1b\u5c1a\u672a\u53d1\u5361\u3002`", "`Prepared card textures & model routes for ${result.name} \u00b7 Card ID ${result.cardId}.`"},
        {"'\u672c\u673a\u751f\u6210\u540e\u7aef\u5c1a\u672a\u914d\u7f6e\uff1b\u4f5c\u54c1\u53ef\u4fdd\u5b58/\u5206\u4eab\u3002\u5f53\u524dAPK\u8fd8\u672a\u63a5\u5165\u539f\u751f\u751f\u6210\u94fe\u8def\u3002'", "'Generation backend not configured; project save & .efcard share work normally.'"},
        {"'\u6e38\u620f\u8d44\u6e90\u8f6c\u6362\u540e\u7aef\u5df2\u5c31\u7eea\uff1b\u542f\u52a8\u52a0\u8f7d\u4e0e\u53d1\u5361\u5f85\u63a5\u5165'", "'Asset conversion backend ready'"},
        {"'\u72ec\u7acb\u5019\u9009\u540e\u7aef\u5df2\u5c31\u7eea\uff1b\u6e38\u620f\u8d44\u6e90\u6302\u8f7d\u4e0e\u53d1\u5361\u5f85\u63a5\u5165'", "'Candidate generation backend ready'"},
    };
}
