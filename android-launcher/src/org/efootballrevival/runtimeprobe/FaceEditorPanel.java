package org.efootballrevival.runtimeprobe;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Application;
import android.app.Dialog;
import android.content.ActivityNotFoundException;
import android.content.DialogInterface;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.SystemClock;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.Base64;
import android.util.DisplayMetrics;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.BaseAdapter;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

public final class FaceEditorPanel {
    private static final int PICK_FACE_PNG = 16911;
    private static final int MAX_PNG_BYTES = 12 * 1024 * 1024;
    private static final int MAX_RAW_READ_BYTES = 24 * 1024 * 1024;

    // UCL / EA FC 25 Broadcast studio palette aligned with BootScreenUi
    private static final int BG_DARK = 0xFF040A18;
    private static final int SURFACE = 0xFF0B1730;
    private static final int STUDIO_BG = 0xFF060E20;
    private static final int CARD_BG = 0xFF102242;
    private static final int CARD_ALT = 0xFF0B1934;
    private static final int BORDER_HAIRLINE = 0xFF254170;
    private static final int BORDER_GOLD_SUBTLE = 0xFF1E568A;
    private static final int GOLD = 0xFF00D4FF;
    private static final int GOLD_INK = 0xFF040A18;
    private static final int ACCENT = 0xFFCCE0F5;
    private static final int INK = 0xFFEEF5FF;
    private static final int MUTED = 0xFF94B4DA;
    private static final int BTN_PRIMARY = 0xFF1D4ED8;
    private static final int BTN_GREEN = 0xFF15803D;
    private static final int BTN_RED = 0xFF991B1B;
    private static final int BTN_DARK = 0xFF13264A;
    private static final int BTN_AMBER = 0xFFB45309;
    private static final int OK_GREEN = 0xFF22C55E;
    private static final int WARN_ORANGE = 0xFFFBBF24;
    private static final int ERR_RED = 0xFFFCA5A5;

    private static final int PREVIEW_MODE_3D_HIGH = 0;
    private static final int PREVIEW_MODE_3D_LOW = 1;
    private static final int PREVIEW_MODE_2D = 2;

    private static final String[][] FACE_PRESETS = new String[][]{
        {"CR7 Young MU '08", "56322"},
        {"CR7 RM '12", "56323"},
        {"CR7 Modern", "4522"},
        {"CR7 MU 21-22", "4522lg00v0000"},
        {"CR7 BT '26", "4522ep01v0291"},
        {"R9 Ronaldo", "37576"},
        {"Z. Zidane", "9901397"},
        {"T. Henry", "56321"},
        {"Ibra Barça '09", "56328"},
        {"Ibra Official Scan", "2586ep01v0282"}
    };

    private static final long[][] LEGEND_CANDIDATE_CIDS = new long[][]{
        {89136418985302L},
        {89136418985303L},
        {88046292734664L, 37576L},
        {89136418985301L, 9901397L, 88046302598485L},
        {88046326283295L, 88046312750111L},
        {89136418985308L}
    };
    private static final String[] LEGEND_QUICK_LABELS = new String[]{
        "CR7 MU 07-08",
        "CR7 RM '12",
        "R9 Ronaldo",
        "Z. Zidane",
        "T. Henry",
        "Ibra Barça '09"
    };

    private static final String[][] BOOT_PRESETS = new String[][]{
        {"CR7 Superfly (0x07E5)", "2021"},
        {"Superfly 9 Elite", "2022"},
        {"Messi Crazyfast", "1071"},
        {"Phantom GT2", "2062"},
        {"FUTURE 1.4", "3052"}
    };

    private static final String[] SKIN_LABELS = new String[]{
        "1 Very Light", "2 Light", "3 Medium", "4 Tan", "5 Dark", "6 Deep Dark"
    };
    private static final int[] SKIN_SWATCHES = new int[]{
        0xFFF6D7C3, 0xFFEBC0A2, 0xFFD9A37C, 0xFFB97D56, 0xFF8C5535, 0xFF5A331E
    };

    private static final String[] SLEEVE_OPTIONS = new String[]{
        "0 · Auto (Seasonal)", "1 · Short Sleeve", "2 · Long Sleeve"
    };
    private static final String[] SHIRT_TUCK_OPTIONS = new String[]{
        "0 · Tucked In", "1 · Untucked"
    };
    private static final String[] SOCK_OPTIONS = new String[]{
        "0 · Normal (Medium)", "1 · Long", "2 · Short"
    };
    private static final String[] UNDERSHIRT_OPTIONS = new String[]{
        "0 · None", "1 · Standard Undershirt", "2 · High-Neck Undershirt"
    };
    private static final String[] TIGHTS_OPTIONS = new String[]{
        "0 · None", "1 · Short Tights", "2 · Long Tights (Winter)", "3 · Both (Short/Long)"
    };
    private static final String[] WRIST_TAPE_OPTIONS = new String[]{
        "0 · None", "1 · Right Wrist Only", "2 · Left Wrist Only", "3 · Both Wrists"
    };
    private static final String[] TAPE_COLOR_OPTIONS = new String[]{
        "0 · Kit Color", "1 · White", "2 · Black", "3 · Cream / Beige"
    };
    private static final String[] ON_OFF_OPTIONS = new String[]{
        "0 · None", "1 · On"
    };
    private static final String[] GLOVE_COLOR_OPTIONS = new String[]{
        "0 · White", "1 · Black", "2 · Red", "3 · Blue",
        "4 · Yellow", "5 · Green", "6 · Purple", "7 · Gold / Cyan"
    };
    private static final String[] EYE_COLOR_OPTIONS = new String[]{
        "0 · Dark Brown", "1 · Brown", "2 · Light Brown", "3 · Hazel",
        "4 · Blue", "5 · Light Blue", "6 · Green", "7 · Gray",
        "8 · Amber", "9 · Black", "10 · Special"
    };

    private static FaceEditorPanel active;

    private final Activity activity;
    private Dialog dialog;
    private LinearLayout rootView;
    private Application.ActivityLifecycleCallbacks activityLifecycleCb;
    private boolean closed;
    private boolean openedDirectlyForPlayer;
    private boolean catalogDirty;

    // Catalog cache
    private JSONObject hookInfo = new JSONObject();
    private final List<JSONObject> ownedPlayers = new ArrayList<JSONObject>();
    private final List<JSONObject> cachedFaceKeys = new ArrayList<JSONObject>();
    private final List<JSONObject> bootsCatalog = new ArrayList<JSONObject>();
    private int ownedTotal;
    private int faceKeysTotal;
    private String lastPlayerSearch = "";

    // Current player editor state
    private long currentCid;
    private String currentPlayerName = "";
    private JSONObject currentPlayerData;
    private String activePreviewTarget = "face";
    private Bitmap cachedFaceBitmap;
    private Bitmap cachedHairBitmap;
    private String cachedPreviewFaceKey = "";
    private int previewRequestSeq = 0;
    private String pendingImportTarget = "face";
    private String pendingImportFaceKey = "";

    // Editor view references
    private int previewMode = PREVIEW_MODE_3D_HIGH;
    private boolean glPreviewAvailable = true;
    private int activeCameraPreset = Face3DPreviewView.PRESET_FRONT;
    private Face3DPreviewView face3DView;
    private FrameLayout previewViewportFrame;
    private LinearLayout preview2DContainer;
    private LinearLayout previewCameraBar;
    private TextView preview3dOverlayBadge;
    private TextView preview3dEngineBadge;
    private TextView preview3dStatusText;
    private String lastPreviewEngineTag = "";
    private long lastPreviewElapsedMs = -1L;
    private Button modeBtn3dHigh;
    private Button modeBtn3dLow;
    private Button modeBtn2d;
    private Button[] cameraPresetButtons;
    private int lastPreviewLodUsed = -1;
    private boolean lastPreviewHasMesh = false;
    private boolean lastPreviewHasFaceTex = false;
    private boolean lastPreviewHasHairMesh = false;
    private String lastLowGfxModeName = "standard_1024";
    private final float[] liveFaceTone = new float[]{0.0f, 0.0f, 0.0f, 0.0f};
    private final float[] liveHairTone = new float[]{0.0f, 0.0f, 0.0f, 0.0f};
    private boolean updatingToneSliders = false;

    private ImageView previewImageView;
    private TextView previewMetaText;
    private TextView previewHealthBadge;
    private Button previewBtnFace;
    private Button previewBtnHair;
    private Button[] tabButtons;
    private LinearLayout[] tabContainers;
    private int activeTabIndex = 0;

    // Tab 1 controls
    private EditText faceKeyInput;
    private TextView bindingSummaryText;

    // Tab 2 controls
    private TextView texStatusText;
    private Button texTargetFaceBtn;
    private Button texTargetHairBtn;
    private String editTextureTarget = "face";
    private SeekBar brightnessBar;
    private SeekBar contrastBar;
    private SeekBar warmthBar;
    private SeekBar saturationBar;
    private TextView brightnessLabel;
    private TextView contrastLabel;
    private TextView warmthLabel;
    private TextView saturationLabel;
    private CheckBox fromBackupCheck;
    private Button autofixBtn;
    private Button applyToneBtn;
    private Button importPngBtn;
    private Button restoreTexBackupBtn;

    // Tab 3 controls
    private int selectedSkinColor = 3;
    private Button[] skinButtons;
    private Spinner sleeveSpinner;
    private Spinner shirtTuckSpinner;
    private Spinner sockSpinner;
    private Spinner undershirtSpinner;
    private Spinner tightsSpinner;
    private Spinner wristTapeSpinner;
    private Spinner wristLeftColorSpinner;
    private Spinner wristRightColorSpinner;
    private Spinner ankleTapeSpinner;
    private Spinner winterGlovesSpinner;
    private Spinner winterGlovesColorSpinner;
    private Spinner eyeColorSpinner;
    private SeekBar hairRBar;
    private SeekBar hairGBar;
    private SeekBar hairBBar;
    private TextView hairRgbLabel;
    private View hairRgbSwatch;
    private EditText hairstyleIdInput;
    private Spinner hairAccessorySpinner;
    private Spinner bootsSpinner;
    private EditText bootIdInput;
    private boolean updatingBootWidgets;
    private EditText donorCidInput;
    private CheckBox cloneBootsCheck;
    private Button restoreAppBackupBtn;
    private TextView appStatusText;

    private interface RpcCallback {
        void onSuccess(JSONObject response) throws Exception;
    }

    private FaceEditorPanel(Activity activity) {
        this.activity = activity;
    }

    // =========================================================================
    // Public Entry Points (Hooked from GatewayBootActivity & PlayerEditorPanel)
    // =========================================================================

    public static Runnable launcher(final Activity activity) {
        return new Runnable() {
            @Override
            public void run() {
                show(activity);
            }
        };
    }

    public static void show(Activity activity) {
        if (activity == null || activity.isFinishing() || activity.isDestroyed()) {
            return;
        }
        dismissActive();
        FaceEditorPanel panel = new FaceEditorPanel(activity);
        panel.openedDirectlyForPlayer = false;
        active = panel;
        panel.openDialog();
        panel.loadCatalogAndShowPicker("", true, true);
    }

    public static void showForPlayer(Activity activity, long cid, String playerName) {
        if (activity == null || activity.isFinishing() || activity.isDestroyed()) {
            return;
        }
        if (cid <= 0L) {
            show(activity);
            return;
        }
        dismissActive();
        FaceEditorPanel panel = new FaceEditorPanel(activity);
        panel.openedDirectlyForPlayer = true;
        panel.currentCid = cid;
        panel.currentPlayerName = playerName == null ? ("Player " + cid) : playerName;
        active = panel;
        panel.openDialog();
        panel.loadInitialForDirectPlayer(cid, panel.currentPlayerName);
    }

    public static void attachQuickLaunchCard(final Activity activity, LinearLayout parent, final JSONObject player) {
        if (activity == null || parent == null || player == null) {
            return;
        }
        final long cid = parseLongSafe(player.optString("id", ""), 0L);
        final String name = player.optString("name", "Player");

        LinearLayout card = new LinearLayout(activity);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(activity, 14), dp(activity, 12), dp(activity, 14), dp(activity, 12));
        card.setBackground(roundedBox(activity, SURFACE, 12, 1, BORDER_GOLD_SUBTLE));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        lp.topMargin = dp(activity, 8);
        lp.bottomMargin = dp(activity, 8);
        card.setLayoutParams(lp);

        TextView title = makeText(activity, "3D FACE & APPEARANCE STUDIO (pc3700 + dt870)", 12, GOLD, true);
        title.setLetterSpacing(0.06f);
        card.addView(title);

        TextView sub = makeText(
            activity,
            "Swap 3D RealFace models, auto-fix Low-GFX/LOD1 bugs, adjust texture tone, import gallery PNGs, or edit boots & appearance.",
            12, MUTED, false
        );
        sub.setPadding(0, dp(activity, 4), 0, dp(activity, 8));
        card.addView(sub);

