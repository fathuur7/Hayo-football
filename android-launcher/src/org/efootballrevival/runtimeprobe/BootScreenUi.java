package org.efootballrevival.runtimeprobe;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ValueAnimator;
import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.RadialGradient;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.os.Build;
import android.provider.Settings;
import android.text.Editable;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.util.DisplayMetrics;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.LinearInterpolator;
import android.view.animation.PathInterpolator;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.WeakHashMap;

public final class BootScreenUi {

    // =========================================================================
    // UCL / EA FC 25 Matchday Broadcast Palette (Unified Design System)
    // =========================================================================
    public static final int BG_CANVAS = 0xFF040A18;
    public static final int SURFACE_PRIMARY = 0xFF0B1730;
    public static final int SURFACE_INSET = 0xFF071124;
    public static final int SURFACE_ELEVATED = 0xFF102242;
    public static final int SURFACE_PRESSED = 0xFF18315C;
    public static final int SURFACE_FROSTED = 0xDB09152E;
    public static final int SURFACE_FROSTED_FEATURED = 0xE00A162E;
    public static final int SURFACE_FROSTED_TILE = 0xD80B1730;
    public static final int SURFACE_FROSTED_CHIP = 0xCC0B1730;

    public static final int BORDER_HAIRLINE = 0xFF254170;
    public static final int BORDER_SUBTLE = 0xFF1E355E;
    public static final int BORDER_CYAN_SUBTLE = 0xFF1E568A;

    public static final int ACCENT_CYAN = 0xFF00D4FF;
    public static final int ACCENT_CYAN_LIGHT = 0xFF38BDF8;
    public static final int ACCENT_CYAN_HIGHLIGHT = 0xFF7DD3FC;
    public static final int ACCENT_COBALT = 0xFF1D4ED8;
    public static final int ACCENT_COBALT_MID = 0xFF2563EB;
    public static final int ACCENT_CYAN_END = 0xFF00B8F4;
    public static final int ACCENT_CYAN_TINT = 0xFF09223B;

    // Preserved legacy token aliases mapped cleanly to UCL Broadcast colors
    public static final int BORDER_GOLD_SUBTLE = BORDER_CYAN_SUBTLE;
    public static final int ACCENT_GOLD = ACCENT_CYAN;
    public static final int ACCENT_GOLD_LIGHT = ACCENT_CYAN_LIGHT;
    public static final int ACCENT_GOLD_DARK = ACCENT_COBALT;
    public static final int ACCENT_GOLD_INK = 0xFFFFFFFF;
    public static final int ACCENT_GOLD_TINT = ACCENT_CYAN_TINT;

    public static final int INK_HERO = 0xFFF4F8FF;
    public static final int INK_PRIMARY = 0xFFEEF5FF;
    public static final int INK_SOFT = 0xFFCCE0F5;
    public static final int INK_SECONDARY = 0xFF94B4DA;
    public static final int INK_TERTIARY = 0xFF58759A;
    public static final int INK_EYEBROW_RAIL = 0xFF7FA3CE;

    public static final int STATE_READY = 0xFF00D4FF;
    public static final int STATE_READY_TEXT = 0xFF7DD3FC;
    public static final int STATE_READY_BG = 0xCC09223B;
    public static final int STATE_READY_BORDER = 0xFF1E568A;

    public static final int STATE_PENDING = 0xFFF59E0B;
    public static final int STATE_PENDING_TEXT = 0xFFFBBF24;
    public static final int STATE_PENDING_BG = 0xCC241B0B;
    public static final int STATE_PENDING_BORDER = 0xFF5C4216;

    public static final int STATE_ERROR = 0xFFEF4444;
    public static final int STATE_ERROR_TEXT = 0xFFFCA5A5;
    public static final int STATE_ERROR_BG = 0xCC2A1018;
    public static final int STATE_ERROR_BORDER = 0xFF6B2030;

    public static final int RIPPLE_DARK_SURFACE = 0x26FFFFFF;
    public static final int RIPPLE_CTA = 0x33FFFFFF;
    public static final int RIPPLE_GOLD_CTA = RIPPLE_CTA;

    // Status classification constants (package-private for isolated verification)
    static final int STATUS_READY = 0;
    static final int STATUS_CHECKING = 1;
    static final int STATUS_PENDING = 2;
    static final int STATUS_ERROR = 3;
    static final int STATUS_NEUTRAL = 4;

    // Progress banner classification constants
    static final int PROG_EMPTY = 0;
    static final int PROG_DETERMINATE = 1;
    static final int PROG_INDETERMINATE = 2;
    static final int PROG_ERROR = 3;
    static final int PROG_SUCCESS = 4;
    static final int PROG_INFO = 5;

    // Runtime APK asset paths packed under assets/hayo_ui/
    private static final String ASSET_HERO_PORTRAIT = "hayo_ui/launcher_hero_portrait.jpg";
    private static final String ASSET_HERO_LANDSCAPE = "hayo_ui/launcher_hero_landscape.jpg";
    private static final String ASSET_CREST_3D = "hayo_ui/crest_3d.png";

    // Vector icon identifiers
    private static final int ICON_CHEVRON_RIGHT = 1;
    private static final int ICON_SLIDERS = 2;
    private static final int ICON_FACE_MESH = 3;
    private static final int ICON_SAVE_VAULT = 4;
    private static final int ICON_CARD_FRAME = 5;
    private static final int ICON_WRENCH_CHECK = 6;
    private static final int ICON_INFO_DOC = 7;
    private static final int ICON_GLOBE = 8;
    private static final int ICON_ARROW_LEFT = 9;
    private static final int ICON_UPGRADE = 10;
    private static final int ICON_DEDUP = 11;
    private static final int ICON_EXPORT = 12;
    private static final int ICON_IMPORT = 13;
    private static final int ICON_GUIDE_BOOK = 14;
    private static final int ICON_EXTERNAL = 15;
    private static final int ICON_TELEGRAM = 17;

    // Brand Identity constants (HAYO FOOTBALL / SEASON 26)
    public static final String BRAND_NAME = "HAYO FOOTBALL";
    public static final String BRAND_EDITION = "HAYO 26";
    public static final String BRAND_SEASON_SHORT = "26";
    public static final String BRAND_TELEGRAM_HANDLE = "@Hayoyoyoj";
    public static final String BRAND_TELEGRAM_SHORT = "t.me/Hayoyoyoj";
    public static final long COLD_ENTRANCE_DURATION_MS = 1300L;
    public static final long LAUNCH_TRANSITION_DURATION_MS = 450L;

    private static final WeakHashMap<Activity, BootScreenUi> INSTANCES = new WeakHashMap<Activity, BootScreenUi>();
    private static final WeakHashMap<Activity, BrandEntranceView> ACTIVE_OVERLAYS = new WeakHashMap<Activity, BrandEntranceView>();
    private static final Object ASSET_LOCK = new Object();
    private static Bitmap cachedHeroPortrait;
    private static Bitmap cachedHeroLandscape;
    private static Bitmap cachedCrest3d;
    private static boolean triedHeroPortrait = false;
    private static boolean triedHeroLandscape = false;
    private static boolean triedCrest3d = false;
    private static volatile boolean coldEntrancePlayed = false;

    private final Activity activity;
    private final float density;
    private final List<View> interactiveViews = new ArrayList<View>();
    private ImageView heroBgImage;
    private ImageView topCrestImage;
    private View langChip;
    private View exportTile;
    private View backChip;
    private View statusStripBox;
    private View statusStripDot;
    private TextView statusDisplayTv;
    private View progressBannerBox;
    private BroadcastProgressView progressBarView;
    private String lastStatusText = "";
    private boolean lastManagerMode = false;

    private BootScreenUi(Activity activity) {
        this.activity = activity;
        this.density = Math.max(1.0f, activity.getResources().getDisplayMetrics().density);
    }

    // =========================================================================
    // Public Static Hook API (invoked cleanly from GatewayBootActivity.smali)
    // =========================================================================

    public static void applyWindowChrome(Activity activity) {
        if (activity == null) {
            return;
        }
        Window window = activity.getWindow();
        if (window == null) {
            return;
        }
        try {
            window.setStatusBarColor(BG_CANVAS);
            window.setNavigationBarColor(BG_CANVAS);
        } catch (Throwable ignored) {
        }
        if (Build.VERSION.SDK_INT >= 30) {
            try {
                WindowInsetsController controller = window.getInsetsController();
                if (controller != null) {
                    int lightMask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                        | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                    controller.setSystemBarsAppearance(0, lightMask);
                }
            } catch (Throwable ignored) {
            }
        }
    }

    public static Runnable cardDesignerLauncher(final Activity activity) {
        return new Runnable() {
            @Override
            public void run() {
                if (activity != null && !activity.isFinishing()) {
                    CardDesignerPanel.show(activity);
                }
            }
        };
    }

    public static TextView[] renderHome(Activity activity, String versionText, View.OnClickListener[] actions) {
        detach(activity);
        BootScreenUi ui = new BootScreenUi(activity);
        synchronized (INSTANCES) {
            INSTANCES.put(activity, ui);
        }
        return ui.buildHomeScreen(versionText, actions);
    }

    public static TextView[] renderManager(Activity activity, String versionText, View.OnClickListener[] actions) {
        detach(activity);
        BootScreenUi ui = new BootScreenUi(activity);
        synchronized (INSTANCES) {
            INSTANCES.put(activity, ui);
        }
        return ui.buildManagerScreen(versionText, actions);
    }

    public static void setInteractiveEnabled(Activity activity, boolean enabled) {
        BootScreenUi ui;
        synchronized (INSTANCES) {
            ui = INSTANCES.get(activity);
        }
        if (ui != null) {
            ui.applyEnabledAll(enabled);
        }
    }

    public static void applyIdleState(Activity activity, boolean managerMode, boolean gameEntered) {
        BootScreenUi ui;
        synchronized (INSTANCES) {
            ui = INSTANCES.get(activity);
        }
        if (ui != null) {
            if (managerMode && gameEntered) {
                ui.applyEnabledAll(false);
                ui.setViewInteractive(ui.langChip, true);
                ui.setViewInteractive(ui.exportTile, true);
                ui.setViewInteractive(ui.backChip, true);
            } else {
                ui.applyEnabledAll(true);
            }
        }
    }

    public static void styleDialog(Activity activity, AlertDialog dialog) {
        if (activity == null || dialog == null) {
            return;
        }
        float d = Math.max(1.0f, activity.getResources().getDisplayMetrics().density);
        Window win = dialog.getWindow();
        if (win != null) {
            GradientDrawable bg = new GradientDrawable();
            bg.setColor(SURFACE_PRIMARY);
            bg.setCornerRadius(10f * d);
            bg.setStroke(Math.max(1, Math.round(d)), BORDER_HAIRLINE);
            win.setBackgroundDrawable(bg);
        }
        int titleId = activity.getResources().getIdentifier("alertTitle", "id", "android");
        if (titleId != 0) {
            View tv = dialog.findViewById(titleId);
            if (tv instanceof TextView) {
                TextView titleView = (TextView) tv;
                titleView.setTextColor(INK_PRIMARY);
                titleView.setTypeface(makeTypeface(700));
                titleView.setTextSize(17.0f);
            }
        }
        View msgView = dialog.findViewById(android.R.id.message);
        if (msgView instanceof TextView) {
            TextView msg = (TextView) msgView;
            msg.setTextColor(INK_SOFT);
            msg.setTextSize(13.6f);
            msg.setLineSpacing(0f, 1.32f);
        }
        int[][] states = new int[][]{
            new int[]{android.R.attr.state_enabled},
            new int[0]
        };
        Button pos = dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        if (pos != null) {
            pos.setTextColor(new ColorStateList(states, new int[]{ACCENT_CYAN, INK_TERTIARY}));
            pos.setAllCaps(false);
            pos.setTypeface(makeTypeface(700));
        }
        int[] secondaryIds = new int[]{AlertDialog.BUTTON_NEGATIVE, AlertDialog.BUTTON_NEUTRAL};
        for (int i = 0; i < secondaryIds.length; i++) {
            Button btn = dialog.getButton(secondaryIds[i]);
            if (btn != null) {
                btn.setTextColor(new ColorStateList(states, new int[]{INK_SECONDARY, INK_TERTIARY}));
                btn.setAllCaps(false);
                btn.setTypeface(makeTypeface(500));
            }
        }
    }

    public static void detach(Activity activity) {
        if (activity == null) {
            return;
        }
        BootScreenUi prev;
        boolean emptyAfter;
        synchronized (INSTANCES) {
            prev = INSTANCES.remove(activity);
            emptyAfter = INSTANCES.isEmpty();
        }
        if (prev != null) {
            if (prev.progressBarView != null) {
                prev.progressBarView.stopAnimations();
            }
            if (prev.heroBgImage != null) {
                prev.heroBgImage.setImageDrawable(null);
                prev.heroBgImage = null;
            }
            if (prev.topCrestImage != null) {
                prev.topCrestImage.setImageDrawable(null);
                prev.topCrestImage = null;
            }
        }
        dismissActiveOverlay(activity);
        if (emptyAfter && activity.isFinishing()) {
            releaseHeroBitmapsIfIdle();
        }
    }