        Button btn = makeBtn(activity, "Open 3D Face Editor for This Player", GOLD);
        btn.setTextColor(GOLD_INK);
        btn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                if (cid > 0L) {
                    showForPlayer(activity, cid, name);
                } else {
                    show(activity);
                }
            }
        });
        card.addView(btn, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(activity, 42)
        ));
        parent.addView(card);
    }

    public static boolean onActivityResult(Activity activity, int requestCode, int resultCode, Intent data) {
        if (requestCode != PICK_FACE_PNG) {
            return false;
        }
        FaceEditorPanel panel = active;
        if (panel == null || panel.activity != activity || panel.closed) {
            return true;
        }
        panel.handleImagePicked(resultCode, data);
        return true;
    }

    public static void destroy(Activity activity) {
        FaceEditorPanel panel = active;
        if (panel == null || panel.activity != activity) {
            return;
        }
        panel.dispose();
    }

    private static void dismissActive() {
        FaceEditorPanel old = active;
        if (old != null) {
            old.dispose();
        }
    }

    // =========================================================================
    // Dialog Host & Back Navigation
    // =========================================================================

    private void openDialog() {
        this.dialog = new Dialog(this.activity, android.R.style.Theme_Material_NoActionBar);
        this.rootView = new LinearLayout(this.activity);
        this.rootView.setOrientation(LinearLayout.VERTICAL);
        this.rootView.setBackgroundColor(BG_DARK);
        if (Build.VERSION.SDK_INT >= 30) {
            this.rootView.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
                @Override
                public WindowInsets onApplyWindowInsets(View v, WindowInsets insets) {
                    android.graphics.Insets bars = insets.getInsets(
                        WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout()
                    );
                    v.setPadding(bars.left, bars.top, bars.right, bars.bottom);
                    return insets;
                }
            });
        }
        this.dialog.setContentView(this.rootView);
        this.dialog.setCancelable(false);
        this.dialog.setOnKeyListener(new DialogInterface.OnKeyListener() {
            @Override
            public boolean onKey(DialogInterface d, int keyCode, KeyEvent event) {
                if (keyCode == KeyEvent.KEYCODE_BACK && event.getAction() == KeyEvent.ACTION_UP) {
                    handleBackPress();
                    return true;
                }
                return false;
            }
        });
        this.dialog.setOnDismissListener(new DialogInterface.OnDismissListener() {
            @Override
            public void onDismiss(DialogInterface d) {
                cleanupResources();
            }
        });
        this.dialog.show();
        registerActivityLifecycleHook();
        Window w = this.dialog.getWindow();
        if (w != null) {
            w.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT);
            w.setStatusBarColor(BG_DARK);
            w.setNavigationBarColor(BG_DARK);
            if (Build.VERSION.SDK_INT >= 30) {
                try {
                    WindowInsetsController ctrl = w.getInsetsController();
                    if (ctrl != null) {
                        int lightMask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                            | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                        ctrl.setSystemBarsAppearance(0, lightMask);
                    }
                } catch (Throwable ignored) {
                }
            }
        }
        this.rootView.requestApplyInsets();
    }

    private void registerActivityLifecycleHook() {
        unregisterActivityLifecycleHook();
        Application app = this.activity != null ? this.activity.getApplication() : null;
        if (app == null) {
            return;
        }
        this.activityLifecycleCb = new Application.ActivityLifecycleCallbacks() {
            @Override
            public void onActivityCreated(Activity a, Bundle savedInstanceState) {
            }

            @Override
            public void onActivityStarted(Activity a) {
            }

            @Override
            public void onActivityResumed(Activity a) {
                if (a == FaceEditorPanel.this.activity && !FaceEditorPanel.this.closed
                    && FaceEditorPanel.this.face3DView != null
                    && FaceEditorPanel.this.previewMode != PREVIEW_MODE_2D) {
                    FaceEditorPanel.this.face3DView.safeResume();
                }
            }

            @Override
            public void onActivityPaused(Activity a) {
                if (a == FaceEditorPanel.this.activity && FaceEditorPanel.this.face3DView != null) {
                    FaceEditorPanel.this.face3DView.safePause();
                }
            }

            @Override
            public void onActivityStopped(Activity a) {
            }

            @Override
            public void onActivitySaveInstanceState(Activity a, Bundle outState) {
            }

            @Override
            public void onActivityDestroyed(Activity a) {
                if (a == FaceEditorPanel.this.activity) {
                    cleanupResources();
                }
            }
        };
        try {
            app.registerActivityLifecycleCallbacks(this.activityLifecycleCb);
        } catch (Throwable ignored) {
            this.activityLifecycleCb = null;
        }
    }

    private void unregisterActivityLifecycleHook() {
        Application.ActivityLifecycleCallbacks cb = this.activityLifecycleCb;
        this.activityLifecycleCb = null;
        if (cb != null && this.activity != null) {
            Application app = this.activity.getApplication();
            if (app != null) {
                try {
                    app.unregisterActivityLifecycleCallbacks(cb);
                } catch (Throwable ignored) {
                }
            }
        }
    }

    private void handleBackPress() {
        if (this.currentPlayerData != null && !this.openedDirectlyForPlayer) {
            returnToPlayerPicker();
        } else {
            dispose();
        }
    }

    private void returnToPlayerPicker() {
        release3DPreview();
        this.openedDirectlyForPlayer = false;
        this.currentPlayerData = null;
        if (this.ownedPlayers.isEmpty() || this.catalogDirty) {
            this.catalogDirty = false;
            loadCatalogAndShowPicker(this.lastPlayerSearch, false, this.bootsCatalog.isEmpty());
        } else {
            renderPlayerPickerScreen();
        }
    }

    private void dispose() {
        this.closed = true;
        Dialog d = this.dialog;
        this.dialog = null;
        if (d != null && d.isShowing()) {
            try {
                d.dismiss();
            } catch (Exception ignored) {
            }
        }
        cleanupResources();
    }

    private void cleanupResources() {
        this.closed = true;
        unregisterActivityLifecycleHook();
        release3DPreview();
        recyclePreviewBitmaps();
        if (active == this) {
            active = null;
        }
    }

    private void release3DPreview() {
        this.previewRequestSeq++;
        Face3DPreviewView gl = this.face3DView;
        this.face3DView = null;
        if (gl != null) {
            try {
                gl.release();
            } catch (Throwable ignored) {
            }
        }
        this.previewViewportFrame = null;
        this.preview2DContainer = null;
        this.previewCameraBar = null;
        this.preview3dOverlayBadge = null;
        this.preview3dEngineBadge = null;
        this.preview3dStatusText = null;
        this.lastPreviewEngineTag = "";
        this.lastPreviewElapsedMs = -1L;
        this.modeBtn3dHigh = null;
        this.modeBtn3dLow = null;
        this.modeBtn2d = null;
        this.cameraPresetButtons = null;
    }

    private void recyclePreviewBitmaps() {
        if (this.previewImageView != null) {
            this.previewImageView.setImageDrawable(null);
        }
        if (this.cachedFaceBitmap != null && !this.cachedFaceBitmap.isRecycled()) {
            this.cachedFaceBitmap.recycle();
        }
        if (this.cachedHairBitmap != null && !this.cachedHairBitmap.isRecycled()) {
            this.cachedHairBitmap.recycle();
        }
        this.cachedFaceBitmap = null;
        this.cachedHairBitmap = null;
    }

    // =========================================================================
    // RPC Transport Wrapper
    // =========================================================================

    private void callRpc(final String action, final JSONObject payload, final String progressMsg, final RpcCallback callback) {
        if (this.closed || this.activity.isFinishing() || this.activity.isDestroyed()) {
            return;
        }
        final Dialog pd = showLoadingDialog(progressMsg);

        final String reqStr = payload == null ? "{}" : payload.toString();
        new Thread(new Runnable() {
            @Override
            public void run() {
                JSONObject parsed = null;
                Exception err = null;
                try {
                    String raw = EmbeddedGateway.manage(FaceEditorPanel.this.activity, action, reqStr);
                    if (raw == null || raw.trim().isEmpty()) {
                        throw new IOException("Empty response from backend (" + action + ").");
                    }
                    parsed = new JSONObject(raw);
                } catch (Exception e) {
                    err = e;
                }
                final JSONObject finalResp = parsed;
                final Exception finalErr = err;
                FaceEditorPanel.this.activity.runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        dismissLoadingSafe(pd);
                        if (FaceEditorPanel.this.closed || FaceEditorPanel.this.activity.isFinishing() || FaceEditorPanel.this.activity.isDestroyed()) {
                            return;
                        }
                        if (finalErr != null) {
                            showErrorDialog("Failed to call " + action, friendlyError(finalErr));
                            return;
                        }
                        if (!finalResp.optBoolean("ok", false)) {
                            String code = finalResp.optString("error_code", "ERROR");
                            String msg = finalResp.optString("error", "Request could not be processed.");
                            showErrorDialog("Failed (" + code + ")", msg);
                            return;
                        }
                        try {
                            callback.onSuccess(finalResp);
                        } catch (Exception uiErr) {
                            showErrorDialog("Interface Error", friendlyError(uiErr));
                        }
                    }
                });
            }
        }, "face-editor-rpc").start();
    }

    private Dialog showLoadingDialog(String message) {
        if (this.closed || this.activity.isFinishing() || this.activity.isDestroyed()) {
            return null;
        }
        Dialog dlg = new Dialog(this.activity, android.R.style.Theme_Material_Dialog_NoActionBar);
        dlg.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dlg.setCancelable(false);
        dlg.setCanceledOnTouchOutside(false);

        LinearLayout card = new LinearLayout(this.activity);
        card.setOrientation(LinearLayout.HORIZONTAL);
        card.setGravity(Gravity.CENTER_VERTICAL);
        card.setPadding(dp(this.activity, 20), dp(this.activity, 18), dp(this.activity, 20), dp(this.activity, 18));
        card.setBackground(roundedBox(this.activity, SURFACE, 14, 1, GOLD));

        ProgressBar spinner = new ProgressBar(this.activity, null, android.R.attr.progressBarStyle);
        spinner.setIndeterminate(true);
        spinner.setIndeterminateTintList(ColorStateList.valueOf(GOLD));
        LinearLayout.LayoutParams spinLp = new LinearLayout.LayoutParams(dp(this.activity, 32), dp(this.activity, 32));
        spinLp.rightMargin = dp(this.activity, 16);
        card.addView(spinner, spinLp);

        LinearLayout textCol = new LinearLayout(this.activity);
        textCol.setOrientation(LinearLayout.VERTICAL);

        TextView eyebrow = new TextView(this.activity);
        eyebrow.setText("HAYO FACE STUDIO");
        eyebrow.setTextSize(10.0f);
        eyebrow.setTextColor(GOLD);
        eyebrow.setTypeface(Typeface.DEFAULT_BOLD);
        eyebrow.setLetterSpacing(0.08f);
        textCol.addView(eyebrow);

        TextView msgTv = new TextView(this.activity);
        msgTv.setText(message == null ? "" : message);
        msgTv.setTextSize(13.8f);
        msgTv.setTextColor(INK);
        msgTv.setLineSpacing(0f, 1.30f);
        LinearLayout.LayoutParams msgLp = new LinearLayout.LayoutParams(
            ViewGroup.LayoutParams.MATCH_PARENT,
            ViewGroup.LayoutParams.WRAP_CONTENT
        );
        msgLp.topMargin = dp(this.activity, 4);
        textCol.addView(msgTv, msgLp);

        card.addView(textCol, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));
        dlg.setContentView(card);

        Window w = dlg.getWindow();
        if (w != null) {
            w.setBackgroundDrawableResource(android.R.color.transparent);
            int screenW = this.activity.getResources().getDisplayMetrics().widthPixels;
            int maxW = Math.min(dp(this.activity, 380), Math.max(dp(this.activity, 240), screenW - dp(this.activity, 48)));
            w.setLayout(maxW, ViewGroup.LayoutParams.WRAP_CONTENT);
        }
        try {
            dlg.show();
        } catch (Exception ignored) {
        }
        return dlg;
    }

    private void dismissLoadingSafe(Dialog pd) {
        if (pd != null) {
            try {
                if (pd.isShowing()) {
                    pd.dismiss();
                }
            } catch (Exception ignored) {
            }
        }
    }

    // =========================================================================
    // Screen A: Pemilih Pemain (Player Picker)
    // =========================================================================

    private void loadCatalogAndShowPicker(final String query, final boolean includeFaces, final boolean includeBoots) {
        JSONObject req = new JSONObject();
        try {
            req.put("query", query == null ? "" : query);
            req.put("face_query", "");
            req.put("include_faces", includeFaces);
            req.put("include_boots", includeBoots);
            req.put("limit", 250);
            req.put("offset", 0);
            req.put("face_limit", 120);
            req.put("face_offset", 0);
        } catch (Exception ignored) {
        }
        this.lastPlayerSearch = query == null ? "" : query;
        callRpc("face_editor_catalog", req, "Loading player & 3D face catalog...", new RpcCallback() {
            @Override
            public void onSuccess(JSONObject resp) throws Exception {
                ingestCatalogResponse(resp, includeFaces, includeBoots);
                renderPlayerPickerScreen();
            }
        });
    }

    private void loadInitialForDirectPlayer(final long cid, final String playerName) {
        // Load boots + owned list quietly first if boots not loaded, then open player directly
        JSONObject req = new JSONObject();
        try {
            req.put("query", "");
            req.put("face_query", "");
            req.put("include_faces", false);
            req.put("include_boots", true);
            req.put("limit", 120);
            req.put("offset", 0);
        } catch (Exception ignored) {
        }
        callRpc("face_editor_catalog", req, "Preparing 3D Face Editor...", new RpcCallback() {
            @Override
            public void onSuccess(JSONObject resp) throws Exception {
                ingestCatalogResponse(resp, false, true);
                openPlayerEditor(cid, playerName);
            }
        });
    }

    private void ingestCatalogResponse(JSONObject resp, boolean includeFaces, boolean includeBoots) {
        JSONObject hk = resp.optJSONObject("hook");
        if (hk != null) {
            this.hookInfo = hk;
        }
        this.ownedTotal = resp.optInt("owned_total", 0);
        JSONArray playersArr = resp.optJSONArray("owned_players");
        if (playersArr != null) {
            this.ownedPlayers.clear();
            for (int i = 0; i < playersArr.length(); i++) {
                JSONObject p = playersArr.optJSONObject(i);
                if (p != null) {
                    this.ownedPlayers.add(p);
                }
            }
        }
        if (includeFaces) {
            this.faceKeysTotal = resp.optInt("face_keys_total", this.faceKeysTotal);
            JSONArray facesArr = resp.optJSONArray("face_keys");
            if (facesArr != null) {
                this.cachedFaceKeys.clear();
                for (int i = 0; i < facesArr.length(); i++) {
                    JSONObject f = facesArr.optJSONObject(i);
                    if (f != null) {
                        this.cachedFaceKeys.add(f);
                    }
                }
            }
        }
        if (includeBoots) {
            JSONArray bootsArr = resp.optJSONArray("boots");
            if (bootsArr != null) {
                this.bootsCatalog.clear();
                for (int i = 0; i < bootsArr.length(); i++) {
                    JSONObject b = bootsArr.optJSONObject(i);
                    if (b != null) {
                        this.bootsCatalog.add(b);
                    }
                }
            }
        }
    }

    private void renderPlayerPickerScreen() {
        this.rootView.removeAllViews();

        // Top Header Banner
        LinearLayout header = new LinearLayout(this.activity);
        header.setOrientation(LinearLayout.VERTICAL);
        header.setPadding(dp(this.activity, 14), dp(this.activity, 12), dp(this.activity, 14), dp(this.activity, 12));
        GradientDrawable grad = new GradientDrawable(
            GradientDrawable.Orientation.TL_BR,
            new int[]{0xFF102242, 0xFF040A18}
        );
        header.setBackground(grad);

        LinearLayout topBar = new LinearLayout(this.activity);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);

        TextView title = makeText(this.activity, "3D Face & Appearance Editor", 19, GOLD, true);
        topBar.addView(title, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

        Button closeBtn = makeBtn(this.activity, "Back", BTN_DARK);
        closeBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                dispose();
            }
        });
        topBar.addView(closeBtn, new LinearLayout.LayoutParams(dp(this.activity, 88), dp(activity, 36)));
        header.addView(topBar);

        boolean hookInstalled = this.hookInfo.optBoolean("installed", false);
        String hookStatus = this.hookInfo.optString("status", "standby");
        int ovCount = this.hookInfo.optInt("override_count", 0);
        int maxOv = this.hookInfo.optInt("max_entries", 256);
        String subLine = (hookInstalled
            ? "ARM64 Hook Active (" + ovCount + "/" + maxOv + " overrides)"
            : "Boot Mode (" + hookStatus + " · " + ovCount + "/" + maxOv + " saved overrides)")
            + " · " + this.faceKeysTotal + " RealFace"
            + (HayoNative.isAvailable() ? " · Rust 3D" : "");
        TextView sub = makeText(this.activity, subLine, 12, hookInstalled ? OK_GREEN : ACCENT, false);
        sub.setPadding(0, dp(this.activity, 4), 0, 0);
        header.addView(sub);
        this.rootView.addView(header);

        // Quick Legend Shortcuts
        LinearLayout body = new LinearLayout(this.activity);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(this.activity, 12), dp(this.activity, 8), dp(this.activity, 12), dp(this.activity, 8));
        this.rootView.addView(body, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1.0f
        ));

        body.addView(makeText(this.activity, "Custom Legends Quick Access:", 12, GOLD, true));

        HorizontalScrollView hsv = new HorizontalScrollView(this.activity);
        hsv.setHorizontalScrollBarEnabled(false);
        LinearLayout chipRow = new LinearLayout(this.activity);
        chipRow.setOrientation(LinearLayout.HORIZONTAL);
        chipRow.setPadding(0, dp(this.activity, 4), 0, dp(this.activity, 6));
        for (int i = 0; i < LEGEND_QUICK_LABELS.length; i++) {
            final String label = LEGEND_QUICK_LABELS[i];
            final long cid = resolvePreferredLegendCid(LEGEND_CANDIDATE_CIDS[i]);
            Button chip = makeBtn(this.activity, label, BTN_PRIMARY);
            chip.setTextSize(11.5f);
            chip.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    openPlayerEditor(cid, label);
                }
            });
            LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, dp(this.activity, 34)
            );
            clp.rightMargin = dp(this.activity, 6);
            chipRow.addView(chip, clp);
        }
        hsv.addView(chipRow);
        body.addView(hsv);

        // Search Row
        LinearLayout searchRow = new LinearLayout(this.activity);
        searchRow.setOrientation(LinearLayout.HORIZONTAL);
        searchRow.setGravity(Gravity.CENTER_VERTICAL);

        final EditText searchInput = makeEditText(this.activity, "Search player name / CID / face key...", this.lastPlayerSearch);
        searchRow.addView(searchInput, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

        Button serverSearchBtn = makeBtn(this.activity, "Search DB", BTN_PRIMARY);
        LinearLayout.LayoutParams sblp = new LinearLayout.LayoutParams(dp(this.activity, 78), dp(this.activity, 40));
        sblp.leftMargin = dp(this.activity, 6);
        searchRow.addView(serverSearchBtn, sblp);
        body.addView(searchRow);

        final TextView countLabel = makeText(this.activity, "", 12, MUTED, false);
        countLabel.setPadding(0, dp(this.activity, 4), 0, dp(this.activity, 4));
        body.addView(countLabel);

        // Owned Players ListView
        final List<JSONObject> filtered = new ArrayList<JSONObject>();
        final BaseAdapter adapter = new BaseAdapter() {
            @Override
            public int getCount() {
                return filtered.size();
            }

            @Override
            public Object getItem(int position) {
                return filtered.get(position);
            }

            @Override
            public long getItemId(int position) {
                return position;
            }

            @Override
            public View getView(int position, View convertView, ViewGroup parent) {
                JSONObject p = filtered.get(position);
                boolean isLegend = p.optBoolean("has_legends_default", false) || isCustomLegendCid(p.optLong("cid", 0L));
                boolean hasOverride = p.optBoolean("has_custom_override", false);

                LinearLayout row = new LinearLayout(FaceEditorPanel.this.activity);
                row.setOrientation(LinearLayout.VERTICAL);
                row.setPadding(dp(FaceEditorPanel.this.activity, 12), dp(FaceEditorPanel.this.activity, 10),
                    dp(FaceEditorPanel.this.activity, 12), dp(FaceEditorPanel.this.activity, 10));
                int bgColor = (position % 2 == 0) ? CARD_BG : CARD_ALT;
                int strokeColor = hasOverride ? OK_GREEN : (isLegend ? GOLD : BORDER_HAIRLINE);
                row.setBackground(roundedBox(FaceEditorPanel.this.activity, bgColor, 8, (isLegend || hasOverride) ? 2 : 1, strokeColor));

                LinearLayout topLine = new LinearLayout(FaceEditorPanel.this.activity);
                topLine.setOrientation(LinearLayout.HORIZONTAL);
                topLine.setGravity(Gravity.CENTER_VERTICAL);

                String name = p.optString("name", "Player");
                TextView nameTv = makeText(FaceEditorPanel.this.activity, name, 15, isLegend ? GOLD : INK, true);
                topLine.addView(nameTv, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

                if (hasOverride) {
                    TextView badge = makeBadge(FaceEditorPanel.this.activity, "OVERRIDE 3D", 0xFF0B2524, OK_GREEN);
                    topLine.addView(badge);
                } else if (isLegend) {
                    TextView badge = makeBadge(FaceEditorPanel.this.activity, "LEGEND", 0xFF09223B, GOLD);
                    topLine.addView(badge);
                }
                row.addView(topLine);

                String cidStr = p.optString("cid_str", String.valueOf(p.optLong("cid", 0L)));
                String effFace = p.optString("effective_face_key", "-");
                int skin = p.optInt("skin_color", 0);
                int bootId = p.optInt("boot_id", 0);
                String detail = "CID " + cidStr + " · Face: " + effFace
                    + (skin > 0 ? (" · Skin " + skin) : "")
                    + (bootId > 0 ? (" · Boots " + bootId) : "");
                TextView detTv = makeText(FaceEditorPanel.this.activity, detail, 12, MUTED, false);
                detTv.setPadding(0, dp(FaceEditorPanel.this.activity, 3), 0, 0);
                row.addView(detTv);

                LinearLayout wrap = new LinearLayout(FaceEditorPanel.this.activity);
                wrap.setPadding(0, dp(FaceEditorPanel.this.activity, 3), 0, dp(FaceEditorPanel.this.activity, 3));
                wrap.addView(row, new LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
                ));
                return wrap;
            }
        };

        ListView listView = new ListView(this.activity);
        listView.setDivider(null);
        listView.setDividerHeight(0);
        listView.setAdapter(adapter);
        body.addView(listView, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1.0f
        ));

        final Runnable refilter = new Runnable() {
            @Override
            public void run() {
                filtered.clear();
                String q = searchInput.getText().toString().trim().toLowerCase(Locale.ROOT);
                // Put custom legends & overridden players first when query is empty
                List<JSONObject> priority = new ArrayList<JSONObject>();
                List<JSONObject> regular = new ArrayList<JSONObject>();
                for (int i = 0; i < FaceEditorPanel.this.ownedPlayers.size(); i++) {
                    JSONObject p = FaceEditorPanel.this.ownedPlayers.get(i);
                    String hay = (p.optString("name", "") + " "
                        + p.optString("cid_str", String.valueOf(p.optLong("cid", 0L))) + " "
                        + p.optString("effective_face_key", "")).toLowerCase(Locale.ROOT);
                    if (q.isEmpty() || matchesAllTokens(hay, q)) {
                        if (p.optBoolean("has_custom_override", false)
                            || p.optBoolean("has_legends_default", false)
                            || isCustomLegendCid(p.optLong("cid", 0L))) {
                            priority.add(p);
                        } else {
                            regular.add(p);
                        }
                    }
                }
                filtered.addAll(priority);
                filtered.addAll(regular);
                adapter.notifyDataSetChanged();
                if (filtered.isEmpty()) {
                    countLabel.setText("Not found in local list. Tap 'Search DB' to search all " + FaceEditorPanel.this.ownedTotal + " players.");
                } else {
                    countLabel.setText("Showing " + filtered.size() + " of " + FaceEditorPanel.this.ownedTotal + " owned players · Tap to edit 3D face");
                }
            }
        };
        refilter.run();

        searchInput.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                refilter.run();
            }

            @Override
            public void afterTextChanged(Editable s) {
            }
        });

        serverSearchBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                loadCatalogAndShowPicker(searchInput.getText().toString().trim(), false, false);
            }
        });

        listView.setOnItemClickListener(new AdapterView.OnItemClickListener() {
            @Override
            public void onItemClick(AdapterView<?> parent, View view, int position, long id) {
                if (position < 0 || position >= filtered.size()) {
                    return;
                }
                JSONObject p = filtered.get(position);
                long cid = p.optLong("cid", parseLongSafe(p.optString("cid_str", "0"), 0L));
                String name = p.optString("name", "Player " + cid);
                if (cid > 0L) {
                    openPlayerEditor(cid, name);
                }
            }
        });
    }

    private long resolvePreferredLegendCid(long[] candidates) {
        for (int i = 0; i < candidates.length; i++) {
            long c = candidates[i];
            for (int j = 0; j < this.ownedPlayers.size(); j++) {
                if (this.ownedPlayers.get(j).optLong("cid", 0L) == c) {
                    return c;
                }
            }
        }
        return candidates.length > 0 ? candidates[0] : 0L;
    }

    private static boolean isCustomLegendCid(long cid) {
        return cid == 89136418985302L
            || cid == 89136418985303L
            || cid == 88046326283295L
            || cid == 88046292734664L
            || cid == 37576L
            || cid == 9901397L
            || cid == 89136418985301L
            || cid == 88046302598485L
            || cid == 89136418985308L;
    }

    private static boolean matchesAllTokens(String haystack, String queryLower) {
        String[] parts = queryLower.split("\\s+");
        for (int i = 0; i < parts.length; i++) {
            if (!parts[i].isEmpty() && !haystack.contains(parts[i])) {
                return false;
            }
        }
        return true;
    }

    // =========================================================================
    // Screen B: Workspace Editor Pemain (Preview + 3 Tabs)
    // =========================================================================

    private void openPlayerEditor(final long cid, final String fallbackName) {
        this.currentCid = cid;
        this.currentPlayerName = fallbackName == null ? ("Player " + cid) : fallbackName;
        JSONObject req = new JSONObject();
        try {
            req.put("cid", cid);
        } catch (Exception ignored) {
        }
        callRpc("face_editor_get", req, "Loading 3D face & appearance data...", new RpcCallback() {
            @Override
            public void onSuccess(JSONObject resp) throws Exception {
                FaceEditorPanel.this.currentPlayerData = resp;
                String serverName = resp.optString("name", "");
                if (!serverName.isEmpty()) {
                    FaceEditorPanel.this.currentPlayerName = serverName;
                }
                renderPlayerEditorWorkspace(resp);
                JSONObject binding = resp.optJSONObject("face_binding");
                String effKey = binding != null ? binding.optString("effective_face_key", "") : "";
                if (!effKey.isEmpty()) {
                    loadPreviewForFaceKey(effKey, false);
                }
            }
        });
    }

    private void renderPlayerEditorWorkspace(final JSONObject data) {
        release3DPreview();
        recyclePreviewBitmaps();
        resetLiveToneState();
        this.rootView.removeAllViews();

        final JSONObject binding = data.optJSONObject("face_binding") != null ? data.optJSONObject("face_binding") : new JSONObject();
        final JSONObject appearance = data.optJSONObject("appearance") != null ? data.optJSONObject("appearance") : new JSONObject();
        final JSONObject health = data.optJSONObject("asset_health") != null ? data.optJSONObject("asset_health") : new JSONObject();
        final String effKey = binding.optString("effective_face_key", "");
        final String cidStr = data.optString("cid_str", String.valueOf(this.currentCid));

        DisplayMetrics dm = this.activity.getResources().getDisplayMetrics();
        boolean isLandscape = dm != null && dm.widthPixels > dm.heightPixels;

        // 1. Top Navigation Bar
        LinearLayout navBar = new LinearLayout(this.activity);
        navBar.setOrientation(LinearLayout.HORIZONTAL);
        navBar.setGravity(Gravity.CENTER_VERTICAL);
        navBar.setPadding(
            dp(this.activity, 10),
            dp(this.activity, isLandscape ? 6 : 8),
            dp(this.activity, 10),
            dp(this.activity, isLandscape ? 6 : 8)
        );
        navBar.setBackgroundColor(SURFACE);

        Button backBtn = makeBtn(this.activity, this.openedDirectlyForPlayer ? "List" : "← List", BTN_DARK);
        backBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                returnToPlayerPicker();
            }
        });
        navBar.addView(backBtn, new LinearLayout.LayoutParams(dp(this.activity, 78), dp(this.activity, 34)));

        LinearLayout titleCol = new LinearLayout(this.activity);
        titleCol.setOrientation(LinearLayout.VERTICAL);
        titleCol.setPadding(dp(this.activity, 10), 0, dp(this.activity, 6), 0);
        titleCol.addView(makeText(this.activity, this.currentPlayerName, isLandscape ? 15 : 16, GOLD, true));
        titleCol.addView(makeText(this.activity, "CID: " + cidStr + " · Face: " + (effKey.isEmpty() ? "-" : effKey), 11, MUTED, false));
        navBar.addView(titleCol, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

        Button closeBtn = makeBtn(this.activity, "Close", BTN_RED);
        closeBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                dispose();
            }
        });
        navBar.addView(closeBtn, new LinearLayout.LayoutParams(dp(this.activity, 68), dp(this.activity, 34)));
        this.rootView.addView(navBar);

        // 2. Pinned 3D Studio Preview Card (ALWAYS outside ScrollView to avoid SurfaceView clipping & keep live sliders visible!)
        LinearLayout previewCard = buildPreviewCard(binding, health, isLandscape);

        // 3. 3-Tab Switcher Bar + Scrollable Tab Content Area
        LinearLayout tabBar = new LinearLayout(this.activity);
        tabBar.setOrientation(LinearLayout.HORIZONTAL);

        String[] tabTitles = new String[]{"1. Face Swap", "2. 3D Texture", "3. Appearance"};
        this.tabButtons = new Button[3];
        this.tabContainers = new LinearLayout[3];
        int tabBtnH = dp(this.activity, isLandscape ? 36 : 38);
        for (int i = 0; i < 3; i++) {
            final int idx = i;
            Button tb = makeBtn(this.activity, tabTitles[i], BTN_DARK);
            tb.setTextSize(12.0f);
            tb.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    selectTab(idx);
                }
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, tabBtnH, 1.0f);
            if (i > 0) lp.leftMargin = dp(this.activity, 4);
            tabBar.addView(tb, lp);
            this.tabButtons[i] = tb;

            LinearLayout container = new LinearLayout(this.activity);
            container.setOrientation(LinearLayout.VERTICAL);
            this.tabContainers[i] = container;
        }

        ScrollView scroll = new ScrollView(this.activity);
        scroll.setFillViewport(true);
        LinearLayout page = new LinearLayout(this.activity);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(
            dp(this.activity, isLandscape ? 2 : 10),
            dp(this.activity, 2),
            dp(this.activity, isLandscape ? 2 : 10),
            dp(this.activity, 20)
        );
        scroll.addView(page);

        // Build Tab 1, Tab 2, Tab 3 contents inside the ScrollView ONLY
        buildTab1SwapFace(this.tabContainers[0], binding);
        buildTab2TextureEditor(this.tabContainers[1], health);
        buildTab3AppearanceEditor(this.tabContainers[2], appearance);
        for (int i = 0; i < 3; i++) {
            page.addView(this.tabContainers[i]);
        }

        if (isLandscape) {
            // Landscape: 2-column studio — pinned 3D card left (45%), tabs + scrollable controls right (55%)
            LinearLayout splitRow = new LinearLayout(this.activity);
            splitRow.setOrientation(LinearLayout.HORIZONTAL);
            splitRow.setPadding(dp(this.activity, 10), dp(this.activity, 6), dp(this.activity, 10), dp(this.activity, 6));

            LinearLayout.LayoutParams leftLp = new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.MATCH_PARENT, 0.45f
            );
            leftLp.rightMargin = dp(this.activity, 8);
            splitRow.addView(previewCard, leftLp);

            LinearLayout rightPane = new LinearLayout(this.activity);
            rightPane.setOrientation(LinearLayout.VERTICAL);
            LinearLayout.LayoutParams tblp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            );
            tblp.bottomMargin = dp(this.activity, 6);
            rightPane.addView(tabBar, tblp);
            rightPane.addView(scroll, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1.0f
            ));

            splitRow.addView(rightPane, new LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.MATCH_PARENT, 0.55f
            ));
            this.rootView.addView(splitRow, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1.0f
            ));
        } else {
            // Portrait: pinned compact 3D preview card + pinned tab bar on top, scrollable tabs below
            LinearLayout.LayoutParams pcLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            );
            pcLp.leftMargin = dp(this.activity, 10);
            pcLp.rightMargin = dp(this.activity, 10);
            pcLp.topMargin = dp(this.activity, 6);
            this.rootView.addView(previewCard, pcLp);

            LinearLayout.LayoutParams tblp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            );
            tblp.leftMargin = dp(this.activity, 10);
            tblp.rightMargin = dp(this.activity, 10);
            tblp.topMargin = dp(this.activity, 6);
            tblp.bottomMargin = dp(this.activity, 6);
            this.rootView.addView(tabBar, tblp);

            this.rootView.addView(scroll, new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 0, 1.0f
            ));
        }
        selectTab(this.activeTabIndex);
    }

    private void selectTab(int idx) {
        if (idx < 0 || idx > 2) idx = 0;
        this.activeTabIndex = idx;
        for (int i = 0; i < 3; i++) {
            if (this.tabContainers != null && this.tabContainers[i] != null) {
                this.tabContainers[i].setVisibility(i == idx ? View.VISIBLE : View.GONE);
            }
            if (this.tabButtons != null && this.tabButtons[i] != null) {
                this.tabButtons[i].setBackgroundTintList(ColorStateList.valueOf(i == idx ? BTN_PRIMARY : BTN_DARK));
                this.tabButtons[i].setTextColor(i == idx ? GOLD : INK);
            }
        }
    }

    private LinearLayout buildPreviewCard(JSONObject binding, JSONObject health, boolean isLandscape) {
        LinearLayout card = new LinearLayout(this.activity);
        card.setOrientation(LinearLayout.VERTICAL);
        int pad = dp(this.activity, 8);
        card.setPadding(pad, pad, pad, pad);
        card.setBackground(roundedBox(this.activity, SURFACE, 12, 1, BORDER_HAIRLINE));

        // 1. Top Segmented Mode Pill: [3D High/Std] | [3D Low Gfx] | [2D Tekstur]
        LinearLayout modeRow = new LinearLayout(this.activity);
        modeRow.setOrientation(LinearLayout.HORIZONTAL);
        modeRow.setPadding(dp(this.activity, 3), dp(this.activity, 3), dp(this.activity, 3), dp(this.activity, 3));
        modeRow.setBackground(roundedBox(this.activity, 0xFF071124, 10, 1, BORDER_HAIRLINE));
        int modeBtnH = dp(this.activity, isLandscape ? 30 : 32);

        this.modeBtn3dHigh = makePillTabButton(this.activity, "3D High/Std");
        this.modeBtn3dHigh.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                setPreviewMode(PREVIEW_MODE_3D_HIGH);
            }
        });
        modeRow.addView(this.modeBtn3dHigh, new LinearLayout.LayoutParams(0, modeBtnH, 1.0f));

        this.modeBtn3dLow = makePillTabButton(this.activity, "3D Low Gfx");
        this.modeBtn3dLow.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                setPreviewMode(PREVIEW_MODE_3D_LOW);
            }
        });
        LinearLayout.LayoutParams mlLp = new LinearLayout.LayoutParams(0, modeBtnH, 1.0f);
        mlLp.leftMargin = dp(this.activity, 3);
        modeRow.addView(this.modeBtn3dLow, mlLp);

        this.modeBtn2d = makePillTabButton(this.activity, "2D Texture");
        this.modeBtn2d.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                setPreviewMode(PREVIEW_MODE_2D);
            }
        });
        LinearLayout.LayoutParams m2Lp = new LinearLayout.LayoutParams(0, modeBtnH, 1.0f);
        m2Lp.leftMargin = dp(this.activity, 3);
        modeRow.addView(this.modeBtn2d, m2Lp);
        card.addView(modeRow);

        // 2. Pinned Studio Preview Viewport (fills available height in landscape, compact 204dp in portrait)
        this.previewViewportFrame = new FrameLayout(this.activity);
        this.previewViewportFrame.setBackground(roundedBox(this.activity, STUDIO_BG, 10, 1, BORDER_GOLD_SUBTLE));
        this.previewViewportFrame.setPadding(dp(this.activity, 1), dp(this.activity, 1), dp(this.activity, 1), dp(this.activity, 1));
        LinearLayout.LayoutParams vpLp = isLandscape
            ? new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, 0, 1.0f)
            : new LinearLayout.LayoutParams(LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 204));
        vpLp.topMargin = dp(this.activity, 6);
        card.addView(this.previewViewportFrame, vpLp);

        // Layer A: Interactive OpenGL ES 2.0 3D Head & Hair Renderer (defensive creation)
        this.glPreviewAvailable = Face3DPreviewView.isOpenGlEs2Supported(this.activity);
        if (this.glPreviewAvailable) {
            try {
                Face3DPreviewView glView = new Face3DPreviewView(this.activity);
                glView.setOnGlErrorListener(new Face3DPreviewView.OnGlErrorListener() {
                    @Override
                    public void onGlError(String reason) {
                        FaceEditorPanel.this.glPreviewAvailable = false;
                        if (FaceEditorPanel.this.previewMode != PREVIEW_MODE_2D) {
                            FaceEditorPanel.this.previewMode = PREVIEW_MODE_2D;
                            applyPreviewModeUi();
                        }
                        if (FaceEditorPanel.this.preview3dStatusText != null) {
                            FaceEditorPanel.this.preview3dStatusText.setVisibility(View.GONE);
                        }
                    }
                });
                glView.setOnCameraInteractionListener(new Face3DPreviewView.OnCameraInteractionListener() {
                    @Override
                    public void onUserOrbitChanged() {
                        if (FaceEditorPanel.this.activeCameraPreset != -1) {
                            FaceEditorPanel.this.activeCameraPreset = -1;
                            refreshCameraPresetButtons();
                        }
                    }

                    @Override
                    public void onCameraReset() {
                        FaceEditorPanel.this.activeCameraPreset = Face3DPreviewView.PRESET_FRONT;
                        refreshCameraPresetButtons();
                    }
                });
                this.face3DView = glView;
                this.previewViewportFrame.addView(glView, new FrameLayout.LayoutParams(
                    FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
                ));
            } catch (Throwable ignored) {
                this.face3DView = null;
                this.glPreviewAvailable = false;
            }
        }
        if (!this.glPreviewAvailable) {
            this.previewMode = PREVIEW_MODE_2D;
        }

        // Layer B: 2D Texture Container (shown in "2D Texture" mode or ES2 fallback)
        this.preview2DContainer = new LinearLayout(this.activity);
        this.preview2DContainer.setOrientation(LinearLayout.VERTICAL);
        this.preview2DContainer.setBackgroundColor(STUDIO_BG);
        this.preview2DContainer.setPadding(dp(this.activity, 8), dp(this.activity, 8), dp(this.activity, 8), dp(this.activity, 8));

        this.previewImageView = new ImageView(this.activity);
        this.previewImageView.setScaleType(ImageView.ScaleType.FIT_CENTER);
        this.preview2DContainer.addView(this.previewImageView, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, 0, 1.0f
        ));

        LinearLayout toggleRow = new LinearLayout(this.activity);
        toggleRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams trLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        trLp.topMargin = dp(this.activity, 6);
        toggleRow.setLayoutParams(trLp);

        this.previewBtnFace = makeBtn(this.activity, "Face Texture", BTN_PRIMARY);
        this.previewBtnFace.setTextSize(11.5f);
        this.previewBtnFace.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                FaceEditorPanel.this.activePreviewTarget = "face";
                refreshPreviewImageView();
            }
        });
        toggleRow.addView(this.previewBtnFace, new LinearLayout.LayoutParams(0, dp(this.activity, 32), 1.0f));

        this.previewBtnHair = makeBtn(this.activity, "Hair Texture", BTN_DARK);
        this.previewBtnHair.setTextSize(11.5f);
        this.previewBtnHair.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                FaceEditorPanel.this.activePreviewTarget = "hair";
                refreshPreviewImageView();
            }
        });
        LinearLayout.LayoutParams hlp = new LinearLayout.LayoutParams(0, dp(this.activity, 32), 1.0f);
        hlp.leftMargin = dp(this.activity, 6);
        toggleRow.addView(this.previewBtnHair, hlp);
        this.preview2DContainer.addView(toggleRow);

        this.previewViewportFrame.addView(this.preview2DContainer, new FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.MATCH_PARENT, FrameLayout.LayoutParams.MATCH_PARENT
        ));

        // Layer C: Non-intrusive top-left studio overlay badge (clay sculpt / Low-Gfx simulation / LOD)
        this.preview3dOverlayBadge = makeBadge(this.activity, "", 0xCC09223B, GOLD);
        this.preview3dOverlayBadge.setTextSize(10.0f);
        this.preview3dOverlayBadge.setVisibility(View.GONE);
        FrameLayout.LayoutParams badgeLp = new FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.TOP | Gravity.START
        );
        badgeLp.leftMargin = dp(this.activity, 8);
        badgeLp.topMargin = dp(this.activity, 8);
        this.previewViewportFrame.addView(this.preview3dOverlayBadge, badgeLp);

        // Layer C2: Top-right compact preview engine & latency telemetry pill (RUST · 18 ms vs PY · 142 ms)
        this.preview3dEngineBadge = makeBadge(this.activity, "", 0xCC0B2524, OK_GREEN);
        this.preview3dEngineBadge.setTextSize(9.5f);
        this.preview3dEngineBadge.setFontFeatureSettings("tnum");
        this.preview3dEngineBadge.setVisibility(View.GONE);
        FrameLayout.LayoutParams engLp = new FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.TOP | Gravity.END
        );
        engLp.rightMargin = dp(this.activity, 8);
        engLp.topMargin = dp(this.activity, 8);
        this.previewViewportFrame.addView(this.preview3dEngineBadge, engLp);

        // Layer D: Centered loading/status label inside 3D viewport
        this.preview3dStatusText = makeText(this.activity, "Loading 3D model...", 12.0f, MUTED, false);
        this.preview3dStatusText.setPadding(dp(this.activity, 12), dp(this.activity, 6), dp(this.activity, 12), dp(this.activity, 6));
        this.preview3dStatusText.setBackground(roundedBox(this.activity, 0xCC0B1730, 8, 1, BORDER_HAIRLINE));
        FrameLayout.LayoutParams stLp = new FrameLayout.LayoutParams(
            FrameLayout.LayoutParams.WRAP_CONTENT, FrameLayout.LayoutParams.WRAP_CONTENT,
            Gravity.CENTER
        );
        this.previewViewportFrame.addView(this.preview3dStatusText, stLp);

        // 3. Compact Bottom Camera Bar (Depan · 3/4 · Samping · Reset + gesture hint)
        this.previewCameraBar = new LinearLayout(this.activity);
        this.previewCameraBar.setOrientation(LinearLayout.VERTICAL);
        LinearLayout.LayoutParams cbLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        cbLp.topMargin = dp(this.activity, 8);
        this.previewCameraBar.setLayoutParams(cbLp);

        LinearLayout camRow = new LinearLayout(this.activity);
        camRow.setOrientation(LinearLayout.HORIZONTAL);
        String[] presetLabels = new String[]{"Front", "3/4", "Side", "Reset"};
        final int[] presetCodes = new int[]{
            Face3DPreviewView.PRESET_FRONT,
            Face3DPreviewView.PRESET_THREE_QUARTER,
            Face3DPreviewView.PRESET_SIDE,
            Face3DPreviewView.PRESET_RESET
        };
        this.cameraPresetButtons = new Button[presetLabels.length];
        for (int i = 0; i < presetLabels.length; i++) {
            final int preset = presetCodes[i];
            Button pb = makePillTabButton(this.activity, presetLabels[i]);
            pb.setTextSize(11.0f);
            pb.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    if (FaceEditorPanel.this.face3DView != null) {
                        FaceEditorPanel.this.face3DView.applyCameraPreset(preset);
                    }
                    FaceEditorPanel.this.activeCameraPreset = (preset == Face3DPreviewView.PRESET_RESET)
                        ? Face3DPreviewView.PRESET_FRONT : preset;
                    refreshCameraPresetButtons();
                }
            });
            LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(0, dp(this.activity, isLandscape ? 26 : 28), 1.0f);
            if (i > 0) plp.leftMargin = dp(this.activity, 4);
            camRow.addView(pb, plp);
            this.cameraPresetButtons[i] = pb;
        }
        this.previewCameraBar.addView(camRow);

        TextView gestureHint = makeText(
            this.activity,
            "Drag to rotate 360° · Pinch to zoom · Double-tap to reset",
            10.0f, MUTED, false
        );
        gestureHint.setGravity(Gravity.CENTER);
        gestureHint.setPadding(0, dp(this.activity, 3), 0, 0);
        this.previewCameraBar.addView(gestureHint, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ));
        card.addView(this.previewCameraBar);

        // 4. Compact Health Badge & Telemetry Footer
        View divider = new View(this.activity);
        divider.setBackgroundColor(BORDER_HAIRLINE);
        LinearLayout.LayoutParams divLp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 1)
        );
        divLp.topMargin = dp(this.activity, 6);
        divLp.bottomMargin = dp(this.activity, 6);
        card.addView(divider, divLp);

        this.previewHealthBadge = makeBadge(this.activity, "Inspecting assets...", 0xFF13264A, MUTED);
        card.addView(this.previewHealthBadge, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT, LinearLayout.LayoutParams.WRAP_CONTENT
        ));

        this.previewMetaText = makeText(this.activity, "", isLandscape ? 10.0f : 11.0f, MUTED, false);
        this.previewMetaText.setPadding(0, dp(this.activity, 4), 0, 0);
        if (isLandscape) {
            this.previewMetaText.setMaxLines(2);
        }
        card.addView(this.previewMetaText);

        this.activeCameraPreset = Face3DPreviewView.PRESET_FRONT;
        updateHealthBannerViews(binding, health);
        applyPreviewModeUi();
        return card;
    }

    private void setPreviewMode(int mode) {
        if ((mode == PREVIEW_MODE_3D_HIGH || mode == PREVIEW_MODE_3D_LOW)
            && (!this.glPreviewAvailable || this.face3DView == null)) {
            toast("OpenGL 3D mode is unsupported on this device — showing 2D textures.");
            mode = PREVIEW_MODE_2D;
        }
        this.previewMode = mode;
        applyPreviewModeUi();
    }

    private void applyPreviewModeUi() {
        boolean is3D = (this.previewMode != PREVIEW_MODE_2D) && this.glPreviewAvailable && (this.face3DView != null);
        boolean isLow = (this.previewMode == PREVIEW_MODE_3D_LOW);

        if (this.face3DView != null) {
            this.face3DView.setLowGfxMode(isLow);
            if (is3D) {
                this.face3DView.setVisibility(View.VISIBLE);
                this.face3DView.safeResume();
            } else {
                this.face3DView.safePause();
                this.face3DView.setVisibility(View.GONE);
            }
        }
        if (this.preview2DContainer != null) {
            this.preview2DContainer.setVisibility(is3D ? View.GONE : View.VISIBLE);
        }
        if (this.previewCameraBar != null) {
            this.previewCameraBar.setVisibility(is3D ? View.VISIBLE : View.GONE);
        }

        styleSegmentedPill(this.modeBtn3dHigh, is3D && !isLow, this.glPreviewAvailable);
        styleSegmentedPill(this.modeBtn3dLow, is3D && isLow, this.glPreviewAvailable);
        styleSegmentedPill(this.modeBtn2d, !is3D, true);
        refreshCameraPresetButtons();
        update3DOverlayBadge();
        updateEngineBadge();
    }

    private void refreshCameraPresetButtons() {
        if (this.cameraPresetButtons == null) {
            return;
        }
        int[] codes = new int[]{
            Face3DPreviewView.PRESET_FRONT,
            Face3DPreviewView.PRESET_THREE_QUARTER,
            Face3DPreviewView.PRESET_SIDE,
            Face3DPreviewView.PRESET_RESET
        };
        for (int i = 0; i < this.cameraPresetButtons.length && i < codes.length; i++) {
            Button b = this.cameraPresetButtons[i];
            if (b == null) continue;
            boolean activePreset = (codes[i] != Face3DPreviewView.PRESET_RESET) && (this.activeCameraPreset == codes[i]);
            if (activePreset) {
                b.setBackground(roundedBox(this.activity, 0xFF09223B, 8, 1, GOLD));
                b.setTextColor(GOLD);
                b.setTypeface(null, Typeface.BOLD);
            } else {
                b.setBackground(roundedBox(this.activity, CARD_BG, 8, 1, BORDER_HAIRLINE));
                b.setTextColor(ACCENT);
                b.setTypeface(null, Typeface.NORMAL);
            }
        }
    }

    private void update3DOverlayBadge() {
        if (this.preview3dOverlayBadge == null) {
            return;
        }
        boolean is3D = (this.previewMode != PREVIEW_MODE_2D) && this.glPreviewAvailable && (this.face3DView != null);
        if (!is3D || !this.lastPreviewHasMesh) {
            this.preview3dOverlayBadge.setVisibility(View.GONE);
            return;
        }
        this.preview3dOverlayBadge.setVisibility(View.VISIBLE);
        if (!this.lastPreviewHasFaceTex) {
            styleBadge(this.preview3dOverlayBadge, "3D Sculpt (Textures in companion pack)", 0xCC09223B, GOLD);
        } else if (this.previewMode == PREVIEW_MODE_3D_LOW && "broken_2048_atlas".equals(this.lastLowGfxModeName)) {
            styleBadge(this.preview3dOverlayBadge, "Low-GFX Bug Simulation (2048)", 0xCC2A1018, ERR_RED);
        } else if (this.previewMode == PREVIEW_MODE_3D_LOW) {
            styleBadge(this.preview3dOverlayBadge, "3D Low Gfx · Head Only", 0xCC0B1730, OK_GREEN);
        } else {
            String lodTag = this.lastPreviewLodUsed >= 0 ? ("LOD" + this.lastPreviewLodUsed + " · ") : "";
            String hairTag = this.lastPreviewHasHairMesh ? "Head + Hair" : "Head Only";
            styleBadge(this.preview3dOverlayBadge, "3D " + lodTag + hairTag, 0xCC0B1730, GOLD);
        }
    }

    private void updateEngineBadge() {
        if (this.preview3dEngineBadge == null) {
            return;
        }
        String label = formatEngineBadge(this.lastPreviewEngineTag, this.lastPreviewElapsedMs);
        if (label.isEmpty()) {
            this.preview3dEngineBadge.setVisibility(View.GONE);
            return;
        }
        this.preview3dEngineBadge.setVisibility(View.VISIBLE);
        if ("RUST".equals(this.lastPreviewEngineTag)) {
            styleBadge(this.preview3dEngineBadge, label, 0xCC0B2524, OK_GREEN);
        } else {
            styleBadge(this.preview3dEngineBadge, label, 0xCC0B1730, MUTED);
        }
    }

    static String formatEngineBadge(String engineTag, long elapsedMs) {
        if (engineTag == null || engineTag.isEmpty() || elapsedMs < 0L) {
            return "";
        }
        return engineTag + " \u00b7 " + elapsedMs + " ms";
    }

    static boolean shouldDeferToCompanionContainer(JSONObject assetHealth, String cleanKey) {
        if (assetHealth == null || cleanKey == null) {
            return false;
        }
        String hk = assetHealth.optString("face_key", "");
        if (!cleanKey.equals(hk)) {
            return false;
        }
        String container = assetHealth.isNull("container") ? "" : assetHealth.optString("container", "");
        if (container == null || container.isEmpty() || "null".equals(container) || "pc3700_mobile_and".equals(container)) {
            return false;
        }
        return assetHealth.optJSONObject("face_d") != null || assetHealth.optJSONObject("hair_d") != null;
    }

    private void styleSegmentedPill(Button btn, boolean active, boolean enabled) {
        if (btn == null) return;
        btn.setEnabled(enabled);
        btn.setAlpha(enabled ? 1.0f : 0.40f);
        if (active) {
            btn.setBackground(roundedBox(this.activity, GOLD, 8, 0, 0));
            btn.setTextColor(GOLD_INK);
            btn.setTypeface(null, Typeface.BOLD);
        } else {
            btn.setBackground(roundedBox(this.activity, 0x00000000, 8, 0, 0));
            btn.setTextColor(ACCENT);
            btn.setTypeface(null, Typeface.NORMAL);
        }
    }

    private static Button makePillTabButton(Activity activity, String text) {
        Button b = new Button(activity);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextSize(11.5f);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        b.setPadding(dp(activity, 6), dp(activity, 2), dp(activity, 6), dp(activity, 2));
        b.setStateListAnimator(null);
        return b;
    }

    private void updateHealthBannerViews(JSONObject binding, JSONObject health) {
        if (this.previewHealthBadge == null || this.previewMetaText == null) {
            return;
        }
        String status = health != null ? health.optString("health_status", "missing") : "missing";
        boolean atlasBug = health != null && health.optBoolean("atlas_2048_bug", false);
        boolean lod1Bug = health != null && health.optBoolean("lod1_hair_bug", false);
        JSONObject faceD = health != null ? health.optJSONObject("face_d") : null;
        JSONObject hairD = health != null ? health.optJSONObject("hair_d") : null;

        if ("ok".equals(status)) {
            int w = faceD != null ? faceD.optInt("width", 1024) : 1024;
            int h = faceD != null ? faceD.optInt("height", 1024) : 1024;
            styleBadge(this.previewHealthBadge, w + "x" + h + " OK (Low-GFX Safe)", 0xFF0B2524, OK_GREEN);
        } else if ("needs_autofix".equals(status)) {
            StringBuilder sb = new StringBuilder();
            if (atlasBug) sb.append("2048x2048 Low-GFX Bug");
            if (lod1Bug) {
                if (sb.length() > 0) sb.append(" + ");
                sb.append("Hair LOD1 Bug");
            }
            if (sb.length() == 0) sb.append("Needs Low-GFX Auto-Fix");
            styleBadge(this.previewHealthBadge, sb.toString(), 0xFF2A1018, ERR_RED);
        } else if ("mesh_only".equals(status)) {
            styleBadge(this.previewHealthBadge, "3D Sculpt (Textures in companion pack)", 0xFF241B0B, WARN_ORANGE);
        } else {
            styleBadge(this.previewHealthBadge, "RealFace Asset Missing", 0xFF13264A, MUTED);
        }

        String effKey = binding != null ? binding.optString("effective_face_key", "-") : "-";
        String inspectedKey = health != null ? health.optString("face_key", "") : "";
        String src = binding != null ? binding.optString("source", "stock") : "stock";
        String srcLabel = "custom_override".equals(src) ? "Custom Override"
            : ("legends_v10".equals(src) ? "Legend Default" : "Game Default");
        String container = (health == null || health.isNull("container")) ? "-" : health.optString("container", "-");
        if (container == null || container.isEmpty() || "null".equals(container)) {
            container = "-";
        }
        StringBuilder meta = new StringBuilder();
        if (!inspectedKey.isEmpty() && !inspectedKey.equals(effKey)) {
            meta.append("Preview: ").append(inspectedKey)
                .append(" (Active: ").append(effKey).append(" · ").append(srcLabel).append(")");
        } else {
            meta.append("Key: ").append(effKey).append(" (").append(srcLabel).append(")");
        }
        meta.append(" · Pack: ").append(container);
        if (faceD != null) {
            meta.append("\nFace: ").append(faceD.optInt("width", 0)).append("x").append(faceD.optInt("height", 0))
                .append(" ").append(faceD.optString("pixel_format", ""));
        }
        if (hairD != null) {
            meta.append(" · Hair: ").append(hairD.optInt("width", 0)).append("x").append(hairD.optInt("height", 0));
        }
        this.previewMetaText.setText(meta.toString());
    }

    private static final class DecodedPreview3D {
        boolean ok;
        Face3DPreviewView.MeshData mesh;
        Bitmap uiFaceBitmap;
        Bitmap uiHairBitmap;
        Bitmap glFaceBitmap;
        Bitmap glHairBitmap;
        int lodUsed = -1;
        boolean hasFaceTexture;
        boolean hasHairMesh;
        String lowGfxModeName = "standard_1024";
        boolean hideHairInLowGfx = true;
        boolean hideEyelashInLowGfx = true;
        float lowGfxScaleX = 1.0f;
        float lowGfxScaleY = 1.0f;
        float lowGfxOffsetX = 0.0f;
        float lowGfxOffsetY = 0.0f;
        String engineTag = "";
        long elapsedMs = -1L;
        String errorMessage;

        void recycleAll() {
            recycleBitmapQuiet(this.uiFaceBitmap);
            recycleBitmapQuiet(this.uiHairBitmap);
            recycleBitmapQuiet(this.glFaceBitmap);
            recycleBitmapQuiet(this.glHairBitmap);
            this.uiFaceBitmap = null;
            this.uiHairBitmap = null;
            this.glFaceBitmap = null;
            this.glHairBitmap = null;
        }
    }

    private void loadPreviewForFaceKey(final String faceKey, final boolean showSpinner) {
        if (faceKey == null || faceKey.trim().isEmpty()) {
            return;
        }
        final String cleanKey = faceKey.trim();
        this.cachedPreviewFaceKey = cleanKey;
        final int reqSeq = ++this.previewRequestSeq;
        resetLiveToneState();

        if (this.preview3dStatusText != null) {
            this.preview3dStatusText.setText("Loading 3D model " + cleanKey + "...");
            this.preview3dStatusText.setVisibility(View.VISIBLE);
        }

        final Dialog pd;
        if (showSpinner && !this.closed && !this.activity.isFinishing() && !this.activity.isDestroyed()) {
            pd = showLoadingDialog("Loading 3D model & textures " + cleanKey + "...");
        } else {
            pd = null;
        }

        final JSONObject req3d = new JSONObject();
        try {
            req3d.put("face_key", cleanKey);
            req3d.put("max_tex_dim", 512);
            req3d.put("include_hair", true);
        } catch (Exception ignored) {
        }
        final String req3dStr = req3d.toString();

        final JSONObject healthSnapshot = this.currentPlayerData != null
            ? this.currentPlayerData.optJSONObject("asset_health")
            : null;

        new Thread(new Runnable() {
            @Override
            public void run() {
                final DecodedPreview3D decoded = fetchAndDecodePreview3D(cleanKey, req3dStr, healthSnapshot);
                FaceEditorPanel.this.activity.runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        dismissLoadingSafe(pd);
                        if (FaceEditorPanel.this.closed || FaceEditorPanel.this.activity.isFinishing()
                            || FaceEditorPanel.this.activity.isDestroyed()
                            || reqSeq != FaceEditorPanel.this.previewRequestSeq
                            || !cleanKey.equals(FaceEditorPanel.this.cachedPreviewFaceKey)) {
                            decoded.recycleAll();
                            return;
                        }
                        applyDecodedPreview3D(decoded);
                    }
                });
            }
        }, "face-preview-3d").start();
    }

    private DecodedPreview3D fetchAndDecodePreview3D(String cleanKey, String req3dStr, JSONObject healthSnapshot) {
        // Tier 1 Rust Native Fast-Path (pc3700_mobile_and.{utoc,ucas} — auto-reloads on mtime/size change)
        if (HayoNative.isAvailable() && !shouldDeferToCompanionContainer(healthSnapshot, cleanKey)) {
            try {
                String[] pc3700 = HayoNative.resolvePc3700Paths(this.activity.getFilesDir());
                if (pc3700 != null) {
                    long tRust0 = SystemClock.elapsedRealtime();
                    String rawRust = HayoNative.extractFace3DJson(pc3700[0], pc3700[1], cleanKey, 512, true);
                    DecodedPreview3D rustOut = new DecodedPreview3D();
                    if (decodePreview3DJson(rawRust, rustOut)) {
                        boolean expectedFaceTex = healthSnapshot != null
                            && cleanKey.equals(healthSnapshot.optString("face_key", ""))
                            && healthSnapshot.optJSONObject("face_d") != null;
                        if (rustOut.hasFaceTexture || !expectedFaceTex) {
                            rustOut.engineTag = "RUST";
                            rustOut.elapsedMs = Math.max(0L, SystemClock.elapsedRealtime() - tRust0);
                            return rustOut;
                        }
                    }
                    rustOut.recycleAll();
                }
            } catch (Throwable ignored) {
                // Seamless fallback to Python below
            }
        }

        // Python Fallback Path (companion containers / non-pc3700 faces / native unavailable)
        DecodedPreview3D out = new DecodedPreview3D();
        long tPy0 = SystemClock.elapsedRealtime();
        try {
            String raw = EmbeddedGateway.manage(this.activity, "face_editor_preview_3d", req3dStr);
            if (decodePreview3DJson(raw, out)) {
                out.engineTag = "PY";
                out.elapsedMs = Math.max(0L, SystemClock.elapsedRealtime() - tPy0);
                return out;
            }
        } catch (Exception e) {
            out.errorMessage = friendlyError(e);
        }

        // Graceful fallback to 2D preview RPC if mesh is unavailable on this key
        try {
            JSONObject req2d = new JSONObject();
            req2d.put("face_key", cleanKey);
            req2d.put("target", "face");
            req2d.put("include_hair", true);
            req2d.put("max_dim", 256);
            String raw2d = EmbeddedGateway.manage(this.activity, "face_editor_preview", req2d.toString());
            if (raw2d != null && !raw2d.trim().isEmpty()) {
                JSONObject resp2d = new JSONObject(raw2d);
                if (resp2d.optBoolean("ok", false)) {
                    JSONObject faceObj = resp2d.optJSONObject("face");
                    if (faceObj != null && faceObj.optBoolean("available", false)) {
                        out.uiFaceBitmap = decodeBase64Bitmap(faceObj.optString("png_base64", ""));
                    }
                    JSONObject hairObj = resp2d.optJSONObject("hair");
                    if (hairObj != null && hairObj.optBoolean("available", false)) {
                        out.uiHairBitmap = decodeBase64Bitmap(hairObj.optString("png_base64", ""));
                    }
                    out.hasFaceTexture = (out.uiFaceBitmap != null);
                    out.ok = (out.uiFaceBitmap != null || out.uiHairBitmap != null);
                    if (out.ok) {
                        out.engineTag = "PY";
                        out.elapsedMs = Math.max(0L, SystemClock.elapsedRealtime() - tPy0);
                    }
                }
            }
        } catch (Exception ignored) {
        }
        return out;
    }

    private boolean decodePreview3DJson(String raw, DecodedPreview3D out) throws Exception {
        if (raw == null || raw.trim().isEmpty()) {
            return false;
        }
        JSONObject resp = new JSONObject(raw);
        if (!resp.optBoolean("ok", false)) {
            out.errorMessage = resp.optString("error", "3D model unavailable.");
            return false;
        }
        String meshB64 = resp.optString("mesh_zlib_b64", "");
        if (!meshB64.isEmpty()) {
            try {
                byte[] zBytes = Base64.decode(meshB64, Base64.DEFAULT);
                out.mesh = Face3DPreviewView.parseF3D1Zlib(zBytes);
            } catch (Exception meshErr) {
                out.errorMessage = friendlyError(meshErr);
            }
        }

        out.lodUsed = resp.optInt("lod_used", -1);
        out.hasFaceTexture = resp.optBoolean("has_face_texture", false);
        out.hasHairMesh = resp.optBoolean("has_hair_mesh", out.mesh != null && out.mesh.hasHairMesh());

        JSONObject lg = resp.optJSONObject("lowgfx_uv_mode");
        if (lg != null) {
            out.lowGfxModeName = lg.optString("mode", "standard_1024");
            out.hideHairInLowGfx = lg.optBoolean("hide_hair", true);
            out.hideEyelashInLowGfx = lg.optBoolean("hide_eyelash", true);
            JSONArray sc = lg.optJSONArray("uv_scale");
            if (sc != null && sc.length() >= 2) {
                out.lowGfxScaleX = (float) sc.optDouble(0, 1.0);
                out.lowGfxScaleY = (float) sc.optDouble(1, 1.0);
            }
            JSONArray off = lg.optJSONArray("uv_offset");
            if (off != null && off.length() >= 2) {
                out.lowGfxOffsetX = (float) off.optDouble(0, 0.0);
                out.lowGfxOffsetY = (float) off.optDouble(1, 0.0);
            }
        }

        if (!resp.isNull("face_png_b64")) {
            String faceB64 = resp.optString("face_png_b64", "");
            if (!faceB64.isEmpty()) {
                Bitmap[] pair = decodeBitmapPair(faceB64);
                out.uiFaceBitmap = pair[0];
                out.glFaceBitmap = pair[1];
            }
        }
        if (!resp.isNull("hair_png_b64")) {
            String hairB64 = resp.optString("hair_png_b64", "");
            if (!hairB64.isEmpty()) {
                Bitmap[] pair = decodeBitmapPair(hairB64);
                out.uiHairBitmap = pair[0];
                out.glHairBitmap = pair[1];
            }
        }
        out.hasFaceTexture = out.hasFaceTexture && (out.glFaceBitmap != null || out.uiFaceBitmap != null);
        out.ok = (out.mesh != null || out.uiFaceBitmap != null || out.uiHairBitmap != null);
        return out.ok;
    }

    private void applyDecodedPreview3D(DecodedPreview3D decoded) {
        recyclePreviewBitmaps();
        this.cachedFaceBitmap = decoded.uiFaceBitmap;
        this.cachedHairBitmap = decoded.uiHairBitmap;
        decoded.uiFaceBitmap = null;
        decoded.uiHairBitmap = null;

        this.lastPreviewLodUsed = decoded.lodUsed;
        this.lastPreviewHasMesh = (decoded.mesh != null);
        this.lastPreviewHasFaceTex = decoded.hasFaceTexture;
        this.lastPreviewHasHairMesh = decoded.hasHairMesh;
        this.lastLowGfxModeName = decoded.lowGfxModeName == null ? "standard_1024" : decoded.lowGfxModeName;
        this.lastPreviewEngineTag = decoded.engineTag == null ? "" : decoded.engineTag;
        this.lastPreviewElapsedMs = decoded.elapsedMs;

        if ("hair".equals(this.activePreviewTarget) && this.cachedHairBitmap == null) {
            this.activePreviewTarget = "face";
        }
        refreshPreviewImageView();

        if (this.face3DView != null && this.glPreviewAvailable && decoded.mesh != null) {
            this.face3DView.setModelData(
                decoded.mesh,
                decoded.glFaceBitmap,
                decoded.glHairBitmap,
                decoded.hideHairInLowGfx,
                decoded.hideEyelashInLowGfx,
                decoded.lowGfxScaleX,
                decoded.lowGfxScaleY,
                decoded.lowGfxOffsetX,
                decoded.lowGfxOffsetY
            );
            decoded.glFaceBitmap = null;
            decoded.glHairBitmap = null;
            this.face3DView.setTone("face", this.liveFaceTone[0], this.liveFaceTone[1], this.liveFaceTone[2], this.liveFaceTone[3]);
            this.face3DView.setTone("hair", this.liveHairTone[0], this.liveHairTone[1], this.liveHairTone[2], this.liveHairTone[3]);
            if (this.preview3dStatusText != null) {
                this.preview3dStatusText.setVisibility(View.GONE);
            }
        } else {
            decoded.recycleAll();
            if (this.face3DView != null) {
                this.face3DView.setModelData(null, null, null, true, true, 1.0f, 1.0f, 0.0f, 0.0f);
            }
            if (this.cachedFaceBitmap != null || this.cachedHairBitmap != null) {
                if (this.previewMode != PREVIEW_MODE_2D) {
                    this.previewMode = PREVIEW_MODE_2D;
                    applyPreviewModeUi();
                }
                if (this.preview3dStatusText != null) {
                    this.preview3dStatusText.setVisibility(View.GONE);
                }
            } else if (this.preview3dStatusText != null) {
                this.preview3dStatusText.setText(decoded.errorMessage != null ? decoded.errorMessage : "3D model unavailable.");
                this.preview3dStatusText.setVisibility(View.VISIBLE);
            }
        }

        update3DOverlayBadge();
        updateEngineBadge();
    }

    private void applySinglePreviewBase64(String target, String pngBase64) {
        Bitmap[] pair = decodeBitmapPair(pngBase64);
        Bitmap uiBmp = pair[0];
        Bitmap glBmp = pair[1];
        if (uiBmp == null) {
            recycleBitmapQuiet(glBmp);
            return;
        }
        if ("hair".equals(target)) {
            if (this.cachedHairBitmap != null && !this.cachedHairBitmap.isRecycled()) {
                this.cachedHairBitmap.recycle();
            }
            this.cachedHairBitmap = uiBmp;
            this.activePreviewTarget = "hair";
        } else {
            if (this.cachedFaceBitmap != null && !this.cachedFaceBitmap.isRecycled()) {
                this.cachedFaceBitmap.recycle();
            }
            this.cachedFaceBitmap = uiBmp;
            this.activePreviewTarget = "face";
            this.lastPreviewHasFaceTex = true;
        }
        refreshPreviewImageView();
        if (this.face3DView != null && glBmp != null) {
            this.face3DView.updateTexture(target, glBmp);
            this.face3DView.resetTone(target);
        } else {
            recycleBitmapQuiet(glBmp);
        }
        update3DOverlayBadge();
        updateEngineBadge();
    }

    private void refreshPreviewImageView() {
        if (this.previewImageView == null) return;
        boolean showHair = "hair".equals(this.activePreviewTarget);
        Bitmap bmp = showHair ? this.cachedHairBitmap : this.cachedFaceBitmap;
        if (bmp != null && !bmp.isRecycled()) {
            this.previewImageView.setImageBitmap(bmp);
        } else {
            this.previewImageView.setImageResource(android.R.drawable.ic_menu_gallery);
        }
        if (this.previewBtnFace != null) {
            this.previewBtnFace.setBackgroundTintList(ColorStateList.valueOf(!showHair ? BTN_PRIMARY : BTN_DARK));
            this.previewBtnFace.setEnabled(this.cachedFaceBitmap != null);
        }
        if (this.previewBtnHair != null) {
            this.previewBtnHair.setBackgroundTintList(ColorStateList.valueOf(showHair ? BTN_PRIMARY : BTN_DARK));
            this.previewBtnHair.setEnabled(this.cachedHairBitmap != null);
            this.previewBtnHair.setAlpha(this.cachedHairBitmap != null ? 1.0f : 0.45f);
        }
    }

    // =========================================================================
    // Tab 1: Swap Wajah 3D (Real Face Override)
    // =========================================================================

    private void buildTab1SwapFace(LinearLayout parent, JSONObject binding) {
        parent.removeAllViews();

        LinearLayout card = makeCard(this.activity, "3D Face Swap (RealFace Override)");
        String defKey = binding.optString("default_face_key", "-");
        String ovKey = binding.isNull("override_face_key") ? "-" : binding.optString("override_face_key", "-");
        String effKey = binding.optString("effective_face_key", "");
        boolean hk = binding.optBoolean("hook_installed", false);

        this.bindingSummaryText = makeText(
            this.activity,
            "Default Face: " + defKey + " · Custom Override: " + ovKey + "\nARM64 Hook Status: "
                + (hk ? "Live Active (applies immediately in new matches)" : "Saved (auto-activates on game launch)"),
            12, MUTED, false
        );
        this.bindingSummaryText.setPadding(0, dp(this.activity, 4), 0, dp(this.activity, 8));
        card.addView(this.bindingSummaryText);

        // Quick Presets Grid (2 columns)
        card.addView(makeText(this.activity, "Popular 3D Face Presets (tap to preview):", 12.5f, GOLD, true));
        for (int i = 0; i < FACE_PRESETS.length; i += 2) {
            LinearLayout row = new LinearLayout(this.activity);
            row.setOrientation(LinearLayout.HORIZONTAL);
            LinearLayout.LayoutParams rlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            );
            rlp.topMargin = dp(this.activity, 4);
            row.setLayoutParams(rlp);

            for (int j = 0; j < 2 && (i + j) < FACE_PRESETS.length; j++) {
                final String pLabel = FACE_PRESETS[i + j][0];
                final String pKey = FACE_PRESETS[i + j][1];
                Button b = makeBtn(this.activity, pLabel + "\n(" + pKey + ")", BTN_DARK);
                b.setTextSize(11.5f);
                b.setOnClickListener(new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        if (FaceEditorPanel.this.faceKeyInput != null) {
                            FaceEditorPanel.this.faceKeyInput.setText(pKey);
                        }
                        inspectAndPreviewCandidateFaceKey(pKey);
                    }
                });
                LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(0, dp(this.activity, 46), 1.0f);
                if (j > 0) blp.leftMargin = dp(this.activity, 6);
                row.addView(b, blp);
            }
            card.addView(row);
        }

        // Manual Input + Preview + Full Browser
        TextView inputLbl = makeText(this.activity, "3D Face Key (max 22 chars A-Z/0-9/_):", 12.5f, INK, true);
        inputLbl.setPadding(0, dp(this.activity, 12), 0, dp(this.activity, 4));
        card.addView(inputLbl);

        LinearLayout inputRow = new LinearLayout(this.activity);
        inputRow.setOrientation(LinearLayout.HORIZONTAL);
        inputRow.setGravity(Gravity.CENTER_VERTICAL);

        this.faceKeyInput = makeEditText(this.activity, "Example: 56322 or 4522lg00v0000", effKey);
        inputRow.addView(this.faceKeyInput, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

        Button previewCandidateBtn = makeBtn(this.activity, "Preview", BTN_PRIMARY);
        previewCandidateBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                String k = FaceEditorPanel.this.faceKeyInput.getText().toString().trim();
                if (!isValidFaceKey(k)) {
                    toast("Invalid face key (letters/digits/_ max 22 chars).");
                    return;
                }
                inspectAndPreviewCandidateFaceKey(k);
            }
        });
        LinearLayout.LayoutParams pblp = new LinearLayout.LayoutParams(dp(this.activity, 84), dp(this.activity, 40));
        pblp.leftMargin = dp(this.activity, 6);
        inputRow.addView(previewCandidateBtn, pblp);
        card.addView(inputRow);

        Button browseAllBtn = makeBtn(
            this.activity,
            "Browse All " + (this.faceKeysTotal > 0 ? this.faceKeysTotal : 4913) + " RealFace Models (pc3700)",
            BTN_PRIMARY
        );
        browseAllBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                openFaceKeyBrowserDialog();
            }
        });
        LinearLayout.LayoutParams bblp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 42)
        );
        bblp.topMargin = dp(this.activity, 8);
        card.addView(browseAllBtn, bblp);

        // Apply & Reset Action Row
        LinearLayout actRow = new LinearLayout(this.activity);
        actRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams arlp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        arlp.topMargin = dp(this.activity, 12);
        actRow.setLayoutParams(arlp);

        Button applyFaceBtn = makeBtn(this.activity, "Apply 3D Face", BTN_GREEN);
        applyFaceBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                String k = FaceEditorPanel.this.faceKeyInput.getText().toString().trim();
                if (!isValidFaceKey(k)) {
                    toast("Invalid face key (1-22 chars A-Z, 0-9, _).");
                    return;
                }
                submitFaceKeyOverride(k);
            }
        });
        actRow.addView(applyFaceBtn, new LinearLayout.LayoutParams(0, dp(this.activity, 46), 1.3f));

        Button resetFaceBtn = makeBtn(this.activity, "Reset Default", BTN_RED);
        resetFaceBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                submitFaceKeyOverride("");
            }
        });
        LinearLayout.LayoutParams rflp = new LinearLayout.LayoutParams(0, dp(this.activity, 46), 1.0f);
        rflp.leftMargin = dp(this.activity, 8);
        actRow.addView(resetFaceBtn, rflp);
        card.addView(actRow);

        parent.addView(card);
    }

    private void inspectAndPreviewCandidateFaceKey(final String candidateKey) {
        JSONObject req = new JSONObject();
        try {
            req.put("cid", this.currentCid);
            req.put("inspect_face_key", candidateKey);
        } catch (Exception ignored) {
        }
        callRpc("face_editor_get", req, "Checking 3D face " + candidateKey + "...", new RpcCallback() {
            @Override
            public void onSuccess(JSONObject resp) throws Exception {
                JSONObject binding = resp.optJSONObject("face_binding");
                JSONObject health = resp.optJSONObject("asset_health");
                updateHealthBannerViews(binding, health);
                loadPreviewForFaceKey(candidateKey, true);
            }
        });
    }

    private void submitFaceKeyOverride(final String faceKey) {
        JSONObject req = new JSONObject();
        try {
            req.put("cid", this.currentCid);
            req.put("face_key", faceKey);
        } catch (Exception ignored) {
        }
        String prog = faceKey.isEmpty() ? "Resetting face to default..." : ("Applying 3D face " + faceKey + "...");
        callRpc("face_editor_set_face_key", req, prog, new RpcCallback() {
            @Override
            public void onSuccess(JSONObject resp) throws Exception {
                FaceEditorPanel.this.catalogDirty = true;
                String action = resp.optString("action", "set");
                boolean live = resp.optBoolean("live_updated", false);
                String eff = resp.optString("effective_face_key", "-");
                String msg = ("cleared".equals(action) ? "Face override cleared (restored default: " + eff + ")."
                    : "3D face updated to " + eff + ".")
                    + (live ? "\nLive-active in memory!" : "\nSaved — auto-activates on game launch.");
                toast(msg);
                openPlayerEditor(FaceEditorPanel.this.currentCid, FaceEditorPanel.this.currentPlayerName);
            }
        });
    }

    private void openFaceKeyBrowserDialog() {
        LinearLayout box = new LinearLayout(this.activity);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackgroundColor(BG_DARK);
        box.setPadding(dp(this.activity, 12), dp(this.activity, 10), dp(this.activity, 12), dp(this.activity, 10));

        LinearLayout searchRow = new LinearLayout(this.activity);
        searchRow.setOrientation(LinearLayout.HORIZONTAL);
        searchRow.setGravity(Gravity.CENTER_VERTICAL);

        final EditText qInput = makeEditText(this.activity, "Search player name or face key (e.g. Ronaldo / 4522)...", "");
        searchRow.addView(qInput, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

        Button searchBtn = makeBtn(this.activity, "Search", BTN_PRIMARY);
        LinearLayout.LayoutParams sblp = new LinearLayout.LayoutParams(dp(this.activity, 72), dp(this.activity, 40));
        sblp.leftMargin = dp(this.activity, 6);
        searchRow.addView(searchBtn, sblp);
        box.addView(searchRow);

        final TextView infoTv = makeText(this.activity, "Loading face catalog...", 12, MUTED, false);
        infoTv.setPadding(0, dp(this.activity, 4), 0, dp(this.activity, 4));
        box.addView(infoTv);

        final List<JSONObject> rows = new ArrayList<JSONObject>();
        final int[] currentOffset = new int[]{0};
        final int[] totalMatched = new int[]{0};
        final String[] activeQuery = new String[]{""};

        final BaseAdapter adapter = new BaseAdapter() {
            @Override
            public int getCount() {
                return rows.size();
            }

            @Override
            public Object getItem(int position) {
                return rows.get(position);
            }

            @Override
            public long getItemId(int position) {
                return position;
            }

            @Override
            public View getView(int position, View convertView, ViewGroup parent) {
                JSONObject f = rows.get(position);
                String fk = f.optString("face_key", "");
                String nm = f.optString("name", "");
                boolean custom = f.optBoolean("is_custom_legend_face", false);
                boolean hasFaceD = f.optBoolean("has_face_d_in_pc3700", false);
                boolean hasHairD = f.optBoolean("has_hair_d_in_pc3700", false);

                LinearLayout row = new LinearLayout(FaceEditorPanel.this.activity);
                row.setOrientation(LinearLayout.VERTICAL);
                row.setPadding(dp(FaceEditorPanel.this.activity, 10), dp(FaceEditorPanel.this.activity, 8),
                    dp(FaceEditorPanel.this.activity, 10), dp(FaceEditorPanel.this.activity, 8));
                row.setBackgroundColor(position % 2 == 0 ? CARD_BG : CARD_ALT);

                String title = fk + (nm.isEmpty() ? "" : (" · " + nm));
                row.addView(makeText(FaceEditorPanel.this.activity, title, 14, custom ? GOLD : INK, custom));

                String tags = (custom ? "[Custom Legend] " : "")
                    + (hasFaceD ? "[Face_D pc3700] " : "[Mesh pc3700] ")
                    + (hasHairD ? "[Hair_D]" : "");
                row.addView(makeText(FaceEditorPanel.this.activity, tags.trim(), 11, hasFaceD ? OK_GREEN : MUTED, false));
                return row;
            }
        };

        ListView lv = new ListView(this.activity);
        lv.setAdapter(adapter);
        box.addView(lv, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 360)
        ));

        final Button loadMoreBtn = makeBtn(this.activity, "Load More", BTN_DARK);
        loadMoreBtn.setVisibility(View.GONE);
        LinearLayout.LayoutParams lmlp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 40)
        );
        lmlp.topMargin = dp(this.activity, 6);
        box.addView(loadMoreBtn, lmlp);

        final AlertDialog browserDlg = new AlertDialog.Builder(this.activity, android.R.style.Theme_Material_Dialog_Alert)
            .setTitle("3D RealFace Catalog")
            .setView(box)
            .setNegativeButton("Close", null)
            .create();

        final Runnable fetchPage = new Runnable() {
            @Override
            public void run() {
                JSONObject req = new JSONObject();
                try {
                    req.put("query", "");
                    req.put("face_query", activeQuery[0]);
                    req.put("include_faces", true);
                    req.put("include_boots", false);
                    req.put("limit", 1);
                    req.put("offset", 0);
                    req.put("face_limit", 120);
                    req.put("face_offset", currentOffset[0]);
                } catch (Exception ignored) {
                }
                callRpc("face_editor_catalog", req, "Searching RealFace catalog...", new RpcCallback() {
                    @Override
                    public void onSuccess(JSONObject resp) throws Exception {
                        totalMatched[0] = resp.optInt("face_keys_total", 0);
                        JSONArray arr = resp.optJSONArray("face_keys");
                        if (arr != null) {
                            for (int i = 0; i < arr.length(); i++) {
                                JSONObject o = arr.optJSONObject(i);
                                if (o != null) rows.add(o);
                            }
                        }
                        currentOffset[0] = rows.size();
                        adapter.notifyDataSetChanged();
                        infoTv.setText("Showing " + rows.size() + " of " + totalMatched[0] + " 3D faces · Tap to select");
                        loadMoreBtn.setVisibility(rows.size() < totalMatched[0] ? View.VISIBLE : View.GONE);
                    }
                });
            }
        };

        searchBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                rows.clear();
                currentOffset[0] = 0;
                activeQuery[0] = qInput.getText().toString().trim();
                fetchPage.run();
            }
        });

        loadMoreBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                fetchPage.run();
            }
        });

        lv.setOnItemClickListener(new AdapterView.OnItemClickListener() {
            @Override
            public void onItemClick(AdapterView<?> parent, View view, int position, long id) {
                if (position < 0 || position >= rows.size()) return;
                String fk = rows.get(position).optString("face_key", "");
                browserDlg.dismiss();
                if (!fk.isEmpty()) {
                    if (FaceEditorPanel.this.faceKeyInput != null) {
                        FaceEditorPanel.this.faceKeyInput.setText(fk);
                    }
                    inspectAndPreviewCandidateFaceKey(fk);
                }
            }
        });

        browserDlg.show();
        styleAlertDialog(browserDlg);

        // Seed from cache if available and query is empty, else fetch
        if (!this.cachedFaceKeys.isEmpty()) {
            rows.addAll(this.cachedFaceKeys);
            currentOffset[0] = rows.size();
            totalMatched[0] = this.faceKeysTotal;
            adapter.notifyDataSetChanged();
            infoTv.setText("Showing " + rows.size() + " of " + totalMatched[0] + " 3D faces · Tap to select");
            loadMoreBtn.setVisibility(rows.size() < totalMatched[0] ? View.VISIBLE : View.GONE);
        } else {
            fetchPage.run();
        }
    }

    // =========================================================================
    // Tab 2: Edit & Perbaiki Tekstur pc3700 (On-Device)
    // =========================================================================

    private void buildTab2TextureEditor(LinearLayout parent, final JSONObject health) {
        parent.removeAllViews();

        final String faceKey = health.optString("face_key", "");
        final boolean editable = health.optBoolean("editable_texture", false);
        final boolean hasHairD = health.optBoolean("has_hair_d", false);
        final boolean hasBackup = health.optBoolean("has_backup", false);
        final boolean atlasBug = health.optBoolean("atlas_2048_bug", false);
        final boolean lod1Bug = health.optBoolean("lod1_hair_bug", false);
        String rawContainer = health.isNull("container") ? "" : health.optString("container", "");
        final String container = (rawContainer == null || rawContainer.trim().isEmpty() || "null".equals(rawContainer))
            ? "-" : rawContainer;

        // Card 1: Auto-Fix Low Graphics & LOD1
        LinearLayout fixCard = makeCard(this.activity, "Low-GFX & LOD1 Auto-Fix");
        String statusLine;
        if (!editable) {
            statusLine = "Diffuse texture (T_" + faceKey + "_Face_D) not found in local container. "
                + "Use Tab 1 to swap to a custom face (e.g. 56322 / 56323) or verify the full data pack is installed.";
        } else if (atlasBug || lod1Bug) {
            statusLine = "BUG DETECTED on " + faceKey + " (" + container + "): "
                + (atlasBug ? "2048x2048 atlas breaks on Low Graphics. " : "")
                + (lod1Bug ? "Incorrect hair LODMaterialMap (3,3 -> should be 3,4). " : "")
                + "Tap the button below for lossless auto-fix.";
        } else {
            statusLine = "Face asset " + faceKey + " (" + container + ") is clean (1024x1024 standard & LOD1 safe).";
        }
        this.texStatusText = makeText(this.activity, statusLine, 12, (atlasBug || lod1Bug) ? WARN_ORANGE : MUTED, false);
        this.texStatusText.setPadding(0, dp(this.activity, 4), 0, dp(this.activity, 8));
        fixCard.addView(this.texStatusText);

        this.autofixBtn = makeBtn(
            this.activity,
            (atlasBug || lod1Bug) ? "Auto-Fix Low-GFX & LOD1 Now" : "Run Low-GFX Check / Auto-Fix",
            (atlasBug || lod1Bug) ? BTN_AMBER : BTN_PRIMARY
        );
        this.autofixBtn.setEnabled(editable);
        this.autofixBtn.setAlpha(editable ? 1.0f : 0.45f);
        this.autofixBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                confirmDialog(
                    "Low-GFX & LOD1 Auto-Fix",
                    "Repair texture & LOD1 for face key " + faceKey + " losslessly? Original backup is saved automatically first.",
                    new Runnable() {
                        @Override
                        public void run() {
                            JSONObject req = new JSONObject();
                            try {
                                req.put("face_key", faceKey);
                                req.put("mode", "autofix_lowgfx");
                            } catch (Exception ignored) {
                            }
                            runTexturePatch(req, "Running Low-GFX Auto-Fix & container repack...");
                        }
                    }
                );
            }
        });
        fixCard.addView(this.autofixBtn, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 44)
        ));
        parent.addView(fixCard);

        // Card 2: Tone / Color Sliders + Target Selector
        LinearLayout toneCard = makeCard(this.activity, "On-Device Texture Color & Tone");

        if (!hasHairD) {
            this.editTextureTarget = "face";
        }
        LinearLayout targetRow = new LinearLayout(this.activity);
        targetRow.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams trlp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        trlp.topMargin = dp(this.activity, 4);
        trlp.bottomMargin = dp(this.activity, 8);
        targetRow.setLayoutParams(trlp);

        this.texTargetFaceBtn = makeBtn(this.activity, "Target: Face (Face_D)", BTN_PRIMARY);
        this.texTargetFaceBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                FaceEditorPanel.this.editTextureTarget = "face";
                updateTextureTargetButtons(hasHairD);
                syncToneSlidersFromTarget();
            }
        });
        targetRow.addView(this.texTargetFaceBtn, new LinearLayout.LayoutParams(0, dp(this.activity, 38), 1.0f));

        this.texTargetHairBtn = makeBtn(this.activity, hasHairD ? "Target: Hair (Hair_D)" : "Hair (Unavailable)", BTN_DARK);
        this.texTargetHairBtn.setEnabled(hasHairD);
        this.texTargetHairBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                FaceEditorPanel.this.editTextureTarget = "hair";
                updateTextureTargetButtons(hasHairD);
                syncToneSlidersFromTarget();
            }
        });
        LinearLayout.LayoutParams thlp = new LinearLayout.LayoutParams(0, dp(this.activity, 38), 1.0f);
        thlp.leftMargin = dp(this.activity, 6);
        targetRow.addView(this.texTargetHairBtn, thlp);
        toneCard.addView(targetRow);
        updateTextureTargetButtons(hasHairD);

        TextView liveHint = makeText(
            this.activity,
            "Real-time 60 FPS 3D preview updates live as you drag sliders.",
            11.0f, MUTED, false
        );
        liveHint.setPadding(0, 0, 0, dp(this.activity, 6));
        toneCard.addView(liveHint);

        this.brightnessLabel = makeText(this.activity, "Brightness: 0.00", 12, INK, false);
        this.brightnessBar = addToneSlider(toneCard, this.brightnessLabel, "Brightness");
        this.contrastLabel = makeText(this.activity, "Contrast: 0.00", 12, INK, false);
        this.contrastBar = addToneSlider(toneCard, this.contrastLabel, "Contrast");
        this.warmthLabel = makeText(this.activity, "Skin Warmth: 0.00", 12, INK, false);
        this.warmthBar = addToneSlider(toneCard, this.warmthLabel, "Skin Warmth");
        this.saturationLabel = makeText(this.activity, "Saturation: 0.00", 12, INK, false);
        this.saturationBar = addToneSlider(toneCard, this.saturationLabel, "Saturation");
        syncToneSlidersFromTarget();

        this.fromBackupCheck = new CheckBox(this.activity);
        this.fromBackupCheck.setText("Process from original backup (avoids repeated ETC2 loss)");
        this.fromBackupCheck.setTextColor(MUTED);
        this.fromBackupCheck.setTextSize(11.5f);
        this.fromBackupCheck.setChecked(true);
        toneCard.addView(this.fromBackupCheck);

        LinearLayout toneBtns = new LinearLayout(this.activity);
        toneBtns.setOrientation(LinearLayout.HORIZONTAL);
        LinearLayout.LayoutParams tbrlp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        tbrlp.topMargin = dp(this.activity, 8);
        toneBtns.setLayoutParams(tbrlp);

        Button resetSliderBtn = makeBtn(this.activity, "Reset 0.00", BTN_DARK);
        resetSliderBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                FaceEditorPanel.this.brightnessBar.setProgress(50);
                FaceEditorPanel.this.contrastBar.setProgress(50);
                FaceEditorPanel.this.warmthBar.setProgress(50);
                FaceEditorPanel.this.saturationBar.setProgress(50);
            }
        });
        toneBtns.addView(resetSliderBtn, new LinearLayout.LayoutParams(0, dp(this.activity, 42), 0.9f));

        String applyLabel = (editable && !"-".equals(container)) ? ("Apply to " + container) : "Texture Unavailable";
        this.applyToneBtn = makeBtn(this.activity, applyLabel, BTN_GREEN);
        this.applyToneBtn.setEnabled(editable);
        this.applyToneBtn.setAlpha(editable ? 1.0f : 0.45f);
        this.applyToneBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                final double bVal = sliderToSignedHalf(FaceEditorPanel.this.brightnessBar.getProgress());
                final double cVal = sliderToSignedHalf(FaceEditorPanel.this.contrastBar.getProgress());
                final double wVal = sliderToSignedHalf(FaceEditorPanel.this.warmthBar.getProgress());
                final double sVal = sliderToSignedHalf(FaceEditorPanel.this.saturationBar.getProgress());
                final String tgt = FaceEditorPanel.this.editTextureTarget;
                JSONObject req = new JSONObject();
                try {
                    req.put("face_key", faceKey);
                    req.put("mode", "adjust_tone");
                    req.put("target", tgt);
                    req.put("brightness", bVal);
                    req.put("contrast", cVal);
                    req.put("warmth", wVal);
                    req.put("saturation", sVal);
                    req.put("from_backup", FaceEditorPanel.this.fromBackupCheck.isChecked());
                } catch (Exception ignored) {
                }
                runTexturePatch(req, "Adjusting texture & encoding 11-mip ETC2 (please wait)...");
            }
        });
        LinearLayout.LayoutParams atlp = new LinearLayout.LayoutParams(0, dp(this.activity, 42), 1.5f);
        atlp.leftMargin = dp(this.activity, 6);
        toneBtns.addView(this.applyToneBtn, atlp);
        toneCard.addView(toneBtns);
        parent.addView(toneCard);

        // Card 3: Import PNG from Phone Gallery + Restore Backup
        LinearLayout ioCard = makeCard(this.activity, "Import Custom PNG & Original Backup");
        ioCard.addView(makeText(
            this.activity,
            "Select a PNG/JPG/WebP from your gallery to replace texture " + faceKey
                + " (auto-resized to 1024x1024 for face / native size for hair, then ETC2-encoded).",
            12, MUTED, false
        ));

        this.importPngBtn = makeBtn(this.activity, "Import Image from Gallery", BTN_PRIMARY);
        this.importPngBtn.setEnabled(editable);
        this.importPngBtn.setAlpha(editable ? 1.0f : 0.45f);
        this.importPngBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                launchGalleryPicker(faceKey, FaceEditorPanel.this.editTextureTarget);
            }
        });
        LinearLayout.LayoutParams iplp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 44)
        );
        iplp.topMargin = dp(this.activity, 8);
        ioCard.addView(this.importPngBtn, iplp);

        this.restoreTexBackupBtn = makeBtn(
            this.activity,
            hasBackup ? "Restore Original Texture Backup (" + faceKey + ")" : "Restore Original Backup (No Backup Yet)",
            BTN_RED
        );
        this.restoreTexBackupBtn.setEnabled(editable && hasBackup);
        this.restoreTexBackupBtn.setAlpha((editable && hasBackup) ? 1.0f : 0.45f);
        this.restoreTexBackupBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                confirmDialog(
                    "Restore Original Backup",
                    "Restore all original .uasset files for " + faceKey + " to their unmodified state?",
                    new Runnable() {
                        @Override
                        public void run() {
                            JSONObject req = new JSONObject();
                            try {
                                req.put("face_key", faceKey);
                                req.put("mode", "restore_backup");
                            } catch (Exception ignored) {
                            }
                            runTexturePatch(req, "Restoring original backup & repacking container...");
                        }
                    }
                );
            }
        });
        LinearLayout.LayoutParams rblp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 42)
        );
        rblp.topMargin = dp(this.activity, 8);
        ioCard.addView(this.restoreTexBackupBtn, rblp);
        parent.addView(ioCard);
    }

    private SeekBar addToneSlider(LinearLayout parent, final TextView labelView, final String titlePrefix) {
        parent.addView(labelView);
        SeekBar sb = new SeekBar(this.activity);
        sb.setMax(100);
        sb.setProgress(50);
        sb.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override
            public void onProgressChanged(SeekBar seekBar, int progress, boolean fromUser) {
                double val = sliderToSignedHalf(progress);
                labelView.setText(String.format(Locale.ROOT, "%s: %+.2f", titlePrefix, val));
                onToneSliderChanged();
            }

            @Override
            public void onStartTrackingTouch(SeekBar seekBar) {
            }

            @Override
            public void onStopTrackingTouch(SeekBar seekBar) {
            }
        });
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        lp.bottomMargin = dp(this.activity, 4);
        parent.addView(sb, lp);
        return sb;
    }

    private void onToneSliderChanged() {
        if (this.updatingToneSliders
            || this.brightnessBar == null || this.contrastBar == null
            || this.warmthBar == null || this.saturationBar == null) {
            return;
        }
        float b = (float) sliderToSignedHalf(this.brightnessBar.getProgress());
        float c = (float) sliderToSignedHalf(this.contrastBar.getProgress());
        float w = (float) sliderToSignedHalf(this.warmthBar.getProgress());
        float s = (float) sliderToSignedHalf(this.saturationBar.getProgress());
        boolean isHair = "hair".equals(this.editTextureTarget);
        float[] dst = isHair ? this.liveHairTone : this.liveFaceTone;
        dst[0] = b;
        dst[1] = c;
        dst[2] = w;
        dst[3] = s;
        if (this.face3DView != null) {
            this.face3DView.setTone(isHair ? "hair" : "face", b, c, w, s);
        }
    }

    private void syncToneSlidersFromTarget() {
        if (this.brightnessBar == null || this.contrastBar == null
            || this.warmthBar == null || this.saturationBar == null) {
            return;
        }
        boolean isHair = "hair".equals(this.editTextureTarget);
        float[] src = isHair ? this.liveHairTone : this.liveFaceTone;
        this.updatingToneSliders = true;
        try {
            this.brightnessBar.setProgress(signedHalfToSlider(src[0]));
            this.contrastBar.setProgress(signedHalfToSlider(src[1]));
            this.warmthBar.setProgress(signedHalfToSlider(src[2]));
            this.saturationBar.setProgress(signedHalfToSlider(src[3]));
            if (this.brightnessLabel != null) {
                this.brightnessLabel.setText(String.format(Locale.ROOT, "Brightness: %+.2f", src[0]));
            }
            if (this.contrastLabel != null) {
                this.contrastLabel.setText(String.format(Locale.ROOT, "Contrast: %+.2f", src[1]));
            }
            if (this.warmthLabel != null) {
                this.warmthLabel.setText(String.format(Locale.ROOT, "Skin Warmth: %+.2f", src[2]));
            }
            if (this.saturationLabel != null) {
                this.saturationLabel.setText(String.format(Locale.ROOT, "Saturation: %+.2f", src[3]));
            }
        } finally {
            this.updatingToneSliders = false;
        }
    }

    private void resetLiveToneState() {
        for (int i = 0; i < 4; i++) {
            this.liveFaceTone[i] = 0.0f;
            this.liveHairTone[i] = 0.0f;
        }
        if (this.face3DView != null) {
            this.face3DView.resetAllTones();
        }
        syncToneSlidersFromTarget();
    }

    private static int signedHalfToSlider(float val) {
        return clampInt(Math.round(val * 100.0f) + 50, 0, 100);
    }

    private static double sliderToSignedHalf(int progress) {
        return Math.round((progress - 50) * 1.0) / 100.0;
    }

    private void updateTextureTargetButtons(boolean hasHairD) {
        boolean isHair = "hair".equals(this.editTextureTarget) && hasHairD;
        if (this.texTargetFaceBtn != null) {
            this.texTargetFaceBtn.setBackgroundTintList(ColorStateList.valueOf(!isHair ? BTN_PRIMARY : BTN_DARK));
        }
        if (this.texTargetHairBtn != null) {
            this.texTargetHairBtn.setBackgroundTintList(ColorStateList.valueOf(isHair ? BTN_PRIMARY : BTN_DARK));
            this.texTargetHairBtn.setAlpha(hasHairD ? 1.0f : 0.45f);
        }
    }

    private void runTexturePatch(JSONObject req, String progressMsg) {
        final String target = req.optString("target", "face");
        final String mode = req.optString("mode", "");
        final String faceKey = req.optString("face_key", "");
        callRpc("face_editor_patch_texture", req, progressMsg, new RpcCallback() {
            @Override
            public void onSuccess(JSONObject resp) throws Exception {
                String status = resp.optString("status", "patched");
                double ms = resp.optDouble("elapsed_ms", 0.0);
                String hint = resp.optString("needs_restart_hint", "");
                JSONObject newHealth = resp.optJSONObject("health");
                if (FaceEditorPanel.this.currentPlayerData != null && newHealth != null) {
                    FaceEditorPanel.this.currentPlayerData.put("asset_health", newHealth);
                    updateHealthBannerViews(FaceEditorPanel.this.currentPlayerData.optJSONObject("face_binding"), newHealth);
                    if (FaceEditorPanel.this.tabContainers != null && FaceEditorPanel.this.tabContainers[1] != null) {
                        buildTab2TextureEditor(FaceEditorPanel.this.tabContainers[1], newHealth);
                    }
                }
                resetLiveToneState();
                String prevB64 = resp.optString("preview_png_base64", "");
                if (!prevB64.isEmpty()) {
                    applySinglePreviewBase64(target, prevB64);
                }
                if (!faceKey.isEmpty()) {
                    loadPreviewForFaceKey(faceKey, false);
                }
                String msg = "already_clean".equals(status)
                    ? "Texture is already optimal (no repair needed)."
                    : String.format(Locale.ROOT, "Success (%s · %.0f ms).\n%s", status, ms, hint);
                showInfoDialog("3D Texture Updated", msg);
            }
        });
    }

    private void launchGalleryPicker(String faceKey, String target) {
        this.pendingImportFaceKey = faceKey;
        this.pendingImportTarget = target;
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("image/*");
        intent.putExtra(Intent.EXTRA_MIME_TYPES, new String[]{"image/png", "image/jpeg", "image/webp"});
        try {
            this.activity.startActivityForResult(intent, PICK_FACE_PNG);
        } catch (ActivityNotFoundException e) {
            showErrorDialog("File Picker Unavailable", "Please enable the system Files / Documents app first.");
        }
    }

    private void handleImagePicked(int resultCode, Intent data) {
        if (resultCode != Activity.RESULT_OK || data == null || data.getData() == null) {
            return;
        }
        final Uri uri = data.getData();
        final String faceKey = this.pendingImportFaceKey;
        final String target = this.pendingImportTarget;
        if (faceKey == null || faceKey.isEmpty()) {
            return;
        }

        // Determine desired target dimensions from current asset health
        int dstW = 1024;
        int dstH = 1024;
        if ("hair".equals(target) && this.currentPlayerData != null) {
            JSONObject h = this.currentPlayerData.optJSONObject("asset_health");
            JSONObject hd = h != null ? h.optJSONObject("hair_d") : null;
            if (hd != null && hd.optInt("width", 0) > 0 && hd.optInt("height", 0) > 0) {
                dstW = hd.optInt("width", 512);
                dstH = hd.optInt("height", 128);
            } else {
                dstW = 512;
                dstH = 128;
            }
        }
        final int targetW = dstW;
        final int targetH = dstH;

        final Dialog pd = showLoadingDialog("Processing gallery image & encoding ETC2 (please wait)...");

        new Thread(new Runnable() {
            @Override
            public void run() {
                JSONObject rpcResp = null;
                Exception err = null;
                try {
                    byte[] pngBytes = readAndNormalizePickedImage(uri, targetW, targetH);
                    if (pngBytes.length > MAX_PNG_BYTES) {
                        throw new IOException("Processed PNG exceeds the 12 MB size limit.");
                    }
                    String b64 = Base64.encodeToString(pngBytes, Base64.NO_WRAP);
                    JSONObject req = new JSONObject();
                    req.put("face_key", faceKey);
                    req.put("mode", "import_png");
                    req.put("target", target);
                    req.put("png_base64", b64);
                    String raw = EmbeddedGateway.manage(FaceEditorPanel.this.activity, "face_editor_patch_texture", req.toString());
                    if (raw == null || raw.trim().isEmpty()) {
                        throw new IOException("Empty response during PNG import.");
                    }
                    rpcResp = new JSONObject(raw);
                } catch (Exception e) {
                    err = e;
                }

                final JSONObject finalResp = rpcResp;
                final Exception finalErr = err;
                FaceEditorPanel.this.activity.runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        dismissLoadingSafe(pd);
                        if (FaceEditorPanel.this.closed || FaceEditorPanel.this.activity.isFinishing() || FaceEditorPanel.this.activity.isDestroyed()) {
                            return;
                        }
                        if (finalErr != null) {
                            showErrorDialog("PNG Import Failed", friendlyError(finalErr));
                            return;
                        }
                        if (!finalResp.optBoolean("ok", false)) {
                            showErrorDialog("PNG Import Failed (" + finalResp.optString("error_code", "ERROR") + ")",
                                finalResp.optString("error", "Failed to import PNG texture."));
                            return;
                        }
                        try {
                            JSONObject newHealth = finalResp.optJSONObject("health");
                            if (FaceEditorPanel.this.currentPlayerData != null && newHealth != null) {
                                FaceEditorPanel.this.currentPlayerData.put("asset_health", newHealth);
                                updateHealthBannerViews(FaceEditorPanel.this.currentPlayerData.optJSONObject("face_binding"), newHealth);
                                if (FaceEditorPanel.this.tabContainers != null && FaceEditorPanel.this.tabContainers[1] != null) {
                                    buildTab2TextureEditor(FaceEditorPanel.this.tabContainers[1], newHealth);
                                }
                            }
                            resetLiveToneState();
                            String prevB64 = finalResp.optString("preview_png_base64", "");
                            if (!prevB64.isEmpty()) {
                                applySinglePreviewBase64(target, prevB64);
                            }
                            if (!faceKey.isEmpty()) {
                                loadPreviewForFaceKey(faceKey, false);
                            }
                            showInfoDialog("Texture Import Complete",
                                String.format(Locale.ROOT, "Texture %s (%dx%d) applied in %.0f ms.\n%s",
                                    faceKey, targetW, targetH, finalResp.optDouble("elapsed_ms", 0.0),
                                    finalResp.optString("needs_restart_hint", "")));
                        } catch (Exception uiErr) {
                            showErrorDialog("Interface Error", friendlyError(uiErr));
                        }
                    }
                });
            }
        }, "face-import-png").start();
    }

    private byte[] readAndNormalizePickedImage(Uri uri, int targetW, int targetH) throws IOException {
        byte[] rawBytes;
        InputStream in = this.activity.getContentResolver().openInputStream(uri);
        if (in == null) {
            throw new IOException("Unable to read image file.");
        }
        try {
            ByteArrayOutputStream baos = new ByteArrayOutputStream();
            byte[] buf = new byte[32768];
            int total = 0;
            int n;
            while ((n = in.read(buf)) != -1) {
                total += n;
                if (total > MAX_RAW_READ_BYTES) {
                    throw new IOException("Image file is too large (>24 MB).");
                }
                baos.write(buf, 0, n);
            }
            rawBytes = baos.toByteArray();
        } finally {
            try {
                in.close();
            } catch (IOException ignored) {
            }
        }

        if (rawBytes.length < 16) {
            throw new IOException("Image file is empty or corrupted.");
        }

        // Check bounds first to avoid OOM on high-megapixel phone photos
        BitmapFactory.Options bounds = new BitmapFactory.Options();
        bounds.inJustDecodeBounds = true;
        BitmapFactory.decodeByteArray(rawBytes, 0, rawBytes.length, bounds);
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) {
            throw new IOException("Unrecognized image format. Choose a valid PNG/JPG/WebP.");
        }

        // Fast lossless path: already exact PNG with target dimensions and <= 10 MB
        boolean isPngMagic = rawBytes[0] == (byte) 0x89 && rawBytes[1] == 0x50
            && rawBytes[2] == 0x4E && rawBytes[3] == 0x47
            && rawBytes[4] == 0x0D && rawBytes[5] == 0x0A
            && rawBytes[6] == 0x1A && rawBytes[7] == 0x0A;
        if (isPngMagic && bounds.outWidth == targetW && bounds.outHeight == targetH && rawBytes.length <= 10 * 1024 * 1024) {
            return rawBytes;
        }

        int sample = 1;
        while ((bounds.outWidth / (sample * 2)) >= targetW && (bounds.outHeight / (sample * 2)) >= targetH) {
            sample *= 2;
        }
        BitmapFactory.Options decodeOpts = new BitmapFactory.Options();
        decodeOpts.inSampleSize = sample;
        decodeOpts.inPreferredConfig = Bitmap.Config.ARGB_8888;
        Bitmap decoded = BitmapFactory.decodeByteArray(rawBytes, 0, rawBytes.length, decodeOpts);
        if (decoded == null) {
            throw new IOException("Failed to decode image bitmap.");
        }
        Bitmap scaled = decoded;
        try {
            if (decoded.getWidth() != targetW || decoded.getHeight() != targetH) {
                scaled = Bitmap.createScaledBitmap(decoded, targetW, targetH, true);
            }
            ByteArrayOutputStream pngOut = new ByteArrayOutputStream();
            if (!scaled.compress(Bitmap.CompressFormat.PNG, 100, pngOut)) {
                throw new IOException("Failed to convert image to PNG format.");
            }
            return pngOut.toByteArray();
        } finally {
            if (scaled != decoded && scaled != null && !scaled.isRecycled()) {
                scaled.recycle();
            }
            if (!decoded.isRecycled()) {
                decoded.recycle();
            }
        }
    }

    // =========================================================================
    // Tab 3: Appearance & Sepatu (PlayerAppearance.bin + BootsList.bin)
    // =========================================================================

    private void buildTab3AppearanceEditor(LinearLayout parent, JSONObject appearance) {
        parent.removeAllViews();

        boolean exists = appearance.optBoolean("exists", false);
        boolean hasBackup = appearance.optBoolean("has_backup", false);
        JSONObject fields = appearance.optJSONObject("fields") != null ? appearance.optJSONObject("fields") : new JSONObject();
        int currentBootId = appearance.optInt("boot_id", 0);
        String currentBootName = appearance.optString("boot_name", "");

        // Card A: Warna Kulit & Seragam / Aksesori Lapangan (Verified libUE4.so fields)
        LinearLayout kitCard = makeCard(this.activity, "On-Pitch Appearance & Kit Gear (PlayerAppearance.bin)");
        this.appStatusText = makeText(
            this.activity,
            exists
                ? "All 16 fields below are verified against libUE4.so. All other bitfields remain untouched."
                : "This player has no row in PlayerAppearance.bin yet; use 'Clone Donor Appearance' below first to create one (boots can still be saved directly).",
            12, exists ? MUTED : WARN_ORANGE, false
        );
        this.appStatusText.setPadding(0, dp(this.activity, 2), 0, dp(this.activity, 8));
        kitCard.addView(this.appStatusText);

        // 1. skin_color (1..6)
        kitCard.addView(makeText(this.activity, "Skin Tone (1-6):", 12.5f, GOLD, true));
        int sk = fields.optInt("skin_color", 3);
        this.selectedSkinColor = clampInt(sk, 1, 6);
        this.skinButtons = new Button[6];

        for (int rowIdx = 0; rowIdx < 2; rowIdx++) {
            LinearLayout sRow = new LinearLayout(this.activity);
            sRow.setOrientation(LinearLayout.HORIZONTAL);
            LinearLayout.LayoutParams srlp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
            );
            srlp.topMargin = dp(this.activity, 4);
            sRow.setLayoutParams(srlp);

            for (int col = 0; col < 3; col++) {
                final int toneVal = rowIdx * 3 + col + 1;
                Button sb = new Button(this.activity);
                sb.setAllCaps(false);
                sb.setText(SKIN_LABELS[toneVal - 1]);
                sb.setTextSize(11.0f);
                sb.setMinWidth(0);
                sb.setMinimumWidth(0);
                sb.setPadding(dp(this.activity, 4), dp(this.activity, 2), dp(this.activity, 4), dp(this.activity, 2));
                sb.setOnClickListener(new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        FaceEditorPanel.this.selectedSkinColor = toneVal;
                        refreshSkinButtons();
                    }
                });
                LinearLayout.LayoutParams blp = new LinearLayout.LayoutParams(0, dp(this.activity, 38), 1.0f);
                if (col > 0) blp.leftMargin = dp(this.activity, 4);
                sRow.addView(sb, blp);
                this.skinButtons[toneVal - 1] = sb;
            }
            kitCard.addView(sRow);
        }
        refreshSkinButtons();

        // 2-12. Kit & Accessory Verified Spinners
        this.sleeveSpinner = addLabeledSpinner(kitCard, "Jersey Sleeve Length (sleeve_length)", SLEEVE_OPTIONS, clampInt(fields.optInt("sleeve_length", 0), 0, 2));
        this.shirtTuckSpinner = addLabeledSpinner(kitCard, "Jersey Style (shirt_tuck)", SHIRT_TUCK_OPTIONS, clampInt(fields.optInt("shirt_tuck", 1), 0, 1));
        this.sockSpinner = addLabeledSpinner(kitCard, "Sock Length (sock_length)", SOCK_OPTIONS, clampInt(fields.optInt("sock_length", 0), 0, 2));
        this.undershirtSpinner = addLabeledSpinner(kitCard, "Undershirt (undershirt)", UNDERSHIRT_OPTIONS, clampInt(fields.optInt("undershirt", 0), 0, 2));
        this.tightsSpinner = addLabeledSpinner(kitCard, "Undershorts / Tights (undershorts_tights)", TIGHTS_OPTIONS, clampInt(fields.optInt("undershorts_tights", 0), 0, 3));
        this.wristTapeSpinner = addLabeledSpinner(kitCard, "Wrist Tape (wrist_tape)", WRIST_TAPE_OPTIONS, clampInt(fields.optInt("wrist_tape", 0), 0, 3));
        this.wristLeftColorSpinner = addLabeledSpinner(kitCard, "Left Wrist Tape Color", TAPE_COLOR_OPTIONS, clampInt(fields.optInt("wrist_tape_left_color", 0), 0, 3));
        this.wristRightColorSpinner = addLabeledSpinner(kitCard, "Right Wrist Tape Color", TAPE_COLOR_OPTIONS, clampInt(fields.optInt("wrist_tape_right_color", 0), 0, 3));
        this.ankleTapeSpinner = addLabeledSpinner(kitCard, "Ankle Tape (ankle_tape)", ON_OFF_OPTIONS, clampInt(fields.optInt("ankle_tape", 0), 0, 1));
        this.winterGlovesSpinner = addLabeledSpinner(kitCard, "Winter Gloves (winter_gloves)", ON_OFF_OPTIONS, clampInt(fields.optInt("winter_gloves", 0), 0, 1));
        this.winterGlovesColorSpinner = addLabeledSpinner(kitCard, "Glove Color", GLOVE_COLOR_OPTIONS, clampInt(fields.optInt("winter_gloves_color", 0), 0, 7));
        parent.addView(kitCard);

        // Card B: Mata & Rambut Montage (fields 13-16)
        LinearLayout montageCard = makeCard(this.activity, "Montage Eyes & Hair (Optional / Non-RealFace)");
        montageCard.addView(makeText(
            this.activity,
            "Note: Players with full 3D RealFace models typically use their built-in RealFace eye textures and hair mesh.",
            11.5f, MUTED, false
        ));

        this.eyeColorSpinner = addLabeledSpinner(montageCard, "Eye Iris Color (eye_color 0-10)", EYE_COLOR_OPTIONS, clampInt(fields.optInt("eye_color", 0), 0, 10));

        // hair_color_rgb6: [r, g, b] each 0..63
        int hr = 10, hg = 8, hb = 6;
        JSONArray rgbArr = fields.optJSONArray("hair_color_rgb6");
        if (rgbArr != null && rgbArr.length() >= 3) {
            hr = clampInt(rgbArr.optInt(0, 10), 0, 63);
            hg = clampInt(rgbArr.optInt(1, 8), 0, 63);
            hb = clampInt(rgbArr.optInt(2, 6), 0, 63);
        }

        LinearLayout rgbHdr = new LinearLayout(this.activity);
        rgbHdr.setOrientation(LinearLayout.HORIZONTAL);
        rgbHdr.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams rhlp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        rhlp.topMargin = dp(this.activity, 8);
        rgbHdr.setLayoutParams(rhlp);

        this.hairRgbLabel = makeText(this.activity, "", 12, INK, true);
        rgbHdr.addView(this.hairRgbLabel, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));
        this.hairRgbSwatch = new View(this.activity);
        rgbHdr.addView(this.hairRgbSwatch, new LinearLayout.LayoutParams(dp(this.activity, 44), dp(this.activity, 22)));
        montageCard.addView(rgbHdr);

        this.hairRBar = addRgb6Slider(montageCard, "R", hr);
        this.hairGBar = addRgb6Slider(montageCard, "G", hg);
        this.hairBBar = addRgb6Slider(montageCard, "B", hb);
        refreshHairRgbPreview();

        // hairstyle_id (0..511)
        TextView hsLbl = makeText(this.activity, "Montage Hairstyle ID (hairstyle_id 0-511):", 12, INK, true);
        hsLbl.setPadding(0, dp(this.activity, 6), 0, dp(this.activity, 4));
        montageCard.addView(hsLbl);

        LinearLayout hsRow = new LinearLayout(this.activity);
        hsRow.setOrientation(LinearLayout.HORIZONTAL);
        hsRow.setGravity(Gravity.CENTER_VERTICAL);
        this.hairstyleIdInput = makeEditText(this.activity, "0 - 511", String.valueOf(clampInt(fields.optInt("hairstyle_id", 0), 0, 511)));
        this.hairstyleIdInput.setInputType(InputType.TYPE_CLASS_NUMBER);
        hsRow.addView(this.hairstyleIdInput, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

        int[] hsDeltas = new int[]{-10, -1, 1, 10};
        String[] hsLabels = new String[]{"-10", "-1", "+1", "+10"};
        for (int i = 0; i < hsDeltas.length; i++) {
            final int delta = hsDeltas[i];
            Button sb = makeBtn(this.activity, hsLabels[i], BTN_DARK);
            sb.setTextSize(11.0f);
            sb.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    int cur = clampInt((int) parseLongSafe(FaceEditorPanel.this.hairstyleIdInput.getText().toString().trim(), 0L), 0, 511);
                    cur = clampInt(cur + delta, 0, 511);
                    FaceEditorPanel.this.hairstyleIdInput.setText(String.valueOf(cur));
                }
            });
            LinearLayout.LayoutParams dlb = new LinearLayout.LayoutParams(dp(this.activity, 42), dp(this.activity, 36));
            dlb.leftMargin = dp(this.activity, 3);
            hsRow.addView(sb, dlb);
        }
        montageCard.addView(hsRow);

        // hair_accessory (0..1)
        this.hairAccessorySpinner = addLabeledSpinner(montageCard, "Hair Accessory / Headband (hair_accessory)", ON_OFF_OPTIONS, clampInt(fields.optInt("hair_accessory", 0), 0, 1));
        parent.addView(montageCard);

        // Card C: Sepatu (BootsList.bin + Boots.bin)
        LinearLayout bootsCard = makeCard(this.activity, "Player Boots (BootsList.bin · 53 Catalog)");
        String bootSummary = currentBootId > 0
            ? ("Current Boots: ID " + currentBootId + (currentBootName.isEmpty() ? "" : (" (" + currentBootName + ")")))
            : "Current Boots: Default / Not Listed in BootsList.bin";
        bootsCard.addView(makeText(this.activity, bootSummary, 12, GOLD, false));

        // Preset Boot Chips
        HorizontalScrollView bhsv = new HorizontalScrollView(this.activity);
        bhsv.setHorizontalScrollBarEnabled(false);
        LinearLayout bChipRow = new LinearLayout(this.activity);
        bChipRow.setOrientation(LinearLayout.HORIZONTAL);
        bChipRow.setPadding(0, dp(this.activity, 6), 0, dp(this.activity, 6));
        for (int i = 0; i < BOOT_PRESETS.length; i++) {
            final String bTitle = BOOT_PRESETS[i][0];
            final int bId = (int) parseLongSafe(BOOT_PRESETS[i][1], 0L);
            Button cb = makeBtn(this.activity, bTitle, BTN_DARK);
            cb.setTextSize(11.0f);
            cb.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    setSelectedBootId(bId);
                }
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT, dp(this.activity, 34)
            );
            lp.rightMargin = dp(this.activity, 6);
            bChipRow.addView(cb, lp);
        }
        bhsv.addView(bChipRow);
        bootsCard.addView(bhsv);

        // Named Boots Spinner
        final List<Integer> bootIds = new ArrayList<Integer>();
        List<String> bootLabels = new ArrayList<String>();
        bootIds.add(0);
        bootLabels.add("— Unchanged / Use Manual Input —");
        int selBootPos = 0;
        for (int i = 0; i < this.bootsCatalog.size(); i++) {
            JSONObject b = this.bootsCatalog.get(i);
            int id = b.optInt("boot_id", 0);
            String nm = b.optString("name", "Boot " + id);
            bootIds.add(id);
            bootLabels.add(id + " · " + nm);
            if (id == currentBootId && currentBootId > 0) {
                selBootPos = bootIds.size() - 1;
            }
        }
        this.bootsSpinner = makeStyledSpinner(this.activity, bootLabels.toArray(new String[0]));
        this.bootsSpinner.setSelection(selBootPos);
        bootsCard.addView(this.bootsSpinner);

        LinearLayout bootInputRow = new LinearLayout(this.activity);
        bootInputRow.setOrientation(LinearLayout.HORIZONTAL);
        bootInputRow.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams birlp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        birlp.topMargin = dp(this.activity, 6);
        bootInputRow.setLayoutParams(birlp);

        this.bootIdInput = makeEditText(this.activity, "Manual Boot ID (e.g. 2021 or 0x07E5)", currentBootId > 0 ? String.valueOf(currentBootId) : "");
        bootInputRow.addView(this.bootIdInput, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

        Button clearBootBtn = makeBtn(this.activity, "Clear Boots", BTN_RED);
        clearBootBtn.setTextSize(11.5f);
        clearBootBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                confirmDialog(
                    "Clear Boot Override",
                    "Remove this player's entry from BootsList.bin to restore default boots?",
                    new Runnable() {
                        @Override
                        public void run() {
                            JSONObject req = new JSONObject();
                            try {
                                req.put("cid", FaceEditorPanel.this.currentCid);
                                req.put("boot_id", JSONObject.NULL);
                            } catch (Exception ignored) {
                            }
                            submitAppearanceUpdate(req, "Removing boot entry from dt870_mobile_and.cpk...");
                        }
                    }
                );
            }
        });
        LinearLayout.LayoutParams cblp = new LinearLayout.LayoutParams(dp(this.activity, 108), dp(this.activity, 38));
        cblp.leftMargin = dp(this.activity, 6);
        bootInputRow.addView(clearBootBtn, cblp);
        bootsCard.addView(bootInputRow);

        this.bootsSpinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parentView, View view, int pos, long id) {
                if (FaceEditorPanel.this.updatingBootWidgets) return;
                if (pos > 0 && pos < bootIds.size()) {
                    int bid = bootIds.get(pos);
                    FaceEditorPanel.this.updatingBootWidgets = true;
                    FaceEditorPanel.this.bootIdInput.setText(String.valueOf(bid));
                    FaceEditorPanel.this.updatingBootWidgets = false;
                }
            }

            @Override
            public void onNothingSelected(AdapterView<?> parentView) {
            }
        });
        parent.addView(bootsCard);

        // Card D: Simpan Appearance & Restore Backup
        LinearLayout saveCard = makeCard(this.activity, "Save Appearance & Boot Changes");
        Button saveAppBtn = makeBtn(this.activity, "Save Appearance & Boots to dt870", BTN_GREEN);
        saveAppBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                saveAppearanceForm();
            }
        });
        saveCard.addView(saveAppBtn, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 46)
        ));

        this.restoreAppBackupBtn = makeBtn(
            this.activity,
            hasBackup ? "Restore Original Appearance Backup" : "Restore Appearance Backup (No Backup Yet)",
            BTN_RED
        );
        this.restoreAppBackupBtn.setEnabled(hasBackup);
        this.restoreAppBackupBtn.setAlpha(hasBackup ? 1.0f : 0.45f);
        this.restoreAppBackupBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                confirmDialog(
                    "Restore Appearance Backup",
                    "Restore original 64-byte PlayerAppearance & boots for this player?",
                    new Runnable() {
                        @Override
                        public void run() {
                            JSONObject req = new JSONObject();
                            try {
                                req.put("cid", FaceEditorPanel.this.currentCid);
                                req.put("restore_backup", true);
                            } catch (Exception ignored) {
                            }
                            submitAppearanceUpdate(req, "Restoring appearance backup to dt870_mobile_and.cpk...");
                        }
                    }
                );
            }
        });
        LinearLayout.LayoutParams ralp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 40)
        );
        ralp.topMargin = dp(this.activity, 8);
        saveCard.addView(this.restoreAppBackupBtn, ralp);
        parent.addView(saveCard);

        // Card E: Salin Appearance dari Pemain Lain (Clone Donor CID)
        LinearLayout cloneCard = makeCard(this.activity, "Clone Appearance from Another Player (52B Donor)");
        cloneCard.addView(makeText(
            this.activity,
            "Copies all 52 bytes of appearance data (montage face/body proportions, skin tone, accessories) from the donor player to this player.",
            12, MUTED, false
        ));

        LinearLayout donorRow = new LinearLayout(this.activity);
        donorRow.setOrientation(LinearLayout.HORIZONTAL);
        donorRow.setGravity(Gravity.CENTER_VERTICAL);
        LinearLayout.LayoutParams drlp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        drlp.topMargin = dp(this.activity, 6);
        donorRow.setLayoutParams(drlp);

        this.donorCidInput = makeEditText(this.activity, "Enter Donor CID (e.g. 17592186048938)", "");
        this.donorCidInput.setInputType(InputType.TYPE_CLASS_NUMBER);
        donorRow.addView(this.donorCidInput, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));

        Button pickDonorBtn = makeBtn(this.activity, "Pick Donor", BTN_PRIMARY);
        pickDonorBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                openDonorPickerDialog();
            }
        });
        LinearLayout.LayoutParams pdlp = new LinearLayout.LayoutParams(dp(this.activity, 98), dp(this.activity, 40));
        pdlp.leftMargin = dp(this.activity, 6);
        donorRow.addView(pickDonorBtn, pdlp);
        cloneCard.addView(donorRow);

        this.cloneBootsCheck = new CheckBox(this.activity);
        this.cloneBootsCheck.setText("Also copy boots (BootsList) from donor player");
        this.cloneBootsCheck.setTextColor(INK);
        this.cloneBootsCheck.setTextSize(12.0f);
        this.cloneBootsCheck.setChecked(true);
        cloneCard.addView(this.cloneBootsCheck);

        Button doCloneBtn = makeBtn(this.activity, "Clone Donor Appearance Now", BTN_AMBER);
        doCloneBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                final long donorCid = parseLongSafe(FaceEditorPanel.this.donorCidInput.getText().toString().trim(), 0L);
                if (donorCid <= 0L) {
                    toast("Enter a valid donor CID first.");
                    return;
                }
                if (donorCid == FaceEditorPanel.this.currentCid) {
                    toast("Donor CID matches the player currently being edited.");
                    return;
                }
                final boolean withBoots = FaceEditorPanel.this.cloneBootsCheck.isChecked();
                confirmDialog(
                    "Confirm Clone Appearance",
                    "Copy full 52-byte PlayerAppearance" + (withBoots ? " including boots" : "")
                        + " from CID " + donorCid + " to " + FaceEditorPanel.this.currentPlayerName + "?",
                    new Runnable() {
                        @Override
                        public void run() {
                            JSONObject req = new JSONObject();
                            try {
                                req.put("cid", FaceEditorPanel.this.currentCid);
                                req.put("clone_from_cid", donorCid);
                                req.put("clone_boots", withBoots);
                            } catch (Exception ignored) {
                            }
                            submitAppearanceUpdate(req, "Cloning donor appearance & syncing 4 dt870 paths...");
                        }
                    }
                );
            }
        });
        LinearLayout.LayoutParams dclp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 42)
        );
        dclp.topMargin = dp(this.activity, 6);
        cloneCard.addView(doCloneBtn, dclp);
        parent.addView(cloneCard);
    }

    private void refreshSkinButtons() {
        if (this.skinButtons == null) return;
        for (int i = 0; i < this.skinButtons.length; i++) {
            int tone = i + 1;
            boolean sel = (tone == this.selectedSkinColor);
            Button b = this.skinButtons[i];
            b.setBackground(roundedBox(this.activity, SKIN_SWATCHES[i], 8, sel ? 3 : 1, sel ? GOLD : BORDER_HAIRLINE));
            b.setTextColor(tone <= 3 ? BG_DARK : 0xFFFFFFFF);
            b.setTypeface(null, sel ? Typeface.BOLD : Typeface.NORMAL);
        }
    }

    private SeekBar addRgb6Slider(LinearLayout parent, String channel, int initialVal) {
        LinearLayout row = new LinearLayout(this.activity);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        TextView chTv = makeText(this.activity, channel, 12, GOLD, true);
        row.addView(chTv, new LinearLayout.LayoutParams(dp(this.activity, 20), LinearLayout.LayoutParams.WRAP_CONTENT));
        SeekBar sb = new SeekBar(this.activity);
        sb.setMax(63);
        sb.setProgress(clampInt(initialVal, 0, 63));
        sb.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override
            public void onProgressChanged(SeekBar seekBar, int progress, boolean fromUser) {
                refreshHairRgbPreview();
            }

            @Override
            public void onStartTrackingTouch(SeekBar seekBar) {
            }

            @Override
            public void onStopTrackingTouch(SeekBar seekBar) {
            }
        });
        row.addView(sb, new LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1.0f));
        parent.addView(row);
        return sb;
    }

    private void refreshHairRgbPreview() {
        if (this.hairRBar == null || this.hairGBar == null || this.hairBBar == null) return;
        int r = this.hairRBar.getProgress();
        int g = this.hairGBar.getProgress();
        int b = this.hairBBar.getProgress();
        if (this.hairRgbLabel != null) {
            this.hairRgbLabel.setText("Hair Color RGB6 (0-63): [" + r + ", " + g + ", " + b + "]");
        }
        if (this.hairRgbSwatch != null) {
            int c = Color.rgb((r * 255) / 63, (g * 255) / 63, (b * 255) / 63);
            this.hairRgbSwatch.setBackground(roundedBox(this.activity, c, 6, 1, GOLD));
        }
    }

    private void setSelectedBootId(int bootId) {
        this.updatingBootWidgets = true;
        try {
            if (this.bootIdInput != null) {
                this.bootIdInput.setText(bootId > 0 ? String.valueOf(bootId) : "");
            }
            if (this.bootsSpinner != null) {
                int match = 0;
                for (int i = 0; i < this.bootsCatalog.size(); i++) {
                    if (this.bootsCatalog.get(i).optInt("boot_id", 0) == bootId) {
                        match = i + 1;
                        break;
                    }
                }
                this.bootsSpinner.setSelection(match);
            }
        } finally {
            this.updatingBootWidgets = false;
        }
    }

    private void saveAppearanceForm() {
        try {
            JSONObject fields = new JSONObject();
            fields.put("skin_color", clampInt(this.selectedSkinColor, 1, 6));
            fields.put("sleeve_length", clampInt(this.sleeveSpinner.getSelectedItemPosition(), 0, 2));
            fields.put("shirt_tuck", clampInt(this.shirtTuckSpinner.getSelectedItemPosition(), 0, 1));
            fields.put("sock_length", clampInt(this.sockSpinner.getSelectedItemPosition(), 0, 2));
            fields.put("undershirt", clampInt(this.undershirtSpinner.getSelectedItemPosition(), 0, 2));
            fields.put("undershorts_tights", clampInt(this.tightsSpinner.getSelectedItemPosition(), 0, 3));
            fields.put("wrist_tape", clampInt(this.wristTapeSpinner.getSelectedItemPosition(), 0, 3));
            fields.put("wrist_tape_left_color", clampInt(this.wristLeftColorSpinner.getSelectedItemPosition(), 0, 3));
            fields.put("wrist_tape_right_color", clampInt(this.wristRightColorSpinner.getSelectedItemPosition(), 0, 3));
            fields.put("ankle_tape", clampInt(this.ankleTapeSpinner.getSelectedItemPosition(), 0, 1));
            fields.put("winter_gloves", clampInt(this.winterGlovesSpinner.getSelectedItemPosition(), 0, 1));
            fields.put("winter_gloves_color", clampInt(this.winterGlovesColorSpinner.getSelectedItemPosition(), 0, 7));
            fields.put("eye_color", clampInt(this.eyeColorSpinner.getSelectedItemPosition(), 0, 10));

            JSONArray rgb = new JSONArray();
            rgb.put(clampInt(this.hairRBar.getProgress(), 0, 63));
            rgb.put(clampInt(this.hairGBar.getProgress(), 0, 63));
            rgb.put(clampInt(this.hairBBar.getProgress(), 0, 63));
            fields.put("hair_color_rgb6", rgb);

            int hsId = clampInt((int) parseLongSafe(this.hairstyleIdInput.getText().toString().trim(), 0L), 0, 511);
            fields.put("hairstyle_id", hsId);
            fields.put("hair_accessory", clampInt(this.hairAccessorySpinner.getSelectedItemPosition(), 0, 1));

            JSONObject req = new JSONObject();
            req.put("cid", this.currentCid);
            req.put("fields", fields);

            String rawBoot = this.bootIdInput.getText().toString().trim();
            if (!rawBoot.isEmpty()) {
                int parsedBoot = parseIntOrHex(rawBoot, -1);
                if (parsedBoot <= 0) {
                    toast("Invalid Boot ID format. Enter a positive number (e.g. 2021 or 0x07E5).");
                    return;
                }
                req.put("boot_id", parsedBoot);
            }

            submitAppearanceUpdate(req, "Saving appearance & boots to 4 dt870_mobile_and.cpk paths...");
        } catch (Exception e) {
            showErrorDialog("Failed to Prepare Data", friendlyError(e));
        }
    }

    private void submitAppearanceUpdate(JSONObject req, String progressMsg) {
        callRpc("face_editor_set_appearance", req, progressMsg, new RpcCallback() {
            @Override
            public void onSuccess(JSONObject resp) throws Exception {
                FaceEditorPanel.this.catalogDirty = true;
                JSONObject updatedApp = resp.optJSONObject("appearance");
                if (FaceEditorPanel.this.currentPlayerData != null && updatedApp != null) {
                    FaceEditorPanel.this.currentPlayerData.put("appearance", updatedApp);
                    if (FaceEditorPanel.this.tabContainers != null && FaceEditorPanel.this.tabContainers[2] != null) {
                        buildTab3AppearanceEditor(FaceEditorPanel.this.tabContainers[2], updatedApp);
                    }
                }
                int synced = resp.optInt("synced_paths", 0);
                double ms = resp.optDouble("elapsed_ms", 0.0);
                String hint = resp.optString("needs_restart_hint", "");
                showInfoDialog(
                    "Appearance Saved",
                    String.format(Locale.ROOT, "Saved & synced to %d dt870_mobile_and.cpk paths (%.0f ms).\n%s",
                        synced, ms, hint)
                );
            }
        });
    }

    private void openDonorPickerDialog() {
        if (this.ownedPlayers.isEmpty()) {
            JSONObject req = new JSONObject();
            try {
                req.put("query", "");
                req.put("include_faces", false);
                req.put("include_boots", false);
                req.put("limit", 250);
                req.put("offset", 0);
            } catch (Exception ignored) {
            }
            callRpc("face_editor_catalog", req, "Loading donor player list...", new RpcCallback() {
                @Override
                public void onSuccess(JSONObject resp) throws Exception {
                    ingestCatalogResponse(resp, false, false);
                    showDonorPickerDialogNow();
                }
            });
        } else {
            showDonorPickerDialogNow();
        }
    }

    private void showDonorPickerDialogNow() {
        LinearLayout box = new LinearLayout(this.activity);
        box.setOrientation(LinearLayout.VERTICAL);
        box.setBackgroundColor(BG_DARK);
        box.setPadding(dp(this.activity, 12), dp(this.activity, 10), dp(this.activity, 12), dp(this.activity, 10));

        final EditText qInput = makeEditText(this.activity, "Search donor name or CID...", "");
        box.addView(qInput);

        final List<JSONObject> filtered = new ArrayList<JSONObject>();
        final BaseAdapter adapter = new BaseAdapter() {
            @Override
            public int getCount() {
                return filtered.size();
            }

            @Override
            public Object getItem(int position) {
                return filtered.get(position);
            }

            @Override
            public long getItemId(int position) {
                return position;
            }

            @Override
            public View getView(int position, View convertView, ViewGroup parent) {
                JSONObject p = filtered.get(position);
                LinearLayout row = new LinearLayout(FaceEditorPanel.this.activity);
                row.setOrientation(LinearLayout.VERTICAL);
                row.setPadding(dp(FaceEditorPanel.this.activity, 10), dp(FaceEditorPanel.this.activity, 8),
                    dp(FaceEditorPanel.this.activity, 10), dp(FaceEditorPanel.this.activity, 8));
                row.setBackgroundColor(position % 2 == 0 ? CARD_BG : CARD_ALT);
                row.addView(makeText(FaceEditorPanel.this.activity, p.optString("name", "Player"), 14, INK, true));
                String sub = "CID " + p.optString("cid_str", String.valueOf(p.optLong("cid", 0L)))
                    + " · Skin " + p.optInt("skin_color", 0) + " · Boots " + p.optInt("boot_id", 0);
                row.addView(makeText(FaceEditorPanel.this.activity, sub, 11.5f, MUTED, false));
                return row;
            }
        };

        ListView lv = new ListView(this.activity);
        lv.setAdapter(adapter);
        box.addView(lv, new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, dp(this.activity, 340)
        ));

        final Runnable refilter = new Runnable() {
            @Override
            public void run() {
                filtered.clear();
                String q = qInput.getText().toString().trim().toLowerCase(Locale.ROOT);
                for (int i = 0; i < FaceEditorPanel.this.ownedPlayers.size(); i++) {
                    JSONObject p = FaceEditorPanel.this.ownedPlayers.get(i);
                    if (!p.optBoolean("has_appearance_record", true)) continue;
                    String hay = (p.optString("name", "") + " " + p.optString("cid_str", "")).toLowerCase(Locale.ROOT);
                    if (q.isEmpty() || matchesAllTokens(hay, q)) {
                        filtered.add(p);
                    }
                }
                adapter.notifyDataSetChanged();
            }
        };
        refilter.run();

        qInput.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                refilter.run();
            }

            @Override
            public void afterTextChanged(Editable s) {
            }
        });

        final AlertDialog dlg = new AlertDialog.Builder(this.activity, android.R.style.Theme_Material_Dialog_Alert)
            .setTitle("Select Appearance Donor Player")
            .setView(box)
            .setNegativeButton("Cancel", null)
            .create();

        lv.setOnItemClickListener(new AdapterView.OnItemClickListener() {
            @Override
            public void onItemClick(AdapterView<?> parent, View view, int position, long id) {
                if (position < 0 || position >= filtered.size()) return;
                JSONObject p = filtered.get(position);
                String cidStr = p.optString("cid_str", String.valueOf(p.optLong("cid", 0L)));
                if (FaceEditorPanel.this.donorCidInput != null) {
                    FaceEditorPanel.this.donorCidInput.setText(cidStr);
                }
                dlg.dismiss();
            }
        });

        dlg.show();
        styleAlertDialog(dlg);
    }

    // =========================================================================
    // UI Builders & Utilities
    // =========================================================================

    private Spinner addLabeledSpinner(LinearLayout parent, String label, String[] options, int selectedIdx) {
        TextView tv = makeText(this.activity, label, 12, INK, false);
        tv.setPadding(0, dp(this.activity, 6), 0, dp(this.activity, 2));
        parent.addView(tv);
        Spinner sp = makeStyledSpinner(this.activity, options);
        if (selectedIdx >= 0 && selectedIdx < options.length) {
            sp.setSelection(selectedIdx);
        }
        parent.addView(sp);
        return sp;
    }

    private static Spinner makeStyledSpinner(final Activity activity, String[] items) {
        Spinner sp = new Spinner(activity);
        ArrayAdapter<String> adapter = new ArrayAdapter<String>(activity, android.R.layout.simple_spinner_dropdown_item, items) {
            private View styleView(View v) {
                if (v instanceof TextView) {
                    TextView tv = (TextView) v;
                    tv.setTextColor(INK);
                    tv.setTextSize(13.0f);
                    tv.setBackgroundColor(CARD_BG);
                    tv.setPadding(dp(activity, 10), dp(activity, 8), dp(activity, 10), dp(activity, 8));
                }
                return v;
            }

            @Override
            public View getView(int position, View convertView, ViewGroup parent) {
                return styleView(super.getView(position, convertView, parent));
            }

            @Override
            public View getDropDownView(int position, View convertView, ViewGroup parent) {
                return styleView(super.getDropDownView(position, convertView, parent));
            }
        };
        sp.setAdapter(adapter);
        return sp;
    }

    private static LinearLayout makeCard(Activity activity, String title) {
        LinearLayout card = new LinearLayout(activity);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(activity, 12), dp(activity, 10), dp(activity, 12), dp(activity, 12));
        card.setBackground(roundedBox(activity, CARD_BG, 10, 1, BORDER_HAIRLINE));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        lp.bottomMargin = dp(activity, 10);
        card.setLayoutParams(lp);
        TextView hdr = makeText(activity, title, 14, GOLD, true);
        hdr.setPadding(0, 0, 0, dp(activity, 4));
        card.addView(hdr);
        return card;
    }

    private static TextView makeText(Activity activity, String txt, float sp, int color, boolean bold) {
        TextView tv = new TextView(activity);
        tv.setText(txt == null ? "" : txt);
        tv.setTextSize(sp);
        tv.setTextColor(color);
        if (bold) {
            tv.setTypeface(null, Typeface.BOLD);
        }
        return tv;
    }

    private static TextView makeBadge(Activity activity, String txt, int bgColor, int fgColor) {
        TextView tv = new TextView(activity);
        tv.setTextSize(10.5f);
        tv.setTypeface(null, Typeface.BOLD);
        tv.setPadding(dp(activity, 8), dp(activity, 3), dp(activity, 8), dp(activity, 3));
        styleBadge(tv, txt, bgColor, fgColor);
        return tv;
    }

    private static void styleBadge(TextView tv, String txt, int bgColor, int fgColor) {
        tv.setText(txt);
        tv.setTextColor(fgColor);
        GradientDrawable d = new GradientDrawable();
        d.setColor(bgColor);
        d.setCornerRadius(14.0f);
        d.setStroke(1, fgColor);
        tv.setBackground(d);
    }

    private static Button makeBtn(Activity activity, String text, int bgColor) {
        Button b = new Button(activity);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(0xFFFFFFFF);
        b.setTextSize(12.5f);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        b.setPadding(dp(activity, 8), dp(activity, 4), dp(activity, 8), dp(activity, 4));
        b.setBackgroundTintList(ColorStateList.valueOf(bgColor));
        return b;
    }

    private static EditText makeEditText(Activity activity, String hint, String initial) {
        EditText et = new EditText(activity);
        et.setHint(hint);
        et.setSingleLine(true);
        et.setText(initial == null ? "" : initial);
        et.setTextSize(13.5f);
        et.setTextColor(INK);
        et.setHintTextColor(MUTED);
        et.setBackgroundTintList(ColorStateList.valueOf(GOLD));
        return et;
    }

    private static GradientDrawable roundedBox(Activity activity, int fillColor, int radiusDp, int strokeDp, int strokeColor) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(fillColor);
        gd.setCornerRadius(dp(activity, radiusDp));
        if (strokeDp > 0 && strokeColor != 0) {
            gd.setStroke(dp(activity, strokeDp), strokeColor);
        }
        return gd;
    }

    private static int dp(Activity activity, int v) {
        return (int) (v * activity.getResources().getDisplayMetrics().density);
    }

    private static int clampInt(int v, int lo, int hi) {
        return Math.max(lo, Math.min(hi, v));
    }

    private static long parseLongSafe(String s, long def) {
        if (s == null || s.isEmpty()) return def;
        try {
            return Long.parseLong(s.trim());
        } catch (Exception e) {
            return def;
        }
    }

    private static int parseIntOrHex(String s, int def) {
        if (s == null || s.isEmpty()) return def;
        String t = s.trim();
        try {
            if (t.startsWith("0x") || t.startsWith("0X")) {
                return Integer.parseInt(t.substring(2), 16);
            }
            return Integer.parseInt(t, 10);
        } catch (Exception e) {
            return def;
        }
    }

    private static boolean isValidFaceKey(String key) {
        if (key == null || key.isEmpty() || key.length() > 22) {
            return false;
        }
        for (int i = 0; i < key.length(); i++) {
            char c = key.charAt(i);
            boolean ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_';
            if (!ok) return false;
        }
        return true;
    }

    private static Bitmap decodeBase64Bitmap(String b64) {
        if (b64 == null || b64.isEmpty()) return null;
        try {
            int comma = b64.indexOf(',');
            String clean = comma >= 0 ? b64.substring(comma + 1) : b64;
            byte[] bytes = Base64.decode(clean, Base64.DEFAULT);
            return BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
        } catch (Exception e) {
            return null;
        }
    }

    private static Bitmap[] decodeBitmapPair(String b64) {
        Bitmap[] pair = new Bitmap[]{null, null};
        if (b64 == null || b64.isEmpty()) return pair;
        try {
            int comma = b64.indexOf(',');
            String clean = comma >= 0 ? b64.substring(comma + 1) : b64;
            byte[] bytes = Base64.decode(clean, Base64.DEFAULT);

            // pair[0]: UI ImageView bitmap (default inPremultiplied=true required by Android Canvas)
            BitmapFactory.Options uiOpts = new BitmapFactory.Options();
            uiOpts.inPreferredConfig = Bitmap.Config.ARGB_8888;
            Bitmap uiBmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, uiOpts);

            // pair[1]: OpenGL ES 2.0 texture bitmap (straight non-premultiplied RGB so hair alpha
            //          blending and GLSL applyTone() operate on exact straight RGB without rgb*a^2 darkening)
            BitmapFactory.Options glOpts = new BitmapFactory.Options();
            glOpts.inPreferredConfig = Bitmap.Config.ARGB_8888;
            glOpts.inPremultiplied = false;
            Bitmap glBmp = BitmapFactory.decodeByteArray(bytes, 0, bytes.length, glOpts);

            pair[0] = uiBmp;
            pair[1] = glBmp;
        } catch (Exception ignored) {
        }
        return pair;
    }

    private static void recycleBitmapQuiet(Bitmap bmp) {
        if (bmp != null && !bmp.isRecycled()) {
            try {
                bmp.recycle();
            } catch (Throwable ignored) {
            }
        }
    }

    private static String friendlyError(Exception e) {
        String m = e == null ? null : e.getMessage();
        if (m == null || m.trim().isEmpty()) {
            return "An error occurred while processing the request.";
        }
        return m.length() > 360 ? m.substring(0, 360) + "..." : m;
    }

    private void toast(String msg) {
        Toast.makeText(this.activity, msg, Toast.LENGTH_LONG).show();
    }

    private void showErrorDialog(String title, String message) {
        AlertDialog d = new AlertDialog.Builder(this.activity, android.R.style.Theme_Material_Dialog_Alert)
            .setTitle(title)
            .setMessage(message)
            .setPositiveButton("Close", null)
            .create();
        d.show();
        styleAlertDialog(d);
    }

    private void showInfoDialog(String title, String message) {
        AlertDialog d = new AlertDialog.Builder(this.activity, android.R.style.Theme_Material_Dialog_Alert)
            .setTitle(title)
            .setMessage(message)
            .setPositiveButton("OK", null)
            .create();
        d.show();
        styleAlertDialog(d);
    }

    private void confirmDialog(String title, String message, final Runnable onConfirm) {
        AlertDialog d = new AlertDialog.Builder(this.activity, android.R.style.Theme_Material_Dialog_Alert)
            .setTitle(title)
            .setMessage(message)
            .setNegativeButton("Cancel", null)
            .setPositiveButton("Continue", new DialogInterface.OnClickListener() {
                @Override
                public void onClick(DialogInterface dialogInterface, int which) {
                    onConfirm.run();
                }
            })
            .create();
        d.show();
        styleAlertDialog(d);
    }

    private void styleAlertDialog(AlertDialog d) {
        Window w = d.getWindow();
        if (w != null) {
            w.setBackgroundDrawable(roundedBox(this.activity, SURFACE, 12, 1, GOLD));
        }
        int titleId = this.activity.getResources().getIdentifier("alertTitle", "id", "android");
        if (titleId != 0) {
            View tv = d.findViewById(titleId);
            if (tv instanceof TextView) {
                TextView titleView = (TextView) tv;
                titleView.setTextColor(INK);
                titleView.setTypeface(Typeface.DEFAULT_BOLD);
            }
        }
        TextView msgTv = (TextView) d.findViewById(android.R.id.message);
        if (msgTv != null) {
            msgTv.setTextColor(INK);
        }
        int[] btnIds = new int[]{DialogInterface.BUTTON_POSITIVE, DialogInterface.BUTTON_NEGATIVE, DialogInterface.BUTTON_NEUTRAL};
        for (int i = 0; i < btnIds.length; i++) {
            Button b = d.getButton(btnIds[i]);
            if (b != null) {
                b.setTextColor(btnIds[i] == DialogInterface.BUTTON_POSITIVE ? GOLD : ACCENT);
            }
        }
    }
}