    /**
     * Plays the once-per-process ~1.3s UCL Midnight Navy + Electric Cyan Brand Entrance overlay.
     * Skippable on tap anywhere; automatically skipped when Android reduced-motion is enabled.
     */
    public static void playEntranceOverlay(final Activity activity) {
        if (activity == null || activity.isFinishing() || coldEntrancePlayed) {
            return;
        }
        coldEntrancePlayed = true;
        if (!areAnimationsEnabledFor(activity)) {
            return;
        }
        ViewGroup contentRoot = findContentRoot(activity);
        if (contentRoot == null) {
            return;
        }
        dismissActiveOverlay(activity);
        final float d = Math.max(1.0f, activity.getResources().getDisplayMetrics().density);
        final BrandEntranceView overlay = new BrandEntranceView(activity, d, false, null);
        synchronized (ACTIVE_OVERLAYS) {
            ACTIVE_OVERLAYS.put(activity, overlay);
        }
        contentRoot.addView(overlay, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT
        ));
        overlay.start();
    }

    /**
     * Convenience entry point invoked from GatewayBootActivity right before
     * handing off to com.epicgames.ue4.SplashActivity.
     */
    public static void playGameLaunchTransition(final Activity activity) {
        if (activity == null || activity.isFinishing()) {
            return;
        }
        playGameLaunchTransition(activity, new Runnable() {
            @Override
            public void run() {
                if (activity.isFinishing()) {
                    return;
                }
                Intent intent = new Intent();
                intent.setClassName(activity.getPackageName(), "com.epicgames.ue4.SplashActivity");
                activity.startActivity(intent);
                try {
                    activity.overridePendingTransition(0, 0);
                } catch (Throwable ignored) {
                }
                activity.finish();
            }
        });
    }

    /**
     * Plays a crisp ~450ms midnight-navy + electric-cyan launch curtain that stays opaque during
     * hand-off into SplashActivity/splashscreen_landscape.png so there is zero white/black flash.
     */
    public static void playGameLaunchTransition(final Activity activity, final Runnable onComplete) {
        if (onComplete == null) {
            return;
        }
        if (activity == null || activity.isFinishing() || !areAnimationsEnabledFor(activity)) {
            onComplete.run();
            return;
        }
        ViewGroup contentRoot = findContentRoot(activity);
        if (contentRoot == null) {
            onComplete.run();
            return;
        }
        dismissActiveOverlay(activity);
        final float d = Math.max(1.0f, activity.getResources().getDisplayMetrics().density);
        final BrandEntranceView overlay = new BrandEntranceView(activity, d, true, onComplete);
        synchronized (ACTIVE_OVERLAYS) {
            ACTIVE_OVERLAYS.put(activity, overlay);
        }
        contentRoot.addView(overlay, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT
        ));
        overlay.start();
    }

    // =========================================================================
    // Runtime Asset Loader (Safe Caching & Graceful Fallback)
    // =========================================================================

    private static Bitmap loadHeroBitmap(Context ctx, boolean landscape) {
        if (ctx == null) {
            return null;
        }
        synchronized (ASSET_LOCK) {
            if (landscape) {
                if (cachedHeroLandscape != null && !cachedHeroLandscape.isRecycled()) {
                    return cachedHeroLandscape;
                }
                if (triedHeroLandscape) {
                    return null;
                }
                triedHeroLandscape = true;
                cachedHeroLandscape = decodeAssetBitmap(ctx, ASSET_HERO_LANDSCAPE, Bitmap.Config.RGB_565);
                return cachedHeroLandscape;
            }
            if (cachedHeroPortrait != null && !cachedHeroPortrait.isRecycled()) {
                return cachedHeroPortrait;
            }
            if (triedHeroPortrait) {
                return null;
            }
            triedHeroPortrait = true;
            cachedHeroPortrait = decodeAssetBitmap(ctx, ASSET_HERO_PORTRAIT, Bitmap.Config.RGB_565);
            return cachedHeroPortrait;
        }
    }

    private static Bitmap loadCrestBitmap(Context ctx) {
        if (ctx == null) {
            return null;
        }
        synchronized (ASSET_LOCK) {
            if (cachedCrest3d != null && !cachedCrest3d.isRecycled()) {
                return cachedCrest3d;
            }
            if (triedCrest3d) {
                return null;
            }
            triedCrest3d = true;
            cachedCrest3d = decodeAssetBitmap(ctx, ASSET_CREST_3D, Bitmap.Config.ARGB_8888);
            return cachedCrest3d;
        }
    }

    private static Bitmap decodeAssetBitmap(Context ctx, String assetPath, Bitmap.Config config) {
        InputStream is = null;
        try {
            is = ctx.getAssets().open(assetPath);
            BitmapFactory.Options opts = new BitmapFactory.Options();
            opts.inPreferredConfig = config;
            opts.inScaled = false;
            return BitmapFactory.decodeStream(is, null, opts);
        } catch (Throwable ignored) {
            return null;
        } finally {
            if (is != null) {
                try {
                    is.close();
                } catch (Throwable ignored) {
                }
            }
        }
    }

    private static void releaseHeroBitmapsIfIdle() {
        synchronized (ASSET_LOCK) {
            if (cachedHeroPortrait != null && !cachedHeroPortrait.isRecycled()) {
                cachedHeroPortrait.recycle();
            }
            if (cachedHeroLandscape != null && !cachedHeroLandscape.isRecycled()) {
                cachedHeroLandscape.recycle();
            }
            cachedHeroPortrait = null;
            cachedHeroLandscape = null;
            triedHeroPortrait = false;
            triedHeroLandscape = false;
        }
    }

    private static ViewGroup findContentRoot(Activity activity) {
        try {
            View v = activity.findViewById(android.R.id.content);
            if (v instanceof ViewGroup) {
                return (ViewGroup) v;
            }
        } catch (Throwable ignored) {
        }
        return null;
    }

    private static void dismissActiveOverlay(Activity activity) {
        BrandEntranceView prev;
        synchronized (ACTIVE_OVERLAYS) {
            prev = ACTIVE_OVERLAYS.remove(activity);
        }
        if (prev != null) {
            prev.cancelAndRemove();
        }
    }

    private static void clearOverlayRef(Activity activity, BrandEntranceView overlay) {
        synchronized (ACTIVE_OVERLAYS) {
            if (ACTIVE_OVERLAYS.get(activity) == overlay) {
                ACTIVE_OVERLAYS.remove(activity);
            }
        }
    }

    private static boolean areAnimationsEnabledFor(Activity activity) {
        if (activity == null) {
            return false;
        }
        try {
            return Settings.Global.getFloat(
                activity.getContentResolver(),
                Settings.Global.ANIMATOR_DURATION_SCALE,
                1.0f
            ) > 0.0f;
        } catch (Throwable ignored) {
            return true;
        }
    }

    // =========================================================================
    // Pure Logic Helpers (testable without Android runtime)
    // =========================================================================

    static String extractVersionBadge(String versionText) {
        if (versionText == null) {
            return BRAND_EDITION;
        }
        String trimmed = versionText.trim();
        int slash = trimmed.lastIndexOf('/');
        if (slash >= 0 && slash + 1 < trimmed.length()) {
            String suffix = trimmed.substring(slash + 1).trim();
            if (!suffix.isEmpty()) {
                return suffix;
            }
        }
        if (trimmed.isEmpty() || BRAND_NAME.equalsIgnoreCase(trimmed)) {
            return BRAND_EDITION;
        }
        return trimmed;
    }

    static String extractSeasonShort(String versionBadge) {
        if (versionBadge == null || versionBadge.trim().isEmpty()) {
            return BRAND_SEASON_SHORT;
        }
        String s = versionBadge.trim();
        StringBuilder digits = new StringBuilder();
        for (int i = s.length() - 1; i >= 0; i--) {
            char c = s.charAt(i);
            if (Character.isDigit(c)) {
                digits.insert(0, c);
            } else if (digits.length() > 0) {
                break;
            }
        }
        if (digits.length() >= 2 && digits.length() <= 4) {
            return digits.toString();
        }
        return BRAND_SEASON_SHORT;
    }

    static String formatHomeStatusLine(String rawText, int state, boolean en) {
        if (state == STATUS_READY) {
            return en ? "READY \u00b7 LOCAL SAVE ACTIVE" : "\u5c31\u7eea \u00b7 \u672c\u5730\u5b58\u6863\u5df2\u6fc0\u6d3b";
        }
        String cleaned = rawText == null ? "" : rawText.replace('\n', ' ').replaceAll("\\s+", " ").trim();
        if (state == STATUS_CHECKING) {
            if (cleaned.isEmpty()
                || cleaned.contains("Checking local resources")
                || cleaned.contains("\u6b63\u5728\u68c0\u67e5\u672c\u5730\u8d44\u6e90")) {
                return en ? "SYNCING ENGINE \u00b7 CHECKING LOCAL PACK" : "\u6b63\u5728\u68c0\u67e5\u672c\u5730\u8d44\u6e90\u2026";
            }
            return cleaned;
        }
        if (!cleaned.isEmpty()) {
            return cleaned;
        }
        return en ? "LOCAL ENGINE STANDBY" : "\u672c\u5730\u5f15\u64ce\u5f85\u547d";
    }

    /**
     * Computes adaptive upper stadium air above the landscape split row so both columns
     * (including the full KICK OFF CTA and bottom footer) stay above the fold on 720p/1080p
     * and 2712x1220 phones while retaining an open floodlit window on taller landscape screens.
     */
    static int computeLandscapeTopAirPx(int heightPx, float density) {
        float d = Math.max(1.0f, density);
        float heightDp = heightPx / d;
        int airDp = Math.max(0, Math.min(56, Math.round((heightDp - 356.0f) * 0.72f)));
        return Math.round(airDp * d);
    }

    static float computeEntrancePhase(float t, float start, float end) {
        if (end <= start) {
            return t >= end ? 1.0f : 0.0f;
        }
        float v = (t - start) / (end - start);
        if (v < 0.0f) {
            return 0.0f;
        }
        if (v > 1.0f) {
            return 1.0f;
        }
        return v;
    }

    static float easeOutCubic(float x) {
        float clamped = Math.max(0.0f, Math.min(1.0f, x));
        float inv = 1.0f - clamped;
        return 1.0f - inv * inv * inv;
    }

    static String formatEntranceSubtitle(boolean en, boolean launchMode) {
        if (launchMode) {
            return en ? "SEASON 26 \u00b7 KICKING OFF..." : "SEASON 26 \u00b7 \u6b63\u5728\u542f\u52a8...";
        }
        return en ? "SEASON 26 \u00b7 MATCHDAY BROADCAST" : "SEASON 26 \u00b7 \u6bd4\u8d5b\u65e5\u7248";
    }

    static int parsePercent(String text) {
        if (text == null || text.isEmpty()) {
            return -1;
        }
        int pctIdx = text.indexOf('%');
        if (pctIdx <= 0) {
            return -1;
        }
        int end = pctIdx;
        int start = end;
        while (start > 0 && Character.isDigit(text.charAt(start - 1))) {
            start--;
        }
        if (start == end) {
            return -1;
        }
        try {
            int val = Integer.parseInt(text.substring(start, end));
            if (val < 0) {
                return 0;
            }
            if (val > 100) {
                return 100;
            }
            return val;
        } catch (NumberFormatException ignored) {
            return -1;
        }
    }

    static int classifyStatus(String text) {
        if (text == null || text.trim().isEmpty()) {
            return STATUS_NEUTRAL;
        }
        String s = text;
        if (containsAny(s, new String[]{
            "\u8d44\u6e90\u7f3a\u5931", "Resources missing", "\u672a\u5b8c\u6210", "incomplete", "Incomplete",
            "failed", "Failed", "Could not", "\u7a7a\u95f4\u4e0d\u8db3", "Not enough space",
            "expired", "\u5931\u6548", "\u4e0d\u53ef\u5199", "\u4e0d\u53ef\u8bfb", "not writable",
            "cannot be written", "cannot be read", "\u4e0d\u5b8c\u6574"
        })) {
            return STATUS_ERROR;
        }
        if (containsAny(s, new String[]{
            "\u8d44\u6e90\u5f85\u51c6\u5907", "Resources pending"
        })) {
            return STATUS_PENDING;
        }
        if (containsAny(s, new String[]{
            "\u8d44\u6e90\u5b8c\u6574", "\u8d44\u6e90\u5df2\u4fdd\u5b58", "\u8d44\u6e90\u5df2\u5c31\u7eea", "Resources ready", "Resources saved",
            "\u5df2\u6301\u6709", "Owned", "Export Save is ready", "Save backup saved", "Save exported",
            "players", "squads"
        })) {
            return STATUS_READY;
        }
        if (containsAny(s, new String[]{
            "\u6b63\u5728", "Checking", "Reading", "Working", "Selecting",
            "\u6821\u9a8c\u8d44\u6e90", "\u5bfc\u5165\u8d44\u6e90", "Verifying", "Importing", "\u5b8c\u6210\u8d44\u6e90\u51c6\u5907"
        })) {
            return STATUS_CHECKING;
        }
        return STATUS_NEUTRAL;
    }

    static int classifyProgress(String text) {
        if (text == null || text.trim().isEmpty()) {
            return PROG_EMPTY;
        }
        if (parsePercent(text) >= 0) {
            return PROG_DETERMINATE;
        }
        if (containsAny(text, new String[]{
            "\u8d44\u6e90\u7f3a\u5931", "Resources missing", "\u672a\u5b8c\u6210", "incomplete", "Incomplete",
            "failed", "Failed", "Could not", "\u7a7a\u95f4\u4e0d\u8db3", "Not enough space",
            "expired", "\u5931\u6548", "\u4e0d\u53ef\u5199", "\u4e0d\u53ef\u8bfb", "not writable",
            "cannot be written", "cannot be read", "\u4e0d\u5b8c\u6574"
        })) {
            return PROG_ERROR;
        }
        if (containsAny(text, new String[]{
            "\u5df2\u5347\u7ea7", "Upgraded", "\u5df2\u6e05\u7406", "Cleaned", "exported", "\u5df2\u5bfc\u51fa",
            "\u5df2\u5bfc\u5165", "imported", "Save backup", "\u6ca1\u6709\u53ef\u6e05\u7406", "No lower-level",
            "No under-leveled", "\u626b\u63cf\u5b8c\u6210", "Scan complete"
        })) {
            return PROG_SUCCESS;
        }
        if (containsAny(text, new String[]{
            "\u6b63\u5728", "Working", "\u8bf7\u7a0d\u5019", "please wait", "Checking", "Reading",
            "Selecting", "\u6821\u9a8c", "\u5bfc\u5165\u8d44\u6e90", "Verifying", "Importing",
            "\u8bf7\u9009\u62e9", "Choose where"
        })) {
            return PROG_INDETERMINATE;
        }
        return PROG_INFO;
    }

    private static boolean containsAny(String haystack, String[] needles) {
        for (int i = 0; i < needles.length; i++) {
            if (haystack.contains(needles[i])) {
                return true;
            }
        }
        return false;
    }

    // =========================================================================
    // Home Screen Builder — AAA UCL / EA FC 25 Full-Bleed Broadcast Stage
    // =========================================================================

    private TextView[] buildHomeScreen(String versionText, View.OnClickListener[] actions) {
        final boolean en = UiStrings.isEnglish();
        final boolean isWide = isLandscapeWide();
        final int padH = dp(isWide ? 24 : 18);
        final int padTop = dp(isWide ? 6 : 14);
        final int padBottom = dp(isWide ? 10 : 18);

        FrameLayout stageRoot = createFullBleedStageRoot(isWide, false);
        ScrollView scroll = createTransparentScrollView(padH, padTop, padBottom);
        stageRoot.addView(scroll, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT
        ));

        MaxWidthFrameLayout maxFrame = new MaxWidthFrameLayout(activity, dp(isWide ? 1000 : 540));
        LinearLayout outerCenter = new LinearLayout(activity);
        outerCenter.setOrientation(LinearLayout.VERTICAL);
        outerCenter.setGravity(Gravity.CENTER_HORIZONTAL);
        scroll.addView(outerCenter, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        LinearLayout page = new LinearLayout(activity);
        page.setOrientation(LinearLayout.VERTICAL);
        maxFrame.addView(page, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));
        outerCenter.addView(maxFrame, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        // 1. Minimal Broadcast Top Bar (3D Chrome Crest + HAYO FOOTBALL + Angled Cyan 26 + Frosted EN/ID)
        String versionBadge = extractVersionBadge(versionText);
        page.addView(
            buildHomeTopBar(extractSeasonShort(versionBadge), actionAt(actions, 0), isWide),
            marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(isWide ? 6 : 12))
        );

        // 2. Floating Broadcast Hero Zone (NO container box!)
        TextView[] statusAndProgress = new TextView[2];
        View heroZone = buildFloatingHeroZone(en, isWide, actionAt(actions, 1), statusAndProgress);

        // 3. Asymmetric Matchday Studio Rail (Featured full-width card + 3-col precision strip)
        View studioHeader = buildSectionHeader(en ? "MATCHDAY STUDIO" : "\u6bd4\u8d5b\u65e5\u5de5\u574a");
        View[] railTiles = new View[4];
        View studioRail = buildAsymmetricStudioRail(en, isWide, actions, railTiles);

        // 4. Slim 3-Way Bottom Utility Bar (Repair | Guide | Disclaimer) + Subtle Telegram Link
        View utilityBar = buildHomeUtilityBar(en, isWide, actionAt(actions, 6), actionAt(actions, 7));
        View contactFooter = buildSubtleContactFooter(actionAt(actions, 9), isWide);

        if (isWide) {
            LinearLayout splitRow = new LinearLayout(activity);
            splitRow.setOrientation(LinearLayout.HORIZONTAL);
            splitRow.setBaselineAligned(false);
            splitRow.setGravity(Gravity.BOTTOM);

            LinearLayout leftPane = new LinearLayout(activity);
            leftPane.setOrientation(LinearLayout.VERTICAL);
            leftPane.setGravity(Gravity.BOTTOM);
            leftPane.addView(heroZone, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));

            LinearLayout rightPane = new LinearLayout(activity);
            rightPane.setOrientation(LinearLayout.VERTICAL);
            rightPane.setGravity(Gravity.BOTTOM);
            rightPane.addView(studioHeader, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(5)));
            rightPane.addView(studioRail, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(6)));
            rightPane.addView(utilityBar, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(4)));
            rightPane.addView(contactFooter, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));

            LinearLayout.LayoutParams leftLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.48f);
            // Align KICK OFF CTA baseline with the right utility bar bottom (above the subtle Telegram link)
            leftLp.bottomMargin = dp(26);
            LinearLayout.LayoutParams rightLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.52f);
            rightLp.leftMargin = dp(20);
            splitRow.addView(leftPane, leftLp);
            splitRow.addView(rightPane, rightLp);

            // Height-adaptive upper stadium air so the entire split row + KICK OFF CTA fit above the fold
            DisplayMetrics dm = activity.getResources().getDisplayMetrics();
            int landAirPx = computeLandscapeTopAirPx(dm.heightPixels, density);
            if (landAirPx > 0) {
                View topAir = new View(activity);
                page.addView(topAir, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, landAirPx));
            }
            page.addView(splitRow, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));
        } else {
            // Portrait: open floodlit stadium & glistening match football window at top (~24% viewport)
            DisplayMetrics dm = activity.getResources().getDisplayMetrics();
            int openWindowPx = Math.max(dp(118), Math.min(dp(236), Math.round(dm.heightPixels * 0.235f)));
            View stadiumWindow = new View(activity);
            page.addView(stadiumWindow, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, openWindowPx));

            page.addView(heroZone, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(18)));
            page.addView(studioHeader, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(9)));
            page.addView(studioRail, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(11)));
            page.addView(utilityBar, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(10)));
            page.addView(contactFooter, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));
        }

        activity.setContentView(stageRoot);
        scroll.requestApplyInsets();

        attachStateWatchers(statusAndProgress[0], statusAndProgress[1], false);
        runEntranceMotion(heroZone, railTiles);
        if (!coldEntrancePlayed && NoticeGate.accepted(activity)) {
            playEntranceOverlay(activity);
        }
        return statusAndProgress;
    }

    // =========================================================================
    // Save Vault (Manager) Screen Builder — Cohesive UCL Broadcast Theme
    // =========================================================================

    private TextView[] buildManagerScreen(String versionText, View.OnClickListener[] actions) {
        final boolean en = UiStrings.isEnglish();
        final boolean isWide = isLandscapeWide();
        final int padH = dp(isWide ? 24 : 18);
        final int padTop = dp(isWide ? 6 : 14);
        final int padBottom = dp(isWide ? 10 : 18);

        FrameLayout stageRoot = createFullBleedStageRoot(isWide, true);
        ScrollView scroll = createTransparentScrollView(padH, padTop, padBottom);
        stageRoot.addView(scroll, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT
        ));

        MaxWidthFrameLayout maxFrame = new MaxWidthFrameLayout(activity, dp(isWide ? 980 : 540));
        LinearLayout outerCenter = new LinearLayout(activity);
        outerCenter.setOrientation(LinearLayout.VERTICAL);
        outerCenter.setGravity(Gravity.CENTER_HORIZONTAL);
        scroll.addView(outerCenter, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        LinearLayout page = new LinearLayout(activity);
        page.setOrientation(LinearLayout.VERTICAL);
        maxFrame.addView(page, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));
        outerCenter.addView(maxFrame, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        page.addView(buildManagerTopBar(en, actionAt(actions, 5), actionAt(actions, 0)),
            marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(isWide ? 12 : 14)));

        TextView[] statusAndProgress = new TextView[2];
        View summaryCard = buildManagerSummaryCard(en, extractVersionBadge(versionText), statusAndProgress);

        View opsHeader = buildSectionHeader(en ? "SAVE OPERATIONS" : "\u5b58\u6863\u64cd\u4f5c");
        View[] opTiles = new View[4];
        View opsGrid = buildManagerOpsGrid(en, actions, opTiles);

        View safetyCallout = buildManagerSafetyCallout();
        View contactFooter = buildSubtleContactFooter(actionAt(actions, 7));

        if (isWide) {
            LinearLayout splitRow = new LinearLayout(activity);
            splitRow.setOrientation(LinearLayout.HORIZONTAL);
            splitRow.setBaselineAligned(false);

            LinearLayout leftPane = new LinearLayout(activity);
            leftPane.setOrientation(LinearLayout.VERTICAL);
            leftPane.addView(summaryCard, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(10)));
            leftPane.addView(safetyCallout, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

            LinearLayout rightPane = new LinearLayout(activity);
            rightPane.setOrientation(LinearLayout.VERTICAL);
            rightPane.addView(opsHeader, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(2), 0, dp(8)));
            rightPane.addView(opsGrid, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(10)));
            rightPane.addView(contactFooter, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

            LinearLayout.LayoutParams leftLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.42f);
            LinearLayout.LayoutParams rightLp = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 0.58f);
            rightLp.leftMargin = dp(16);
            splitRow.addView(leftPane, leftLp);
            splitRow.addView(rightPane, rightLp);
            page.addView(splitRow, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));
        } else {
            page.addView(summaryCard, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(14)));
            page.addView(opsHeader, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(9)));
            page.addView(opsGrid, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(11)));
            page.addView(safetyCallout, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(12)));
            page.addView(contactFooter, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));
        }

        activity.setContentView(stageRoot);
        scroll.requestApplyInsets();

        attachStateWatchers(statusAndProgress[0], statusAndProgress[1], true);
        runEntranceMotion(summaryCard, opTiles);
        return statusAndProgress;
    }

    // =========================================================================
    // Full-Bleed Hero Stage & Component Builders
    // =========================================================================

    private FrameLayout createFullBleedStageRoot(boolean landscape, boolean deeperScrim) {
        FrameLayout root = new FrameLayout(activity);
        root.setBackgroundColor(BG_CANVAS);

        // Layer 1: Full-bleed pre-generated AAA stadium artwork (graceful sapphire gradient fallback if missing)
        ImageView bgImg = new ImageView(activity);
        bgImg.setScaleType(ImageView.ScaleType.CENTER_CROP);
        Bitmap heroBmp = loadHeroBitmap(activity, landscape);
        if (heroBmp != null) {
            bgImg.setImageBitmap(heroBmp);
        } else {
            bgImg.setBackground(new GradientDrawable(
                GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0xFF0F2450, 0xFF071430, BG_CANVAS}
            ));
        }
        this.heroBgImage = bgImg;
        root.addView(bgImg, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT
        ));

        // Layer 2: Cinematic vertical broadcast scrim (0x28040A18 -> 0xA8040A18 -> 0xF5040A18 -> 0xFF040A18)
        View scrim = new View(activity);
        scrim.setBackground(new BroadcastHeroScrimDrawable(landscape, deeperScrim));
        root.addView(scrim, new FrameLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT
        ));

        return root;
    }

    private ScrollView createTransparentScrollView(final int baseH, final int baseTop, final int baseBottom) {
        final ScrollView scroll = new ScrollView(activity);
        scroll.setBackgroundColor(0x00000000);
        scroll.setFillViewport(true);
        scroll.setClipToPadding(false);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.setOverScrollMode(View.OVER_SCROLL_IF_CONTENT_SCROLLS);
        scroll.setPadding(baseH, baseTop, baseH, baseBottom);

        if (Build.VERSION.SDK_INT >= 30) {
            scroll.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
                @Override
                public WindowInsets onApplyWindowInsets(View v, WindowInsets insets) {
                    android.graphics.Insets bars = insets.getInsets(
                        WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout()
                    );
                    v.setPadding(
                        baseH + bars.left,
                        baseTop + bars.top,
                        baseH + bars.right,
                        baseBottom + bars.bottom
                    );
                    return insets;
                }
            });
        }
        return scroll;
    }

    private View buildHomeTopBar(String seasonShort, View.OnClickListener langAction, boolean compactLandscape) {
        LinearLayout bar = new LinearLayout(activity);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setMinimumHeight(dp(compactLandscape ? 34 : 40));

        // Left: 3D Chrome Starball Crest Bitmap (28dp landscape / 32dp portrait, graceful vector fallback)
        ImageView crest = new ImageView(activity);
        crest.setScaleType(ImageView.ScaleType.FIT_CENTER);
        Bitmap crestBmp = loadCrestBitmap(activity);
        if (crestBmp != null) {
            crest.setImageBitmap(crestBmp);
        } else {
            crest.setImageDrawable(new CrestStarballDrawable(density));
        }
        this.topCrestImage = crest;
        int crestPx = dp(compactLandscape ? 28 : 32);
        bar.addView(crest, marginLp(crestPx, crestPx, 0, 0, dp(9), 0));

        // Brand Wordmark + Sharp Angled Electric-Cyan "26" Season Tag
        BrandLockupRow brandGroup = new BrandLockupRow(activity, dp(7));

        TextView brand = new TextView(activity);
        brand.setText(BRAND_NAME);
        brand.setTextSize(14.5f);
        brand.setTextColor(INK_HERO);
        brand.setTypeface(makeCondensedTypeface(700));
        brand.setLetterSpacing(0.05f);
        brand.setMaxLines(1);
        brand.setEllipsize(TextUtils.TruncateAt.END);
        brand.setShadowLayer(4f * density, 0f, 1.5f * density, 0xCC020610);
        brandGroup.addView(brand);

        TextView seasonTag = new TextView(activity);
        seasonTag.setText(seasonShort);
        seasonTag.setTextSize(10.5f);
        seasonTag.setTextColor(0xFF040A18);
        seasonTag.setTypeface(makeCondensedTypeface(700));
        seasonTag.setFontFeatureSettings("tnum");
        seasonTag.setLetterSpacing(0.04f);
        seasonTag.setMaxLines(1);
        seasonTag.setGravity(Gravity.CENTER);
        seasonTag.setPadding(dp(8), dp(2), dp(8), dp(2));
        seasonTag.setBackground(new AngledSeasonTagDrawable(density));
        brandGroup.addView(seasonTag);

        bar.addView(brandGroup, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        // Right: Compact Translucent Frosted Glass Language Toggle (NO SaaS green READY pill!)
        View langBtn = buildLanguageChip(langAction);
        this.langChip = langBtn;
        bar.addView(langBtn, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(8), 0, 0, 0));

        return bar;
    }

    private View buildManagerTopBar(boolean en, View.OnClickListener backAction, View.OnClickListener langAction) {
        LinearLayout bar = new LinearLayout(activity);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setMinimumHeight(dp(42));

        LinearLayout back = new LinearLayout(activity);
        back.setOrientation(LinearLayout.HORIZONTAL);
        back.setGravity(Gravity.CENTER_VERTICAL);
        back.setPadding(dp(10), dp(7), dp(12), dp(7));
        back.setMinimumHeight(dp(34));
        back.setBackground(makeInteractiveBackground(SURFACE_FROSTED_TILE, BORDER_HAIRLINE, SURFACE_INSET, dp(6), RIPPLE_DARK_SURFACE));

        ImageView arrow = new ImageView(activity);
        arrow.setImageDrawable(new VectorIconDrawable(ICON_ARROW_LEFT, INK_PRIMARY, density));
        back.addView(arrow, marginLp(dp(14), dp(14), 0, 0, dp(6), 0));

        TextView backLabel = new TextView(activity);
        backLabel.setText(UiStrings.t("\u8fd4\u56de"));
        backLabel.setTextSize(12.2f);
        backLabel.setTextColor(INK_PRIMARY);
        backLabel.setTypeface(makeTypeface(600));
        backLabel.setSingleLine(true);
        back.addView(backLabel);

        wireInteractive(back, backAction);
        this.backChip = back;
        bar.addView(back, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, dp(12), 0));

        TextView title = new TextView(activity);
        title.setText(en ? "SAVE VAULT" : "\u5b58\u6863\u7ba1\u7406\u5668");
        title.setTextSize(16.5f);
        title.setTextColor(INK_HERO);
        title.setTypeface(makeCondensedTypeface(700));
        title.setLetterSpacing(0.05f);
        title.setSingleLine(true);
        title.setEllipsize(TextUtils.TruncateAt.END);
        bar.addView(title, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        View langBtn = buildLanguageChip(langAction);
        this.langChip = langBtn;
        bar.addView(langBtn, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(8), 0, 0, 0));

        return bar;
    }

    private View buildLanguageChip(View.OnClickListener langAction) {
        LinearLayout chip = new LinearLayout(activity);
        chip.setOrientation(LinearLayout.HORIZONTAL);
        chip.setGravity(Gravity.CENTER_VERTICAL);
        chip.setPadding(dp(9), dp(5), dp(10), dp(5));
        chip.setMinimumHeight(dp(30));
        chip.setBackground(makeInteractiveBackground(SURFACE_FROSTED_CHIP, BORDER_HAIRLINE, SURFACE_INSET, dp(6), RIPPLE_DARK_SURFACE));

        ImageView globe = new ImageView(activity);
        globe.setImageDrawable(new VectorIconDrawable(ICON_GLOBE, ACCENT_CYAN_LIGHT, density));
        chip.addView(globe, marginLp(dp(12), dp(12), 0, 0, dp(5), 0));

        TextView label = new TextView(activity);
        label.setText(UiStrings.isEnglish() ? "EN / ID" : "\u4e2d\u6587");
        label.setTextSize(10.8f);
        label.setTextColor(INK_PRIMARY);
        label.setTypeface(makeTypeface(600));
        label.setLetterSpacing(0.03f);
        label.setMaxLines(1);
        chip.addView(label);

        wireInteractive(chip, langAction);
        return chip;
    }

    /**
     * Floating Broadcast Hero Zone positioned directly over the open dark stadium scrim — NO container box!
     */
    private View buildFloatingHeroZone(
        boolean en,
        boolean isWide,
        View.OnClickListener enterGameAction,
        TextView[] outStatusProgress
    ) {
        LinearLayout hero = new LinearLayout(activity);
        hero.setOrientation(LinearLayout.VERTICAL);

        // 1. Tight Electric-Cyan Eyebrow
        LinearLayout eyebrowRow = new LinearLayout(activity);
        eyebrowRow.setOrientation(LinearLayout.HORIZONTAL);
        eyebrowRow.setGravity(Gravity.CENTER_VERTICAL);

        View cyanBar = new View(activity);
        cyanBar.setBackgroundColor(ACCENT_CYAN);
        eyebrowRow.addView(cyanBar, marginLp(dp(16), dp(2), 0, 0, dp(8), 0));

        TextView eyebrow = new TextView(activity);
        eyebrow.setText(en ? "MATCHDAY BROADCAST  \u00b7  OFFLINE ENGINE" : "\u6bd4\u8d5b\u65e5\u76f4\u64ad  \u00b7  \u79bb\u7ebf\u5f15\u64ce");
        eyebrow.setTextSize(10.0f);
        eyebrow.setTextColor(ACCENT_CYAN_LIGHT);
        eyebrow.setTypeface(makeTypeface(700));
        eyebrow.setLetterSpacing(0.14f);
        eyebrow.setSingleLine(true);
        eyebrow.setShadowLayer(4f * density, 0f, 1f * density, 0xCC020610);
        eyebrowRow.addView(eyebrow);
        hero.addView(eyebrowRow, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(isWide ? 3 : 4)));

        // 2. High-Impact Condensed Broadcast Headline
        TextView headline = new TextView(activity);
        headline.setText(BRAND_NAME);
        headline.setTextSize(isWide ? 30.0f : 34.0f);
        headline.setTextColor(INK_HERO);
        headline.setTypeface(makeCondensedTypeface(700));
        headline.setLetterSpacing(0.03f);
        headline.setIncludeFontPadding(false);
        headline.setMaxLines(1);
        headline.setShadowLayer(10f * density, 0f, 3f * density, 0xDD020610);
        hero.addView(headline, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(isWide ? 5 : 8)));

        // 3. Single Concise Live Status Line with Crisp 6dp Cyan Indicator
        //    (Uses hidden statusSink so GatewayBootActivity.status.setText(...) stays 100% compatible
        //     without ever rendering the wordy 2-line SaaS paragraph when ready!)
        LinearLayout statusRow = new LinearLayout(activity);
        statusRow.setOrientation(LinearLayout.HORIZONTAL);
        statusRow.setGravity(Gravity.CENTER_VERTICAL);

        View liveDot = new View(activity);
        liveDot.setBackground(circleDrawable(ACCENT_CYAN));
        this.statusStripDot = liveDot;
        statusRow.addView(liveDot, marginLp(dp(6), dp(6), dp(1), 0, dp(8), 0));

        TextView visibleStatus = new TextView(activity);
        visibleStatus.setText(en ? "SYNCING ENGINE \u00b7 CHECKING LOCAL PACK" : "\u6b63\u5728\u68c0\u67e5\u672c\u5730\u8d44\u6e90\u2026");
        visibleStatus.setTextSize(11.2f);
        visibleStatus.setTextColor(INK_SOFT);
        visibleStatus.setTypeface(makeTypeface(600));
        visibleStatus.setLetterSpacing(0.06f);
        visibleStatus.setMaxLines(2);
        visibleStatus.setEllipsize(TextUtils.TruncateAt.END);
        visibleStatus.setShadowLayer(4f * density, 0f, 1f * density, 0xCC020610);
        this.statusDisplayTv = visibleStatus;
        statusRow.addView(visibleStatus, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        // Hidden receiver bound to GatewayBootActivity.status (preserves exact getText/setText contract)
        TextView statusSink = new TextView(activity);
        statusSink.setText(UiStrings.t("\u6b63\u5728\u68c0\u67e5\u672c\u5730\u8d44\u6e90\u2026"));
        statusSink.setVisibility(View.GONE);
        statusRow.addView(statusSink, new LinearLayout.LayoutParams(0, 0));
        outStatusProgress[0] = statusSink;

        hero.addView(statusRow, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(isWide ? 9 : 12)));

        // 4. Dynamic Progress / Error Banner (starts GONE; pops in cleanly during verify/import/error)
        View progressBanner = buildProgressBanner(outStatusProgress);
        hero.addView(progressBanner, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(isWide ? 7 : 10)));

        // 5. Razor-Sharp Architectural Broadcast Primary CTA ("KICK OFF — ENTER GAME")
        String ctaLabel = en ? "KICK OFF  \u2014  ENTER GAME" : "\u5f00\u7403  \u2014  \u8fdb\u5165\u6e38\u620f";
        View cta = buildBroadcastPrimaryCta(ctaLabel, enterGameAction);
        hero.addView(cta, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, dp(isWide ? 48 : 52), 0, dp(2), 0, 0));

        return hero;
    }

    private View buildBroadcastPrimaryCta(String labelText, View.OnClickListener action) {
        LinearLayout cta = new LinearLayout(activity);
        cta.setOrientation(LinearLayout.HORIZONTAL);
        cta.setGravity(Gravity.CENTER_VERTICAL);
        cta.setPadding(dp(18), 0, dp(16), 0);
        cta.setBackground(makeBroadcastCtaBackground());

        TextView label = new TextView(activity);
        label.setText(labelText);
        label.setTextSize(14.5f);
        label.setTextColor(new ColorStateList(
            new int[][]{new int[]{android.R.attr.state_enabled}, new int[0]},
            new int[]{0xFFFFFFFF, INK_SECONDARY}
        ));
        label.setTypeface(makeCondensedTypeface(700));
        label.setLetterSpacing(0.08f);
        label.setIncludeFontPadding(false);
        label.setSingleLine(true);
        label.setShadowLayer(3f * density, 0f, 1f * density, 0x66040A18);
        label.setDuplicateParentStateEnabled(true);
        cta.addView(label, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        // Sleek Right Directional Broadcast Chevron
        ImageView chevron = new ImageView(activity);
        StateListDrawable chevStates = new StateListDrawable();
        chevStates.addState(
            new int[]{-android.R.attr.state_enabled},
            new VectorIconDrawable(ICON_CHEVRON_RIGHT, INK_SECONDARY, density)
        );
        chevStates.addState(
            new int[0],
            new VectorIconDrawable(ICON_CHEVRON_RIGHT, 0xFFFFFFFF, density)
        );
        chevron.setImageDrawable(chevStates);
        chevron.setDuplicateParentStateEnabled(true);
        cta.addView(chevron, new LinearLayout.LayoutParams(dp(18), dp(18)));

        wireInteractive(cta, action);
        return cta;
    }

    private View buildSectionHeader(String title) {
        LinearLayout row = new LinearLayout(activity);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);

        TextView tv = new TextView(activity);
        tv.setText(title);
        tv.setTextSize(10.0f);
        tv.setTextColor(INK_EYEBROW_RAIL);
        tv.setTypeface(makeTypeface(700));
        tv.setLetterSpacing(0.14f);
        tv.setSingleLine(true);
        row.addView(tv, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(1), 0, dp(10), 0));

        View rule = new View(activity);
        rule.setBackgroundColor(BORDER_SUBTLE);
        row.addView(rule, new LinearLayout.LayoutParams(0, Math.max(1, dp(1)), 1.0f));
        return row;
    }

    /**
     * Asymmetric Studio Tools Rail replacing the 4 uniform SaaS cards:
     * - Top: Featured Full-Width Card ("Player & Skill Studio") with 3dp electric-cyan left stripe
     * - Bottom: Compact 3-Column Precision Strip ("3D Face", "Save Vault", "Card Studio")
     */
    private View buildAsymmetricStudioRail(boolean en, boolean compactLandscape, View.OnClickListener[] actions, View[] outTiles) {
        LinearLayout rail = new LinearLayout(activity);
        rail.setOrientation(LinearLayout.VERTICAL);

        // Featured Full-Width Studio Card (top)
        View featured = buildFeaturedStudioCard(
            en ? "Player & Skill Studio" : "\u7403\u5458\u4e0e\u6280\u80fd\u5de5\u574a",
            en ? "OVR \u00b7 Super Blitz Curler \u00b7 eFHUB Model \u00b7 Full DB" : "\u603b\u8bc4 \u00b7 \u8d85\u7ea7\u95ea\u7535\u5f27\u7ebf \u00b7 eFHUB \u4f53\u578b \u00b7 \u5168\u5e93",
            compactLandscape,
            actionAt(actions, 3)
        );
        outTiles[0] = featured;
        rail.addView(featured, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(compactLandscape ? 6 : 9)));

        // Compact 3-Column Precision Strip (below)
        LinearLayout strip = new LinearLayout(activity);
        strip.setOrientation(LinearLayout.HORIZONTAL);
        strip.setBaselineAligned(false);

        View tileFace = buildPrecisionTile(
            ICON_FACE_MESH,
            en ? "3D Face" : "3D \u8138\u578b",
            "Rust GL",
            compactLandscape,
            actionAt(actions, 4)
        );
        View tileVault = buildPrecisionTile(
            ICON_SAVE_VAULT,
            en ? "Save Vault" : "\u5b58\u6863\u5e93",
            ".efsave",
            compactLandscape,
            actionAt(actions, 2)
        );
        View tileCard = buildPrecisionTile(
            ICON_CARD_FRAME,
            en ? "Card Studio" : "DIY \u5361\u9762",
            "DIY",
            compactLandscape,
            actionAt(actions, 5)
        );

        outTiles[1] = tileFace;
        outTiles[2] = tileVault;
        outTiles[3] = tileCard;

        LinearLayout.LayoutParams lp1 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1.0f);
        LinearLayout.LayoutParams lp2 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1.0f);
        lp2.leftMargin = dp(8);
        LinearLayout.LayoutParams lp3 = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1.0f);
        lp3.leftMargin = dp(8);

        strip.addView(tileFace, lp1);
        strip.addView(tileVault, lp2);
        strip.addView(tileCard, lp3);

        rail.addView(strip, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        return rail;
    }

    private View buildFeaturedStudioCard(String titleText, String subText, boolean compactLandscape, View.OnClickListener action) {
        LinearLayout card = new LinearLayout(activity);
        card.setOrientation(LinearLayout.HORIZONTAL);
        card.setGravity(Gravity.CENTER_VERTICAL);
        card.setMinimumHeight(dp(compactLandscape ? 52 : 64));
        card.setPadding(
            dp(compactLandscape ? 14 : 16),
            dp(compactLandscape ? 8 : 12),
            dp(compactLandscape ? 12 : 14),
            dp(compactLandscape ? 8 : 12)
        );
        card.setBackground(makeFeaturedStripeBackground());

        // Monochrome Ice-White Slider Icon inside subtle frosted well
        FrameLayout iconWell = new FrameLayout(activity);
        iconWell.setBackground(roundedRect(SURFACE_ELEVATED, BORDER_CYAN_SUBTLE, dp(6), Math.max(1, dp(1))));
        ImageView icon = new ImageView(activity);
        icon.setImageDrawable(new VectorIconDrawable(ICON_SLIDERS, INK_PRIMARY, density));
        int glyphPx = dp(compactLandscape ? 16 : 18);
        iconWell.addView(icon, new FrameLayout.LayoutParams(glyphPx, glyphPx, Gravity.CENTER));
        int wellPx = dp(compactLandscape ? 32 : 36);
        card.addView(iconWell, marginLp(wellPx, wellPx, 0, 0, dp(compactLandscape ? 10 : 12), 0));

        LinearLayout textCol = new LinearLayout(activity);
        textCol.setOrientation(LinearLayout.VERTICAL);

        TextView title = new TextView(activity);
        title.setText(titleText);
        title.setTextSize(14.5f);
        title.setTextColor(INK_PRIMARY);
        title.setTypeface(makeTypeface(700));
        title.setLetterSpacing(-0.01f);
        title.setSingleLine(true);
        title.setEllipsize(TextUtils.TruncateAt.END);
        textCol.addView(title);

        TextView sub = new TextView(activity);
        sub.setText(subText);
        sub.setTextSize(10.8f);
        sub.setTextColor(INK_SECONDARY);
        sub.setTypeface(makeTypeface(500));
        sub.setSingleLine(true);
        sub.setEllipsize(TextUtils.TruncateAt.END);
        sub.setPadding(0, dp(2), 0, 0);
        textCol.addView(sub);

        card.addView(textCol, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        ImageView chev = new ImageView(activity);
        chev.setImageDrawable(new VectorIconDrawable(ICON_CHEVRON_RIGHT, ACCENT_CYAN, density));
        card.addView(chev, marginLp(dp(16), dp(16), dp(8), 0, 0, 0));

        wireInteractive(card, action);
        return card;
    }

    private View buildPrecisionTile(int iconId, String titleText, String subText, boolean compactLandscape, View.OnClickListener action) {
        LinearLayout tile = new LinearLayout(activity);
        tile.setOrientation(LinearLayout.VERTICAL);
        tile.setGravity(Gravity.CENTER_VERTICAL);
        tile.setMinimumHeight(dp(compactLandscape ? 64 : 82));
        tile.setPadding(
            dp(compactLandscape ? 10 : 11),
            dp(compactLandscape ? 7 : 11),
            dp(10),
            dp(compactLandscape ? 7 : 11)
        );
        tile.setBackground(makeInteractiveBackground(
            SURFACE_FROSTED_TILE, BORDER_HAIRLINE, SURFACE_INSET, dp(8), RIPPLE_DARK_SURFACE
        ));

        // Crisp custom vector icon in ice-white / cyan
        ImageView icon = new ImageView(activity);
        icon.setImageDrawable(new VectorIconDrawable(iconId, ACCENT_CYAN_LIGHT, density));
        int iconPx = dp(compactLandscape ? 18 : 20);
        tile.addView(icon, marginLp(iconPx, iconPx, 0, 0, 0, dp(compactLandscape ? 5 : 9)));

        TextView title = new TextView(activity);
        title.setText(titleText);
        title.setTextSize(12.5f);
        title.setTextColor(INK_PRIMARY);
        title.setTypeface(makeTypeface(700));
        title.setSingleLine(true);
        title.setEllipsize(TextUtils.TruncateAt.END);
        tile.addView(title);

        TextView sub = new TextView(activity);
        sub.setText(subText);
        sub.setTextSize(10.2f);
        sub.setTextColor(INK_SECONDARY);
        sub.setTypeface(makeTypeface(500));
        sub.setFontFeatureSettings("tnum");
        sub.setLetterSpacing(0.03f);
        sub.setSingleLine(true);
        sub.setEllipsize(TextUtils.TruncateAt.END);
        sub.setPadding(0, dp(2), 0, 0);
        tile.addView(sub);

        wireInteractive(tile, action);
        return tile;
    }

    private View buildHomeUtilityBar(
        final boolean en,
        boolean compactLandscape,
        View.OnClickListener repairAction,
        View.OnClickListener disclaimerAction
    ) {
        int barH = dp(compactLandscape ? 36 : 42);
        int divH = dp(compactLandscape ? 16 : 20);
        LinearLayout bar = new LinearLayout(activity);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setMinimumHeight(barH);
        bar.setBackground(roundedRect(SURFACE_FROSTED, BORDER_HAIRLINE, dp(8), Math.max(1, dp(1))));

        View repairBtn = buildUtilitySegment(
            ICON_WRENCH_CHECK,
            en ? "Repair" : "\u4fee\u590d",
            0,
            repairAction
        );
        bar.addView(repairBtn, new LinearLayout.LayoutParams(0, barH, 1.0f));

        View div1 = new View(activity);
        div1.setBackgroundColor(BORDER_SUBTLE);
        bar.addView(div1, new LinearLayout.LayoutParams(Math.max(1, dp(1)), divH));

        View guideBtn = buildUtilitySegment(
            ICON_GUIDE_BOOK,
            en ? "Guide" : "\u6307\u5357",
            1,
            new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    showBroadcastGuideDialog(en);
                }
            }
        );
        bar.addView(guideBtn, new LinearLayout.LayoutParams(0, barH, 1.0f));

        View div2 = new View(activity);
        div2.setBackgroundColor(BORDER_SUBTLE);
        bar.addView(div2, new LinearLayout.LayoutParams(Math.max(1, dp(1)), divH));

        View disclaimerBtn = buildUtilitySegment(
            ICON_INFO_DOC,
            en ? "Disclaimer" : "\u58f0\u660e",
            2,
            disclaimerAction
        );
        bar.addView(disclaimerBtn, new LinearLayout.LayoutParams(0, barH, 1.0f));

        return bar;
    }

    private View buildUtilitySegment(int iconId, String text, int posIndex, View.OnClickListener action) {
        LinearLayout seg = new LinearLayout(activity);
        seg.setOrientation(LinearLayout.HORIZONTAL);
        seg.setGravity(Gravity.CENTER);
        seg.setPadding(dp(6), 0, dp(6), 0);

        float r = dp(8);
        float[] radii;
        if (posIndex == 0) {
            radii = new float[]{r, r, 0, 0, 0, 0, r, r};
        } else if (posIndex == 2) {
            radii = new float[]{0, 0, r, r, r, r, 0, 0};
        } else {
            radii = new float[]{0, 0, 0, 0, 0, 0, 0, 0};
        }
        GradientDrawable mask = new GradientDrawable();
        mask.setColor(0xFFFFFFFF);
        mask.setCornerRadii(radii);
        seg.setBackground(new RippleDrawable(ColorStateList.valueOf(RIPPLE_DARK_SURFACE), null, mask));

        ImageView iv = new ImageView(activity);
        iv.setImageDrawable(new VectorIconDrawable(iconId, INK_SECONDARY, density));
        seg.addView(iv, marginLp(dp(13), dp(13), 0, 0, dp(6), 0));

        TextView tv = new TextView(activity);
        tv.setText(text);
        tv.setTextSize(11.6f);
        tv.setTextColor(INK_SOFT);
        tv.setTypeface(makeTypeface(600));
        tv.setSingleLine(true);
        tv.setEllipsize(TextUtils.TruncateAt.END);
        seg.addView(tv);

        wireInteractive(seg, action);
        return seg;
    }

    private void showBroadcastGuideDialog(boolean en) {
        if (activity == null || activity.isFinishing()) {
            return;
        }
        String lead = UiStrings.t(
            "\u5982\u679c\u9047\u5230\u8f7d\u5165\u8d44\u6e90\u5361\u4f4f\u7684\u60c5\u51b5\uff0c\u8bf7\u5207\u4e00\u4e0b\u5230\u8d44\u6e90\u5b89\u88c5\u5305\u5230\u524d\u53f0\u518d\u5207\u56de\u53bb\u3002\n"
                + "\u5982\u679c\u6e38\u620f\u8fdb\u5165\u9ed1\u5c4f\u9000\u51fa\u518d\u8fdb\u4e00\u6b21\u5373\u53ef"
        );
        String details = UiStrings.t(
            "\u8d44\u6e90\u7f3a\u5931\uff1a\u5b89\u88c5\u79bb\u7ebf\u8d44\u6e90\u5305\u540e\u8fdb\u5165\u6e38\u620f\uff0c\u81ea\u52a8\u5bfc\u5165\u3002\n"
                + "\u8d44\u6e90\u5b8c\u6574\uff1a\u76f4\u63a5\u8fdb\u5165\u3002\u8986\u76d6\u66f4\u65b0\u4fdd\u7559\u8d44\u6e90\u4e0e\u5b58\u6863\uff1b\u8bf7\u52ff\u6e05\u9664\u6570\u636e\u6216\u5378\u8f7d\u4e3b\u6e38\u620f\u3002"
        );
        AlertDialog dlg = new AlertDialog.Builder(activity, android.R.style.Theme_Material_Dialog_Alert)
            .setTitle(en ? "Matchday Quick Guide" : "\u5feb\u901f\u6307\u5357")
            .setMessage(lead + "\n\n" + details)
            .setPositiveButton(en ? "Got It" : "\u77e5\u9053\u4e86", null)
            .create();
        dlg.show();
        styleDialog(activity, dlg);
    }

    private View buildSubtleContactFooter(View.OnClickListener tgAction) {
        return buildSubtleContactFooter(tgAction, false);
    }

    private View buildSubtleContactFooter(View.OnClickListener tgAction, boolean compactLandscape) {
        LinearLayout row = new LinearLayout(activity);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER);
        int rowV = dp(compactLandscape ? 0 : 2);
        row.setPadding(0, rowV, 0, rowV);

        LinearLayout tgChip = new LinearLayout(activity);
        tgChip.setOrientation(LinearLayout.HORIZONTAL);
        tgChip.setGravity(Gravity.CENTER_VERTICAL);
        int chipH = dp(compactLandscape ? 10 : 12);
        int chipV = dp(compactLandscape ? 3 : 6);
        tgChip.setPadding(chipH, chipV, chipH, chipV);
        GradientDrawable mask = roundedRect(0xFFFFFFFF, 0, dp(6), 0);
        tgChip.setBackground(new RippleDrawable(ColorStateList.valueOf(RIPPLE_DARK_SURFACE), null, mask));

        ImageView tgIcon = new ImageView(activity);
        tgIcon.setImageDrawable(new VectorIconDrawable(ICON_TELEGRAM, ACCENT_CYAN_LIGHT, density));
        tgChip.addView(tgIcon, marginLp(dp(12), dp(12), 0, 0, dp(6), 0));

        TextView tgTv = new TextView(activity);
        tgTv.setText(BRAND_TELEGRAM_SHORT + "  \u00b7  " + BRAND_TELEGRAM_HANDLE);
        tgTv.setTextSize(10.8f);
        tgTv.setTextColor(INK_SECONDARY);
        tgTv.setTypeface(makeTypeface(600));
        tgTv.setLetterSpacing(0.03f);
        tgChip.addView(tgTv, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, dp(5), 0));

        ImageView extIv = new ImageView(activity);
        extIv.setImageDrawable(new VectorIconDrawable(ICON_EXTERNAL, INK_TERTIARY, density));
        tgChip.addView(extIv, new LinearLayout.LayoutParams(dp(10), dp(10)));

        tgChip.setClickable(true);
        tgChip.setFocusable(true);
        if (tgAction != null) {
            tgChip.setOnClickListener(tgAction);
        }
        row.addView(tgChip);
        return row;
    }

    // =========================================================================
    // Save Vault (Manager) Components
    // =========================================================================

    private View buildManagerSummaryCard(boolean en, String versionBadge, TextView[] outStatusProgress) {
        LinearLayout card = new LinearLayout(activity);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(16), dp(14), dp(16), dp(14));
        card.setBackground(roundedRect(SURFACE_FROSTED, BORDER_CYAN_SUBTLE, dp(8), Math.max(1, dp(1))));

        LinearLayout eyebrowRow = new LinearLayout(activity);
        eyebrowRow.setOrientation(LinearLayout.HORIZONTAL);
        eyebrowRow.setGravity(Gravity.CENTER_VERTICAL);

        View cyanDash = new View(activity);
        cyanDash.setBackgroundColor(ACCENT_CYAN);
        eyebrowRow.addView(cyanDash, marginLp(dp(14), dp(2), 0, 0, dp(8), 0));

        TextView eyebrow = new TextView(activity);
        eyebrow.setText((en ? "LOCAL SAVE VAULT \u00b7 " : "\u672c\u673a\u5b58\u6863\u5e93 \u00b7 ") + versionBadge);
        eyebrow.setTextSize(10.0f);
        eyebrow.setTextColor(ACCENT_CYAN_LIGHT);
        eyebrow.setTypeface(makeTypeface(700));
        eyebrow.setLetterSpacing(0.12f);
        eyebrow.setFontFeatureSettings("tnum");
        eyebrowRow.addView(eyebrow);
        card.addView(eyebrowRow, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(6)));

        TextView sub = new TextView(activity);
        sub.setText(UiStrings.t("\u7ba1\u7406\u672c\u673a\u8fdb\u5ea6\u3002\u5bfc\u5165\u524d\u4f1a\u4fdd\u7559\u5907\u4efd\u3002"));
        sub.setTextSize(12.2f);
        sub.setTextColor(INK_SECONDARY);
        sub.setLineSpacing(0f, 1.26f);
        card.addView(sub, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(11)));

        // Manager Status Strip (shows exact live player/squad counts directly)
        LinearLayout strip = new LinearLayout(activity);
        strip.setOrientation(LinearLayout.HORIZONTAL);
        strip.setGravity(Gravity.TOP);
        strip.setPadding(dp(11), dp(10), dp(11), dp(10));
        strip.setBackground(roundedRect(SURFACE_INSET, BORDER_HAIRLINE, dp(8), Math.max(1, dp(1))));
        this.statusStripBox = strip;

        View dot = new View(activity);
        dot.setBackground(circleDrawable(ACCENT_CYAN));
        this.statusStripDot = dot;
        strip.addView(dot, marginLp(dp(6), dp(6), 0, dp(5), dp(9), 0));

        TextView statusTv = new TextView(activity);
        statusTv.setText(UiStrings.t("\u6b63\u5728\u8bfb\u53d6\u5b58\u6863\u2026"));
        statusTv.setTextSize(12.2f);
        statusTv.setTextColor(INK_PRIMARY);
        statusTv.setTypeface(makeTypeface(500));
        statusTv.setLineSpacing(0f, 1.26f);
        strip.addView(statusTv, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));
        outStatusProgress[0] = statusTv;
        this.statusDisplayTv = null;
        card.addView(strip, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(8)));

        View progressBanner = buildProgressBanner(outStatusProgress);
        card.addView(progressBanner, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        return card;
    }

    private View buildProgressBanner(TextView[] outStatusProgress) {
        LinearLayout banner = new LinearLayout(activity);
        banner.setOrientation(LinearLayout.VERTICAL);
        banner.setPadding(dp(12), dp(10), dp(12), dp(10));
        banner.setBackground(roundedRect(SURFACE_FROSTED, BORDER_HAIRLINE, dp(8), Math.max(1, dp(1))));
        banner.setVisibility(View.GONE);
        this.progressBannerBox = banner;

        TextView progressTv = new TextView(activity);
        progressTv.setText("");
        progressTv.setTextSize(11.8f);
        progressTv.setTextColor(INK_SOFT);
        progressTv.setTypeface(makeTypeface(600));
        progressTv.setFontFeatureSettings("tnum");
        progressTv.setLineSpacing(0f, 1.26f);
        banner.addView(progressTv, new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
        ));

        BroadcastProgressView bar = new BroadcastProgressView(activity);
        bar.setVisibility(View.GONE);
        this.progressBarView = bar;
        banner.addView(bar, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, dp(3), 0, dp(7), 0, 0));

        outStatusProgress[1] = progressTv;
        return banner;
    }

    private View buildManagerOpsGrid(boolean en, View.OnClickListener[] actions, View[] outTiles) {
        LinearLayout grid = new LinearLayout(activity);
        grid.setOrientation(LinearLayout.VERTICAL);

        View t1 = buildManagerTile(
            ICON_UPGRADE,
            UiStrings.t("\u672a\u6ee1\u7ea7\u7403\u5458\u4e00\u952e\u5347\u7ea7\u5e76\u52a0\u70b9"),
            en ? "Auto-level & allocate; maxed skipped" : "\u4ec5\u5347\u7ea7\u672a\u6ee1\u7ea7\u7403\u5458\uff0c\u81ea\u52a8\u5907\u4efd",
            "AUTO",
            true,
            actionAt(actions, 1)
        );
        View t2 = buildManagerTile(
            ICON_DEDUP,
            UiStrings.t("\u6e05\u7406\u672a\u6ee1\u7ea7\u91cd\u590d\u7403\u5458"),
            en ? "Preview first; locked & squad safe" : "\u5148\u9884\u89c8\uff0c\u9501\u5b9a\u4e0e\u9635\u5bb9\u53d7\u4fdd\u62a4",
            null,
            false,
            actionAt(actions, 2)
        );
        View t3 = buildManagerTile(
            ICON_EXPORT,
            UiStrings.t("\u5bfc\u51fa\u5b58\u6863"),
            en ? "Export .efsave & Download/HAYO_Backups" : "\u5bfc\u51fa .efsave \u81f3 Download/HAYO_Backups",
            ".efsave",
            true,
            actionAt(actions, 3)
        );
        this.exportTile = t3;

        View t4 = buildManagerTile(
            ICON_IMPORT,
            UiStrings.t("\u5bfc\u5165\u5b58\u6863"),
            en ? "Restore .efsave (auto-backups current)" : "\u4ece .efsave \u6062\u590d\uff08\u81ea\u52a8\u5907\u4efd\uff09",
            null,
            false,
            actionAt(actions, 4)
        );

        outTiles[0] = t1;
        outTiles[1] = t2;
        outTiles[2] = t3;
        outTiles[3] = t4;

        grid.addView(buildEqualRow(t1, t2), marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(9)));
        grid.addView(buildEqualRow(t3, t4), new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        return grid;
    }

    private LinearLayout buildEqualRow(View left, View right) {
        LinearLayout row = new LinearLayout(activity);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setBaselineAligned(false);
        LinearLayout.LayoutParams lpLeft = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1.0f);
        LinearLayout.LayoutParams lpRight = new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.MATCH_PARENT, 1.0f);
        lpRight.leftMargin = dp(9);
        row.addView(left, lpLeft);
        row.addView(right, lpRight);
        return row;
    }

    private View buildManagerTile(
        int iconId,
        String titleText,
        String descText,
        String microBadge,
        boolean cyanAccent,
        View.OnClickListener action
    ) {
        LinearLayout tile = new LinearLayout(activity);
        tile.setOrientation(LinearLayout.VERTICAL);
        tile.setPadding(dp(13), dp(12), dp(13), dp(12));
        tile.setMinimumHeight(dp(102));
        tile.setBackground(makeInteractiveBackground(
            SURFACE_FROSTED_TILE,
            cyanAccent ? BORDER_CYAN_SUBTLE : BORDER_HAIRLINE,
            SURFACE_INSET,
            dp(8),
            RIPPLE_DARK_SURFACE
        ));

        LinearLayout topRow = new LinearLayout(activity);
        topRow.setOrientation(LinearLayout.HORIZONTAL);
        topRow.setGravity(Gravity.CENTER_VERTICAL);

        FrameLayout well = new FrameLayout(activity);
        well.setBackground(roundedRect(
            cyanAccent ? ACCENT_CYAN_TINT : SURFACE_ELEVATED,
            cyanAccent ? BORDER_CYAN_SUBTLE : BORDER_HAIRLINE,
            dp(6),
            Math.max(1, dp(1))
        ));
        ImageView icon = new ImageView(activity);
        icon.setImageDrawable(new VectorIconDrawable(iconId, cyanAccent ? ACCENT_CYAN : INK_SOFT, density));
        well.addView(icon, new FrameLayout.LayoutParams(dp(17), dp(17), Gravity.CENTER));
        topRow.addView(well, new LinearLayout.LayoutParams(dp(32), dp(32)));

        View spacer = new View(activity);
        topRow.addView(spacer, new LinearLayout.LayoutParams(0, 1, 1.0f));

        if (microBadge != null && !microBadge.isEmpty()) {
            TextView tag = new TextView(activity);
            tag.setText(microBadge);
            tag.setTextSize(9.2f);
            tag.setTextColor(cyanAccent ? ACCENT_CYAN_LIGHT : INK_SECONDARY);
            tag.setTypeface(makeTypeface(700));
            tag.setFontFeatureSettings("tnum");
            tag.setLetterSpacing(0.06f);
            tag.setPadding(dp(6), dp(2), dp(6), dp(2));
            tag.setBackground(roundedRect(
                cyanAccent ? ACCENT_CYAN_TINT : SURFACE_PRIMARY,
                cyanAccent ? BORDER_CYAN_SUBTLE : BORDER_HAIRLINE,
                dp(4),
                Math.max(1, dp(1))
            ));
            topRow.addView(tag);
        }
        tile.addView(topRow, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(9)));

        TextView title = new TextView(activity);
        title.setText(titleText);
        title.setTextSize(13.2f);
        title.setTextColor(INK_PRIMARY);
        title.setTypeface(makeTypeface(700));
        title.setMaxLines(2);
        title.setEllipsize(TextUtils.TruncateAt.END);
        title.setLineSpacing(0f, 1.15f);
        tile.addView(title, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(3)));

        TextView desc = new TextView(activity);
        desc.setText(descText);
        desc.setTextSize(10.8f);
        desc.setTextColor(INK_SECONDARY);
        desc.setLineSpacing(0f, 1.22f);
        desc.setMaxLines(3);
        desc.setEllipsize(TextUtils.TruncateAt.END);
        tile.addView(desc);

        wireInteractive(tile, action);
        return tile;
    }

    private View buildManagerSafetyCallout() {
        LinearLayout card = new LinearLayout(activity);
        card.setOrientation(LinearLayout.HORIZONTAL);
        card.setBackground(roundedRect(SURFACE_INSET, STATE_PENDING_BORDER, dp(8), Math.max(1, dp(1))));

        View accentBar = new View(activity);
        accentBar.setBackgroundColor(STATE_PENDING);
        card.addView(accentBar, marginLp(dp(3), ViewGroup.LayoutParams.MATCH_PARENT, dp(10), dp(10), 0, dp(10)));

        TextView note = new TextView(activity);
        note.setText(UiStrings.t(
            "\u5bfc\u5165\u5c06\u66ff\u6362\u5f53\u524d\u8fdb\u5ea6\uff1b\u53ea\u63a5\u53d7\u672c\u7a0b\u5e8f\u5bfc\u51fa\u7684 .efsave \u6587\u4ef6\u3002\n"
                + "\u8fdb\u5165\u6e38\u620f\u540e\uff0c\u8bf7\u5173\u95ed\u6e38\u620f\u5e76\u91cd\u65b0\u6253\u5f00\uff0c\u518d\u7ba1\u7406\u5b58\u6863\u3002"
        ));
        note.setTextSize(11.2f);
        note.setTextColor(INK_SECONDARY);
        note.setLineSpacing(0f, 1.28f);
        note.setPadding(dp(10), dp(9), dp(12), dp(9));
        card.addView(note, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));
        return card;
    }

    // =========================================================================
    // Live TextWatchers for Status & Progress Transitions
    // =========================================================================

    private void attachStateWatchers(TextView statusTv, TextView progressTv, final boolean managerMode) {
        if (statusTv != null) {
            applyStatusVisual(statusTv.getText() != null ? statusTv.getText().toString() : "", managerMode);
            statusTv.addTextChangedListener(new TextWatcher() {
                @Override
                public void beforeTextChanged(CharSequence s, int start, int count, int after) {
                }

                @Override
                public void onTextChanged(CharSequence s, int start, int before, int count) {
                }

                @Override
                public void afterTextChanged(Editable s) {
                    applyStatusVisual(s != null ? s.toString() : "", managerMode);
                }
            });
        }
        if (progressTv != null) {
            applyProgressVisual(progressTv.getText() != null ? progressTv.getText().toString() : "", progressTv);
            progressTv.addTextChangedListener(new TextWatcher() {
                @Override
                public void beforeTextChanged(CharSequence s, int start, int count, int after) {
                }

                @Override
                public void onTextChanged(CharSequence s, int start, int before, int count) {
                }

                @Override
                public void afterTextChanged(Editable s) {
                    applyProgressVisual(s != null ? s.toString() : "", progressTv);
                }
            });
        }
    }

    private void applyStatusVisual(String text, boolean managerMode) {
        this.lastStatusText = text != null ? text : "";
        this.lastManagerMode = managerMode;
        int state = classifyStatus(text);
        boolean en = UiStrings.isEnglish();

        int dotColor;
        int textColor;
        int stripBorder;

        if (state == STATUS_READY) {
            dotColor = STATE_READY;
            textColor = INK_SOFT;
            stripBorder = BORDER_CYAN_SUBTLE;
        } else if (state == STATUS_ERROR) {
            dotColor = STATE_ERROR;
            textColor = STATE_ERROR_TEXT;
            stripBorder = STATE_ERROR_BORDER;
        } else if (state == STATUS_PENDING) {
            dotColor = STATE_PENDING;
            textColor = STATE_PENDING_TEXT;
            stripBorder = STATE_PENDING_BORDER;
        } else if (state == STATUS_CHECKING) {
            dotColor = ACCENT_CYAN_LIGHT;
            textColor = INK_SOFT;
            stripBorder = BORDER_HAIRLINE;
        } else {
            dotColor = INK_SECONDARY;
            textColor = INK_SECONDARY;
            stripBorder = BORDER_HAIRLINE;
        }

        if (statusStripDot != null) {
            statusStripDot.setBackground(circleDrawable(dotColor));
        }
        if (statusStripBox != null) {
            statusStripBox.setBackground(roundedRect(SURFACE_INSET, stripBorder, dp(8), Math.max(1, dp(1))));
        }
        if (!managerMode && statusDisplayTv != null) {
            statusDisplayTv.setText(formatHomeStatusLine(text, state, en));
            statusDisplayTv.setTextColor(textColor);
        }
    }

    private void applyProgressVisual(String text, TextView progressTv) {
        if (progressBannerBox == null || progressBarView == null) {
            return;
        }
        int kind = classifyProgress(text);
        if (kind == PROG_EMPTY) {
            progressBarView.stopAnimations();
            progressBarView.setVisibility(View.GONE);
            progressBannerBox.setVisibility(View.GONE);
            applyStatusVisual(lastStatusText, lastManagerMode);
            return;
        }
        progressBannerBox.setVisibility(View.VISIBLE);
        if (kind == PROG_DETERMINATE) {
            int pct = parsePercent(text);
            progressBannerBox.setBackground(roundedRect(SURFACE_FROSTED, BORDER_CYAN_SUBTLE, dp(8), Math.max(1, dp(1))));
            progressTv.setTextColor(ACCENT_CYAN_HIGHLIGHT);
            progressBarView.setVisibility(View.VISIBLE);
            progressBarView.setProgressFraction(pct / 100.0f);
        } else if (kind == PROG_INDETERMINATE) {
            progressBannerBox.setBackground(roundedRect(SURFACE_FROSTED, BORDER_CYAN_SUBTLE, dp(8), Math.max(1, dp(1))));
            progressTv.setTextColor(ACCENT_CYAN_LIGHT);
            progressBarView.setVisibility(View.VISIBLE);
            progressBarView.setIndeterminate(areAnimationsEnabled());
        } else if (kind == PROG_ERROR) {
            progressBarView.stopAnimations();
            progressBarView.setVisibility(View.GONE);
            progressBannerBox.setBackground(roundedRect(STATE_ERROR_BG, STATE_ERROR_BORDER, dp(8), Math.max(1, dp(1))));
            progressTv.setTextColor(STATE_ERROR_TEXT);
        } else if (kind == PROG_SUCCESS) {
            progressBarView.stopAnimations();
            progressBarView.setVisibility(View.GONE);
            progressBannerBox.setBackground(roundedRect(STATE_READY_BG, STATE_READY_BORDER, dp(8), Math.max(1, dp(1))));
            progressTv.setTextColor(STATE_READY_TEXT);
            applyStatusVisual(lastStatusText, lastManagerMode);
        } else {
            progressBarView.stopAnimations();
            progressBarView.setVisibility(View.GONE);
            progressBannerBox.setBackground(roundedRect(SURFACE_FROSTED, BORDER_HAIRLINE, dp(8), Math.max(1, dp(1))));
            progressTv.setTextColor(INK_SOFT);
            applyStatusVisual(lastStatusText, lastManagerMode);
        }
    }

    // =========================================================================
    // Tactile Interactions, Enabled State & Restrained Entrance Motion
    // =========================================================================

    private void wireInteractive(View view, View.OnClickListener listener) {
        view.setClickable(true);
        view.setFocusable(true);
        if (listener != null) {
            view.setOnClickListener(listener);
        }
        view.setOnTouchListener(new View.OnTouchListener() {
            @Override
            public boolean onTouch(View v, MotionEvent event) {
                if (!v.isEnabled()) {
                    return false;
                }
                int act = event.getActionMasked();
                if (act == MotionEvent.ACTION_DOWN) {
                    v.animate().scaleX(0.985f).scaleY(0.985f).setDuration(80L).start();
                } else if (act == MotionEvent.ACTION_UP || act == MotionEvent.ACTION_CANCEL) {
                    v.animate().scaleX(1.0f).scaleY(1.0f).setDuration(135L)
                        .setInterpolator(new DecelerateInterpolator()).start();
                }
                return false;
            }
        });
        interactiveViews.add(view);
    }

    private void applyEnabledAll(boolean enabled) {
        for (int i = 0; i < interactiveViews.size(); i++) {
            setViewInteractive(interactiveViews.get(i), enabled);
        }
    }

    private void setViewInteractive(View view, boolean enabled) {
        if (view == null) {
            return;
        }
        view.animate().cancel();
        view.setTranslationY(0.0f);
        view.setScaleX(1.0f);
        view.setScaleY(1.0f);
        view.setEnabled(enabled);
        view.setClickable(enabled);
        view.setAlpha(enabled ? 1.0f : 0.48f);
    }

    private void runEntranceMotion(View heroBlock, View[] tiles) {
        if (!areAnimationsEnabled()) {
            return;
        }
        float offset = dp(10);
        if (heroBlock != null) {
            heroBlock.setAlpha(0f);
            heroBlock.setTranslationY(offset);
            heroBlock.animate()
                .alpha(1f)
                .translationY(0f)
                .setDuration(220L)
                .setInterpolator(new DecelerateInterpolator())
                .start();
        }
        if (tiles != null) {
            for (int i = 0; i < tiles.length; i++) {
                View t = tiles[i];
                if (t == null) {
                    continue;
                }
                float targetAlpha = t.isEnabled() ? 1.0f : 0.48f;
                t.setAlpha(0f);
                t.setTranslationY(offset);
                t.animate()
                    .alpha(targetAlpha)
                    .translationY(0f)
                    .setStartDelay(50L + (long) i * 38L)
                    .setDuration(200L)
                    .setInterpolator(new DecelerateInterpolator())
                    .start();
            }
        }
    }

    private boolean areAnimationsEnabled() {
        return areAnimationsEnabledFor(activity);
    }

    // =========================================================================
    // Drawable & Layout Utilities
    // =========================================================================

    private boolean isLandscapeWide() {
        DisplayMetrics dm = activity.getResources().getDisplayMetrics();
        float widthDp = dm.widthPixels / Math.max(1.0f, dm.density);
        return widthDp >= 600.0f && dm.widthPixels > dm.heightPixels;
    }

    private int dp(int value) {
        return Math.round(value * density);
    }

    private static View.OnClickListener actionAt(View.OnClickListener[] actions, int idx) {
        if (actions == null || idx < 0 || idx >= actions.length) {
            return null;
        }
        return actions[idx];
    }

    private static Typeface makeTypeface(int weight) {
        if (Build.VERSION.SDK_INT >= 28) {
            return Typeface.create(Typeface.SANS_SERIF, weight, false);
        }
        return weight >= 600 ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT;
    }

    private static Typeface makeCondensedTypeface(int weight) {
        try {
            Typeface base = Typeface.create("sans-serif-condensed", weight >= 600 ? Typeface.BOLD : Typeface.NORMAL);
            if (Build.VERSION.SDK_INT >= 28 && base != null) {
                return Typeface.create(base, weight, false);
            }
            if (base != null) {
                return base;
            }
        } catch (Throwable ignored) {
        }
        return makeTypeface(weight);
    }

    private static LinearLayout.LayoutParams marginLp(int w, int h, int l, int t, int r, int b) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(w, h);
        lp.setMargins(l, t, r, b);
        return lp;
    }

    private GradientDrawable roundedRect(int fillColor, int strokeColor, int radiusPx, int strokePx) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(fillColor);
        gd.setCornerRadius(radiusPx);
        if (strokeColor != 0 && strokePx > 0) {
            gd.setStroke(strokePx, strokeColor);
        }
        return gd;
    }

    private GradientDrawable circleDrawable(int color) {
        GradientDrawable gd = new GradientDrawable();
        gd.setShape(GradientDrawable.OVAL);
        gd.setColor(color);
        return gd;
    }

    private Drawable makeInteractiveBackground(
        int normalFill,
        int borderColor,
        int disabledFill,
        int radiusPx,
        int rippleColor
    ) {
        int stroke = Math.max(1, dp(1));
        StateListDrawable states = new StateListDrawable();
        states.addState(
            new int[]{-android.R.attr.state_enabled},
            roundedRect(disabledFill, BORDER_SUBTLE, radiusPx, stroke)
        );
        states.addState(
            new int[]{android.R.attr.state_pressed},
            roundedRect(SURFACE_PRESSED, ACCENT_CYAN_LIGHT, radiusPx, stroke)
        );
        states.addState(
            new int[0],
            roundedRect(normalFill, borderColor, radiusPx, stroke)
        );
        GradientDrawable mask = roundedRect(0xFFFFFFFF, 0, radiusPx, 0);
        return new RippleDrawable(ColorStateList.valueOf(rippleColor), states, mask);
    }

    private Drawable makeFeaturedStripeBackground() {
        int r = dp(8);
        StateListDrawable states = new StateListDrawable();
        states.addState(
            new int[]{-android.R.attr.state_enabled},
            new AccentStripeCardDrawable(density, SURFACE_INSET, BORDER_SUBTLE, BORDER_HAIRLINE, r)
        );
        states.addState(
            new int[]{android.R.attr.state_pressed},
            new AccentStripeCardDrawable(density, SURFACE_PRESSED, ACCENT_CYAN_LIGHT, ACCENT_CYAN, r)
        );
        states.addState(
            new int[0],
            new AccentStripeCardDrawable(density, SURFACE_FROSTED_FEATURED, BORDER_HAIRLINE, ACCENT_CYAN, r)
        );
        GradientDrawable mask = roundedRect(0xFFFFFFFF, 0, r, 0);
        return new RippleDrawable(ColorStateList.valueOf(RIPPLE_DARK_SURFACE), states, mask);
    }

    private Drawable makeBroadcastCtaBackground() {
        int r = dp(6);
        StateListDrawable states = new StateListDrawable();
        states.addState(
            new int[]{-android.R.attr.state_enabled},
            roundedRect(SURFACE_ELEVATED, BORDER_HAIRLINE, r, Math.max(1, dp(1)))
        );
        states.addState(
            new int[]{android.R.attr.state_pressed},
            new BroadcastCtaDrawable(density, r, true)
        );
        states.addState(
            new int[0],
            new BroadcastCtaDrawable(density, r, false)
        );
        GradientDrawable mask = roundedRect(0xFFFFFFFF, 0, r, 0);
        return new RippleDrawable(ColorStateList.valueOf(RIPPLE_CTA), states, mask);
    }

    // =========================================================================
    // Custom Views & Architectural Broadcast Drawables
    // =========================================================================

    private static final class MaxWidthFrameLayout extends FrameLayout {
        private final int maxWidthPx;

        MaxWidthFrameLayout(Activity context, int maxWidthPx) {
            super(context);
            this.maxWidthPx = maxWidthPx;
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            int widthSize = MeasureSpec.getSize(widthMeasureSpec);
            int widthMode = MeasureSpec.getMode(widthMeasureSpec);
            if (maxWidthPx > 0 && widthSize > maxWidthPx && widthMode != MeasureSpec.UNSPECIFIED) {
                widthMeasureSpec = MeasureSpec.makeMeasureSpec(maxWidthPx, widthMode);
            }
            super.onMeasure(widthMeasureSpec, heightMeasureSpec);
        }
    }

    /**
     * Smooth cinematic vertical gradient scrim over full-bleed hero photography:
     * 0x28040A18 -> 0xA8040A18 -> 0xF5040A18 -> 0xFF040A18 so floodlights & ball shine cleanly.
     */
    private static final class BroadcastHeroScrimDrawable extends Drawable {
        private final boolean landscape;
        private final boolean deeper;
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);

        BroadcastHeroScrimDrawable(boolean landscape, boolean deeper) {
            this.landscape = landscape;
            this.deeper = deeper;
        }

        @Override
        protected void onBoundsChange(Rect bounds) {
            super.onBoundsChange(bounds);
            float h = bounds.height();
            if (h <= 0f) {
                return;
            }
            if (deeper) {
                paint.setShader(new LinearGradient(
                    0f, 0f, 0f, h,
                    new int[]{0xB8040A18, 0xE6040A18, 0xFA040A18, 0xFF040A18},
                    new float[]{0.0f, 0.35f, 0.70f, 1.0f},
                    Shader.TileMode.CLAMP
                ));
            } else if (landscape) {
                paint.setShader(new LinearGradient(
                    0f, 0f, 0f, h,
                    new int[]{0x28040A18, 0x90040A18, 0xEE040A18, 0xFF040A18},
                    new float[]{0.0f, 0.42f, 0.78f, 1.0f},
                    Shader.TileMode.CLAMP
                ));
            } else {
                paint.setShader(new LinearGradient(
                    0f, 0f, 0f, h,
                    new int[]{0x28040A18, 0xA8040A18, 0xF5040A18, 0xFF040A18},
                    new float[]{0.0f, 0.42f, 0.66f, 0.86f},
                    Shader.TileMode.CLAMP
                ));
            }
        }

        @Override
        public void draw(Canvas canvas) {
            Rect b = getBounds();
            if (b.width() > 0 && b.height() > 0) {
                canvas.drawRect(b, paint);
            }
        }

        @Override
        public void setAlpha(int alpha) {
            paint.setAlpha(alpha);
        }

        @Override
        public void setColorFilter(ColorFilter colorFilter) {
            paint.setColorFilter(colorFilter);
        }

        @Override
        public int getOpacity() {
            return PixelFormat.TRANSLUCENT;
        }
    }

    /**
     * Sharp angled electric-cyan season tag ("26") matching UCL / EA FC 25 broadcast lower-thirds.
     */
    private static final class AngledSeasonTagDrawable extends Drawable {
        private final float d;
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path path = new Path();

        AngledSeasonTagDrawable(float density) {
            this.d = density;
            fillPaint.setStyle(Paint.Style.FILL);
        }

        @Override
        protected void onBoundsChange(Rect bounds) {
            super.onBoundsChange(bounds);
            float w = bounds.width();
            float h = bounds.height();
            if (w <= 0f || h <= 0f) {
                return;
            }
            float skew = Math.min(4.0f * d, w * 0.16f);
            path.reset();
            path.moveTo(skew, 0f);
            path.lineTo(w, 0f);
            path.lineTo(w - skew, h);
            path.lineTo(0f, h);
            path.close();

            fillPaint.setShader(new LinearGradient(
                0f, 0f, w, h,
                new int[]{ACCENT_CYAN, ACCENT_CYAN_LIGHT},
                null,
                Shader.TileMode.CLAMP
            ));
        }

        @Override
        public void draw(Canvas canvas) {
            if (!path.isEmpty()) {
                canvas.drawPath(path, fillPaint);
            }
        }

        @Override
        public void setAlpha(int alpha) {
            fillPaint.setAlpha(alpha);
        }

        @Override
        public void setColorFilter(ColorFilter colorFilter) {
            fillPaint.setColorFilter(colorFilter);
        }

        @Override
        public int getOpacity() {
            return PixelFormat.TRANSLUCENT;
        }
    }

    /**
     * Architectural horizontal cobalt -> electric-cyan broadcast CTA button with 1dp ice-cyan top highlight.
     */
    private static final class BroadcastCtaDrawable extends Drawable {
        private final float d;
        private final float radius;
        private final boolean pressed;
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint borderPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint topHighlightPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF rect = new RectF();
        private final Path clip = new Path();

        BroadcastCtaDrawable(float density, float radiusPx, boolean pressed) {
            this.d = density;
            this.radius = radiusPx;
            this.pressed = pressed;
            fillPaint.setStyle(Paint.Style.FILL);
            borderPaint.setStyle(Paint.Style.STROKE);
            borderPaint.setStrokeWidth(Math.max(1f, 1.0f * d));
            borderPaint.setColor(pressed ? 0xFF38BDF8 : 0x667DD3FC);
            topHighlightPaint.setStyle(Paint.Style.STROKE);
            topHighlightPaint.setStrokeWidth(Math.max(1.2f, 1.15f * d));
            topHighlightPaint.setColor(pressed ? 0xAA7DD3FC : 0xEEBAE6FD);
        }

        @Override
        protected void onBoundsChange(Rect bounds) {
            super.onBoundsChange(bounds);
            float w = bounds.width();
            float h = bounds.height();
            if (w <= 0f || h <= 0f) {
                return;
            }
            float half = 0.5f * d;
            rect.set(half, half, w - half, h - half);
            clip.reset();
            clip.addRoundRect(rect, radius, radius, Path.Direction.CW);
            fillPaint.setShader(new LinearGradient(
                0f, 0f, w, 0f,
                pressed
                    ? new int[]{0xFF173EA8, 0xFF1E4FD0, 0xFF0096C7}
                    : new int[]{ACCENT_COBALT, ACCENT_COBALT_MID, ACCENT_CYAN_END},
                new float[]{0.0f, 0.48f, 1.0f},
                Shader.TileMode.CLAMP
            ));
        }

        @Override
        public void draw(Canvas canvas) {
            Rect b = getBounds();
            if (b.width() <= 0 || b.height() <= 0) {
                return;
            }
            canvas.save();
            canvas.clipPath(clip);
            canvas.drawRoundRect(rect, radius, radius, fillPaint);
            // Razor-sharp 1dp bright ice-cyan top border highlight
            canvas.drawLine(radius * 0.6f, 0.9f * d, b.width() - radius * 0.6f, 0.9f * d, topHighlightPaint);
            canvas.restore();
            canvas.drawRoundRect(rect, radius, radius, borderPaint);
        }

        @Override
        public void setAlpha(int alpha) {
            fillPaint.setAlpha(alpha);
            borderPaint.setAlpha(alpha);
            topHighlightPaint.setAlpha(alpha);
        }

        @Override
        public void setColorFilter(ColorFilter colorFilter) {
            fillPaint.setColorFilter(colorFilter);
        }

        @Override
        public int getOpacity() {
            return PixelFormat.TRANSLUCENT;
        }
    }

    /**
     * Frosted midnight glass card with crisp 3dp left electric-cyan broadcast accent stripe clipped to 8dp corners.
     */
    private static final class AccentStripeCardDrawable extends Drawable {
        private final float d;
        private final float radius;
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint borderPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint stripePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF rect = new RectF();
        private final Path clip = new Path();

        AccentStripeCardDrawable(float density, int fillColor, int borderColor, int stripeColor, float radiusPx) {
            this.d = density;
            this.radius = radiusPx;
            fillPaint.setColor(fillColor);
            fillPaint.setStyle(Paint.Style.FILL);
            borderPaint.setColor(borderColor);
            borderPaint.setStyle(Paint.Style.STROKE);
            borderPaint.setStrokeWidth(Math.max(1f, 1.0f * d));
            stripePaint.setColor(stripeColor);
            stripePaint.setStyle(Paint.Style.FILL);
        }

        @Override
        protected void onBoundsChange(Rect bounds) {
            super.onBoundsChange(bounds);
            float w = bounds.width();
            float h = bounds.height();
            if (w <= 0f || h <= 0f) {
                return;
            }
            float half = 0.5f * d;
            rect.set(half, half, w - half, h - half);
            clip.reset();
            clip.addRoundRect(rect, radius, radius, Path.Direction.CW);
        }

        @Override
        public void draw(Canvas canvas) {
            Rect b = getBounds();
            if (b.width() <= 0 || b.height() <= 0) {
                return;
            }
            canvas.save();
            canvas.clipPath(clip);
            canvas.drawRoundRect(rect, radius, radius, fillPaint);
            canvas.drawRect(0f, 0f, 3.0f * d, b.height(), stripePaint);
            canvas.restore();
            canvas.drawRoundRect(rect, radius, radius, borderPaint);
        }

        @Override
        public void setAlpha(int alpha) {
            fillPaint.setAlpha(alpha);
            borderPaint.setAlpha(alpha);
            stripePaint.setAlpha(alpha);
        }

        @Override
        public void setColorFilter(ColorFilter colorFilter) {
            fillPaint.setColorFilter(colorFilter);
        }

        @Override
        public int getOpacity() {
            return PixelFormat.TRANSLUCENT;
        }
    }

    private static final class BroadcastProgressView extends View {
        private final Paint trackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF trackRect = new RectF();
        private final RectF fillRect = new RectF();
        private float progressFraction = 0.0f;
        private boolean indeterminate = false;
        private float shimmerPhase = 0.0f;
        private ValueAnimator animator;

        BroadcastProgressView(Activity context) {
            super(context);
            trackPaint.setColor(BORDER_HAIRLINE);
            fillPaint.setColor(ACCENT_CYAN);
        }

        void setProgressFraction(float fraction) {
            stopAnimations();
            this.indeterminate = false;
            this.progressFraction = Math.max(0.0f, Math.min(1.0f, fraction));
            invalidate();
        }

        void setIndeterminate(boolean animate) {
            this.indeterminate = true;
            if (!animate) {
                stopAnimations();
                this.shimmerPhase = 0.35f;
                invalidate();
                return;
            }
            if (animator != null && animator.isRunning()) {
                return;
            }
            animator = ValueAnimator.ofFloat(0.0f, 1.0f);
            animator.setDuration(1050L);
            animator.setRepeatCount(ValueAnimator.INFINITE);
            animator.setInterpolator(new LinearInterpolator());
            animator.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
                @Override
                public void onAnimationUpdate(ValueAnimator animation) {
                    shimmerPhase = (Float) animation.getAnimatedValue();
                    invalidate();
                }
            });
            animator.start();
        }

        void stopAnimations() {
            if (animator != null) {
                animator.cancel();
                animator = null;
            }
        }

        @Override
        protected void onDetachedFromWindow() {
            stopAnimations();
            super.onDetachedFromWindow();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth();
            float h = getHeight();
            if (w <= 0f || h <= 0f) {
                return;
            }
            float r = h * 0.5f;
            trackRect.set(0f, 0f, w, h);
            canvas.drawRoundRect(trackRect, r, r, trackPaint);

            if (indeterminate) {
                float segW = w * 0.34f;
                float start = -segW + shimmerPhase * (w + segW);
                float left = Math.max(0f, start);
                float right = Math.min(w, start + segW);
                if (right > left) {
                    fillRect.set(left, 0f, right, h);
                    canvas.drawRoundRect(fillRect, r, r, fillPaint);
                }
            } else if (progressFraction > 0f) {
                float right = Math.max(h, w * progressFraction);
                fillRect.set(0f, 0f, Math.min(w, right), h);
                canvas.drawRoundRect(fillRect, r, r, fillPaint);
            }
        }
    }

    /**
     * Crisp fallback vector hexagonal starball crest if hayo_ui/crest_3d.png is not yet packed.
     */
    private static final class CrestStarballDrawable extends Drawable {
        private final float d;
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint strokePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint starPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path hexPath = new Path();
        private final Path starPath = new Path();

        CrestStarballDrawable(float density) {
            this.d = density;
            fillPaint.setStyle(Paint.Style.FILL);
            strokePaint.setStyle(Paint.Style.STROKE);
            strokePaint.setStrokeJoin(Paint.Join.MITER);
            starPaint.setStyle(Paint.Style.FILL);
        }

        @Override
        protected void onBoundsChange(Rect bounds) {
            super.onBoundsChange(bounds);
            float w = bounds.width();
            float h = bounds.height();
            if (w <= 0f || h <= 0f) {
                return;
            }
            float cx = w * 0.5f;
            float cy = h * 0.5f;
            float r = Math.min(w, h) * 0.44f;
            hexPath.reset();
            for (int i = 0; i < 6; i++) {
                double ang = Math.toRadians(60 * i);
                float px = cx + (float) (r * Math.sin(ang));
                float py = cy - (float) (r * Math.cos(ang));
                if (i == 0) {
                    hexPath.moveTo(px, py);
                } else {
                    hexPath.lineTo(px, py);
                }
            }
            hexPath.close();

            float outerR = r * 0.54f;
            float innerR = r * 0.23f;
            starPath.reset();
            for (int i = 0; i < 10; i++) {
                double ang = Math.toRadians(-90 + i * 36);
                float sr = (i % 2 == 0) ? outerR : innerR;
                float px = cx + (float) (sr * Math.cos(ang));
                float py = cy + (float) (sr * Math.sin(ang));
                if (i == 0) {
                    starPath.moveTo(px, py);
                } else {
                    starPath.lineTo(px, py);
                }
            }
            starPath.close();

            fillPaint.setShader(new RadialGradient(
                cx, cy, r * 1.1f,
                new int[]{0xFF143168, 0xFF0A1A3D, 0xFF050C1F},
                new float[]{0.0f, 0.55f, 1.0f},
                Shader.TileMode.CLAMP
            ));
            strokePaint.setShader(new LinearGradient(
                0f, 0f, w, h,
                new int[]{0xFFEEF5FF, ACCENT_CYAN, 0xFF64748B, 0xFFEEF5FF},
                null,
                Shader.TileMode.CLAMP
            ));
            strokePaint.setStrokeWidth(Math.max(1.5f * d, w * 0.055f));
            starPaint.setShader(new LinearGradient(
                cx, cy - outerR, cx, cy + outerR,
                new int[]{0xFFFFFFFF, 0xFF94B4DA},
                null,
                Shader.TileMode.CLAMP
            ));
        }

        @Override
        public void draw(Canvas canvas) {
            canvas.drawPath(hexPath, fillPaint);
            canvas.drawPath(starPath, starPaint);
            canvas.drawPath(hexPath, strokePaint);
        }

        @Override
        public void setAlpha(int alpha) {
            fillPaint.setAlpha(alpha);
            strokePaint.setAlpha(alpha);
            starPaint.setAlpha(alpha);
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

    /**
     * Horizontal brand lockup container that always measures the trailing season tag first
     * so "26" never clips against the right language button on compact screens.
     */
    private static final class BrandLockupRow extends ViewGroup {
        private final int gapPx;

        BrandLockupRow(Activity activity, int gapPx) {
            super(activity);
            this.gapPx = gapPx;
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            int availW = MeasureSpec.getSize(widthMeasureSpec);
            int widthMode = MeasureSpec.getMode(widthMeasureSpec);
            int count = getChildCount();
            if (count == 0) {
                setMeasuredDimension(0, 0);
                return;
            }
            if (count == 1) {
                View c0 = getChildAt(0);
                c0.measure(widthMeasureSpec, MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
                setMeasuredDimension(
                    widthMode == MeasureSpec.EXACTLY ? availW : c0.getMeasuredWidth(),
                    c0.getMeasuredHeight()
                );
                return;
            }
            View brandView = getChildAt(0);
            View tagView = getChildAt(1);

            int unspec = MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED);
            tagView.measure(unspec, unspec);
            int tagW = tagView.getMeasuredWidth();
            int tagH = tagView.getMeasuredHeight();

            int brandMaxW = widthMode == MeasureSpec.UNSPECIFIED
                ? Integer.MAX_VALUE
                : Math.max(0, availW - tagW - gapPx);
            int brandWSpec = widthMode == MeasureSpec.UNSPECIFIED
                ? unspec
                : MeasureSpec.makeMeasureSpec(brandMaxW, MeasureSpec.AT_MOST);
            brandView.measure(brandWSpec, unspec);

            int totalW = brandView.getMeasuredWidth() + gapPx + tagW;
            int totalH = Math.max(brandView.getMeasuredHeight(), tagH);
            int finalW = widthMode == MeasureSpec.EXACTLY ? availW : Math.min(availW, totalW);
            setMeasuredDimension(finalW, totalH);
        }

        @Override
        protected void onLayout(boolean changed, int l, int t, int r, int b) {
            int count = getChildCount();
            if (count == 0) {
                return;
            }
            int h = b - t;
            View brandView = getChildAt(0);
            int bw = brandView.getMeasuredWidth();
            int bh = brandView.getMeasuredHeight();
            int by = Math.max(0, (h - bh) / 2);
            brandView.layout(0, by, bw, by + bh);

            if (count > 1) {
                View tagView = getChildAt(1);
                int tw = tagView.getMeasuredWidth();
                int th = tagView.getMeasuredHeight();
                int ty = Math.max(0, (h - th) / 2);
                int tx = bw + gapPx;
                tagView.layout(tx, ty, tx + tw, ty + th);
            }
        }
    }

    /**
     * Full-screen Midnight Navy + Electric Cyan Brand Entrance & Launch Transition Curtain.
     * Displays hayo_ui/crest_3d.png (with vector fallback), stadium floodlight radial bloom,
     * diagonal electric-cyan light sweep, and bold HAYO FOOTBALL · SEASON 26 broadcast lockup.
     */
    private static final class BrandEntranceView extends FrameLayout {
        private final Activity host;
        private final float d;
        private final boolean launchMode;
        private final Runnable onLaunchReady;
        private final Paint bgPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint glowPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint ringCyanPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint ringSlatePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint sweepPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint rulePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Matrix sweepMatrix = new Matrix();
        private LinearGradient sweepGradient;
        private final ImageView crestView;
        private final TextView titleView;
        private final TextView subView;
        private final TextView skipHintView;
        private final View centerBlock;
        private ValueAnimator animator;
        private float glowAlpha = 0.0f;
        private float ruleProgress = 0.0f;
        private float bgSweepProgress = -1.0f;
        private boolean finished = false;
        private boolean launchCallbackFired = false;

        BrandEntranceView(Activity activity, float density, boolean launchMode, Runnable onLaunchReady) {
            super(activity);
            this.host = activity;
            this.d = density;
            this.launchMode = launchMode;
            this.onLaunchReady = onLaunchReady;

            setWillNotDraw(false);
            setClickable(true);
            setFocusable(true);
            setElevation(24.0f * d);

            bgPaint.setColor(BG_CANVAS);
            bgPaint.setStyle(Paint.Style.FILL);

            ringSlatePaint.setColor(0x1E38BDF8);
            ringSlatePaint.setStyle(Paint.Style.STROKE);
            ringSlatePaint.setStrokeWidth(1.0f * d);

            ringCyanPaint.setColor(0x3800D4FF);
            ringCyanPaint.setStyle(Paint.Style.STROKE);
            ringCyanPaint.setStrokeWidth(1.2f * d);

            rulePaint.setColor(ACCENT_CYAN);
            rulePaint.setStyle(Paint.Style.STROKE);
            rulePaint.setStrokeWidth(1.5f * d);

            sweepPaint.setStyle(Paint.Style.FILL);

            LinearLayout stack = new LinearLayout(activity);
            stack.setOrientation(LinearLayout.VERTICAL);
            stack.setGravity(Gravity.CENTER_HORIZONTAL);
            stack.setClipChildren(false);
            stack.setClipToPadding(false);
            stack.setPadding(Math.round(16 * d), Math.round(8 * d), Math.round(16 * d), Math.round(10 * d));
            this.centerBlock = stack;

            int crestSize = Math.round((launchMode ? 88 : 104) * d);
            this.crestView = new ImageView(activity);
            this.crestView.setScaleType(ImageView.ScaleType.FIT_CENTER);
            Bitmap crestBmp = loadCrestBitmap(activity);
            if (crestBmp != null) {
                this.crestView.setImageBitmap(crestBmp);
            } else {
                this.crestView.setImageDrawable(new CrestStarballDrawable(d));
            }
            stack.addView(crestView, marginLp(crestSize, crestSize, 0, 0, 0, Math.round(18 * d)));

            this.titleView = new TextView(activity);
            this.titleView.setText(BRAND_NAME);
            this.titleView.setTextSize(launchMode ? 24.0f : 27.0f);
            this.titleView.setTextColor(INK_HERO);
            this.titleView.setTypeface(makeCondensedTypeface(700));
            this.titleView.setLetterSpacing(0.14f);
            this.titleView.setGravity(Gravity.CENTER);
            this.titleView.setMaxLines(1);
            this.titleView.setIncludeFontPadding(true);
            this.titleView.setPadding(Math.round(4 * d), Math.round(2 * d), Math.round(4 * d), Math.round(2 * d));
            stack.addView(titleView, marginLp(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT,
                0, 0, 0, Math.round(6 * d)
            ));

            this.subView = new TextView(activity);
            this.subView.setText(formatEntranceSubtitle(UiStrings.isEnglish(), launchMode));
            this.subView.setTextSize(10.5f);
            this.subView.setTextColor(ACCENT_CYAN_LIGHT);
            this.subView.setTypeface(makeTypeface(700));
            this.subView.setLetterSpacing(0.14f);
            this.subView.setGravity(Gravity.CENTER);
            this.subView.setMaxLines(1);
            this.subView.setIncludeFontPadding(true);
            this.subView.setPadding(Math.round(6 * d), Math.round(2 * d), Math.round(6 * d), Math.round(6 * d));
            stack.addView(subView, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT
            ));

            addView(stack, new FrameLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, Gravity.CENTER
            ));

            this.skipHintView = new TextView(activity);
            if (!launchMode) {
                this.skipHintView.setText(UiStrings.isEnglish() ? "TAP TO SKIP" : "\u8f7b\u89e6\u8df3\u8fc7");
                this.skipHintView.setTextSize(9.5f);
                this.skipHintView.setTextColor(INK_TERTIARY);
                this.skipHintView.setTypeface(makeTypeface(600));
                this.skipHintView.setLetterSpacing(0.16f);
                this.skipHintView.setGravity(Gravity.CENTER);
                FrameLayout.LayoutParams hintLp = new FrameLayout.LayoutParams(
                    ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT,
                    Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL
                );
                hintLp.bottomMargin = Math.round(32 * d);
                addView(skipHintView, hintLp);
            } else {
                this.skipHintView.setVisibility(View.GONE);
            }

            setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    skipNow();
                }
            });

            if (launchMode) {
                setAlpha(0.0f);
            } else {
                crestView.setAlpha(0.0f);
                crestView.setScaleX(0.84f);
                crestView.setScaleY(0.84f);
                titleView.setAlpha(0.0f);
                titleView.setTranslationY(10.0f * d);
                subView.setAlpha(0.0f);
                subView.setTranslationY(8.0f * d);
                skipHintView.setAlpha(0.0f);
            }
        }

        @Override
        protected void onSizeChanged(int w, int h, int oldw, int oldh) {
            super.onSizeChanged(w, h, oldw, oldh);
            if (w <= 0 || h <= 0) {
                return;
            }
            glowPaint.setShader(new RadialGradient(
                w * 0.5f, h * 0.44f, Math.max(w, h) * 0.54f,
                new int[]{0x420F2450, 0x2600D4FF, 0x00040A18},
                new float[]{0.0f, 0.36f, 1.0f},
                Shader.TileMode.CLAMP
            ));
            sweepGradient = new LinearGradient(
                -w * 0.24f, -h * 0.10f, w * 0.24f, h * 0.10f,
                new int[]{0x0000D4FF, 0x1E38BDF8, 0x3800D4FF, 0x1A1D4ED8, 0x00040A18},
                new float[]{0.0f, 0.34f, 0.50f, 0.68f, 1.0f},
                Shader.TileMode.CLAMP
            );
            sweepPaint.setShader(sweepGradient);
        }

        void start() {
            if (finished) {
                return;
            }
            long duration = launchMode ? LAUNCH_TRANSITION_DURATION_MS : COLD_ENTRANCE_DURATION_MS;
            animator = ValueAnimator.ofFloat(0.0f, 1.0f);
            animator.setDuration(duration);
            animator.setInterpolator(new LinearInterpolator());
            animator.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
                @Override
                public void onAnimationUpdate(ValueAnimator animation) {
                    applyProgress((Float) animation.getAnimatedValue());
                }
            });
            animator.addListener(new AnimatorListenerAdapter() {
                @Override
                public void onAnimationEnd(Animator animation) {
                    if (finished) {
                        return;
                    }
                    if (launchMode) {
                        finished = true;
                        fireLaunchCallbackOnce();
                    } else {
                        cancelAndRemove();
                    }
                }
            });
            animator.start();
        }

        private void applyProgress(float t) {
            if (launchMode) {
                float fadeIn = easeOutCubic(computeEntrancePhase(t, 0.0f, 0.36f));
                setAlpha(fadeIn);
                float crestScale = 0.92f + 0.08f * fadeIn;
                crestView.setScaleX(crestScale);
                crestView.setScaleY(crestScale);
                glowAlpha = fadeIn;
                ruleProgress = easeOutCubic(computeEntrancePhase(t, 0.14f, 0.78f));
                bgSweepProgress = t >= 0.12f && t <= 0.92f ? computeEntrancePhase(t, 0.12f, 0.92f) : -1.0f;
            } else {
                float crestP = easeOutCubic(computeEntrancePhase(t, 0.0f, 0.28f));
                float textP = easeOutCubic(computeEntrancePhase(t, 0.22f, 0.50f));
                float exitP = computeEntrancePhase(t, 0.76f, 1.0f);

                glowAlpha = easeOutCubic(computeEntrancePhase(t, 0.0f, 0.25f));
                ruleProgress = easeOutCubic(computeEntrancePhase(t, 0.22f, 0.58f));

                float scale = 0.84f + 0.16f * crestP + 0.025f * exitP;
                crestView.setAlpha(crestP);
                crestView.setScaleX(scale);
                crestView.setScaleY(scale);
                bgSweepProgress = t >= 0.18f && t <= 0.68f ? computeEntrancePhase(t, 0.18f, 0.68f) : -1.0f;

                titleView.setAlpha(textP);
                titleView.setTranslationY((1.0f - textP) * 10.0f * d);
                subView.setAlpha(textP);
                subView.setTranslationY((1.0f - textP) * 8.0f * d);
                skipHintView.setAlpha(textP * 0.74f);

                setAlpha(1.0f - exitP);
            }
            invalidate();
        }

        private void skipNow() {
            if (finished) {
                return;
            }
            finished = true;
            if (animator != null) {
                animator.cancel();
                animator = null;
            }
            if (launchMode) {
                setAlpha(1.0f);
                fireLaunchCallbackOnce();
                return;
            }
            animate()
                .alpha(0.0f)
                .setDuration(110L)
                .setInterpolator(new PathInterpolator(0.2f, 0.0f, 0.4f, 1.0f))
                .withEndAction(new Runnable() {
                    @Override
                    public void run() {
                        removeSelf();
                    }
                })
                .start();
        }

        private void fireLaunchCallbackOnce() {
            if (launchCallbackFired) {
                return;
            }
            launchCallbackFired = true;
            if (onLaunchReady != null) {
                onLaunchReady.run();
            }
        }

        void cancelAndRemove() {
            finished = true;
            if (animator != null) {
                animator.cancel();
                animator = null;
            }
            animate().cancel();
            removeSelf();
        }

        private void removeSelf() {
            clearOverlayRef(host, this);
            if (getParent() instanceof ViewGroup) {
                ((ViewGroup) getParent()).removeView(this);
            }
        }

        @Override
        protected void onDetachedFromWindow() {
            finished = true;
            if (animator != null) {
                animator.cancel();
                animator = null;
            }
            animate().cancel();
            crestView.setImageDrawable(null);
            clearOverlayRef(host, this);
            super.onDetachedFromWindow();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth();
            float h = getHeight();
            if (w <= 0f || h <= 0f) {
                return;
            }
            canvas.drawRect(0f, 0f, w, h, bgPaint);

            if (glowAlpha > 0.005f) {
                glowPaint.setAlpha(Math.round(255f * glowAlpha));
                canvas.drawRect(0f, 0f, w, h, glowPaint);
            }

            float cx = w * 0.5f;
            float cy = h * 0.5f;
            float pitchR = Math.min(w, h) * 0.26f;
            canvas.drawCircle(cx, cy, pitchR, ringCyanPaint);
            canvas.drawCircle(cx, cy, pitchR * 1.38f, ringSlatePaint);

            if (ruleProgress > 0.005f) {
                float halfLine = Math.min(w * 0.36f, 140.0f * d) * ruleProgress;
                float ruleY = centerBlock.getBottom() + 12.0f * d;
                if (ruleY > h * 0.45f && ruleY < h - 24.0f * d) {
                    rulePaint.setAlpha(Math.round(180f * ruleProgress));
                    canvas.drawLine(cx - halfLine, ruleY, cx + halfLine, ruleY, rulePaint);
                }
            }

            if (sweepGradient != null && bgSweepProgress >= 0.0f && bgSweepProgress <= 1.0f) {
                float dx = -w * 0.35f + bgSweepProgress * w * 1.70f;
                float dy = -h * 0.15f + bgSweepProgress * h * 0.30f;
                sweepMatrix.reset();
                sweepMatrix.setTranslate(dx, dy);
                sweepGradient.setLocalMatrix(sweepMatrix);
                canvas.drawRect(0f, 0f, w, h, sweepPaint);
            }
        }
    }

    /**
     * Unified 24x24 normalized Canvas vector icon library (zero emojis, uniform stroke weight).
     */
    private static final class VectorIconDrawable extends Drawable {
        private final int iconId;
        private final Paint strokePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path path = new Path();
        private final RectF oval = new RectF();

        VectorIconDrawable(int iconId, int color, float density) {
            this.iconId = iconId;
            strokePaint.setColor(color);
            strokePaint.setStyle(Paint.Style.STROKE);
            strokePaint.setStrokeCap(Paint.Cap.ROUND);
            strokePaint.setStrokeJoin(Paint.Join.ROUND);

            fillPaint.setColor(color);
            fillPaint.setStyle(Paint.Style.FILL);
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
            strokePaint.setStrokeWidth(1.9f);

            path.reset();
            switch (iconId) {
                case ICON_CHEVRON_RIGHT:
                    strokePaint.setStrokeWidth(2.3f);
                    path.moveTo(8.5f, 5.5f);
                    path.lineTo(15.5f, 12.0f);
                    path.lineTo(8.5f, 18.5f);
                    canvas.drawPath(path, strokePaint);
                    break;

                case ICON_SLIDERS:
                    canvas.drawLine(4f, 6f, 7f, 6f, strokePaint);
                    canvas.drawLine(12f, 6f, 20f, 6f, strokePaint);
                    canvas.drawCircle(9.5f, 6f, 2.2f, strokePaint);

                    canvas.drawLine(4f, 12f, 13.5f, 12f, strokePaint);
                    canvas.drawLine(18.5f, 12f, 20f, 12f, strokePaint);
                    canvas.drawCircle(16f, 12f, 2.2f, strokePaint);

                    canvas.drawLine(4f, 18f, 8.5f, 18f, strokePaint);
                    canvas.drawLine(13.5f, 18f, 20f, 18f, strokePaint);
                    canvas.drawCircle(11f, 18f, 2.2f, strokePaint);
                    break;

                case ICON_FACE_MESH:
                    oval.set(5.2f, 3.2f, 18.8f, 20.8f);
                    canvas.drawOval(oval, strokePaint);
                    canvas.drawLine(12f, 3.4f, 12f, 20.6f, strokePaint);
                    path.moveTo(5.6f, 10.6f);
                    path.quadTo(12f, 12.2f, 18.4f, 10.6f);
                    path.moveTo(6.6f, 15.6f);
                    path.quadTo(12f, 17.2f, 17.4f, 15.6f);
                    canvas.drawPath(path, strokePaint);
                    canvas.drawCircle(12f, 11.4f, 1.15f, fillPaint);
                    canvas.drawCircle(9.2f, 11.0f, 0.85f, fillPaint);
                    canvas.drawCircle(14.8f, 11.0f, 0.85f, fillPaint);
                    break;

                case ICON_SAVE_VAULT:
                    oval.set(3.5f, 4.5f, 20.5f, 19.5f);
                    canvas.drawRoundRect(oval, 2.5f, 2.5f, strokePaint);
                    canvas.drawLine(3.8f, 9.5f, 20.2f, 9.5f, strokePaint);
                    canvas.drawLine(9.5f, 14.2f, 14.5f, 14.2f, strokePaint);
                    break;

                case ICON_CARD_FRAME:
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
                    break;

                case ICON_WRENCH_CHECK:
                    oval.set(4.0f, 4.0f, 20.0f, 20.0f);
                    canvas.drawArc(oval, -55f, 295f, false, strokePaint);
                    path.moveTo(15.2f, 4.2f);
                    path.lineTo(19.0f, 4.6f);
                    path.lineTo(18.2f, 8.4f);
                    path.moveTo(8.8f, 12.2f);
                    path.lineTo(11.1f, 14.5f);
                    path.lineTo(15.4f, 10.0f);
                    canvas.drawPath(path, strokePaint);
                    break;

                case ICON_GUIDE_BOOK:
                    path.moveTo(4.5f, 5.5f);
                    path.lineTo(11.0f, 5.5f);
                    path.quadTo(12.0f, 5.5f, 12.0f, 7.0f);
                    path.lineTo(12.0f, 19.0f);
                    path.quadTo(12.0f, 17.8f, 10.6f, 17.8f);
                    path.lineTo(4.5f, 17.8f);
                    path.close();
                    path.moveTo(19.5f, 5.5f);
                    path.lineTo(13.0f, 5.5f);
                    path.quadTo(12.0f, 5.5f, 12.0f, 7.0f);
                    path.lineTo(12.0f, 19.0f);
                    path.quadTo(12.0f, 17.8f, 13.4f, 17.8f);
                    path.lineTo(19.5f, 17.8f);
                    path.close();
                    canvas.drawPath(path, strokePaint);
                    break;

                case ICON_INFO_DOC:
                    path.moveTo(6.0f, 3.5f);
                    path.lineTo(14.5f, 3.5f);
                    path.lineTo(18.5f, 7.5f);
                    path.lineTo(18.5f, 20.5f);
                    path.lineTo(6.0f, 20.5f);
                    path.close();
                    canvas.drawPath(path, strokePaint);
                    canvas.drawLine(14.2f, 3.8f, 14.2f, 7.8f, strokePaint);
                    canvas.drawLine(14.2f, 7.8f, 18.2f, 7.8f, strokePaint);
                    canvas.drawLine(9.0f, 12.2f, 15.5f, 12.2f, strokePaint);
                    canvas.drawLine(9.0f, 15.8f, 13.8f, 15.8f, strokePaint);
                    break;

                case ICON_GLOBE:
                    canvas.drawCircle(12f, 12f, 8.5f, strokePaint);
                    oval.set(8.2f, 3.5f, 15.8f, 20.5f);
                    canvas.drawOval(oval, strokePaint);
                    canvas.drawLine(3.8f, 12f, 20.2f, 12f, strokePaint);
                    break;

                case ICON_ARROW_LEFT:
                    canvas.drawLine(19.0f, 12.0f, 5.5f, 12.0f, strokePaint);
                    path.moveTo(11.0f, 6.5f);
                    path.lineTo(5.5f, 12.0f);
                    path.lineTo(11.0f, 17.5f);
                    canvas.drawPath(path, strokePaint);
                    break;

                case ICON_UPGRADE:
                    path.moveTo(6.5f, 11.8f);
                    path.lineTo(12.0f, 6.3f);
                    path.lineTo(17.5f, 11.8f);
                    path.moveTo(6.5f, 17.6f);
                    path.lineTo(12.0f, 12.1f);
                    path.lineTo(17.5f, 17.6f);
                    canvas.drawPath(path, strokePaint);
                    break;

                case ICON_DEDUP:
                    oval.set(4.0f, 4.5f, 14.5f, 15.5f);
                    canvas.drawRoundRect(oval, 2.0f, 2.0f, strokePaint);
                    oval.set(9.5f, 8.5f, 20.0f, 19.5f);
                    canvas.drawRoundRect(oval, 2.0f, 2.0f, strokePaint);
                    canvas.drawLine(12.4f, 14.0f, 17.1f, 14.0f, strokePaint);
                    break;

                case ICON_EXPORT:
                    path.moveTo(4.5f, 14.8f);
                    path.lineTo(4.5f, 18.8f);
                    path.lineTo(19.5f, 18.8f);
                    path.lineTo(19.5f, 14.8f);
                    canvas.drawPath(path, strokePaint);
                    canvas.drawLine(12.0f, 14.8f, 12.0f, 5.2f, strokePaint);
                    path.reset();
                    path.moveTo(8.0f, 9.2f);
                    path.lineTo(12.0f, 5.2f);
                    path.lineTo(16.0f, 9.2f);
                    canvas.drawPath(path, strokePaint);
                    break;

                case ICON_IMPORT:
                    path.moveTo(4.5f, 14.8f);
                    path.lineTo(4.5f, 18.8f);
                    path.lineTo(19.5f, 18.8f);
                    path.lineTo(19.5f, 14.8f);
                    canvas.drawPath(path, strokePaint);
                    canvas.drawLine(12.0f, 5.0f, 12.0f, 14.5f, strokePaint);
                    path.reset();
                    path.moveTo(8.0f, 10.6f);
                    path.lineTo(12.0f, 14.6f);
                    path.lineTo(16.0f, 10.6f);
                    canvas.drawPath(path, strokePaint);
                    break;

                case ICON_EXTERNAL:
                    path.moveTo(14.0f, 5.0f);
                    path.lineTo(19.2f, 5.0f);
                    path.lineTo(19.2f, 10.2f);
                    canvas.drawPath(path, strokePaint);
                    canvas.drawLine(11.5f, 12.5f, 19.0f, 5.2f, strokePaint);
                    path.reset();
                    path.moveTo(18.5f, 14.0f);
                    path.lineTo(18.5f, 18.2f);
                    path.quadTo(18.5f, 19.5f, 17.2f, 19.5f);
                    path.lineTo(5.8f, 19.5f);
                    path.quadTo(4.5f, 19.5f, 4.5f, 18.2f);
                    path.lineTo(4.5f, 6.8f);
                    path.quadTo(4.5f, 5.5f, 5.8f, 5.5f);
                    path.lineTo(10.0f, 5.5f);
                    canvas.drawPath(path, strokePaint);
                    break;

                case ICON_TELEGRAM:
                    path.moveTo(20.6f, 4.4f);
                    path.lineTo(3.4f, 11.2f);
                    path.lineTo(9.8f, 13.6f);
                    path.lineTo(18.4f, 6.8f);
                    path.lineTo(11.6f, 15.4f);
                    path.lineTo(17.4f, 19.6f);
                    path.close();
                    canvas.drawPath(path, strokePaint);
                    canvas.drawLine(9.8f, 13.6f, 10.6f, 18.8f, strokePaint);
                    canvas.drawLine(10.6f, 18.8f, 13.2f, 16.4f, strokePaint);
                    break;

                default:
                    break;
            }
            canvas.restore();
        }

        @Override
        public void setAlpha(int alpha) {
            strokePaint.setAlpha(alpha);
            fillPaint.setAlpha(alpha);
        }

        @Override
        public void setColorFilter(ColorFilter colorFilter) {
            strokePaint.setColorFilter(colorFilter);
            fillPaint.setColorFilter(colorFilter);
        }

        @Override
        public int getOpacity() {
            return PixelFormat.TRANSLUCENT;
        }
    }
}
