package org.efootballrevival.runtimeprobe;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.app.ProgressDialog;
import android.content.DialogInterface;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.RadialGradient;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.graphics.drawable.ClipDrawable;
import android.graphics.drawable.ColorDrawable;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.LayerDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.os.Build;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.util.Base64;
import android.util.DisplayMetrics;
import android.util.LruCache;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.BaseAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.HorizontalScrollView;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ListView;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.Spinner;
import android.widget.TextView;
import android.widget.Toast;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.lang.ref.WeakReference;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.Locale;
import java.util.Map;
import java.util.TreeSet;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.ThreadFactory;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

public final class PlayerEditorPanel {
    // Canonical UCL / EA FC 25 Broadcast palette (matches BootScreenUi)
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
    private static final int ACCENT_GOLD_DARK = 0xFF1D4ED8;
    private static final int ACCENT_GOLD_INK = 0xFFFFFFFF;
    private static final int ACCENT_GOLD_TINT = 0xFF09223B;
    private static final int INK_PRIMARY = 0xFFEEF5FF;
    private static final int INK_SECONDARY = 0xFF94B4DA;
    private static final int INK_TERTIARY = 0xFF58759A;
    private static final int INK_SOFT = 0xFFCCE0F5;
    private static final int STATE_READY = 0xFF22C55E;
    private static final int STATE_READY_TEXT = 0xFF4ADE80;
    private static final int STATE_READY_BG = 0xFF0B2524;
    private static final int STATE_READY_BORDER = 0xFF174E45;
    private static final int STATE_ERROR_TEXT = 0xFFFCA5A5;
    private static final int PITCH_BG = 0xFF07191A;
    private static final int PITCH_BORDER = 0xFF144242;
    private static final int RIPPLE_DARK = 0x24FFFFFF;
    private static final int RIPPLE_GOLD = 0x33FFFFFF;

    private static final LruCache<String, Bitmap> images = new LruCache<String, Bitmap>(8388608) {
        @Override
        protected int sizeOf(String key, Bitmap bitmap) {
            return bitmap.getByteCount();
        }
    };

    private static final ThreadPoolExecutor portraitQueue = new ThreadPoolExecutor(
        1, 1, 10L, TimeUnit.SECONDS,
        new ArrayBlockingQueue<Runnable>(64),
        new ThreadFactory() {
            @Override
            public Thread newThread(Runnable runnable) {
                Thread thread = new Thread(runnable, "editor-portraits");
                thread.setDaemon(true);
                return thread;
            }
        },
        new ThreadPoolExecutor.DiscardPolicy()
    );

    interface Result {
        void accept(JSONObject response) throws Exception;
    }

    static final class Selection {
        String query = "";
        int scope = 0;
        int order = 0;
    }

    private PlayerEditorPanel() {
    }

    // =========================================================================
    // Public Entry Points & Shared Component Factories (used by BannerEditor / SkillEditor / GatewayBootActivity)
    // =========================================================================

    public static void show(Activity activity) {
        if (activity == null || activity.isFinishing() || activity.isDestroyed()) {
            return;
        }
        show(activity, new Selection());
    }

    /**
     * Public shared button factory — also invoked directly by SkillEditor.smali.
     */
    public static Button action(Activity activity, String text) {
        Button b = new Button(activity);
        b.setText(UiStrings.t(text));
        b.setAllCaps(false);
        b.setTextColor(INK_PRIMARY);
        b.setTextSize(12.5f);
        b.setTypeface(makeTypeface(600));
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(activity, 10), dp(activity, 6), dp(activity, 10), dp(activity, 6));
        b.setBackground(makeRippleSurface(activity, SURFACE_ELEVATED, BORDER_HAIRLINE, 9));
        return b;
    }

    /**
     * Public shared spinner factory — also invoked directly by BannerEditor.smali and SkillEditor.smali.
     */
    public static Spinner spinner(final Activity activity, String[] labels) {
        Spinner spinner = new Spinner(activity);
        String[] localized = UiStrings.labels(labels);
        ArrayAdapter<String> adapter = new ArrayAdapter<String>(
            activity,
            android.R.layout.simple_spinner_dropdown_item,
            localized
        ) {
            @Override
            public View getView(int position, View convertView, ViewGroup parent) {
                TextView tv = (TextView) super.getView(position, convertView, parent);
                tv.setTextColor(INK_PRIMARY);
                tv.setTextSize(13.0f);
                tv.setTypeface(makeTypeface(500));
                tv.setSingleLine(true);
                tv.setEllipsize(TextUtils.TruncateAt.END);
                tv.setBackgroundColor(0);
                tv.setPadding(dp(activity, 10), dp(activity, 8), dp(activity, 26), dp(activity, 8));
                return tv;
            }

            @Override
            public View getDropDownView(int position, View convertView, ViewGroup parent) {
                TextView tv = (TextView) super.getDropDownView(position, convertView, parent);
                tv.setTextColor(INK_PRIMARY);
                tv.setTextSize(13.5f);
                tv.setTypeface(makeTypeface(500));
                tv.setBackgroundColor(position % 2 == 0 ? SURFACE_PRIMARY : SURFACE_INSET);
                tv.setPadding(dp(activity, 14), dp(activity, 11), dp(activity, 14), dp(activity, 11));
                return tv;
            }
        };
        spinner.setAdapter(adapter);
        spinner.setBackground(new ObsidianSpinnerDrawable(activity.getResources().getDisplayMetrics().density));
        spinner.setPopupBackgroundDrawable(roundedRect(SURFACE_PRIMARY, BORDER_HAIRLINE, dp(activity, 10), dp(activity, 1)));
        spinner.setMinimumHeight(dp(activity, 40));
        return spinner;
    }

    // =========================================================================
    // Styling & Layout Helpers
    // =========================================================================

    private static String loc(String en, String zh) {
        return UiStrings.isEnglish() ? en : zh;
    }

    private static int dp(Activity activity, int value) {
        return Math.round(value * activity.getResources().getDisplayMetrics().density);
    }

    private static boolean isLandscape(Activity activity) {
        DisplayMetrics dm = activity.getResources().getDisplayMetrics();
        return dm.widthPixels > dm.heightPixels;
    }

    private static Typeface makeTypeface(int weight) {
        if (Build.VERSION.SDK_INT >= 28) {
            return Typeface.create(Typeface.SANS_SERIF, weight, false);
        }
        return weight >= 600 ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT;
    }

    private static GradientDrawable roundedRect(int fill, int stroke, int radiusPx, int strokePx) {
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(fill);
        gd.setCornerRadius(radiusPx);
        if (stroke != 0 && strokePx > 0) {
            gd.setStroke(strokePx, stroke);
        }
        return gd;
    }

    private static Drawable makeRippleSurface(Activity activity, int fill, int border, int radiusDp) {
        int r = dp(activity, radiusDp);
        int st = Math.max(1, dp(activity, 1));
        StateListDrawable sld = new StateListDrawable();
        sld.addState(new int[]{-android.R.attr.state_enabled}, roundedRect(SURFACE_INSET, BORDER_SUBTLE, r, st));
        sld.addState(new int[]{android.R.attr.state_pressed}, roundedRect(SURFACE_PRESSED, border, r, st));
        sld.addState(new int[0], roundedRect(fill, border, r, st));
        return new RippleDrawable(ColorStateList.valueOf(RIPPLE_DARK), sld, roundedRect(0xFFFFFFFF, 0, r, 0));
    }

    private static Drawable makeGoldCtaDrawable(Activity activity, int radiusDp) {
        int r = dp(activity, radiusDp);
        int st = Math.max(1, dp(activity, 1));
        GradientDrawable enabled = new GradientDrawable(
            GradientDrawable.Orientation.LEFT_RIGHT,
            new int[]{ACCENT_GOLD_DARK, 0xFF2563EB, 0xFF00B8F4}
        );
        enabled.setCornerRadius(r);
        enabled.setStroke(st, 0xFF7DD3FC);

        GradientDrawable pressed = new GradientDrawable(
            GradientDrawable.Orientation.LEFT_RIGHT,
            new int[]{0xFF173EA8, 0xFF0096C7}
        );
        pressed.setCornerRadius(r);
        pressed.setStroke(st, ACCENT_GOLD);

        GradientDrawable disabled = roundedRect(SURFACE_ELEVATED, BORDER_HAIRLINE, r, st);

        StateListDrawable sld = new StateListDrawable();
        sld.addState(new int[]{-android.R.attr.state_enabled}, disabled);
        sld.addState(new int[]{android.R.attr.state_pressed}, pressed);
        sld.addState(new int[0], enabled);
        return new RippleDrawable(ColorStateList.valueOf(RIPPLE_GOLD), sld, roundedRect(0xFFFFFFFF, 0, r, 0));
    }

    private static Button makeGoldButton(Activity activity, String label) {
        Button b = new Button(activity);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(13.0f);
        b.setTypeface(makeTypeface(700));
        b.setTextColor(new ColorStateList(
            new int[][]{new int[]{android.R.attr.state_enabled}, new int[0]},
            new int[]{ACCENT_GOLD_INK, INK_SECONDARY}
        ));
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(activity, 14), dp(activity, 6), dp(activity, 14), dp(activity, 6));
        b.setBackground(makeGoldCtaDrawable(activity, 9));
        return b;
    }

    private static Button makeChipAction(Activity activity, String label, boolean goldAccent) {
        Button b = new Button(activity);
        b.setText(label);
        b.setAllCaps(false);
        b.setTextSize(11.8f);
        b.setTypeface(makeTypeface(600));
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setMinHeight(0);
        b.setMinimumHeight(0);
        b.setSingleLine(true);
        b.setGravity(Gravity.CENTER);
        b.setPadding(dp(activity, 11), dp(activity, 6), dp(activity, 11), dp(activity, 6));
        if (goldAccent) {
            b.setTextColor(ACCENT_GOLD_INK);
            b.setBackground(makeGoldCtaDrawable(activity, 8));
        } else {
            b.setTextColor(INK_PRIMARY);
            b.setBackground(makeRippleSurface(activity, SURFACE_ELEVATED, BORDER_HAIRLINE, 8));
        }
        return b;
    }

    private static TextView makeText(Activity activity, String text, float sizeSp, int color, int weight) {
        TextView tv = new TextView(activity);
        tv.setText(text);
        tv.setTextSize(sizeSp);
        tv.setTextColor(color);
        tv.setTypeface(makeTypeface(weight));
        return tv;
    }

    private static TextView makePill(Activity activity, String text, int fill, int border, int inkColor, float sizeSp) {
        TextView tv = new TextView(activity);
        tv.setText(text);
        tv.setTextSize(sizeSp);
        tv.setTextColor(inkColor);
        tv.setTypeface(makeTypeface(700));
        tv.setFontFeatureSettings("tnum");
        tv.setSingleLine(true);
        tv.setGravity(Gravity.CENTER);
        tv.setPadding(dp(activity, 7), dp(activity, 2), dp(activity, 7), dp(activity, 2));
        tv.setBackground(roundedRect(fill, border, dp(activity, 5), Math.max(1, dp(activity, 1))));
        return tv;
    }

    private static LinearLayout makeCard(Activity activity, boolean goldBorder) {
        LinearLayout card = new LinearLayout(activity);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(activity, 14), dp(activity, 12), dp(activity, 14), dp(activity, 12));
        card.setBackground(roundedRect(
            SURFACE_PRIMARY,
            goldBorder ? BORDER_GOLD_SUBTLE : BORDER_HAIRLINE,
            dp(activity, 12),
            Math.max(1, dp(activity, 1))
        ));
        return card;
    }

    private static View makeSectionHeader(Activity activity, String title) {
        LinearLayout row = new LinearLayout(activity);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);

        View dash = new View(activity);
        dash.setBackground(roundedRect(ACCENT_GOLD, 0, dp(activity, 1), 0));
        LinearLayout.LayoutParams dlp = new LinearLayout.LayoutParams(dp(activity, 10), dp(activity, 2));
        dlp.rightMargin = dp(activity, 7);
        row.addView(dash, dlp);

        TextView tv = makeText(activity, title, 10.8f, ACCENT_GOLD_LIGHT, 700);
        tv.setLetterSpacing(0.08f);
        tv.setSingleLine(true);
        row.addView(tv);
        return row;
    }

    private static LinearLayout.LayoutParams marginLp(int w, int h, int l, int t, int r, int b) {
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(w, h);
        lp.setMargins(l, t, r, b);
        return lp;
    }

    private static EditText makeSearchInput(Activity activity, String hint, String initialText) {
        EditText et = new EditText(activity);
        et.setHint(hint);
        et.setSingleLine(true);
        et.setTextSize(13.5f);
        et.setTextColor(INK_PRIMARY);
        et.setHintTextColor(INK_TERTIARY);
        et.setTypeface(makeTypeface(400));
        et.setBackground(null);
        et.setPadding(dp(activity, 10), dp(activity, 8), dp(activity, 6), dp(activity, 8));
        if (initialText != null && !initialText.isEmpty()) {
            et.setText(initialText);
        }
        return et;
    }

    private static LinearLayout buildSearchBar(Activity activity, EditText editText) {
        LinearLayout box = new LinearLayout(activity);
        box.setOrientation(LinearLayout.HORIZONTAL);
        box.setGravity(Gravity.CENTER_VERTICAL);
        box.setBackground(roundedRect(SURFACE_INSET, BORDER_HAIRLINE, dp(activity, 10), Math.max(1, dp(activity, 1))));
        box.setPadding(dp(activity, 4), 0, dp(activity, 6), 0);

        box.addView(editText, new LinearLayout.LayoutParams(0, dp(activity, 42), 1.0f));

        final TextView clearBtn = makeText(activity, "\u00d7", 17.0f, INK_SECONDARY, 600);
        clearBtn.setGravity(Gravity.CENTER);
        clearBtn.setPadding(dp(activity, 8), dp(activity, 4), dp(activity, 8), dp(activity, 4));
        clearBtn.setVisibility(editText.getText().length() > 0 ? View.VISIBLE : View.GONE);
        clearBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                editText.setText("");
            }
        });
        editText.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                clearBtn.setVisibility(s != null && s.length() > 0 ? View.VISIBLE : View.GONE);
            }

            @Override
            public void afterTextChanged(Editable s) {
            }
        });
        box.addView(clearBtn, new LinearLayout.LayoutParams(dp(activity, 32), dp(activity, 32)));
        return box;
    }

    private static Dialog createStudioDialog(Activity activity, final View rootView, final Runnable onBackPress) {
        final Dialog dialog = new Dialog(activity, android.R.style.Theme_Material_NoActionBar);
        dialog.setContentView(rootView);
        dialog.setCancelable(false);
        dialog.setOnKeyListener(new DialogInterface.OnKeyListener() {
            @Override
            public boolean onKey(DialogInterface d, int keyCode, KeyEvent event) {
                if (keyCode == KeyEvent.KEYCODE_BACK && event.getAction() == KeyEvent.ACTION_UP) {
                    if (onBackPress != null) {
                        onBackPress.run();
                    } else {
                        safeDismiss(dialog);
                    }
                    return true;
                }
                return false;
            }
        });

        applyWindowInsets(rootView);
        dialog.show();

        Window w = dialog.getWindow();
        if (w != null) {
            w.setLayout(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT);
            w.setBackgroundDrawable(new ColorDrawable(BG_CANVAS));
            w.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_STATE_HIDDEN | WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
            try {
                w.setStatusBarColor(BG_CANVAS);
                w.setNavigationBarColor(BG_CANVAS);
            } catch (Throwable ignored) {
            }
            if (Build.VERSION.SDK_INT >= 30) {
                try {
                    WindowInsetsController ctrl = w.getInsetsController();
                    if (ctrl != null) {
                        int mask = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS
                            | WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS;
                        ctrl.setSystemBarsAppearance(0, mask);
                    }
                } catch (Throwable ignored) {
                }
            }
        }
        rootView.requestApplyInsets();
        return dialog;
    }

    private static void applyWindowInsets(final View root) {
        if (Build.VERSION.SDK_INT >= 30) {
            root.setOnApplyWindowInsetsListener(new View.OnApplyWindowInsetsListener() {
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
    }

    private static void safeDismiss(Dialog dialog) {
        if (dialog != null) {
            try {
                if (dialog.isShowing()) {
                    dialog.dismiss();
                }
            } catch (Exception ignored) {
            }
        }
    }

    private static AlertDialog.Builder modalBuilder(Activity activity, String title) {
        TextView tv = makeText(activity, title, 17.0f, INK_PRIMARY, 700);
        tv.setPadding(dp(activity, 20), dp(activity, 18), dp(activity, 20), dp(activity, 10));
        tv.setBackgroundColor(SURFACE_PRIMARY);
        return new AlertDialog.Builder(activity, android.R.style.Theme_Material_Dialog_Alert).setCustomTitle(tv);
    }

    private static void showModal(Activity activity, AlertDialog dialog) {
        dialog.show();
        BootScreenUi.styleDialog(activity, dialog);
        Window w = dialog.getWindow();
        if (w != null) {
            int maxW = Math.min(dp(activity, 520), activity.getResources().getDisplayMetrics().widthPixels - dp(activity, 28));
            w.setLayout(maxW, ViewGroup.LayoutParams.WRAP_CONTENT);
        }
    }

    // =========================================================================
    // Portrait Loader & Metadata Formatters
    // =========================================================================

    private static FrameLayout portraitFrame(final Activity activity, final JSONObject player, int sizeDp, boolean goldFrame) {
        FrameLayout frame = new FrameLayout(activity);
        frame.setBackground(roundedRect(
            SURFACE_INSET,
            goldFrame ? BORDER_GOLD_SUBTLE : BORDER_HAIRLINE,
            dp(activity, 9),
            Math.max(1, dp(activity, 1))
        ));
        int pad = dp(activity, 2);
        frame.setPadding(pad, pad, pad, pad);

        ImageView iv = portrait(activity, player, sizeDp);
        frame.addView(iv, new FrameLayout.LayoutParams(dp(activity, sizeDp), dp(activity, sizeDp), Gravity.CENTER));
        return frame;
    }

    private static ImageView portrait(final Activity activity, final JSONObject player, int sizeDp) {
        ImageView imageView = new ImageView(activity);
        imageView.setScaleType(ImageView.ScaleType.FIT_CENTER);
        imageView.setLayoutParams(new LinearLayout.LayoutParams(dp(activity, sizeDp), dp(activity, sizeDp)));
        final String id = player.optString("id");
        final String cacheKey = id + "/" + player.optString("portrait_revision");
        imageView.setTag(cacheKey);

        Bitmap cached = images.get(cacheKey);
        if (cached != null) {
            imageView.setImageBitmap(cached);
            imageView.setContentDescription(player.optString("name"));
        } else {
            imageView.setImageResource(android.R.drawable.ic_menu_myplaces);
            imageView.setAlpha(0.55f);
            if (id.matches("[0-9]{1,18}")) {
                final WeakReference<ImageView> ref = new WeakReference<ImageView>(imageView);
                portraitQueue.execute(new Runnable() {
                    @Override
                    public void run() {
                        loadPortraitAsync(activity, ref, cacheKey, player, id);
                    }
                });
            }
        }
        return imageView;
    }

    private static void loadPortraitAsync(
        final Activity activity,
        final WeakReference<ImageView> ref,
        final String cacheKey,
        final JSONObject player,
        String id
    ) {
        if (activity.isFinishing() || activity.isDestroyed() || ref.get() == null) {
            return;
        }
        Bitmap decoded = images.get(cacheKey);
        if (decoded == null) {
            try {
                if (!player.has("portrait_revision")) {
                    String pKey = player.optString("portrait");
                    if (pKey.matches("[0-9]{1,18}")) {
                        InputStream is = activity.getAssets().open("player-editor/" + pKey + ".png");
                        try {
                            decoded = BitmapFactory.decodeStream(is);
                        } finally {
                            is.close();
                        }
                    }
                } else {
                    String raw = EmbeddedGateway.manage(
                        activity,
                        "editor_portrait",
                        new JSONObject().put("id", id).toString()
                    );
                    JSONObject resp = new JSONObject(raw);
                    if (resp.optBoolean("found")) {
                        byte[] bytes = Base64.decode(resp.getString("png"), Base64.DEFAULT);
                        decoded = BitmapFactory.decodeByteArray(bytes, 0, bytes.length);
                    }
                }
                if (decoded != null) {
                    images.put(cacheKey, decoded);
                }
            } catch (Exception ignored) {
            }
        }
        final Bitmap resultBmp = decoded;
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                ImageView iv = ref.get();
                if (iv == null || activity.isFinishing() || activity.isDestroyed() || !cacheKey.equals(iv.getTag())) {
                    return;
                }
                if (resultBmp != null) {
                    iv.setAlpha(1.0f);
                    iv.setImageBitmap(resultBmp);
                    iv.setContentDescription(player.optString("name"));
                }
            }
        });
    }

    private static String plans(JSONObject player) {
        boolean en = UiStrings.isEnglish();
        JSONArray arr = player.optJSONArray("plans");
        StringBuilder sb = new StringBuilder();
        if (arr != null) {
            for (int i = 0; i < arr.length(); i++) {
                JSONObject item = arr.optJSONObject(i);
                if (item == null) {
                    continue;
                }
                if (sb.length() > 0) {
                    sb.append(" \u00b7 ");
                }
                sb.append(UiStrings.t(item.optString("name")));
                if (item.optBoolean("current")) {
                    sb.append(en ? " (Active)" : "\uff08\u5f53\u524d\uff09");
                }
            }
        }
        if (sb.length() == 0) {
            if (player.optBoolean("warehouse")) {
                sb.append(en ? "Reserve" : "\u50a8\u5907\u7403\u5458");
            } else {
                sb.append(en ? "Not in Game Plan" : "\u672a\u7f16\u5165\u6bd4\u8d5b\u8ba1\u5212");
            }
        }
        return sb.toString();
    }

    private static String positionLabel(JSONObject schema, int positionIndex) {
        if (schema == null || positionIndex < 0) {
            return "--";
        }
        JSONArray arr = schema.optJSONArray("positions");
        if (arr == null || positionIndex >= arr.length()) {
            return "--";
        }
        String raw = arr.optString(positionIndex, "--");
        return raw.isEmpty() ? "--" : UiStrings.t(raw);
    }

    private static final String CUSTOM_SKILLS_PREFS = "hayo-custom-skills";
    private static final String CUSTOM_SKILLS_KEY_SHOT_MULT = "shot_power_mult";
    private static final String CUSTOM_SKILLS_KEY_BLITZ_MODE = "blitz_mode";

    private static final int[] CUSTOM_HYBRID_IDS = new int[]{51, 14, 43, 68, 52};
    private static final String[] CUSTOM_HYBRID_NAMES_EN = new String[]{
        "Omega Finisher",
        "Phantom Dribbler",
        "Maestro Playmaker",
        "Titan Wall",
        "Iron Keeper"
    };
    private static final String[] CUSTOM_HYBRID_NAMES_ZH = new String[]{
        "\u7ec8\u6781\u7ec8\u7ed3\u8005 (Omega Finisher)",
        "\u5e7b\u5f71\u76d8\u5e26\u624b (Phantom Dribbler)",
        "\u5927\u5e08\u7ec4\u7ec7\u8005 (Maestro Playmaker)",
        "\u6cf0\u5766\u94c1\u58c1 (Titan Wall)",
        "\u94a2\u94c1\u95e8\u795e (Iron Keeper)"
    };
    private static final String[] CUSTOM_HYBRID_META = new String[]{
        "ID 51 \u00b7 Param 138",
        "ID 14 \u00b7 Param 140",
        "ID 43 \u00b7 Param 141",
        "ID 68 \u00b7 Param 142",
        "ID 52 \u00b7 Param 139"
    };
    private static final String[] CUSTOM_HYBRID_DESCS_EN = new String[]{
        "Blitz Curler \u00b7 Phenomenal Finishing \u00b7 Low Screamer \u00b7 Willpower \u00b7 Snap Strike \u00b7 Long-range Curler \u00b7 Long-range Shooting \u00b7 First-time Shot",
        "Momentum Dribbling \u00b7 Acceleration Burst \u00b7 Magnetic Feet \u00b7 Attacking Surge \u00b7 Tap Trick \u00b7 Double Touch \u00b7 Sole Control",
        "Visionary Pass \u00b7 Phenomenal Pass \u00b7 Game-changing Pass \u00b7 Edged Crossing \u00b7 Attack Trigger \u00b7 Through Passing \u00b7 One-touch Pass \u00b7 Pinpoint Crossing",
        "Fortress \u00b7 Aerial Fort \u00b7 Long-reach Tackle \u00b7 Power Tackle \u00b7 Shadow Hunt \u00b7 Interception \u00b7 Blocker \u00b7 Aerial Superiority",
        "GK Directing Defence \u00b7 GK Spirit Roar \u00b7 GK High Punt \u00b7 GK Low Punt \u00b7 GK Long Throw \u00b7 GK Penalty Saver"
    };
    private static final String[] BODY_MODEL_ORDER = new String[]{
        "arm_length", "shoulder_width", "neck_length", "chest_measurement",
        "neck_size", "shoulder_height", "leg_length", "thigh_size",
        "waist_size", "arm_size", "calf_size"
    };

    private static String customHybridSkillName(int id, boolean en) {
        for (int i = 0; i < CUSTOM_HYBRID_IDS.length; i++) {
            if (CUSTOM_HYBRID_IDS[i] == id) {
                return en ? CUSTOM_HYBRID_NAMES_EN[i] : CUSTOM_HYBRID_NAMES_ZH[i];
            }
        }
        return null;
    }

    static String diffValue(String field, Object value, JSONObject schema) {
        boolean en = UiStrings.isEnglish();
        if ("boosters".equals(field) && value instanceof JSONArray) {
            JSONArray arr = (JSONArray) value;
            JSONArray catalog = schema == null ? null : schema.optJSONArray("boosters");
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < arr.length(); i++) {
                int id = arr.optInt(i);
                String label;
                if (id == 0) {
                    label = en ? "Off" : "\u672a\u542f\u7528";
                } else if (id == 136) {
                    label = en ? "Empty Slot" : "\u5f85\u5236\u4f5c\uff08\u7a7a\u69fd\uff09";
                } else {
                    label = en ? ("ID " + id) : ("\u4fdd\u7559\u539f\u589e\u80fd \u00b7 \u7f16\u53f7 " + id);
                }
                if (catalog != null) {
                    for (int j = 0; j < catalog.length(); j++) {
                        JSONObject item = catalog.optJSONObject(j);
                        if (item != null && item.optInt("id") == id) {
                            label = UiStrings.t(item.optString("label"));
                            break;
                        }
                    }
                }
                if (i > 0) {
                    sb.append(" / ");
                }
                sb.append(en ? ("S" + (i + 1) + ": ") : ("\u69fd" + (i + 1) + "\uff1a")).append(label);
            }
            return sb.toString();
        }
        if ("play_style".equals(field) && value instanceof JSONArray) {
            JSONArray arr = (JSONArray) value;
            JSONObject styles = schema == null ? null : schema.optJSONObject("play_styles");
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < 2; i++) {
                int id = arr.optInt(i);
                String label = en ? ("Original Style \u00b7 ID " + id) : ("\u4fdd\u7559\u539f\u98ce\u683c \u00b7 ID " + id);
                JSONArray list = styles == null ? null : styles.optJSONArray(i == 0 ? "attack" : "defense");
                if (list != null) {
                    for (int j = 0; j < list.length(); j++) {
                        JSONObject item = list.optJSONObject(j);
                        if (item != null && item.optInt("id") == id) {
                            label = UiStrings.t(item.optString("label"));
                            break;
                        }
                    }
                }
                if (i > 0) {
                    sb.append(" / ");
                }
                sb.append(i == 0 ? (en ? "Atk: " : "\u8fdb\u653b\uff1a") : (en ? "Def: " : "\u9632\u5b88\uff1a")).append(label);
            }
            return sb.toString();
        }
        if (("skills".equals(field) || "innate_skills".equals(field)) && value instanceof JSONArray) {
            JSONArray arr = (JSONArray) value;
            JSONArray catalog = schema == null ? null : schema.optJSONArray("skills");
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < arr.length(); i++) {
                int id = arr.optInt(i);
                String hybrid = customHybridSkillName(id, en);
                String label = hybrid != null ? hybrid : ("ID " + id);
                if (catalog != null) {
                    for (int j = 0; j < catalog.length(); j++) {
                        JSONObject item = catalog.optJSONObject(j);
                        if (item != null && item.optInt("id") == id) {
                            label = UiStrings.t(item.optString("label"));
                            break;
                        }
                    }
                }
                if (sb.length() > 0) {
                    sb.append(en ? ", " : "\u3001");
                }
                sb.append(label);
            }
            return sb.length() == 0 ? (en ? "None" : "\u65e0") : sb.toString();
        }
        if ("weak_foot_usage".equals(field) && value instanceof Number) {
            int wfu = ((Number) value).intValue();
            return wfu + " (" + EditorForm.weakFootUsageLabel(wfu, en) + ")";
        }
        if ("weak_foot_accuracy".equals(field) && value instanceof Number) {
            int wfa = ((Number) value).intValue();
            return wfa + " (" + EditorForm.weakFootAccuracyLabel(wfa, en) + ")";
        }
        if ("body_model".equals(field) && value instanceof JSONObject) {
            JSONObject bm = (JSONObject) value;
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < BODY_MODEL_ORDER.length; i++) {
                String k = BODY_MODEL_ORDER[i];
                if (bm.has(k)) {
                    if (sb.length() > 0) {
                        sb.append(", ");
                    }
                    sb.append(EditorForm.bodyModelFieldLabel(k, en)).append(" ").append(bm.optInt(k));
                }
            }
            Iterator<String> it = bm.keys();
            while (it.hasNext()) {
                String k = it.next();
                boolean seen = false;
                for (int i = 0; i < BODY_MODEL_ORDER.length; i++) {
                    if (BODY_MODEL_ORDER[i].equals(k)) {
                        seen = true;
                        break;
                    }
                }
                if (!seen) {
                    if (sb.length() > 0) {
                        sb.append(", ");
                    }
                    sb.append(EditorForm.bodyModelFieldLabel(k, en)).append(" ").append(bm.opt(k));
                }
            }
            return sb.length() == 0 ? (en ? "Unchanged" : "\u672a\u53d8\u5316") : sb.toString();
        }
        if (field != null && field.startsWith("body_model:") && value instanceof Number) {
            return ((Number) value).intValue() + " / 14";
        }
        if (field != null && field.startsWith("aptitude:") && value instanceof Number) {
            int level = ((Number) value).intValue();
            if (level >= 0 && level <= 2) {
                String[] names = en
                    ? new String[]{"None", "Partial", "Full"}
                    : new String[]{"\u4e0d\u719f\u7ec3", "\u90e8\u5206\u719f\u7ec3", "\u5b8c\u5168\u719f\u7ec3"};
                return names[level];
            }
            return String.valueOf(value);
        }
        if ("condition".equals(field) && value instanceof Number) {
            int cond = ((Number) value).intValue();
            if (cond >= 1 && cond <= 4) {
                return new String[]{"D", "C", "B", "A"}[cond - 1];
            }
            return en ? ("Raw " + cond) : ("\u539f\u72b6\u6001\u503c " + cond);
        }
        return UiStrings.t(String.valueOf(value));
    }

    private static String[] labels(JSONArray array) {
        if (array == null) {
            return new String[0];
        }
        String[] out = new String[array.length()];
        for (int i = 0; i < array.length(); i++) {
            out[i] = array.optString(i);
        }
        return out;
    }

    // =========================================================================
    // Backend RPC Wrapper
    // =========================================================================

    private static void call(Activity activity, String actionName, String payload, Result result) {
        call(activity, actionName, payload, result, null);
    }

    private static void call(
        final Activity activity,
        final String actionName,
        final String payload,
        final Result result,
        final Runnable onError
    ) {
        boolean en = UiStrings.isEnglish();
        String progressText;
        if ("editor_apply".equals(actionName)) {
            progressText = en ? "Backing up and saving\u2026" : "\u6b63\u5728\u5907\u4efd\u5e76\u4fdd\u5b58\u2026";
        } else if ("editor_preview".equals(actionName)) {
            progressText = en ? "Checking changes\u2026" : "\u6b63\u5728\u6838\u5bf9\u4fee\u6539\u2026";
        } else if ("editor_undo".equals(actionName)) {
            progressText = en ? "Restoring previous edit\u2026" : "\u6b63\u5728\u6062\u590d\u4e0a\u6b21\u7f16\u8f91\u2026";
        } else if ("editor_catalog".equals(actionName)) {
            progressText = en ? "Loading player database\u2026" : "\u6b63\u5728\u8bfb\u53d6\u5168\u6570\u636e\u5e93\u2026";
        } else if ("editor_add".equals(actionName)) {
            progressText = en ? "Adding card to My Team\u2026" : "\u6b63\u5728\u52a0\u5165\u4ed3\u5e93\u2026";
        } else {
            progressText = en ? "Reading local save\u2026" : "\u6b63\u5728\u8bfb\u53d6\u672c\u5730\u5b58\u6863\u2026";
        }

        final ProgressDialog progressDialog = new ProgressDialog(activity, android.R.style.Theme_Material_Dialog_Alert);
        progressDialog.setMessage(progressText);
        progressDialog.setCancelable(false);
        try {
            progressDialog.show();
        } catch (Exception ignored) {
        }

        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    final JSONObject json = new JSONObject(EmbeddedGateway.manage(activity, actionName, payload));
                    activity.runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            if (activity.isFinishing() || activity.isDestroyed()) {
                                return;
                            }
                            safeDismiss(progressDialog);
                            try {
                                result.accept(json);
                            } catch (Exception e) {
                                if (onError != null) {
                                    onError.run();
                                }
                                showError(activity, e);
                            }
                        }
                    });
                } catch (final Exception e) {
                    activity.runOnUiThread(new Runnable() {
                        @Override
                        public void run() {
                            if (activity.isFinishing() || activity.isDestroyed()) {
                                return;
                            }
                            safeDismiss(progressDialog);
                            if (onError != null) {
                                onError.run();
                            }
                            showError(activity, e);
                        }
                    });
                }
            }
        }, "player-editor").start();
    }

    private static void showError(Activity activity, Exception e) {
        String msg = e == null || e.getMessage() == null
            ? loc("Request could not be completed.", "\u8bf7\u6c42\u672a\u80fd\u5b8c\u6210\u3002")
            : UiStrings.t(e.getMessage());
        AlertDialog d = modalBuilder(activity, loc("Edit Not Completed", "\u7f16\u8f91\u672a\u5b8c\u6210"))
            .setMessage(msg)
            .setPositiveButton(loc("OK", "\u77e5\u9053\u4e86"), null)
            .create();
        showModal(activity, d);
    }

    // =========================================================================
    // Screen 1: My Players List
    // =========================================================================

    private static void show(final Activity activity, final Selection selection) {
        call(activity, "editor_list", "", new Result() {
            @Override
            public void accept(JSONObject response) throws Exception {
                renderPlayerList(activity, selection, response);
            }
        });
    }

    private static void renderPlayerList(final Activity activity, final Selection selection, JSONObject response) throws Exception {
        final boolean en = UiStrings.isEnglish();
        final boolean landscape = isLandscape(activity);
        final JSONArray players = response.getJSONArray("players");
        final JSONObject schema = response.getJSONObject("schema");

        final LinearLayout root = new LinearLayout(activity);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG_CANVAS);

        final Dialog[] dialogRef = new Dialog[1];

        // 1. Studio Top Bar
        LinearLayout topBar = new LinearLayout(activity);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);
        topBar.setBackgroundColor(SURFACE_PRIMARY);
        topBar.setPadding(dp(activity, 12), dp(activity, landscape ? 5 : 10), dp(activity, 12), dp(activity, landscape ? 5 : 10));

        int topBtnH = dp(activity, landscape ? 30 : 34);
        Button backBtn = makeChipAction(activity, en ? "\u2190 Back" : "\u2190 \u8fd4\u56de", false);
        if (landscape) {
            backBtn.setTextSize(11.2f);
            backBtn.setPadding(dp(activity, 9), dp(activity, 3), dp(activity, 9), dp(activity, 3));
        }
        backBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                safeDismiss(dialogRef[0]);
            }
        });
        topBar.addView(backBtn, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, topBtnH, 0, 0, dp(activity, 10), 0));

        TextView titleTv = makeText(activity, en ? "Player Editor" : "\u7403\u5458\u7f16\u8f91\u5668", landscape ? 14.5f : 16.0f, INK_PRIMARY, 700);
        titleTv.setSingleLine(true);
        titleTv.setEllipsize(TextUtils.TruncateAt.END);
        topBar.addView(titleTv, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, dp(activity, 6), 0));

        TextView countPill = makePill(activity, String.valueOf(players.length()), ACCENT_GOLD_TINT, BORDER_GOLD_SUBTLE, ACCENT_GOLD_LIGHT, 10.5f);
        topBar.addView(countPill);

        View spacer = new View(activity);
        topBar.addView(spacer, new LinearLayout.LayoutParams(0, 1, 1.0f));

        Button undoBtn = makeChipAction(activity, en ? "Undo" : "\u64a4\u9500", false);
        if (landscape) {
            undoBtn.setTextSize(11.2f);
            undoBtn.setPadding(dp(activity, 9), dp(activity, 3), dp(activity, 9), dp(activity, 3));
        }
        undoBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                handleUndoAction(activity, selection, dialogRef[0]);
            }
        });
        topBar.addView(undoBtn, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, topBtnH, dp(activity, 6), 0, dp(activity, 6), 0));

        Button dbBtn = makeChipAction(activity, en ? "Database" : "\u5168\u5e93\u9009\u4eba", true);
        if (landscape) {
            dbBtn.setTextSize(11.2f);
            dbBtn.setPadding(dp(activity, 9), dp(activity, 3), dp(activity, 9), dp(activity, 3));
        }
        dbBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                safeDismiss(dialogRef[0]);
                catalog(activity, schema, selection);
            }
        });
        topBar.addView(dbBtn, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, topBtnH));
        root.addView(topBar);

        View headerRule = new View(activity);
        headerRule.setBackgroundColor(BORDER_HAIRLINE);
        root.addView(headerRule, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(activity, 1))));

        // 2. Main Body Container
        LinearLayout content = new LinearLayout(activity);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(dp(activity, 12), dp(activity, landscape ? 6 : 10), dp(activity, 12), dp(activity, landscape ? 6 : 10));
        root.addView(content, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1.0f));

        // Search & Filter Card
        LinearLayout filterCard = makeCard(activity, false);
        if (landscape) {
            filterCard.setPadding(dp(activity, 10), dp(activity, 6), dp(activity, 10), dp(activity, 6));
        }
        final EditText searchInput = makeSearchInput(
            activity,
            en ? "Name, Card ID, or Game Plan..." : "\u540d\u5b57 / \u5361\u7247ID / \u6bd4\u8d5b\u8ba1\u5212\uff08\u7a7a\u683c\u7ec4\u5408\u641c\u7d22\uff09",
            selection.query
        );
        LinearLayout searchBox = buildSearchBar(activity, searchInput);

        String[] scopeItems = en
            ? new String[]{"All Owned", "Current Plan", "In Any Plan", "Reserves", "Not in Plan"}
            : new String[]{"\u5168\u90e8\u6301\u6709", "\u5f53\u524d\u6bd4\u8d5b\u8ba1\u5212", "\u6240\u6709\u6bd4\u8d5b\u8ba1\u5212\u5185", "\u50a8\u5907\u7403\u5458", "\u672a\u7f16\u5165\u8ba1\u5212"};
        final Spinner scopeSpinner = spinner(activity, scopeItems);
        scopeSpinner.setSelection(Math.max(0, Math.min(scopeItems.length - 1, selection.scope)));

        String[] orderItems = en
            ? new String[]{"Sort: Name", "Sort: OVR \u2193", "Sort: Level \u2193"}
            : new String[]{"\u6309\u540d\u79f0\u6392\u5e8f", "\u6309\u53c2\u8003\u603b\u8bc4\u964d\u5e8f", "\u6309\u7b49\u7ea7\u964d\u5e8f"};
        final Spinner orderSpinner = spinner(activity, orderItems);
        orderSpinner.setSelection(Math.max(0, Math.min(orderItems.length - 1, selection.order)));

        if (landscape) {
            searchInput.setTextSize(12.5f);
            searchInput.setPadding(dp(activity, 8), dp(activity, 4), dp(activity, 4), dp(activity, 4));
            ViewGroup.LayoutParams etLp = searchInput.getLayoutParams();
            if (etLp != null) {
                etLp.height = dp(activity, 36);
            }
            LinearLayout compactControls = new LinearLayout(activity);
            compactControls.setOrientation(LinearLayout.HORIZONTAL);
            compactControls.setGravity(Gravity.CENTER_VERTICAL);

            LinearLayout.LayoutParams sbLp = new LinearLayout.LayoutParams(0, dp(activity, 36), 1.45f);
            sbLp.rightMargin = dp(activity, 6);
            compactControls.addView(searchBox, sbLp);

            scopeSpinner.setMinimumHeight(dp(activity, 36));
            orderSpinner.setMinimumHeight(dp(activity, 36));
            LinearLayout.LayoutParams s1Lp = new LinearLayout.LayoutParams(0, dp(activity, 36), 0.85f);
            s1Lp.rightMargin = dp(activity, 6);
            LinearLayout.LayoutParams s2Lp = new LinearLayout.LayoutParams(0, dp(activity, 36), 0.75f);
            compactControls.addView(scopeSpinner, s1Lp);
            compactControls.addView(orderSpinner, s2Lp);
            filterCard.addView(compactControls, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        } else {
            filterCard.addView(searchBox);
            LinearLayout spinnersRow = new LinearLayout(activity);
            spinnersRow.setOrientation(LinearLayout.HORIZONTAL);
            LinearLayout.LayoutParams s1Lp = new LinearLayout.LayoutParams(0, dp(activity, 38), 1.0f);
            s1Lp.rightMargin = dp(activity, 4);
            LinearLayout.LayoutParams s2Lp = new LinearLayout.LayoutParams(0, dp(activity, 38), 1.0f);
            s2Lp.leftMargin = dp(activity, 4);
            spinnersRow.addView(scopeSpinner, s1Lp);
            spinnersRow.addView(orderSpinner, s2Lp);
            filterCard.addView(spinnersRow, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 8), 0, 0));
        }

        final TextView resultCountTv = makeText(activity, "", landscape ? 10.8f : 11.5f, INK_SECONDARY, 500);
        resultCountTv.setFontFeatureSettings("tnum");
        resultCountTv.setPadding(dp(activity, 2), dp(activity, landscape ? 4 : 8), 0, 0);
        filterCard.addView(resultCountTv);
        content.addView(filterCard, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, landscape ? 6 : 10)));

        // Player List
        final ListView listView = new ListView(activity);
        listView.setDivider(new ColorDrawable(0));
        listView.setDividerHeight(dp(activity, 8));
        listView.setSelector(new ColorDrawable(0));
        listView.setClipToPadding(false);
        listView.setPadding(0, 0, 0, dp(activity, 12));
        content.addView(listView, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1.0f));

        final ArrayList<JSONObject> filtered = new ArrayList<JSONObject>();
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
                LinearLayout row = new LinearLayout(activity);
                row.setOrientation(LinearLayout.HORIZONTAL);
                row.setGravity(Gravity.CENTER_VERTICAL);
                row.setPadding(dp(activity, 10), dp(activity, 10), dp(activity, 12), dp(activity, 10));
                row.setBackground(makeRippleSurface(activity, SURFACE_PRIMARY, BORDER_HAIRLINE, 11));

                // Left: Portrait Frame
                FrameLayout pFrame = portraitFrame(activity, p, 48, false);
                row.addView(pFrame, marginLp(dp(activity, 52), dp(activity, 52), 0, 0, dp(activity, 11), 0));

                // Middle: Identity + Plan + Meta
                LinearLayout mid = new LinearLayout(activity);
                mid.setOrientation(LinearLayout.VERTICAL);

                TextView nameTv = makeText(activity, p.optString("name"), 14.8f, INK_PRIMARY, 600);
                nameTv.setSingleLine(true);
                nameTv.setEllipsize(TextUtils.TruncateAt.END);
                mid.addView(nameTv);

                TextView planTv = makeText(
                    activity,
                    plans(p) + " \u00b7 #" + p.optInt("serial") + " \u00b7 ID " + p.optString("id"),
                    11.2f,
                    INK_SECONDARY,
                    400
                );
                planTv.setSingleLine(true);
                planTv.setEllipsize(TextUtils.TruncateAt.END);
                planTv.setFontFeatureSettings("tnum");
                planTv.setPadding(0, dp(activity, 2), 0, 0);
                mid.addView(planTv);

                JSONArray addSkills = p.optJSONArray("additional_skills");
                int addCount = addSkills == null ? 0 : addSkills.length();
                String boosterDesc = diffValue("boosters", p.optJSONArray("boosters"), schema);
                String metaLine = en
                    ? ("Skills +" + addCount + " \u00b7 " + boosterDesc)
                    : ("\u9644\u52a0\u6280\u80fd " + addCount + " \u00b7 " + boosterDesc);
                TextView metaTv = makeText(activity, metaLine, 10.6f, INK_TERTIARY, 400);
                metaTv.setSingleLine(true);
                metaTv.setEllipsize(TextUtils.TruncateAt.END);
                metaTv.setPadding(0, dp(activity, 2), 0, 0);
                mid.addView(metaTv);

                row.addView(mid, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

                // Right: Gold OVR + Position + Level Cluster
                LinearLayout right = new LinearLayout(activity);
                right.setOrientation(LinearLayout.VERTICAL);
                right.setGravity(Gravity.END);
                right.setPadding(dp(activity, 8), 0, 0, 0);

                TextView ovrBadge = makePill(
                    activity,
                    String.valueOf(p.optInt("overall")),
                    ACCENT_GOLD_TINT,
                    BORDER_GOLD_SUBTLE,
                    ACCENT_GOLD_LIGHT,
                    14.0f
                );
                ovrBadge.setMinimumWidth(dp(activity, 40));
                right.addView(ovrBadge);

                LinearLayout subPills = new LinearLayout(activity);
                subPills.setOrientation(LinearLayout.HORIZONTAL);
                subPills.setGravity(Gravity.END | Gravity.CENTER_VERTICAL);
                TextView posPill = makePill(
                    activity,
                    positionLabel(schema, p.optInt("position", -1)),
                    SURFACE_ELEVATED,
                    BORDER_HAIRLINE,
                    INK_SOFT,
                    9.8f
                );
                subPills.addView(posPill);

                TextView lvTv = makeText(activity, "Lv." + p.optInt("level", 1), 10.2f, INK_SECONDARY, 600);
                lvTv.setFontFeatureSettings("tnum");
                lvTv.setPadding(dp(activity, 5), 0, 0, 0);
                subPills.addView(lvTv);

                right.addView(subPills, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 5), 0, 0));
                row.addView(right);

                return row;
            }
        };
        listView.setAdapter(adapter);

        final Runnable refreshList = new Runnable() {
            @Override
            public void run() {
                filtered.clear();
                String queryRaw = searchInput.getText().toString();
                String queryLower = queryRaw.trim().toLowerCase(Locale.ROOT);
                selection.query = queryRaw;
                selection.scope = scopeSpinner.getSelectedItemPosition();
                selection.order = orderSpinner.getSelectedItemPosition();

                for (int i = 0; i < players.length(); i++) {
                    JSONObject p = players.optJSONObject(i);
                    if (p == null) {
                        continue;
                    }
                    String hay = p.optString("name") + " " + p.optString("name_en")
                        + " " + p.optString("id") + " " + p.optInt("serial") + " " + plans(p);
                    if (EditorSearch.matches(
                        queryLower,
                        hay,
                        selection.scope,
                        p.optBoolean("current_squad"),
                        p.optBoolean("in_squad"),
                        p.optBoolean("warehouse")
                    )) {
                        filtered.add(p);
                    }
                }
                Collections.sort(filtered, new Comparator<JSONObject>() {
                    @Override
                    public int compare(JSONObject a, JSONObject b) {
                        int cmp = 0;
                        if (selection.order == 1) {
                            cmp = Integer.compare(b.optInt("overall"), a.optInt("overall"));
                        } else if (selection.order == 2) {
                            cmp = Integer.compare(b.optInt("level"), a.optInt("level"));
                        }
                        if (cmp == 0) {
                            cmp = a.optString("name").compareTo(b.optString("name"));
                        }
                        if (cmp == 0) {
                            cmp = a.optString("id").compareTo(b.optString("id"));
                        }
                        if (cmp == 0) {
                            cmp = Integer.compare(a.optInt("serial"), b.optInt("serial"));
                        }
                        return cmp;
                    }
                });
                adapter.notifyDataSetChanged();
                if (filtered.isEmpty()) {
                    resultCountTv.setText(en
                        ? "No players match this filter."
                        : "\u672a\u627e\u5230\u7403\u5458\uff0c\u8bf7\u8c03\u6574\u5173\u952e\u8bcd\u6216\u7b5b\u9009");
                } else {
                    resultCountTv.setText(en
                        ? ("Showing " + filtered.size() + " / " + players.length() + " players \u00b7 Tap a card to edit")
                        : ("\u663e\u793a " + filtered.size() + " / " + players.length() + " \u4eba \u00b7 \u70b9\u6309\u5361\u7247\u7f16\u8f91"));
                }
            }
        };

        refreshList.run();

        AdapterView.OnItemSelectedListener filterListener = new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int pos, long id) {
                refreshList.run();
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {
            }
        };
        scopeSpinner.setOnItemSelectedListener(filterListener);
        orderSpinner.setOnItemSelectedListener(filterListener);
        searchInput.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                refreshList.run();
            }

            @Override
            public void afterTextChanged(Editable s) {
            }
        });

        listView.setOnItemClickListener(new AdapterView.OnItemClickListener() {
            @Override
            public void onItemClick(AdapterView<?> parent, View view, int position, long id) {
                if (position < 0 || position >= filtered.size()) {
                    return;
                }
                JSONObject p = filtered.get(position);
                if (!p.optBoolean("editable")) {
                    Toast.makeText(
                        activity,
                        loc("This player's data format is not editable yet; original data preserved.",
                            "\u6b64\u7403\u5458\u53c2\u6570\u683c\u5f0f\u6682\u672a\u652f\u6301\uff0c\u5df2\u4fdd\u7559\u539f\u6570\u636e"),
                        Toast.LENGTH_SHORT
                    ).show();
                    return;
                }
                try {
                    choose(activity, p, schema, selection);
                    safeDismiss(dialogRef[0]);
                } catch (Exception e) {
                    showError(activity, e);
                }
            }
        });

        dialogRef[0] = createStudioDialog(activity, root, new Runnable() {
            @Override
            public void run() {
                safeDismiss(dialogRef[0]);
            }
        });
    }

    private static void handleUndoAction(final Activity activity, final Selection selection, final Dialog parentDialog) {
        final String undoToken = activity.getSharedPreferences("player-editor", 0).getString("undo", "");
        if (undoToken == null || undoToken.isEmpty()) {
            Toast.makeText(
                activity,
                loc("No previous edit available to undo.", "\u6682\u65e0\u53ef\u64a4\u9500\u8bb0\u5f55"),
                Toast.LENGTH_SHORT
            ).show();
            return;
        }
        AlertDialog confirm = modalBuilder(activity, loc("Undo Last Edit?", "\u64a4\u9500\u4e0a\u6b21\u7f16\u8f91\uff1f"))
            .setMessage(loc(
                "Restores only the last edited player instance. New match progress made after the edit triggers safety protection.",
                "\u4ec5\u6062\u590d\u4e0a\u6b21\u7f16\u8f91\u7684\u7403\u5458\u5b9e\u4f8b\uff1b\u7f16\u8f91\u540e\u7684\u65b0\u6bd4\u8d5b\u8fdb\u5ea6\u4f1a\u89e6\u53d1\u4fdd\u62a4\u3002"
            ))
            .setNegativeButton(loc("Cancel", "\u53d6\u6d88"), null)
            .setPositiveButton(loc("Confirm Undo", "\u786e\u8ba4\u64a4\u9500"), new DialogInterface.OnClickListener() {
                @Override
                public void onClick(DialogInterface d, int which) {
                    try {
                        call(activity, "editor_undo", new JSONObject().put("undo", undoToken).toString(), new Result() {
                            @Override
                            public void accept(JSONObject resp) {
                                activity.getSharedPreferences("player-editor", 0).edit().remove("undo").commit();
                                safeDismiss(parentDialog);
                                show(activity, selection);
                            }
                        });
                    } catch (Exception e) {
                        showError(activity, e);
                    }
                }
            })
            .create();
        showModal(activity, confirm);
    }

    // =========================================================================
    // Screen 2: Full Database Catalog
    // =========================================================================

    private static void catalog(final Activity activity, final JSONObject schema, final Selection selection) {
        call(activity, "editor_catalog", "", new Result() {
            @Override
            public void accept(JSONObject response) throws Exception {
                renderCatalog(activity, schema, selection, response);
            }
        });
    }

    private static void renderCatalog(
        final Activity activity,
        final JSONObject schema,
        final Selection selection,
        JSONObject response
    ) throws Exception {
        final boolean en = UiStrings.isEnglish();
        JSONArray cardsArr = response.optJSONArray("cards");
        if (cardsArr == null) {
            cardsArr = new JSONArray();
        }
        final JSONArray cards = cardsArr;
        final JSONObject squad = response.optJSONObject("squad");

        final LinearLayout root = new LinearLayout(activity);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG_CANVAS);

        final Dialog[] dialogRef = new Dialog[1];
        final Runnable backToOwned = new Runnable() {
            @Override
            public void run() {
                safeDismiss(dialogRef[0]);
                show(activity, selection);
            }
        };

        // Top Bar
        LinearLayout topBar = new LinearLayout(activity);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);
        topBar.setBackgroundColor(SURFACE_PRIMARY);
        topBar.setPadding(dp(activity, 12), dp(activity, 10), dp(activity, 12), dp(activity, 10));

        Button backBtn = makeChipAction(activity, en ? "\u2190 My Team" : "\u2190 \u8fd4\u56de", false);
        backBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                backToOwned.run();
            }
        });
        topBar.addView(backBtn, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 34), 0, 0, dp(activity, 10), 0));

        TextView titleTv = makeText(activity, en ? "Player Database" : "\u5168\u6570\u636e\u5e93\u9009\u4eba", 16.0f, INK_PRIMARY, 700);
        topBar.addView(titleTv, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, dp(activity, 8), 0));

        TextView countPill = makePill(activity, String.valueOf(cards.length()), ACCENT_GOLD_TINT, BORDER_GOLD_SUBTLE, ACCENT_GOLD_LIGHT, 10.5f);
        topBar.addView(countPill);
        root.addView(topBar);

        View rule = new View(activity);
        rule.setBackgroundColor(BORDER_HAIRLINE);
        root.addView(rule, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(activity, 1))));

        // Body
        LinearLayout content = new LinearLayout(activity);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setPadding(dp(activity, 12), dp(activity, 10), dp(activity, 12), dp(activity, 10));
        root.addView(content, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1.0f));

        // Squad status strip
        String squadInfo;
        if (squad == null) {
            squadInfo = en
                ? "Target: My Team inventory (auto max-level + recommended progression)"
                : "\u76ee\u6807\uff1a\u6211\u7684\u7403\u961f\u4ed3\u5e93\uff08\u81ea\u52a8\u6ee1\u7ea7\u5e76\u6309\u63a8\u8350\u65b9\u6848\u52a0\u70b9\uff09";
        } else {
            squadInfo = en
                ? ("Active Plan: " + UiStrings.t(squad.optString("name")) + " \u00b7 " + squad.optInt("free_slots") + " free slots")
                : ("\u76ee\u6807\u8ba1\u5212\uff1a" + squad.optString("name") + " \u00b7 \u5269\u4f59 " + squad.optInt("free_slots") + " \u4e2a\u7a7a\u4f4d");
        }
        LinearLayout infoStrip = new LinearLayout(activity);
        infoStrip.setOrientation(LinearLayout.HORIZONTAL);
        infoStrip.setGravity(Gravity.CENTER_VERTICAL);
        infoStrip.setPadding(dp(activity, 10), dp(activity, 8), dp(activity, 10), dp(activity, 8));
        infoStrip.setBackground(roundedRect(SURFACE_INSET, BORDER_GOLD_SUBTLE, dp(activity, 9), Math.max(1, dp(activity, 1))));
        View goldBar = new View(activity);
        goldBar.setBackground(roundedRect(ACCENT_GOLD, 0, dp(activity, 2), 0));
        infoStrip.addView(goldBar, marginLp(dp(activity, 3), dp(activity, 14), 0, 0, dp(activity, 8), 0));
        TextView squadTv = makeText(activity, squadInfo, 11.5f, INK_SOFT, 500);
        squadTv.setSingleLine(true);
        squadTv.setEllipsize(TextUtils.TruncateAt.END);
        infoStrip.addView(squadTv, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));
        content.addView(infoStrip, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 8)));

        // Search & 3-way filter card
        LinearLayout filterCard = makeCard(activity, false);
        final EditText searchInput = makeSearchInput(
            activity,
            en ? "Name, Card ID, Position, or Card Type..." : "\u540d\u5b57 / \u5361\u7247ID / \u4f4d\u7f6e / \u5361\u578b",
            ""
        );
        filterCard.addView(buildSearchBar(activity, searchInput));

        final JSONArray positionsArr = schema.optJSONArray("positions");
        int posCount = (positionsArr == null ? 0 : positionsArr.length()) + 1;
        String[] posOptions = new String[posCount];
        posOptions[0] = en ? "All Pos" : "\u5168\u90e8\u4f4d\u7f6e";
        for (int i = 1; i < posCount; i++) {
            posOptions[i] = positionsArr.optString(i - 1);
        }

        TreeSet<String> typeSet = new TreeSet<String>();
        for (int i = 0; i < cards.length(); i++) {
            JSONObject c = cards.optJSONObject(i);
            if (c != null) {
                String lbl = c.optString("card_type_label");
                if (!lbl.isEmpty()) {
                    typeSet.add(lbl);
                }
            }
        }
        final ArrayList<String> rawCardTypes = new ArrayList<String>();
        rawCardTypes.add(en ? "All Types" : "\u5168\u90e8\u5361\u578b");
        rawCardTypes.addAll(typeSet);

        String[] sortOptions = en
            ? new String[]{"OVR \u2193", "Name A-Z", "Max Lv \u2193", "Unowned"}
            : new String[]{"\u603b\u8bc4\u964d\u5e8f", "\u540d\u79f0\u987a\u5e8f", "\u7b49\u7ea7\u4e0a\u9650\u964d\u5e8f", "\u4f18\u5148\u672a\u6301\u6709"};

        LinearLayout fRow = new LinearLayout(activity);
        fRow.setOrientation(LinearLayout.HORIZONTAL);
        final Spinner posSpinner = spinner(activity, posOptions);
        final Spinner typeSpinner = spinner(activity, rawCardTypes.toArray(new String[0]));
        final Spinner sortSpinner = spinner(activity, sortOptions);
        LinearLayout.LayoutParams f1 = new LinearLayout.LayoutParams(0, dp(activity, 38), 0.9f);
        f1.rightMargin = dp(activity, 3);
        LinearLayout.LayoutParams f2 = new LinearLayout.LayoutParams(0, dp(activity, 38), 1.15f);
        f2.leftMargin = dp(activity, 3);
        f2.rightMargin = dp(activity, 3);
        LinearLayout.LayoutParams f3 = new LinearLayout.LayoutParams(0, dp(activity, 38), 0.95f);
        f3.leftMargin = dp(activity, 3);
        fRow.addView(posSpinner, f1);
        fRow.addView(typeSpinner, f2);
        fRow.addView(sortSpinner, f3);
        filterCard.addView(fRow, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 8), 0, 0));

        final TextView countTv = makeText(activity, "", 11.5f, INK_SECONDARY, 500);
        countTv.setFontFeatureSettings("tnum");
        countTv.setPadding(dp(activity, 2), dp(activity, 8), 0, 0);
        filterCard.addView(countTv);
        content.addView(filterCard, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 10)));

        // Catalog ListView
        ListView listView = new ListView(activity);
        listView.setDivider(new ColorDrawable(0));
        listView.setDividerHeight(dp(activity, 8));
        listView.setSelector(new ColorDrawable(0));
        listView.setClipToPadding(false);
        listView.setPadding(0, 0, 0, dp(activity, 12));
        content.addView(listView, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1.0f));

        final ArrayList<JSONObject> filtered = new ArrayList<JSONObject>();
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
                JSONObject c = filtered.get(position);
                LinearLayout row = new LinearLayout(activity);
                row.setOrientation(LinearLayout.HORIZONTAL);
                row.setGravity(Gravity.CENTER_VERTICAL);
                row.setPadding(dp(activity, 10), dp(activity, 10), dp(activity, 12), dp(activity, 10));
                row.setBackground(makeRippleSurface(activity, SURFACE_PRIMARY, BORDER_HAIRLINE, 11));

                row.addView(portraitFrame(activity, c, 48, false), marginLp(dp(activity, 52), dp(activity, 52), 0, 0, dp(activity, 11), 0));

                LinearLayout mid = new LinearLayout(activity);
                mid.setOrientation(LinearLayout.VERTICAL);

                TextView nameTv = makeText(activity, c.optString("name"), 14.5f, INK_PRIMARY, 600);
                nameTv.setSingleLine(true);
                nameTv.setEllipsize(TextUtils.TruncateAt.END);
                mid.addView(nameTv);

                String typeDisplay = UiStrings.t(c.optString("card_type_label"));
                TextView subTv = makeText(
                    activity,
                    "ID " + c.optString("id") + (typeDisplay.isEmpty() ? "" : (" \u00b7 " + typeDisplay)),
                    11.2f,
                    INK_SECONDARY,
                    400
                );
                subTv.setSingleLine(true);
                subTv.setEllipsize(TextUtils.TruncateAt.END);
                subTv.setFontFeatureSettings("tnum");
                subTv.setPadding(0, dp(activity, 2), 0, 0);
                mid.addView(subTv);

                int ownedCount = c.optInt("owned");
                LinearLayout badgeRow = new LinearLayout(activity);
                badgeRow.setOrientation(LinearLayout.HORIZONTAL);
                badgeRow.setGravity(Gravity.CENTER_VERTICAL);
                TextView capTv = makeText(
                    activity,
                    (en ? "Max Lv." : "\u7b49\u7ea7\u4e0a\u9650 ") + c.optInt("level_limit"),
                    10.8f,
                    INK_TERTIARY,
                    500
                );
                capTv.setFontFeatureSettings("tnum");
                badgeRow.addView(capTv);

                TextView ownPill = makePill(
                    activity,
                    en ? ("Owned " + ownedCount) : ("\u5df2\u6301\u6709 " + ownedCount),
                    ownedCount > 0 ? STATE_READY_BG : SURFACE_INSET,
                    ownedCount > 0 ? STATE_READY_BORDER : BORDER_SUBTLE,
                    ownedCount > 0 ? STATE_READY_TEXT : INK_TERTIARY,
                    9.8f
                );
                badgeRow.addView(ownPill, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 8), 0, 0, 0));
                mid.addView(badgeRow, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 4), 0, 0));

                row.addView(mid, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

                // Right: OVR + Pos
                LinearLayout right = new LinearLayout(activity);
                right.setOrientation(LinearLayout.VERTICAL);
                right.setGravity(Gravity.END);
                right.setPadding(dp(activity, 8), 0, 0, 0);

                TextView ovr = makePill(activity, String.valueOf(c.optInt("overall")), ACCENT_GOLD_TINT, BORDER_GOLD_SUBTLE, ACCENT_GOLD_LIGHT, 14.0f);
                ovr.setMinimumWidth(dp(activity, 40));
                right.addView(ovr);

                TextView pos = makePill(activity, positionLabel(schema, c.optInt("position", -1)), SURFACE_ELEVATED, BORDER_HAIRLINE, INK_SOFT, 9.8f);
                right.addView(pos, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 5), 0, 0));
                row.addView(right);

                return row;
            }
        };
        listView.setAdapter(adapter);

        final Runnable refreshCatalog = new Runnable() {
            @Override
            public void run() {
                filtered.clear();
                String q = searchInput.getText().toString().trim().toLowerCase(Locale.ROOT);
                int posFilter = posSpinner.getSelectedItemPosition() - 1;
                String typeFilter = typeSpinner.getSelectedItemPosition() > 0
                    ? rawCardTypes.get(typeSpinner.getSelectedItemPosition())
                    : "";
                for (int i = 0; i < cards.length(); i++) {
                    JSONObject c = cards.optJSONObject(i);
                    if (c == null) {
                        continue;
                    }
                    int pIdx = c.optInt("position", -1);
                    String rawType = c.optString("card_type_label");
                    String posStr = positionsArr == null ? "" : positionsArr.optString(pIdx);
                    String hay = c.optString("name") + " " + c.optString("name_en") + " " + c.optString("id")
                        + " " + rawType + " " + UiStrings.t(rawType) + " " + posStr;
                    if (EditorSearch.catalogMatches(q, hay, posFilter, pIdx, typeFilter, rawType)) {
                        filtered.add(c);
                    }
                }
                final int order = sortSpinner.getSelectedItemPosition();
                Collections.sort(filtered, new Comparator<JSONObject>() {
                    @Override
                    public int compare(JSONObject a, JSONObject b) {
                        int cmp = 0;
                        if (order == 0) {
                            cmp = Integer.compare(b.optInt("overall"), a.optInt("overall"));
                        } else if (order == 2) {
                            cmp = Integer.compare(b.optInt("level_limit"), a.optInt("level_limit"));
                        } else if (order == 3) {
                            cmp = Integer.compare(a.optInt("owned"), b.optInt("owned"));
                        }
                        if (cmp == 0) {
                            cmp = a.optString("name").compareTo(b.optString("name"));
                        }
                        if (cmp == 0) {
                            cmp = a.optString("id").compareTo(b.optString("id"));
                        }
                        return cmp;
                    }
                });
                adapter.notifyDataSetChanged();
                if (filtered.isEmpty()) {
                    countTv.setText(en ? "No cards match this search." : "\u672a\u627e\u5230\u5361\u7247\uff0c\u8bf7\u8c03\u6574\u5173\u952e\u8bcd");
                } else {
                    countTv.setText(en
                        ? ("Showing " + filtered.size() + " / " + cards.length() + " cards \u00b7 Tap to add to My Team")
                        : ("\u663e\u793a " + filtered.size() + " / " + cards.length() + " \u5f20 \u00b7 \u70b9\u6309\u52a0\u5165\u4ed3\u5e93"));
                }
            }
        };

        searchInput.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {
            }

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                refreshCatalog.run();
            }

            @Override
            public void afterTextChanged(Editable s) {
            }
        });
        AdapterView.OnItemSelectedListener l = new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int pos, long id) {
                refreshCatalog.run();
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {
            }
        };
        posSpinner.setOnItemSelectedListener(l);
        typeSpinner.setOnItemSelectedListener(l);
        sortSpinner.setOnItemSelectedListener(l);
        refreshCatalog.run();

        listView.setOnItemClickListener(new AdapterView.OnItemClickListener() {
            @Override
            public void onItemClick(AdapterView<?> parent, View view, int position, long id) {
                if (position < 0 || position >= filtered.size()) {
                    return;
                }
                confirmAdd(activity, filtered.get(position), schema, selection, dialogRef[0]);
            }
        });

        dialogRef[0] = createStudioDialog(activity, root, backToOwned);
    }

    private static void confirmAdd(
        final Activity activity,
        final JSONObject card,
        JSONObject schema,
        final Selection selection,
        final Dialog catalogDialog
    ) {
        final boolean en = UiStrings.isEnglish();
        LinearLayout body = new LinearLayout(activity);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setGravity(Gravity.CENTER_HORIZONTAL);
        body.setBackgroundColor(SURFACE_PRIMARY);
        body.setPadding(dp(activity, 18), dp(activity, 12), dp(activity, 18), dp(activity, 14));

        body.addView(portraitFrame(activity, card, 92, true), marginLp(dp(activity, 98), dp(activity, 98), 0, 0, 0, dp(activity, 10)));

        TextView nameTv = makeText(activity, card.optString("name"), 19.0f, INK_PRIMARY, 700);
        nameTv.setGravity(Gravity.CENTER);
        body.addView(nameTv);

        LinearLayout pills = new LinearLayout(activity);
        pills.setOrientation(LinearLayout.HORIZONTAL);
        pills.setGravity(Gravity.CENTER);
        pills.addView(makePill(activity, "OVR " + card.optInt("overall"), ACCENT_GOLD_TINT, BORDER_GOLD_SUBTLE, ACCENT_GOLD_LIGHT, 11.5f));
        pills.addView(makePill(activity, positionLabel(schema, card.optInt("position", -1)), SURFACE_ELEVATED, BORDER_HAIRLINE, INK_SOFT, 11.5f),
            marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 6), 0, 0, 0));
        String typeLbl = UiStrings.t(card.optString("card_type_label"));
        if (!typeLbl.isEmpty()) {
            pills.addView(makePill(activity, typeLbl, SURFACE_ELEVATED, BORDER_HAIRLINE, INK_SOFT, 11.0f),
                marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 6), 0, 0, 0));
        }
        body.addView(pills, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 8), 0, dp(activity, 8)));

        TextView statsMeta = makeText(
            activity,
            (en ? "ID " : "ID ") + card.optString("id")
                + " \u00b7 " + (en ? "Max Lv. " : "\u7b49\u7ea7\u4e0a\u9650 ") + card.optInt("level_limit")
                + " \u00b7 " + (en ? "Owned: " : "\u5df2\u6301\u6709 ") + card.optInt("owned"),
            12.0f,
            INK_SECONDARY,
            500
        );
        statsMeta.setFontFeatureSettings("tnum");
        statsMeta.setGravity(Gravity.CENTER);
        body.addView(statsMeta, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 12)));

        LinearLayout noteBox = new LinearLayout(activity);
        noteBox.setOrientation(LinearLayout.VERTICAL);
        noteBox.setPadding(dp(activity, 12), dp(activity, 10), dp(activity, 12), dp(activity, 10));
        noteBox.setBackground(roundedRect(SURFACE_INSET, BORDER_HAIRLINE, dp(activity, 10), Math.max(1, dp(activity, 1))));
        noteBox.addView(makeText(
            activity,
            en ? "Target: My Team (Owned Players List)" : "\u76ee\u6807\uff1a\u4ed3\u5e93\uff08\u666e\u901a\u6301\u6709\u7403\u5458\u540d\u5355\uff09",
            12.5f,
            ACCENT_GOLD_LIGHT,
            600
        ));
        TextView descTv = makeText(
            activity,
            en
                ? "Creates a new owned card at max level with recommended progression and adds it to My Team; Game Plan stays unchanged. Auto-backed up before saving."
                : "\u65b0\u5efa\u4e00\u5f20\u6301\u6709\u5361\uff0c\u81ea\u52a8\u5347\u81f3\u7b49\u7ea7\u4e0a\u9650\u5e76\u6309\u63a8\u8350\u65b9\u6848\u52a0\u70b9\uff0c\u52a0\u5165\u4ed3\u5e93\uff1b\u6bd4\u8d5b\u8ba1\u5212\u4fdd\u6301\u539f\u6837\u3002\u5199\u5165\u524d\u81ea\u52a8\u5907\u4efd\u3002",
            11.8f,
            INK_SECONDARY,
            400
        );
        descTv.setLineSpacing(0f, 1.28f);
        descTv.setPadding(0, dp(activity, 4), 0, 0);
        noteBox.addView(descTv);
        body.addView(noteBox, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        ScrollView sv = new ScrollView(activity);
        sv.addView(body);

        final AlertDialog confirmDialog = modalBuilder(
            activity,
            en ? "Confirm Add to My Team" : "\u786e\u8ba4\u52a0\u5165\u4ed3\u5e93"
        )
            .setView(sv)
            .setNegativeButton(en ? "Cancel" : "\u53d6\u6d88", null)
            .setPositiveButton(en ? "Add Max-Level Card" : "\u6ee1\u7ea7\u52a0\u5165\u4ed3\u5e93", null)
            .create();
        showModal(activity, confirmDialog);

        final Button posBtn = confirmDialog.getButton(AlertDialog.BUTTON_POSITIVE);
        posBtn.setEnabled(card.optBoolean("editable"));
        posBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                posBtn.setEnabled(false);
                try {
                    JSONObject req = new JSONObject()
                        .put("card_id", Long.parseLong(card.getString("id")))
                        .put("destination", "inventory");
                    call(activity, "editor_add", req.toString(), new Result() {
                        @Override
                        public void accept(JSONObject resp) {
                            JSONObject created = resp.optJSONObject("player");
                            safeDismiss(confirmDialog);
                            safeDismiss(catalogDialog);
                            String pName = created == null ? card.optString("name") : created.optString("name");
                            int lv = created == null ? card.optInt("level_limit") : created.optInt("level");
                            int lim = created == null ? card.optInt("level_limit") : created.optInt("level_limit");
                            AlertDialog done = modalBuilder(activity, en ? "Added to My Team" : "\u52a0\u5165\u5b8c\u6210")
                                .setMessage((en ? "Added to My Team:\n" : "\u5df2\u52a0\u5165\u4ed3\u5e93\uff1a\n")
                                    + pName + " \u00b7 Lv. " + lv + " / " + lim)
                                .setPositiveButton(en ? "Back to List" : "\u8fd4\u56de\u5217\u8868", new DialogInterface.OnClickListener() {
                                    @Override
                                    public void onClick(DialogInterface d, int which) {
                                        show(activity, selection);
                                    }
                                })
                                .setCancelable(false)
                                .create();
                            showModal(activity, done);
                        }
                    }, new Runnable() {
                        @Override
                        public void run() {
                            posBtn.setEnabled(true);
                        }
                    });
                } catch (Exception e) {
                    posBtn.setEnabled(true);
                    showError(activity, e);
                }
            }
        });
    }

    // =========================================================================
    // Screen 3: Player Detail Editor (5 Studio Tabs)
    // =========================================================================

    private static void choose(
        final Activity activity,
        final JSONObject player,
        final JSONObject schema,
        final Selection selection
    ) throws Exception {
        final boolean en = UiStrings.isEnglish();
        final boolean landscape = isLandscape(activity);

        final LinearLayout root = new LinearLayout(activity);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG_CANVAS);

        final Dialog[] dialogRef = new Dialog[1];
        final Runnable backToList = new Runnable() {
            @Override
            public void run() {
                safeDismiss(dialogRef[0]);
                show(activity, selection);
            }
        };

        // 1. Top Bar (+ Compact Single-Row Player Summary Card in Landscape for >= 50% scrollable viewport)
        LinearLayout topBar = new LinearLayout(activity);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);
        topBar.setBackgroundColor(SURFACE_PRIMARY);
        topBar.setPadding(
            dp(activity, landscape ? 10 : 12),
            dp(activity, landscape ? 4 : 10),
            dp(activity, landscape ? 10 : 12),
            dp(activity, landscape ? 4 : 10)
        );

        Button backBtn = makeChipAction(activity, en ? "\u2190 Players" : "\u2190 \u8fd4\u56de\u5217\u8868", false);
        if (landscape) {
            backBtn.setTextSize(11.2f);
            backBtn.setPadding(dp(activity, 9), dp(activity, 3), dp(activity, 9), dp(activity, 3));
        }
        backBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                backToList.run();
            }
        });
        topBar.addView(
            backBtn,
            marginLp(
                ViewGroup.LayoutParams.WRAP_CONTENT,
                dp(activity, landscape ? 28 : 34),
                0,
                0,
                dp(activity, landscape ? 8 : 10),
                0
            )
        );

        LinearLayout heroWrap = new LinearLayout(activity);
        heroWrap.setOrientation(LinearLayout.VERTICAL);

        if (landscape) {
            // Compact single-row player summary banner merged cleanly into the top header row
            LinearLayout compactHero = new LinearLayout(activity);
            compactHero.setOrientation(LinearLayout.HORIZONTAL);
            compactHero.setGravity(Gravity.CENTER_VERTICAL);
            compactHero.setPadding(dp(activity, 8), dp(activity, 3), dp(activity, 8), dp(activity, 3));
            compactHero.setBackground(new HeroHeaderDrawable(activity.getResources().getDisplayMetrics().density));

            compactHero.addView(
                portraitFrame(activity, player, 28, true),
                marginLp(dp(activity, 32), dp(activity, 32), 0, 0, dp(activity, 8), 0)
            );

            LinearLayout compactInfo = new LinearLayout(activity);
            compactInfo.setOrientation(LinearLayout.VERTICAL);
            compactInfo.setGravity(Gravity.CENTER_VERTICAL);

            TextView cName = makeText(activity, player.optString("name"), 13.5f, INK_PRIMARY, 700);
            cName.setSingleLine(true);
            cName.setEllipsize(TextUtils.TruncateAt.END);
            cName.setIncludeFontPadding(false);
            compactInfo.addView(cName);

            TextView cSub = makeText(
                activity,
                plans(player) + " \u00b7 #" + player.optInt("serial") + " \u00b7 " + player.optString("id"),
                9.8f,
                INK_SOFT,
                500
            );
            cSub.setSingleLine(true);
            cSub.setEllipsize(TextUtils.TruncateAt.END);
            cSub.setFontFeatureSettings("tnum");
            cSub.setIncludeFontPadding(false);
            cSub.setPadding(0, dp(activity, 1), 0, 0);
            compactInfo.addView(cSub);
            compactHero.addView(compactInfo, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

            TextView cPosPill = makePill(
                activity,
                positionLabel(schema, player.optInt("position", -1)),
                SURFACE_ELEVATED,
                BORDER_HAIRLINE,
                INK_PRIMARY,
                9.6f
            );
            compactHero.addView(
                cPosPill,
                marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 6), 0, 0, 0)
            );

            TextView cLvPill = makePill(
                activity,
                "Lv. " + player.optInt("level", 1) + "/" + player.optInt("level_limit", 1),
                SURFACE_INSET,
                BORDER_HAIRLINE,
                INK_SECONDARY,
                9.6f
            );
            compactHero.addView(
                cLvPill,
                marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 5), 0, 0, 0)
            );

            TextView cOvrPill = makePill(
                activity,
                "OVR " + player.optInt("overall"),
                ACCENT_GOLD_TINT,
                BORDER_GOLD_SUBTLE,
                ACCENT_GOLD_LIGHT,
                11.5f
            );
            cOvrPill.setPadding(dp(activity, 8), dp(activity, 3), dp(activity, 8), dp(activity, 3));
            compactHero.addView(
                cOvrPill,
                marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 6), 0, 0, 0)
            );

            topBar.addView(compactHero, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));
            root.addView(topBar);

            View topRule = new View(activity);
            topRule.setBackgroundColor(BORDER_HAIRLINE);
            root.addView(topRule, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(activity, 1))));

            heroWrap.setPadding(dp(activity, 10), dp(activity, 4), dp(activity, 10), dp(activity, 4));
        } else {
            TextView titleTv = makeText(activity, en ? "Edit Player" : "\u7403\u5458\u7f16\u8f91", 16.0f, INK_PRIMARY, 700);
            topBar.addView(titleTv, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

            TextView idPill = makePill(
                activity,
                "#" + player.optInt("serial") + " \u00b7 " + player.optString("id"),
                SURFACE_ELEVATED,
                BORDER_HAIRLINE,
                INK_SECONDARY,
                10.2f
            );
            topBar.addView(idPill);
            root.addView(topBar);

            View topRule = new View(activity);
            topRule.setBackgroundColor(BORDER_HAIRLINE);
            root.addView(topRule, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(activity, 1))));

            // 2. Portrait Hero Player Banner Card
            heroWrap.setPadding(dp(activity, 12), dp(activity, 10), dp(activity, 12), dp(activity, 8));

            LinearLayout heroCard = new LinearLayout(activity);
            heroCard.setOrientation(LinearLayout.HORIZONTAL);
            heroCard.setGravity(Gravity.CENTER_VERTICAL);
            heroCard.setPadding(dp(activity, 12), dp(activity, 11), dp(activity, 12), dp(activity, 11));
            heroCard.setBackground(new HeroHeaderDrawable(activity.getResources().getDisplayMetrics().density));

            heroCard.addView(portraitFrame(activity, player, 64, true), marginLp(dp(activity, 68), dp(activity, 68), 0, 0, dp(activity, 12), 0));

            LinearLayout heroInfo = new LinearLayout(activity);
            heroInfo.setOrientation(LinearLayout.VERTICAL);
            TextView heroName = makeText(activity, player.optString("name"), 17.5f, INK_PRIMARY, 700);
            heroName.setSingleLine(true);
            heroName.setEllipsize(TextUtils.TruncateAt.END);
            heroInfo.addView(heroName);

            TextView heroPlans = makeText(activity, plans(player), 11.8f, INK_SOFT, 500);
            heroPlans.setSingleLine(true);
            heroPlans.setEllipsize(TextUtils.TruncateAt.END);
            heroPlans.setPadding(0, dp(activity, 3), 0, dp(activity, 5));
            heroInfo.addView(heroPlans);

            LinearLayout heroTags = new LinearLayout(activity);
            heroTags.setOrientation(LinearLayout.HORIZONTAL);
            heroTags.setGravity(Gravity.CENTER_VERTICAL);
            heroTags.addView(makePill(activity, positionLabel(schema, player.optInt("position", -1)), SURFACE_ELEVATED, BORDER_HAIRLINE, INK_PRIMARY, 10.2f));
            heroTags.addView(
                makePill(
                    activity,
                    "Lv. " + player.optInt("level", 1) + " / " + player.optInt("level_limit", 1),
                    SURFACE_INSET,
                    BORDER_HAIRLINE,
                    INK_SECONDARY,
                    10.2f
                ),
                marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 6), 0, 0, 0)
            );
            heroInfo.addView(heroTags);
            heroCard.addView(heroInfo, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

            // Large Gold OVR Block on Right
            LinearLayout ovrBox = new LinearLayout(activity);
            ovrBox.setOrientation(LinearLayout.VERTICAL);
            ovrBox.setGravity(Gravity.CENTER);
            ovrBox.setPadding(dp(activity, 10), dp(activity, 6), dp(activity, 10), dp(activity, 6));
            ovrBox.setBackground(roundedRect(ACCENT_GOLD_TINT, BORDER_GOLD_SUBTLE, dp(activity, 10), Math.max(1, dp(activity, 1))));
            TextView ovrLabel = makeText(activity, "OVR", 9.0f, ACCENT_GOLD, 700);
            ovrLabel.setLetterSpacing(0.10f);
            ovrBox.addView(ovrLabel);
            TextView ovrVal = makeText(activity, String.valueOf(player.optInt("overall")), 20.0f, ACCENT_GOLD_LIGHT, 700);
            ovrVal.setFontFeatureSettings("tnum");
            ovrVal.setIncludeFontPadding(false);
            ovrBox.addView(ovrVal);
            heroCard.addView(ovrBox, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 8), 0, 0, 0));

            heroWrap.addView(heroCard);
        }

        // 3. 5-Tab Segmented Navigation Strip
        final HorizontalScrollView tabScroll = new HorizontalScrollView(activity);
        tabScroll.setHorizontalScrollBarEnabled(false);
        tabScroll.setHorizontalFadingEdgeEnabled(true);
        tabScroll.setFadingEdgeLength(dp(activity, 16));
        tabScroll.setFillViewport(true);
        tabScroll.setBackground(roundedRect(SURFACE_PRIMARY, BORDER_HAIRLINE, dp(activity, landscape ? 8 : 10), Math.max(1, dp(activity, 1))));
        int tabPad = dp(activity, 3);
        tabScroll.setPadding(tabPad, tabPad, tabPad, tabPad);

        LinearLayout tabRow = new LinearLayout(activity);
        tabRow.setOrientation(LinearLayout.HORIZONTAL);
        tabScroll.addView(tabRow, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        final int TAB_COUNT = 5;
        String[] tabNames = resolveTabNames(en, landscape);

        final LinearLayout[] tabContainers = new LinearLayout[TAB_COUNT];
        final Button[] tabButtons = new Button[TAB_COUNT];
        final Runnable[] onSkillsTabVisible = new Runnable[1];
        final ScrollView bodyScroll = new ScrollView(activity);

        for (int i = 0; i < TAB_COUNT; i++) {
            tabContainers[i] = new LinearLayout(activity);
            tabContainers[i].setOrientation(LinearLayout.VERTICAL);
            tabContainers[i].setVisibility(i == 0 ? View.VISIBLE : View.GONE);

            final int idx = i;
            Button tb = new Button(activity);
            tb.setText(tabNames[i]);
            tb.setAllCaps(false);
            tb.setTextSize(11.2f);
            tb.setMinWidth(0);
            tb.setMinimumWidth(0);
            tb.setMinHeight(0);
            tb.setMinimumHeight(0);
            tb.setSingleLine(true);
            tb.setGravity(Gravity.CENTER);
            tb.setPadding(
                dp(activity, landscape ? 11 : 6),
                dp(activity, landscape ? 3 : 6),
                dp(activity, landscape ? 11 : 6),
                dp(activity, landscape ? 3 : 6)
            );
            tabButtons[i] = tb;

            LinearLayout.LayoutParams tblp = landscape
                ? new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 28))
                : new LinearLayout.LayoutParams(ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 36), 1.0f);
            if (i > 0) {
                tblp.leftMargin = dp(activity, landscape ? 4 : 3);
            }
            tabRow.addView(tb, tblp);

            tb.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    selectTab(activity, tabContainers, tabButtons, idx);
                    scrollTabIntoView(tabScroll, tabButtons[idx]);
                    bodyScroll.scrollTo(0, 0);
                    bodyScroll.post(new Runnable() {
                        @Override
                        public void run() {
                            bodyScroll.scrollTo(0, 0);
                        }
                    });
                    if (idx == 3 && onSkillsTabVisible[0] != null) {
                        onSkillsTabVisible[0].run();
                    }
                }
            });
        }
        heroWrap.addView(
            tabScroll,
            marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, landscape ? 0 : 9), 0, 0)
        );
        root.addView(heroWrap);

        // 4. Scrollable Tab Body
        bodyScroll.setFillViewport(true);
        bodyScroll.setVerticalScrollBarEnabled(false);
        LinearLayout bodyHost = new LinearLayout(activity);
        bodyHost.setOrientation(LinearLayout.VERTICAL);
        bodyHost.setPadding(dp(activity, landscape ? 10 : 12), dp(activity, 2), dp(activity, landscape ? 10 : 12), dp(activity, landscape ? 10 : 16));
        for (int i = 0; i < TAB_COUNT; i++) {
            bodyHost.addView(tabContainers[i]);
        }
        bodyScroll.addView(bodyHost);
        root.addView(bodyScroll, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1.0f));

        // --- TAB 0: Stats & Progression (DevelopmentDraft) ---
        final DevelopmentDraft developmentDraft = new DevelopmentDraft(activity, player, schema);
        tabContainers[0].addView(developmentDraft.view);

        // --- TAB 1: Condition, Position & Playing Style ---
        JSONArray positionsArr = schema.getJSONArray("positions");
        JSONArray aptitudesArr = schema.getJSONArray("aptitudes");

        // Condition Card
        LinearLayout condCard = makeCard(activity, false);
        condCard.addView(makeSectionHeader(activity, en ? "MATCH CONDITION (A / B / C / D)" : "\u6bd4\u8d5b\u72b6\u6001 (A / B / C / D)"));
        final int initialCondition = player.optInt("condition", 0);
        final int[] selectedCondition = new int[]{(initialCondition < 1 || initialCondition > 4) ? 0 : initialCondition};
        final int[] condValues = new int[]{4, 3, 2, 1};
        final String[] condLabels = new String[]{"A", "B", "C", "D"};
        final Button[] condButtons = new Button[4];

        final TextView condStatusTv = makeText(
            activity,
            (en ? "Current Condition: " : "\u5f53\u524d\u72b6\u6001\uff1a") + diffValue("condition", Integer.valueOf(initialCondition), schema),
            12.0f,
            ACCENT_GOLD_LIGHT,
            600
        );
        condStatusTv.setPadding(0, dp(activity, 6), 0, dp(activity, 8));
        condCard.addView(condStatusTv);

        LinearLayout condRow = new LinearLayout(activity);
        condRow.setOrientation(LinearLayout.HORIZONTAL);
        for (int i = 0; i < 4; i++) {
            final int idx = i;
            Button cb = action(activity, condLabels[i]);
            condButtons[i] = cb;
            cb.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    selectedCondition[0] = condValues[idx];
                    paintCondition(activity, condButtons, condValues, selectedCondition[0]);
                    condStatusTv.setText((en ? "Pending Condition: " : "\u5f85\u4fdd\u5b58\u72b6\u6001\uff1a") + condLabels[idx]);
                }
            });
            LinearLayout.LayoutParams clp = new LinearLayout.LayoutParams(0, dp(activity, 40), 1.0f);
            if (i > 0) {
                clp.leftMargin = dp(activity, 6);
            }
            condRow.addView(cb, clp);
        }
        condCard.addView(condRow);
        paintCondition(activity, condButtons, condValues, selectedCondition[0]);
        tabContainers[1].addView(condCard, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 10)));

        // Position & Tactical Pitch Card
        LinearLayout posCard = makeCard(activity, false);
        posCard.addView(makeSectionHeader(activity, en ? "PRIMARY POSITION & FAMILIARITY" : "\u4e3b\u4f4d\u7f6e\u4e0e\u4f4d\u7f6e\u9002\u6027"));
        final Spinner mainPosSpinner = spinner(activity, labels(positionsArr));
        mainPosSpinner.setSelection(Math.max(0, player.optInt("position")));
        posCard.addView(mainPosSpinner, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, dp(activity, 42), 0, dp(activity, 8), 0, dp(activity, 8)));

        TextView pitchHint = makeText(
            activity,
            en
                ? "Tap any pitch zone to cycle: None \u2192 Partial \u2192 Full. Primary position stays Full (cyan border)."
                : "\u70b9\u6309\u4f4d\u7f6e\u5207\u6362\uff1a\u4e0d\u719f\u7ec3 \u2192 \u90e8\u5206\u719f\u7ec3 \u2192 \u5b8c\u5168\u719f\u7ec3\u3002\u4e3b\u4f4d\u7f6e\u9501\u5b9a\u5b8c\u5168\u719f\u7ec3\uff08\u9752\u8fb9\uff09\u3002",
            11.5f,
            INK_SECONDARY,
            400
        );
        pitchHint.setPadding(0, 0, 0, dp(activity, 8));
        posCard.addView(pitchHint);

        final JSONArray initialAptitudes = player.getJSONArray("aptitudes");
        final PositionDraft positionDraft = new PositionDraft(activity, player, aptitudesArr);
        posCard.addView(positionDraft.view);

        mainPosSpinner.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override
            public void onItemSelected(AdapterView<?> parent, View view, int pos, long id) {
                positionDraft.setMain(pos);
                positionDraft.refresh();
            }

            @Override
            public void onNothingSelected(AdapterView<?> parent) {
            }
        });
        tabContainers[1].addView(posCard, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 10)));

        // Playing Style Card
        LinearLayout styleCard = makeCard(activity, false);
        styleCard.addView(makeSectionHeader(activity, en ? "PLAYING STYLE" : "\u6bd4\u8d5b\u98ce\u683c"));

        final JSONArray initialPlayStyle = player.optJSONArray("play_style");
        boolean playStyleEditable = initialPlayStyle != null && initialPlayStyle.length() == 2;
        for (int i = 0; i < 2 && playStyleEditable; i++) {
            Object v = initialPlayStyle.opt(i);
            playStyleEditable = (v instanceof Integer) && initialPlayStyle.optInt(i) >= 0 && initialPlayStyle.optInt(i) <= 63;
        }
        final StyleChoice[] styleChoices = new StyleChoice[2];
        if (playStyleEditable) {
            JSONObject playStylesObj = schema.getJSONObject("play_styles");
            for (int i = 0; i < 2; i++) {
                TextView sl = makeText(
                    activity,
                    i == 0 ? (en ? "Attacking Style" : "\u8fdb\u653b\u98ce\u683c") : (en ? "Defensive Style" : "\u9632\u5b88\u98ce\u683c"),
                    12.0f,
                    INK_SECONDARY,
                    500
                );
                sl.setPadding(0, dp(activity, 8), 0, dp(activity, 4));
                styleCard.addView(sl);

                StyleChoice sc = new StyleChoice(
                    activity,
                    playStylesObj.getJSONArray(i == 0 ? "attack" : "defense"),
                    initialPlayStyle.getInt(i)
                );
                styleChoices[i] = sc;
                styleCard.addView(sc.view, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(activity, 42)));
            }
            TextView styleNote = makeText(
                activity,
                en
                    ? "Both slots can be edited independently. Select No Style to clear a slot."
                    : "\u4e24\u69fd\u72ec\u7acb\u4fee\u6539\uff1b\u9009\u62e9\u65e0\u98ce\u683c\u53ef\u6e05\u9664\u6b64\u69fd\u3002",
                11.3f,
                INK_TERTIARY,
                400
            );
            styleNote.setPadding(0, dp(activity, 7), 0, 0);
            styleCard.addView(styleNote);
        } else {
            TextView lockedNote = makeText(
                activity,
                en ? "Special playing style format detected; original data preserved." : "\u73b0\u6709\u98ce\u683c\u4f7f\u7528\u7279\u6b8a\u683c\u5f0f\uff0c\u4fdd\u6301\u539f\u6570\u636e\u3002",
                12.0f,
                INK_SECONDARY,
                400
            );
            lockedNote.setPadding(0, dp(activity, 6), 0, 0);
            styleCard.addView(lockedNote);
        }
        tabContainers[1].addView(styleCard, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 10)));

        // --- TAB 2: Body, Foot Dominance, Banner & 3D Face Editor ---
        BodyEditor bodyEditor = new BodyEditor(player);
        bodyEditor.attach(activity, tabContainers[2]);
        bodyEditor.setJumping(developmentDraft.ability(39));

        BannerEditor bannerEditor = new BannerEditor(player);
        bannerEditor.attach(activity, tabContainers[2]);

        FaceEditorPanel.attachQuickLaunchCard(activity, tabContainers[2], player);

        // --- TAB 3: Custom Hybrid Skills (ARM64) + Dynamic Skills (SkillEditor preserved intact!) ---
        SkillEditor skillEditor = new SkillEditor(player, schema);
        LinearLayout skillEditorHost = new LinearLayout(activity);
        skillEditorHost.setOrientation(LinearLayout.VERTICAL);
        skillEditor.attach(activity, skillEditorHost);

        View customSkillsCard = buildCustomHybridSkillsCard(activity, skillEditor, onSkillsTabVisible);
        tabContainers[3].addView(
            customSkillsCard,
            marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 4), 0, dp(activity, 8))
        );
        tabContainers[3].addView(
            skillEditorHost,
            new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT)
        );

        // --- TAB 4: Boosters (BoosterDraft) ---
        final BoosterDraft boosterDraft = new BoosterDraft(activity, player, schema);
        tabContainers[4].addView(boosterDraft.view);

        // Select initial tab 0
        selectTab(activity, tabContainers, tabButtons, 0);

        // 5. Sticky Bottom Action Bar
        View footRule = new View(activity);
        footRule.setBackgroundColor(BORDER_HAIRLINE);
        root.addView(footRule, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(activity, 1))));

        LinearLayout footer = new LinearLayout(activity);
        footer.setOrientation(LinearLayout.HORIZONTAL);
        footer.setGravity(Gravity.CENTER_VERTICAL);
        footer.setBackgroundColor(SURFACE_PRIMARY);
        footer.setPadding(
            dp(activity, landscape ? 10 : 12),
            dp(activity, landscape ? 4 : 10),
            dp(activity, landscape ? 10 : 12),
            dp(activity, landscape ? 4 : 10)
        );

        int footerBtnH = dp(activity, landscape ? 32 : 44);
        Button footerBack = action(activity, en ? "Back to List" : "\u8fd4\u56de\u5217\u8868");
        if (landscape) {
            footerBack.setTextSize(11.8f);
            footerBack.setPadding(dp(activity, 10), dp(activity, 3), dp(activity, 10), dp(activity, 3));
        }
        footerBack.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                backToList.run();
            }
        });
        footer.addView(footerBack, marginLp(0, footerBtnH, 0, 0, dp(activity, 8), 0));
        ((LinearLayout.LayoutParams) footerBack.getLayoutParams()).weight = 0.85f;

        final Button reviewBtn = makeGoldButton(activity, en ? "Review & Save Changes" : "\u6838\u5bf9\u4fee\u6539");
        if (landscape) {
            reviewBtn.setTextSize(12.2f);
            reviewBtn.setPadding(dp(activity, 12), dp(activity, 3), dp(activity, 12), dp(activity, 3));
        }
        LinearLayout.LayoutParams revLp = new LinearLayout.LayoutParams(0, footerBtnH, 1.45f);
        footer.addView(reviewBtn, revLp);
        root.addView(footer);

        final boolean styleEditableFinal = playStyleEditable;
        reviewBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                try {
                    JSONObject changes = new JSONObject();
                    JSONObject devChanges = developmentDraft.changes();
                    if (devChanges != null) {
                        changes.put("development", devChanges);
                    }
                    if (mainPosSpinner.getSelectedItemPosition() != player.optInt("position")) {
                        changes.put("position", mainPosSpinner.getSelectedItemPosition());
                    }
                    JSONObject aptDiff = new JSONObject();
                    for (int i = 0; i < positionDraft.values.length; i++) {
                        if (positionDraft.values[i] != initialAptitudes.optInt(i)) {
                            aptDiff.put(String.valueOf(i + 1), positionDraft.values[i]);
                        }
                    }
                    if (aptDiff.length() > 0) {
                        changes.put("aptitudes", aptDiff);
                    }
                    if (selectedCondition[0] != 0 && selectedCondition[0] != initialCondition) {
                        changes.put("condition", selectedCondition[0]);
                    }
                    if (styleEditableFinal
                        && (styleChoices[0].value() != initialPlayStyle.optInt(0)
                            || styleChoices[1].value() != initialPlayStyle.optInt(1))) {
                        changes.put(
                            "play_style",
                            new JSONArray((Collection) Arrays.asList(
                                Integer.valueOf(styleChoices[0].value()),
                                Integer.valueOf(styleChoices[1].value())
                            ))
                        );
                    }

                    // Apply live custom sub-editors (BodyEditor, BannerEditor, SkillEditor)
                    if (BodyEditor.current != null) {
                        BodyEditor.current.applyChanges(changes);
                    }
                    if (BannerEditor.current != null) {
                        BannerEditor.current.applyChanges(changes);
                    }
                    if (SkillEditor.current != null) {
                        SkillEditor.current.applyChanges(changes);
                    }

                    final JSONObject payload = new JSONObject()
                        .put("id", player.getString("id"))
                        .put("serial", player.getInt("serial"))
                        .put("changes", changes);

                    JSONArray boosterChanges = boosterDraft.changes();
                    if (boosterChanges != null) {
                        payload.put("boosters", boosterChanges);
                    }

                    if (changes.length() == 0 && boosterChanges == null) {
                        Toast.makeText(
                            activity,
                            loc("No fields modified yet.", "\u5c1a\u672a\u4fee\u6539\u4efb\u4f55\u5b57\u6bb5"),
                            Toast.LENGTH_SHORT
                        ).show();
                        return;
                    }

                    call(activity, "editor_preview", payload.toString(), new Result() {
                        @Override
                        public void accept(JSONObject previewResp) throws Exception {
                            showDiffConfirmation(activity, payload, player, schema, dialogRef[0], reviewBtn, selection, previewResp);
                        }
                    });
                } catch (Exception e) {
                    showError(activity, e);
                }
            }
        });

        dialogRef[0] = createStudioDialog(activity, root, backToList);
    }

    private static View buildCustomHybridSkillsCard(
        final Activity activity,
        final SkillEditor skillEditor,
        final Runnable[] outSyncRef
    ) {
        final boolean en = UiStrings.isEnglish();
        LinearLayout card = makeCard(activity, true);

        // Header Row + Native ARM64 Status Pill
        LinearLayout headerRow = new LinearLayout(activity);
        headerRow.setOrientation(LinearLayout.HORIZONTAL);
        headerRow.setGravity(Gravity.CENTER_VERTICAL);

        View headerTitle = makeSectionHeader(
            activity,
            en ? "CUSTOM HYBRID SKILLS (ARM64)" : "\u81ea\u5b9a\u4e49\u6df7\u5408\u7279\u6280 (ARM64)"
        );
        headerRow.addView(headerTitle, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        boolean nativeAvail = HayoNative.isAvailable();
        String hookStatus = nativeAvail ? HayoNative.getCustomSkillsStatus() : "";
        boolean hooksLive = nativeAvail && hookStatus != null && hookStatus.contains("\"installed\":true");
        TextView nativePill = makePill(
            activity,
            hooksLive ? "ARM64 LIVE" : (nativeAvail ? "ARM64 READY" : "NATIVE OFF"),
            hooksLive ? STATE_READY_BG : (nativeAvail ? ACCENT_GOLD_TINT : SURFACE_INSET),
            hooksLive ? STATE_READY_BORDER : (nativeAvail ? BORDER_GOLD_SUBTLE : BORDER_HAIRLINE),
            hooksLive ? STATE_READY_TEXT : (nativeAvail ? ACCENT_GOLD_LIGHT : INK_SECONDARY),
            9.5f
        );
        headerRow.addView(nativePill);
        card.addView(headerRow);

        TextView intro = makeText(
            activity,
            en
                ? "Toggle any of the 5 HAYO hybrid Show Time skills into this player's Innate Skills. Expanded automatically by libhayo_gateway.so during matches."
                : "\u4e00\u952e\u4e3a\u8be5\u7403\u5458\u5f00\u5173 5 \u9879 HAYO \u6df7\u5408\u7279\u6280\uff08\u5199\u5165\u56fa\u6709\u6280\u80fd\uff09\uff0c\u6bd4\u8d5b\u4e2d\u7531 libhayo_gateway.so \u81ea\u52a8\u5c55\u5f00\u751f\u6548\u3002",
            11.3f,
            INK_SECONDARY,
            400
        );
        intro.setLineSpacing(0f, 1.24f);
        intro.setPadding(0, dp(activity, 5), 0, dp(activity, 8));
        card.addView(intro);

        final Button[] toggleButtons = new Button[CUSTOM_HYBRID_IDS.length];
        final Runnable refreshAllPills = new Runnable() {
            @Override
            public void run() {
                for (int i = 0; i < CUSTOM_HYBRID_IDS.length; i++) {
                    Button btn = toggleButtons[i];
                    if (btn == null) {
                        continue;
                    }
                    boolean on = skillEditor != null
                        && skillEditor.selectedInnateSkills != null
                        && skillEditor.selectedInnateSkills.contains(Integer.valueOf(CUSTOM_HYBRID_IDS[i]));
                    btn.setText(on ? (en ? "ACTIVE" : "\u5df2\u542f\u7528") : (en ? "EQUIP" : "\u672a\u88c5\u5907"));
                    btn.setTextColor(on ? STATE_READY_TEXT : INK_SECONDARY);
                    btn.setTypeface(makeTypeface(on ? 700 : 600));
                    btn.setBackground(makeRippleSurface(
                        activity,
                        on ? STATE_READY_BG : SURFACE_ELEVATED,
                        on ? STATE_READY_BORDER : BORDER_HAIRLINE,
                        7
                    ));
                }
            }
        };
        if (outSyncRef != null && outSyncRef.length > 0) {
            outSyncRef[0] = refreshAllPills;
        }

        for (int i = 0; i < CUSTOM_HYBRID_IDS.length; i++) {
            final int idx = i;
            final int skillId = CUSTOM_HYBRID_IDS[i];

            LinearLayout row = new LinearLayout(activity);
            row.setOrientation(LinearLayout.HORIZONTAL);
            row.setGravity(Gravity.CENTER_VERTICAL);
            row.setPadding(dp(activity, 10), dp(activity, 9), dp(activity, 10), dp(activity, 9));
            row.setBackground(roundedRect(
                i % 2 == 0 ? SURFACE_INSET : SURFACE_PRIMARY,
                BORDER_SUBTLE,
                dp(activity, 9),
                Math.max(1, dp(activity, 1))
            ));

            LinearLayout textCol = new LinearLayout(activity);
            textCol.setOrientation(LinearLayout.VERTICAL);

            LinearLayout nameLine = new LinearLayout(activity);
            nameLine.setOrientation(LinearLayout.HORIZONTAL);
            nameLine.setGravity(Gravity.CENTER_VERTICAL);
            TextView nameTv = makeText(
                activity,
                en ? CUSTOM_HYBRID_NAMES_EN[i] : CUSTOM_HYBRID_NAMES_ZH[i],
                13.0f,
                INK_PRIMARY,
                700
            );
            nameLine.addView(nameTv);
            TextView metaPill = makePill(
                activity,
                CUSTOM_HYBRID_META[i],
                ACCENT_GOLD_TINT,
                BORDER_GOLD_SUBTLE,
                ACCENT_GOLD_LIGHT,
                9.2f
            );
            nameLine.addView(
                metaPill,
                marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, 6), 0, 0, 0)
            );
            textCol.addView(nameLine);

            TextView descTv = makeText(activity, CUSTOM_HYBRID_DESCS_EN[i], 10.7f, INK_SECONDARY, 400);
            descTv.setLineSpacing(0f, 1.22f);
            descTv.setPadding(0, dp(activity, 3), dp(activity, 8), 0);
            textCol.addView(descTv);

            row.addView(textCol, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

            Button toggleBtn = action(activity, "");
            toggleBtn.setTextSize(11.0f);
            toggleBtn.setPadding(dp(activity, 8), dp(activity, 4), dp(activity, 8), dp(activity, 4));
            toggleButtons[i] = toggleBtn;

            View.OnClickListener toggleAction = new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    if (skillEditor == null || skillEditor.selectedInnateSkills == null) {
                        return;
                    }
                    Integer boxed = Integer.valueOf(skillId);
                    if (skillEditor.selectedInnateSkills.contains(boxed)) {
                        skillEditor.selectedInnateSkills.remove(boxed);
                    } else {
                        skillEditor.selectedInnateSkills.add(boxed);
                    }
                    refreshAllPills.run();
                    syncSkillEditorInnateSummary(skillEditor);
                }
            };
            toggleBtn.setOnClickListener(toggleAction);
            row.setClickable(true);
            row.setOnClickListener(toggleAction);
            row.addView(toggleBtn, new LinearLayout.LayoutParams(dp(activity, 76), dp(activity, 34)));

            card.addView(
                row,
                marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 6))
            );
        }
        refreshAllPills.run();

        // Omega Finisher Super Blitz Curler 3-Preset Live Selector
        View div = new View(activity);
        div.setBackgroundColor(BORDER_GOLD_SUBTLE);
        card.addView(
            div,
            marginLp(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(activity, 1)), 0, dp(activity, 6), 0, dp(activity, 10))
        );

        LinearLayout blitzHeaderRow = new LinearLayout(activity);
        blitzHeaderRow.setOrientation(LinearLayout.HORIZONTAL);
        blitzHeaderRow.setGravity(Gravity.CENTER_VERTICAL);

        TextView blitzTitle = makeText(
            activity,
            en ? "SUPER BLITZ CURLER PRESET" : "\u8d85\u7ea7\u95ea\u7535\u5f27\u7ebf\u9884\u8bbe",
            10.8f,
            ACCENT_GOLD_LIGHT,
            700
        );
        blitzTitle.setLetterSpacing(0.08f);
        blitzHeaderRow.addView(blitzTitle, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        TextView blitzGatePill = makePill(
            activity,
            en ? "OMEGA FINISHER ONLY" : "\u4ec5\u7ec8\u6781\u7ec8\u7ed3\u8005\u751f\u6548",
            ACCENT_GOLD_TINT,
            BORDER_GOLD_SUBTLE,
            ACCENT_GOLD_LIGHT,
            9.0f
        );
        blitzHeaderRow.addView(blitzGatePill);
        card.addView(blitzHeaderRow);

        final int[] presetModes = new int[]{
            HayoNative.SUPER_BLITZ_MODE_STANDARD,
            HayoNative.SUPER_BLITZ_MODE_SUPER,
            HayoNative.SUPER_BLITZ_MODE_MAX
        };
        final String[] presetLabels = en
            ? new String[]{"Standard", "Super Blitz", "Max Curve + Dip"}
            : new String[]{"\u6807\u51c6\u6a21\u5f0f", "\u8d85\u7ea7\u95ea\u7535", "\u6781\u9650\u5f27\u7ebf+\u6025\u5760"};
        final String[] presetSubtitles = en
            ? new String[]{
                "Pure 8\u00d7 Show Time stack \u00b7 Vanilla ball physics",
                "Recommended \u00b7 Gauge 20% \u00b7 +12m \u00b7 2.5\u00d7 Dip \u00b7 1.45\u00d7 Curve \u00b7 70% Tighter Aim",
                "Gauge 20% \u00b7 +14m \u00b7 2.85\u00d7 Dip \u00b7 1.65\u00d7 Curve \u00b7 Laser Aim"
            }
            : new String[]{
                "\u7eaf 8 \u9879 Show Time \u53e0\u5c42 \u00b7 \u539f\u7248\u5c04\u95e8\u7269\u7406",
                "\u63a8\u8350 \u00b7 \u84c4\u529b 20% \u00b7 +12m \u00b7 2.5\u00d7 \u6025\u5760 \u00b7 1.45\u00d7 \u5f27\u7ebf \u00b7 \u51c6\u5ea6 +70%",
                "\u84c4\u529b 20% \u00b7 +14m \u00b7 2.85\u00d7 \u6025\u5760 \u00b7 1.65\u00d7 \u5f27\u7ebf \u00b7 \u6fc0\u5149\u51c6\u5ea6"
            };
        final Button[] blitzButtons = new Button[presetModes.length];

        final int savedMode = loadOrMigrateSuperBlitzMode(activity, hooksLive);
        final int[] activeIdx = new int[]{savedMode};

        final LinearLayout specBox = new LinearLayout(activity);
        specBox.setOrientation(LinearLayout.VERTICAL);
        specBox.setPadding(dp(activity, 10), dp(activity, 7), dp(activity, 10), dp(activity, 7));

        final TextView specSubtitleTv = makeText(activity, presetSubtitles[savedMode], 11.4f, INK_PRIMARY, 600);
        specSubtitleTv.setFontFeatureSettings("tnum");
        specSubtitleTv.setLineSpacing(0f, 1.22f);
        specBox.addView(specSubtitleTv);

        final TextView blitzStatusTv = makeText(activity, "", 10.8f, INK_SECONDARY, 500);
        blitzStatusTv.setFontFeatureSettings("tnum");
        blitzStatusTv.setPadding(0, dp(activity, 3), 0, 0);
        specBox.addView(blitzStatusTv);

        final Runnable paintBlitzPresets = new Runnable() {
            @Override
            public void run() {
                int cur = activeIdx[0];
                for (int i = 0; i < presetModes.length; i++) {
                    boolean active = i == cur;
                    blitzButtons[i].setBackground(makeRippleSurface(
                        activity,
                        active ? ACCENT_GOLD_TINT : SURFACE_ELEVATED,
                        active ? ACCENT_GOLD : BORDER_HAIRLINE,
                        8
                    ));
                    blitzButtons[i].setTextColor(active ? ACCENT_GOLD_LIGHT : INK_SOFT);
                    blitzButtons[i].setTypeface(makeTypeface(active ? 700 : 500));
                }
                boolean blitzOn = cur != HayoNative.SUPER_BLITZ_MODE_STANDARD;
                specBox.setBackground(roundedRect(
                    SURFACE_INSET,
                    blitzOn ? BORDER_GOLD_SUBTLE : BORDER_SUBTLE,
                    dp(activity, 8),
                    Math.max(1, dp(activity, 1))
                ));
                specSubtitleTv.setText(presetSubtitles[cur]);
                specSubtitleTv.setTextColor(blitzOn ? ACCENT_GOLD_LIGHT : INK_SOFT);
            }
        };

        LinearLayout blitzRow = new LinearLayout(activity);
        blitzRow.setOrientation(LinearLayout.HORIZONTAL);
        for (int i = 0; i < presetModes.length; i++) {
            final int idx = i;
            final int mode = presetModes[i];
            Button b = action(activity, presetLabels[i]);
            b.setTextSize(11.4f);
            b.setSingleLine(true);
            b.setEllipsize(TextUtils.TruncateAt.END);
            b.setPadding(dp(activity, 6), dp(activity, 5), dp(activity, 6), dp(activity, 5));
            blitzButtons[i] = b;
            b.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    activeIdx[0] = idx;
                    paintBlitzPresets.run();
                    String cfgJson = HayoNative.buildSuperBlitzConfigJson(mode);
                    persistSuperBlitzPreset(activity, mode, cfgJson);
                    String resp = HayoNative.tryUpdateCustomSkills(cfgJson);
                    String modeLabel = presetLabels[idx];
                    if (resp != null && resp.contains("\"ok\":true")) {
                        blitzStatusTv.setTextColor(STATE_READY_TEXT);
                        blitzStatusTv.setText(en
                            ? ("ARM64 Live \u00b7 " + modeLabel + " applied immediately")
                            : ("ARM64 \u5df2\u5b9e\u65f6\u751f\u6548 \u00b7 " + modeLabel));
                    } else if (HayoNative.isAvailable() && resp != null && resp.contains("not installed yet")) {
                        blitzStatusTv.setTextColor(ACCENT_GOLD_LIGHT);
                        blitzStatusTv.setText(en
                            ? ("Saved " + modeLabel + " \u00b7 Activates automatically on match launch")
                            : ("\u5df2\u4fdd\u5b58 " + modeLabel + " \u00b7 \u8fdb\u5165\u6bd4\u8d5b\u540e\u81ea\u52a8\u751f\u6548"));
                    } else if (!HayoNative.isAvailable()) {
                        blitzStatusTv.setTextColor(INK_SECONDARY);
                        blitzStatusTv.setText(en
                            ? ("Saved " + modeLabel + " \u00b7 Pending libhayo_gateway.so")
                            : ("\u5df2\u4fdd\u5b58 " + modeLabel + " \u00b7 \u7b49\u5f85 libhayo_gateway.so"));
                    } else {
                        blitzStatusTv.setTextColor(ACCENT_GOLD_LIGHT);
                        blitzStatusTv.setText(en
                            ? ("Saved " + modeLabel + " (" + resp + ")")
                            : ("\u5df2\u4fdd\u5b58 " + modeLabel));
                    }
                }
            });
            LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(0, dp(activity, 36), 1.0f);
            if (i > 0) {
                lp.leftMargin = dp(activity, 6);
            }
            blitzRow.addView(b, lp);
        }
        card.addView(blitzRow, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 7), 0, 0));
        card.addView(specBox, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 7), 0, 0));
        paintBlitzPresets.run();

        String initLabel = presetLabels[activeIdx[0]];
        blitzStatusTv.setText(en
            ? ("Active Preset: " + initLabel + " \u00b7 Zero AI effect (THAMES Match 69 gate)")
            : ("\u5f53\u524d\u9884\u8bbe\uff1a" + initLabel + " \u00b7 \u4ec5\u9650\u7ec8\u6781\u7ec8\u7ed3\u8005\uff0c\u4e0d\u5f71\u54cd AI"));

        return card;
    }

    private static int loadOrMigrateSuperBlitzMode(Activity activity, boolean hooksLive) {
        try {
            SharedPreferences prefs = activity.getSharedPreferences(CUSTOM_SKILLS_PREFS, 0);
            boolean hasBlitzKey = prefs.contains(CUSTOM_SKILLS_KEY_BLITZ_MODE);
            int stored = hasBlitzKey
                ? prefs.getInt(CUSTOM_SKILLS_KEY_BLITZ_MODE, HayoNative.SUPER_BLITZ_MODE_DEFAULT)
                : HayoNative.SUPER_BLITZ_MODE_DEFAULT;
            int resolved = HayoNative.resolveSuperBlitzMode(hasBlitzKey, stored);
            if (!hasBlitzKey) {
                // Clean upgrade from legacy v42b shot_power_mult=1.25 -> Super Blitz (mode 1)
                String migratedJson = HayoNative.buildSuperBlitzConfigJson(resolved);
                persistSuperBlitzPreset(activity, resolved, migratedJson);
                if (hooksLive) {
                    HayoNative.tryUpdateCustomSkills(migratedJson);
                }
            }
            return resolved;
        } catch (Throwable ignored) {
            return HayoNative.SUPER_BLITZ_MODE_DEFAULT;
        }
    }

    private static void persistSuperBlitzPreset(Activity activity, int mode, String configJson) {
        int safeMode = HayoNative.clampSuperBlitzMode(mode);
        float mult = HayoNative.superBlitzShotPowerMult(safeMode);
        try {
            activity.getSharedPreferences(CUSTOM_SKILLS_PREFS, 0)
                .edit()
                .putInt(CUSTOM_SKILLS_KEY_BLITZ_MODE, safeMode)
                .putFloat(CUSTOM_SKILLS_KEY_SHOT_MULT, mult)
                .apply();
        } catch (Throwable ignored) {
        }
        try {
            File dir = new File(activity.getFilesDir(), "embedded-gateway");
            if (dir.isDirectory() || dir.mkdirs()) {
                File out = new File(dir, "custom_skills_config.json");
                FileOutputStream fos = new FileOutputStream(out, false);
                try {
                    fos.write(configJson.getBytes(StandardCharsets.UTF_8));
                    fos.flush();
                } finally {
                    fos.close();
                }
            }
        } catch (Throwable ignored) {
        }
    }

    private static void syncSkillEditorInnateSummary(SkillEditor skillEditor) {
        if (skillEditor == null || skillEditor.innateSummaryView == null || skillEditor.selectedInnateSkills == null) {
            return;
        }
        boolean en = UiStrings.isEnglish();
        int total = skillEditor.selectedInnateSkills.size();
        if (total == 0) {
            skillEditor.innateSummaryView.setText("No active innate skills yet.");
            return;
        }
        StringBuilder sb = new StringBuilder();
        sb.append("Active Innate Skills (").append(total).append("):\n");
        int shown = 0;
        if (skillEditor.catalogIds != null && skillEditor.catalogLabels != null) {
            int len = Math.min(skillEditor.catalogIds.length, skillEditor.catalogLabels.length);
            for (int i = 0; i < len; i++) {
                int id = skillEditor.catalogIds[i];
                if (skillEditor.selectedInnateSkills.contains(Integer.valueOf(id))) {
                    if (shown > 0) {
                        sb.append(", ");
                    }
                    String hybrid = customHybridSkillName(id, en);
                    sb.append(hybrid != null ? hybrid : UiStrings.t(skillEditor.catalogLabels[i]));
                    shown++;
                    if (shown >= 8 && total > 8) {
                        sb.append("... +").append(total - shown).append(" more");
                        break;
                    }
                }
            }
        }
        if (shown < 8) {
            for (int i = 0; i < CUSTOM_HYBRID_IDS.length; i++) {
                int id = CUSTOM_HYBRID_IDS[i];
                if (!skillEditor.selectedInnateSkills.contains(Integer.valueOf(id))) {
                    continue;
                }
                boolean inCatalog = false;
                if (skillEditor.catalogIds != null) {
                    for (int j = 0; j < skillEditor.catalogIds.length; j++) {
                        if (skillEditor.catalogIds[j] == id) {
                            inCatalog = true;
                            break;
                        }
                    }
                }
                if (!inCatalog) {
                    if (shown > 0) {
                        sb.append(", ");
                    }
                    sb.append(en ? CUSTOM_HYBRID_NAMES_EN[i] : CUSTOM_HYBRID_NAMES_ZH[i]);
                    shown++;
                    if (shown >= 8 && total > 8) {
                        sb.append("... +").append(total - shown).append(" more");
                        break;
                    }
                }
            }
        }
        skillEditor.innateSummaryView.setText(sb.toString());
    }

    static String[] resolveTabNames(boolean english, boolean landscape) {
        if (english) {
            return landscape
                ? new String[]{"Stats & Level", "Position & Style", "Body & Look", "Skills", "Boosters"}
                : new String[]{"Stats", "Position", "Body & Look", "Skills", "Boosters"};
        }
        return landscape
            ? new String[]{"\u80fd\u529b\u4e0e\u57f9\u517b", "\u4f4d\u7f6e\u4e0e\u98ce\u683c", "\u4f53\u578b\u4e0e\u5916\u89c2", "\u6280\u80fd\u914d\u7f6e", "\u589e\u80fd\u65b9\u6848"}
            : new String[]{"\u80fd\u529b", "\u4f4d\u7f6e", "\u4f53\u578b\u5916\u89c2", "\u6280\u80fd", "\u589e\u80fd"};
    }

    private static void scrollTabIntoView(final HorizontalScrollView tabScroll, final View tabButton) {
        if (tabScroll == null || tabButton == null) {
            return;
        }
        tabScroll.post(new Runnable() {
            @Override
            public void run() {
                int viewportWidth = tabScroll.getWidth() - tabScroll.getPaddingLeft() - tabScroll.getPaddingRight();
                if (viewportWidth <= 0) {
                    return;
                }
                int targetX = tabButton.getLeft() - (viewportWidth - tabButton.getWidth()) / 2;
                tabScroll.smoothScrollTo(Math.max(0, targetX), 0);
            }
        });
    }

    private static void selectTab(Activity activity, LinearLayout[] containers, Button[] buttons, int activeIdx) {
        for (int i = 0; i < containers.length; i++) {
            boolean active = i == activeIdx;
            containers[i].setVisibility(active ? View.VISIBLE : View.GONE);
            buttons[i].setSelected(active);
            if (active) {
                buttons[i].setBackground(makeGoldCtaDrawable(activity, 7));
                buttons[i].setTextColor(ACCENT_GOLD_INK);
                buttons[i].setTypeface(makeTypeface(700));
            } else {
                buttons[i].setBackground(makeRippleSurface(activity, SURFACE_ELEVATED, BORDER_SUBTLE, 7));
                buttons[i].setTextColor(INK_SECONDARY);
                buttons[i].setTypeface(makeTypeface(500));
            }
        }
    }

    private static void paintCondition(Activity activity, Button[] buttons, int[] values, int current) {
        for (int i = 0; i < buttons.length; i++) {
            boolean active = values[i] == current;
            buttons[i].setSelected(active);
            if (active) {
                boolean topForm = values[i] == 4;
                buttons[i].setBackground(makeRippleSurface(
                    activity,
                    topForm ? STATE_READY_BG : ACCENT_GOLD_TINT,
                    topForm ? STATE_READY : ACCENT_GOLD,
                    8
                ));
                buttons[i].setTextColor(topForm ? STATE_READY_TEXT : ACCENT_GOLD_LIGHT);
                buttons[i].setTypeface(makeTypeface(700));
            } else {
                buttons[i].setBackground(makeRippleSurface(activity, SURFACE_ELEVATED, BORDER_HAIRLINE, 8));
                buttons[i].setTextColor(INK_SOFT);
                buttons[i].setTypeface(makeTypeface(600));
            }
            buttons[i].setAlpha(current == 0 ? 0.85f : 1.0f);
        }
    }

    // =========================================================================
    // Screen 4: Review Diff & Save Confirmation
    // =========================================================================

    private static void showDiffConfirmation(
        final Activity activity,
        final JSONObject payload,
        JSONObject player,
        JSONObject schema,
        final Dialog editorDialog,
        final Button editorReviewBtn,
        final Selection selection,
        JSONObject previewResp
    ) throws Exception {
        final boolean en = UiStrings.isEnglish();
        final boolean landscape = isLandscape(activity);
        payload.put("token", previewResp.getString("token"));
        if (!previewResp.getBoolean("changed")) {
            Toast.makeText(
                activity,
                en ? "Values are unchanged; nothing to save." : "\u6570\u636e\u76f8\u540c\uff0c\u65e0\u9700\u4fee\u6539",
                Toast.LENGTH_SHORT
            ).show();
            return;
        }

        JSONArray diff = previewResp.getJSONArray("diff");

        final LinearLayout root = new LinearLayout(activity);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG_CANVAS);

        final Dialog[] diffDialogRef = new Dialog[1];
        final Runnable closeDiff = new Runnable() {
            @Override
            public void run() {
                safeDismiss(diffDialogRef[0]);
                editorReviewBtn.setEnabled(true);
            }
        };

        // Top Bar
        LinearLayout topBar = new LinearLayout(activity);
        topBar.setOrientation(LinearLayout.HORIZONTAL);
        topBar.setGravity(Gravity.CENTER_VERTICAL);
        topBar.setBackgroundColor(SURFACE_PRIMARY);
        topBar.setPadding(dp(activity, 12), dp(activity, landscape ? 5 : 10), dp(activity, 12), dp(activity, landscape ? 5 : 10));

        Button backBtn = makeChipAction(activity, en ? "\u2190 Back" : "\u2190 \u8fd4\u56de\u7f16\u8f91", false);
        if (landscape) {
            backBtn.setTextSize(11.2f);
            backBtn.setPadding(dp(activity, 9), dp(activity, 3), dp(activity, 9), dp(activity, 3));
        }
        backBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                closeDiff.run();
            }
        });
        topBar.addView(backBtn, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, dp(activity, landscape ? 30 : 34), 0, 0, dp(activity, 10), 0));

        TextView titleTv = makeText(
            activity,
            en ? ("Confirm " + diff.length() + " Changes") : ("\u786e\u8ba4 " + diff.length() + " \u9879\u4fee\u6539"),
            landscape ? 14.5f : 16.0f,
            INK_PRIMARY,
            700
        );
        topBar.addView(titleTv, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));
        root.addView(topBar);

        View rule = new View(activity);
        rule.setBackgroundColor(BORDER_HAIRLINE);
        root.addView(rule, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(activity, 1))));

        // Scrollable Diff List
        ScrollView sv = new ScrollView(activity);
        sv.setFillViewport(true);
        LinearLayout body = new LinearLayout(activity);
        body.setOrientation(LinearLayout.VERTICAL);
        body.setPadding(dp(activity, 14), dp(activity, 12), dp(activity, 14), dp(activity, 16));

        // Player Summary Strip
        LinearLayout playerStrip = makeCard(activity, true);
        playerStrip.addView(makeText(activity, player.optString("name"), 16.0f, INK_PRIMARY, 700));
        TextView subId = makeText(
            activity,
            "ID " + player.optString("id") + " \u00b7 #" + player.optInt("serial"),
            11.8f,
            INK_SECONDARY,
            500
        );
        subId.setFontFeatureSettings("tnum");
        subId.setPadding(0, dp(activity, 3), 0, 0);
        playerStrip.addView(subId);
        body.addView(playerStrip, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 10)));

        for (int i = 0; i < diff.length(); i++) {
            JSONObject item = diff.getJSONObject(i);
            String field = item.getString("field");
            String label = UiStrings.t(item.getString("label"));
            String before = diffValue(field, item.get("before"), schema);
            String after = diffValue(field, item.get("after"), schema);

            LinearLayout diffCard = new LinearLayout(activity);
            diffCard.setOrientation(LinearLayout.VERTICAL);
            diffCard.setPadding(dp(activity, 12), dp(activity, 10), dp(activity, 12), dp(activity, 10));
            diffCard.setBackground(roundedRect(SURFACE_ELEVATED, BORDER_HAIRLINE, dp(activity, 10), Math.max(1, dp(activity, 1))));

            diffCard.addView(makeText(activity, label, 11.5f, INK_SECONDARY, 600));

            TextView beforeTv = makeText(activity, before, 12.8f, INK_SOFT, 400);
            beforeTv.setPadding(0, dp(activity, 4), 0, dp(activity, 2));
            diffCard.addView(beforeTv);

            TextView afterTv = makeText(activity, "\u2192  " + after, 13.5f, ACCENT_GOLD_LIGHT, 700);
            diffCard.addView(afterTv);

            body.addView(diffCard, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 8)));
        }

        // Safety Notice Strip
        LinearLayout noticeBox = new LinearLayout(activity);
        noticeBox.setOrientation(LinearLayout.HORIZONTAL);
        noticeBox.setPadding(dp(activity, 12), dp(activity, 10), dp(activity, 12), dp(activity, 10));
        noticeBox.setBackground(roundedRect(STATE_READY_BG, STATE_READY_BORDER, dp(activity, 10), Math.max(1, dp(activity, 1))));
        TextView noticeTv = makeText(
            activity,
            en
                ? "Auto-backup is created before saving. Level, progression points, and records are saved together; match stats and Game Plan are preserved."
                : "\u4fdd\u5b58\u524d\u81ea\u52a8\u5907\u4efd\uff1b\u7b49\u7ea7\u3001\u57f9\u517b\u70b9\u4e0e\u57f9\u517b\u8bb0\u5f55\u4e00\u8d77\u4fdd\u5b58\uff1b\u6bd4\u8d5b\u7edf\u8ba1\u548c\u6bd4\u8d5b\u8ba1\u5212\u4fdd\u6301\u3002\u53c2\u8003\u603b\u8bc4\u4ee5\u6e38\u620f\u5185\u8ba1\u7b97\u4e3a\u51c6\u3002",
            11.5f,
            STATE_READY_TEXT,
            400
        );
        noticeTv.setLineSpacing(0f, 1.28f);
        noticeBox.addView(noticeTv);
        body.addView(noticeBox, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 4), 0, 0));

        sv.addView(body);
        root.addView(sv, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1.0f));

        // Sticky Footer
        View fRule = new View(activity);
        fRule.setBackgroundColor(BORDER_HAIRLINE);
        root.addView(fRule, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, Math.max(1, dp(activity, 1))));

        LinearLayout footer = new LinearLayout(activity);
        footer.setOrientation(LinearLayout.HORIZONTAL);
        footer.setGravity(Gravity.CENTER_VERTICAL);
        footer.setBackgroundColor(SURFACE_PRIMARY);
        footer.setPadding(dp(activity, 12), dp(activity, landscape ? 5 : 10), dp(activity, 12), dp(activity, landscape ? 5 : 10));

        int diffFooterBtnH = dp(activity, landscape ? 34 : 44);
        Button cancelBtn = action(activity, en ? "Back to Edit" : "\u8fd4\u56de\u7f16\u8f91");
        if (landscape) {
            cancelBtn.setTextSize(11.8f);
            cancelBtn.setPadding(dp(activity, 10), dp(activity, 3), dp(activity, 10), dp(activity, 3));
        }
        cancelBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                closeDiff.run();
            }
        });
        LinearLayout.LayoutParams cLp = new LinearLayout.LayoutParams(0, diffFooterBtnH, 0.9f);
        cLp.rightMargin = dp(activity, 8);
        footer.addView(cancelBtn, cLp);

        final Button saveBtn = makeGoldButton(activity, en ? "Backup & Save" : "\u5907\u4efd\u5e76\u4fdd\u5b58");
        if (landscape) {
            saveBtn.setTextSize(12.2f);
            saveBtn.setPadding(dp(activity, 12), dp(activity, 3), dp(activity, 12), dp(activity, 3));
        }
        footer.addView(saveBtn, new LinearLayout.LayoutParams(0, diffFooterBtnH, 1.4f));
        root.addView(footer);

        editorReviewBtn.setEnabled(false);
        saveBtn.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                saveBtn.setEnabled(false);
                call(activity, "editor_apply", payload.toString(), new Result() {
                    @Override
                    public void accept(JSONObject applyResp) throws Exception {
                        if (applyResp.getBoolean("changed")) {
                            activity.getSharedPreferences("player-editor", 0)
                                .edit()
                                .putString("undo", applyResp.getString("undo"))
                                .commit();
                        }
                        safeDismiss(diffDialogRef[0]);
                        safeDismiss(editorDialog);
                        AlertDialog done = modalBuilder(activity, en ? "Changes Saved" : "\u4fdd\u5b58\u5b8c\u6210")
                            .setMessage(applyResp.getBoolean("changed")
                                ? (en ? "Backed up and saved. Enter the game to verify changes." : "\u5df2\u5907\u4efd\u5e76\u4fdd\u5b58\uff0c\u8fdb\u5165\u6e38\u620f\u68c0\u67e5\u6548\u679c\u3002")
                                : (en ? "Values are identical; nothing changed." : "\u6570\u636e\u76f8\u540c\uff0c\u65e0\u9700\u4fee\u6539\u3002"))
                            .setPositiveButton(en ? "Back to List" : "\u8fd4\u56de\u5217\u8868", new DialogInterface.OnClickListener() {
                                @Override
                                public void onClick(DialogInterface d, int which) {
                                    show(activity, selection);
                                }
                            })
                            .setCancelable(false)
                            .create();
                        showModal(activity, done);
                    }
                }, new Runnable() {
                    @Override
                    public void run() {
                        saveBtn.setEnabled(true);
                    }
                });
            }
        });

        diffDialogRef[0] = createStudioDialog(activity, root, closeDiff);
    }

    // =========================================================================
    // DevelopmentDraft (Stats, Level Cap 1..150 & Progression Allocation)
    // =========================================================================

    static final class DevelopmentDraft {
        final Activity a;
        final boolean available;
        final JSONObject state;
        final JSONArray groups;
        final JSONObject oldAbilities;
        final int initialLevel;
        final int initialLimit;
        final int levelCap;
        final int limitCap;
        final String cardTypeLabel;
        final int budget;
        final int[] counts;
        final int[] original;

        int level;
        int limit;
        boolean binding;

        final LinearLayout view;
        final TextView levelLabel;
        final Button up;
        final Button limitButton;
        final TextView balanceLabel;
        final TextView summary;
        final Button[] plus;
        final Button[] minus;
        final TextView[] countLabels;
        final SeekBar[] sliders;
        final Map<Integer, TextView> values = new LinkedHashMap<Integer, TextView>();
        final Map<Integer, TextView> deltas = new LinkedHashMap<Integer, TextView>();

        DevelopmentDraft(Activity activity, JSONObject player, JSONObject schema) throws Exception {
            this.a = activity;
            final boolean en = UiStrings.isEnglish();
            this.state = player.optJSONObject("development");
            this.groups = schema.getJSONArray("development_groups");
            this.oldAbilities = player.getJSONObject("abilities");
            this.available = this.state != null && this.state.optBoolean("available") && this.groups.length() == 10;

            this.initialLevel = player.optInt("level", 1);
            this.level = this.initialLevel;
            this.initialLimit = player.optInt("level_limit", this.initialLevel);
            this.limit = this.initialLimit;
            this.levelCap = player.optInt("level_cap", EditorForm.DEFAULT_LEVEL_CAP);
            this.limitCap = Math.max(this.levelCap, this.initialLimit);
            this.cardTypeLabel = player.optString("card_type_label", player.optString("card_type", ""));
            this.budget = this.available ? this.state.getInt("budget") : 0;
            this.counts = new int[this.groups.length()];
            this.original = new int[this.groups.length()];

            for (int i = 0; i < this.groups.length(); i++) {
                int c = this.available
                    ? this.state.getJSONObject("counts").getInt(this.groups.getJSONObject(i).getString("key"))
                    : 0;
                this.original[i] = c;
                this.counts[i] = c;
            }

            this.view = new LinearLayout(this.a);
            this.view.setOrientation(LinearLayout.VERTICAL);

            // 1. Level & Points Summary Card
            LinearLayout topCard = makeCard(this.a, true);
            topCard.addView(makeSectionHeader(this.a, en ? "LEVEL & PROGRESSION" : "\u7b49\u7ea7\u4e0e\u57f9\u517b\u70b9"));

            LinearLayout lvRow = new LinearLayout(this.a);
            lvRow.setOrientation(LinearLayout.HORIZONTAL);
            lvRow.setGravity(Gravity.CENTER_VERTICAL);

            this.levelLabel = makeText(this.a, "", 15.5f, INK_PRIMARY, 700);
            this.levelLabel.setFontFeatureSettings("tnum");
            lvRow.addView(this.levelLabel, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

            this.up = makeGoldButton(this.a, en ? "Max Level" : "\u4e00\u952e\u6ee1\u7ea7");
            this.up.setTextSize(12.2f);
            lvRow.addView(this.up, marginLp(dp(this.a, 104), dp(this.a, 38), dp(this.a, 8), 0, 0, 0));
            topCard.addView(lvRow, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(this.a, 8), 0, dp(this.a, 8)));

            this.limitButton = action(this.a, "");
            this.limitButton.setFontFeatureSettings("tnum");
            this.limitButton.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    openLevelLimitModal();
                }
            });
            topCard.addView(this.limitButton, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, dp(this.a, 40), 0, 0, 0, dp(this.a, 8)));

            // Inset Points Balance Strip
            LinearLayout balStrip = new LinearLayout(this.a);
            balStrip.setOrientation(LinearLayout.VERTICAL);
            balStrip.setPadding(dp(this.a, 11), dp(this.a, 8), dp(this.a, 11), dp(this.a, 8));
            balStrip.setBackground(roundedRect(SURFACE_INSET, BORDER_HAIRLINE, dp(this.a, 8), Math.max(1, dp(this.a, 1))));

            this.balanceLabel = makeText(this.a, "", 13.5f, ACCENT_GOLD_LIGHT, 700);
            this.balanceLabel.setFontFeatureSettings("tnum");
            this.balanceLabel.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
            balStrip.addView(this.balanceLabel);

            this.summary = makeText(this.a, "", 11.2f, INK_SECONDARY, 500);
            this.summary.setFontFeatureSettings("tnum");
            this.summary.setPadding(0, dp(this.a, 4), 0, 0);
            balStrip.addView(this.summary);
            topCard.addView(balStrip);

            this.view.addView(topCard, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(this.a, 10)));

            // 2. Expandable Progression Allocator
            final Button toggleBtn = action(this.a, en ? "Allocate Progression Points \u25be" : "\u5206\u914d\u57f9\u517b\u70b9 \u25be");
            toggleBtn.setTextColor(ACCENT_GOLD_LIGHT);
            toggleBtn.setBackground(makeRippleSurface(this.a, SURFACE_PRIMARY, BORDER_GOLD_SUBTLE, 10));
            this.view.addView(toggleBtn, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, dp(this.a, 44), 0, 0, 0, dp(this.a, 8)));

            final LinearLayout slidersBox = new LinearLayout(this.a);
            slidersBox.setOrientation(LinearLayout.VERTICAL);
            slidersBox.setVisibility(View.GONE);
            this.view.addView(slidersBox);

            this.plus = new Button[this.counts.length];
            this.minus = new Button[this.counts.length];
            this.countLabels = new TextView[this.counts.length];
            this.sliders = new SeekBar[this.counts.length];

            JSONArray abilitiesArr = schema.getJSONArray("abilities");
            HashMap<Integer, String> abilityNames = new HashMap<Integer, String>();
            for (int i = 0; i < abilitiesArr.length(); i++) {
                JSONObject ab = abilitiesArr.getJSONObject(i);
                abilityNames.put(Integer.valueOf(ab.getInt("index")), UiStrings.t(ab.getString("label")));
            }

            for (int idx = 0; idx < this.groups.length(); idx++) {
                final int i = idx;
                JSONObject group = this.groups.getJSONObject(i);
                LinearLayout gCard = new LinearLayout(this.a);
                gCard.setOrientation(LinearLayout.VERTICAL);
                gCard.setPadding(dp(this.a, 11), dp(this.a, 8), dp(this.a, 11), dp(this.a, 6));
                gCard.setBackground(roundedRect(
                    i % 2 == 0 ? SURFACE_PRIMARY : SURFACE_INSET,
                    BORDER_HAIRLINE,
                    dp(this.a, 10),
                    Math.max(1, dp(this.a, 1))
                ));

                LinearLayout topRow = new LinearLayout(this.a);
                topRow.setOrientation(LinearLayout.HORIZONTAL);
                topRow.setGravity(Gravity.CENTER_VERTICAL);

                LinearLayout textCol = new LinearLayout(this.a);
                textCol.setOrientation(LinearLayout.VERTICAL);
                textCol.addView(makeText(this.a, UiStrings.t(group.getString("label")), 13.2f, INK_PRIMARY, 600));

                StringBuilder sub = new StringBuilder();
                JSONArray indices = group.getJSONArray("indices");
                for (int j = 0; j < indices.length(); j++) {
                    if (j > 0) {
                        sub.append(" \u00b7 ");
                    }
                    String nm = abilityNames.get(Integer.valueOf(indices.getInt(j)));
                    if (nm != null) {
                        sub.append(nm);
                    }
                }
                TextView subTv = makeText(this.a, sub.toString(), 10.6f, INK_SECONDARY, 400);
                subTv.setPadding(0, dp(this.a, 2), 0, 0);
                textCol.addView(subTv);
                topRow.addView(textCol, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

                this.minus[i] = action(this.a, "\u2212");
                this.minus[i].setTextSize(15.0f);
                topRow.addView(this.minus[i], new LinearLayout.LayoutParams(dp(this.a, 36), dp(this.a, 34)));

                this.countLabels[i] = makeText(this.a, "", 13.5f, ACCENT_GOLD_LIGHT, 700);
                this.countLabels[i].setFontFeatureSettings("tnum");
                this.countLabels[i].setGravity(Gravity.CENTER);
                topRow.addView(this.countLabels[i], new LinearLayout.LayoutParams(dp(this.a, 36), dp(this.a, 34)));

                this.plus[i] = action(this.a, "+");
                this.plus[i].setTextSize(15.0f);
                topRow.addView(this.plus[i], new LinearLayout.LayoutParams(dp(this.a, 36), dp(this.a, 34)));
                gCard.addView(topRow);

                this.sliders[i] = new SeekBar(this.a);
                this.sliders[i].setMax(1000);
                LayerDrawable track = new LayerDrawable(new Drawable[]{
                    roundedRect(BORDER_HAIRLINE, 0, dp(this.a, 4), 0),
                    new ClipDrawable(roundedRect(ACCENT_GOLD, 0, dp(this.a, 4), 0), Gravity.START, ClipDrawable.HORIZONTAL)
                });
                track.setId(0, android.R.id.background);
                track.setId(1, android.R.id.progress);
                for (int k = 0; k < 2; k++) {
                    track.setLayerHeight(k, dp(this.a, 6));
                    track.setLayerGravity(k, Gravity.CENTER_VERTICAL);
                }
                this.sliders[i].setProgressDrawable(track);
                this.sliders[i].setSplitTrack(false);

                GradientDrawable thumb = new GradientDrawable();
                thumb.setShape(GradientDrawable.OVAL);
                thumb.setColor(SURFACE_PRIMARY);
                thumb.setSize(dp(this.a, 20), dp(this.a, 20));
                thumb.setStroke(dp(this.a, 3), ACCENT_GOLD_LIGHT);
                this.sliders[i].setThumb(thumb);

                gCard.addView(this.sliders[i], marginLp(ViewGroup.LayoutParams.MATCH_PARENT, dp(this.a, 36), 0, dp(this.a, 2), 0, 0));

                this.sliders[i].setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
                    @Override
                    public void onStartTrackingTouch(SeekBar seekBar) {
                    }

                    @Override
                    public void onStopTrackingTouch(SeekBar seekBar) {
                    }

                    @Override
                    public void onProgressChanged(SeekBar seekBar, int progress, boolean fromUser) {
                        if (!fromUser || DevelopmentDraft.this.binding || !DevelopmentDraft.this.available) {
                            return;
                        }
                        setCount(i, progress);
                        refresh();
                    }
                });
                this.minus[i].setOnClickListener(new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        if (!DevelopmentDraft.this.available || DevelopmentDraft.this.counts[i] <= 0) {
                            return;
                        }
                        DevelopmentDraft.this.counts[i]--;
                        refresh();
                    }
                });
                this.plus[i].setOnClickListener(new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        if (!DevelopmentDraft.this.available || DevelopmentDraft.this.counts[i] >= 1000) {
                            return;
                        }
                        int cost = EditorForm.careerCost(DevelopmentDraft.this.counts[i] + 1)
                            - EditorForm.careerCost(DevelopmentDraft.this.counts[i]);
                        if (canIncrease(i) && balance() >= cost) {
                            DevelopmentDraft.this.counts[i]++;
                            refresh();
                        }
                    }
                });

                slidersBox.addView(gCard, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(this.a, 6)));
            }

            this.up.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    if (DevelopmentDraft.this.available) {
                        DevelopmentDraft.this.level = Math.max(
                            DevelopmentDraft.this.initialLevel,
                            Math.min(DevelopmentDraft.this.limit, DevelopmentDraft.this.levelCap)
                        );
                        refresh();
                    }
                }
            });

            toggleBtn.setEnabled(this.available);
            toggleBtn.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    boolean show = slidersBox.getVisibility() != View.VISIBLE;
                    slidersBox.setVisibility(show ? View.VISIBLE : View.GONE);
                    toggleBtn.setText(show
                        ? (en ? "Hide Progression Controls \u25b4" : "\u6536\u8d77\u57f9\u517b\u9879\u76ee \u25b4")
                        : (en ? "Allocate Progression Points \u25be" : "\u5206\u914d\u57f9\u517b\u70b9 \u25be"));
                }
            });

            // 3. Attributes Matrix Card (Read-only Preview)
            LinearLayout statsCard = makeCard(this.a, false);
            statsCard.addView(makeSectionHeader(
                this.a,
                en ? "ATTRIBUTES PREVIEW (EXCL. BOOSTERS · MAX 105)" : "\u80fd\u529b\u503c\u9884\u89c8 \u00b7 \u4e0d\u542b\u589e\u80fd \u00b7 \u52a0\u70b9\u6700\u9ad8 105"
            ));

            LinearLayout matrix = new LinearLayout(this.a);
            matrix.setOrientation(LinearLayout.VERTICAL);
            int[] leftCols = new int[]{14, 18, 17, 19, 21, 22, 20, 23, 27, 28, 40, 16, 30, 32};
            int[] rightCols = new int[]{15, 24, 25, 26, 34, 38, 37, 39, 35, 36, -1, 29, 31, -1};

            for (int r = 0; r < leftCols.length; r++) {
                LinearLayout row = new LinearLayout(this.a);
                row.setOrientation(LinearLayout.HORIZONTAL);
                row.setBackgroundColor(r % 2 == 0 ? SURFACE_INSET : SURFACE_PRIMARY);
                int[] pair = new int[]{leftCols[r], rightCols[r]};
                for (int c = 0; c < 2; c++) {
                    int statId = pair[c];
                    LinearLayout cell = new LinearLayout(this.a);
                    cell.setOrientation(LinearLayout.HORIZONTAL);
                    cell.setGravity(Gravity.CENTER_VERTICAL);
                    cell.setPadding(dp(this.a, 7), dp(this.a, 6), dp(this.a, 7), dp(this.a, 6));
                    if (statId >= 0) {
                        String lbl = abilityNames.get(Integer.valueOf(statId));
                        TextView nameTv = makeText(this.a, lbl == null ? ("#" + statId) : lbl, 11.8f, INK_SOFT, 500);
                        nameTv.setSingleLine(true);
                        nameTv.setEllipsize(TextUtils.TruncateAt.END);
                        cell.addView(nameTv, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

                        TextView deltaTv = makeText(this.a, "", 10.5f, STATE_READY_TEXT, 700);
                        deltaTv.setFontFeatureSettings("tnum");
                        deltaTv.setPadding(dp(this.a, 3), 0, dp(this.a, 4), 0);
                        this.deltas.put(Integer.valueOf(statId), deltaTv);
                        cell.addView(deltaTv);

                        TextView valTv = makeText(this.a, "", 12.8f, ACCENT_GOLD_INK, 700);
                        valTv.setFontFeatureSettings("tnum");
                        valTv.setGravity(Gravity.CENTER);
                        cell.addView(valTv, new LinearLayout.LayoutParams(dp(this.a, 34), dp(this.a, 28)));
                        this.values.put(Integer.valueOf(statId), valTv);
                    }
                    row.addView(cell, new LinearLayout.LayoutParams(0, dp(this.a, 42), 1.0f));
                }
                matrix.addView(row);
            }
            statsCard.addView(matrix, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(this.a, 8), 0, 0));

            Button resetBtn = action(this.a, en ? "Reset Progression Draft" : "\u6062\u590d\u672c\u6b21\u57f9\u517b\u8349\u7a3f");
            resetBtn.setTextColor(INK_SECONDARY);
            resetBtn.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    DevelopmentDraft.this.level = DevelopmentDraft.this.initialLevel;
                    DevelopmentDraft.this.limit = DevelopmentDraft.this.initialLimit;
                    System.arraycopy(DevelopmentDraft.this.original, 0, DevelopmentDraft.this.counts, 0, DevelopmentDraft.this.counts.length);
                    refresh();
                }
            });
            statsCard.addView(resetBtn, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, dp(this.a, 40), 0, dp(this.a, 10), 0, 0));
            this.view.addView(statsCard);

            refresh();
        }

        private void openLevelLimitModal() {
            final boolean en = UiStrings.isEnglish();
            LinearLayout box = new LinearLayout(this.a);
            box.setOrientation(LinearLayout.VERTICAL);
            box.setBackgroundColor(SURFACE_PRIMARY);
            box.setPadding(dp(this.a, 18), dp(this.a, 10), dp(this.a, 18), dp(this.a, 12));

            final EditText input = new EditText(this.a);
            input.setSingleLine(true);
            input.setInputType(InputType.TYPE_CLASS_NUMBER);
            input.setTextColor(INK_PRIMARY);
            input.setTextSize(16.0f);
            input.setTypeface(makeTypeface(700));
            input.setFontFeatureSettings("tnum");
            input.setPadding(dp(this.a, 12), dp(this.a, 10), dp(this.a, 12), dp(this.a, 10));
            input.setBackground(roundedRect(SURFACE_INSET, BORDER_GOLD_SUBTLE, dp(this.a, 9), Math.max(1, dp(this.a, 1))));
            input.setText(String.valueOf(this.limit));
            input.selectAll();
            box.addView(input, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(this.a, 8)));

            String typeName = this.cardTypeLabel.isEmpty() ? (en ? "Standard" : "\u666e\u901a\u5361") : UiStrings.t(this.cardTypeLabel);
            String note = en
                ? ("Adjusts max level cap only (1 - " + EditorForm.MAX_LEVEL_LIMIT + "). Does not level up automatically. Base cap for " + typeName + ": " + this.levelCap + ".")
                : ("\u53ea\u8c03\u6574\u4e0a\u9650\uff0c\u4e0d\u76f4\u63a5\u5347\u7ea7\u3001\u4e0d\u8d60\u9001\u57f9\u517b\u70b9\u3002\u8303\u56f4 " + this.level + "\uff5e" + EditorForm.MAX_LEVEL_LIMIT + "\uff1b" + typeName + "\u4e0a\u9650 " + this.levelCap + " \u7ea7");
            TextView noteTv = makeText(this.a, note, 12.0f, INK_SECONDARY, 400);
            noteTv.setLineSpacing(0f, 1.25f);
            box.addView(noteTv, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(this.a, 10)));

            // Live unlocked presets: {30, 40, 60, 80, 100, 150} (or {5, 8, 10} for <=10 cap)
            int[] presets = this.levelCap <= 10
                ? new int[]{5, 8, 10}
                : new int[]{30, 40, 60, 80, 100, 150};

            LinearLayout presetRow = new LinearLayout(this.a);
            presetRow.setOrientation(LinearLayout.HORIZONTAL);
            for (int i = 0; i < presets.length; i++) {
                final int val = presets[i];
                Button pb = action(this.a, String.valueOf(val));
                pb.setFontFeatureSettings("tnum");
                pb.setEnabled(val >= this.level);
                pb.setOnClickListener(new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        input.setText(String.valueOf(val));
                    }
                });
                LinearLayout.LayoutParams plp = new LinearLayout.LayoutParams(0, dp(this.a, 38), 1.0f);
                if (i > 0) {
                    plp.leftMargin = dp(this.a, 4);
                }
                presetRow.addView(pb, plp);
            }
            box.addView(presetRow);

            final AlertDialog dlg = modalBuilder(this.a, en ? "Edit Level Cap" : "\u4fee\u6539\u7b49\u7ea7\u4e0a\u9650")
                .setView(box)
                .setNegativeButton(en ? "Cancel" : "\u53d6\u6d88", null)
                .setPositiveButton(en ? "Apply to Draft" : "\u5e94\u7528\u5230\u8349\u7a3f", null)
                .create();
            showModal(this.a, dlg);
            dlg.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    try {
                        DevelopmentDraft.this.limit = EditorForm.levelLimit(
                            input.getText().toString(),
                            DevelopmentDraft.this.level,
                            DevelopmentDraft.this.levelCap,
                            DevelopmentDraft.this.initialLimit
                        );
                        refresh();
                        dlg.dismiss();
                    } catch (IllegalArgumentException e) {
                        input.setError(e.getMessage());
                    }
                }
            });
        }

        int balance() {
            if (!this.available) {
                return 0;
            }
            return EditorForm.remaining(this.budget, this.initialLevel, this.level, this.limit, this.counts);
        }

        int ability(int statId) {
            if (!this.available) {
                return this.oldAbilities.optInt(String.valueOf(statId));
            }
            int base = this.state.optJSONObject("base").optInt(String.valueOf(statId));
            int added = 0;
            for (int i = 0; i < this.groups.length(); i++) {
                JSONArray indices = this.groups.optJSONObject(i).optJSONArray("indices");
                for (int j = 0; j < indices.length(); j++) {
                    if (indices.optInt(j) == statId) {
                        added += this.counts[i];
                    }
                }
            }
            return EditorForm.developmentAbility(base, this.oldAbilities.optInt(String.valueOf(statId)), added);
        }

        boolean canIncrease(int groupIdx) {
            if (!this.available || this.counts[groupIdx] >= 1000) {
                return false;
            }
            JSONArray indices = this.groups.optJSONObject(groupIdx).optJSONArray("indices");
            for (int j = 0; j < indices.length(); j++) {
                int statId = indices.optInt(j);
                int before = ability(statId);
                this.counts[groupIdx]++;
                try {
                    if (ability(statId) > before) {
                        return true;
                    }
                } finally {
                    this.counts[groupIdx]--;
                }
            }
            return false;
        }

        void setCount(int groupIdx, int desired) {
            int target = EditorForm.allocationTarget(this.counts[groupIdx], desired, balance());
            if (target < this.counts[groupIdx]) {
                this.counts[groupIdx] = Math.max(0, target);
                return;
            }
            while (this.counts[groupIdx] < Math.min(1000, target)
                && canIncrease(groupIdx)
                && balance() >= EditorForm.careerCost(this.counts[groupIdx] + 1) - EditorForm.careerCost(this.counts[groupIdx])) {
                this.counts[groupIdx]++;
            }
        }

        int maximum(int groupIdx) {
            if (!this.available) {
                return this.counts[groupIdx];
            }
            JSONArray indices = this.groups.optJSONObject(groupIdx).optJSONArray("indices");
            int maxHeadroom = 0;
            for (int j = 0; j < indices.length(); j++) {
                int statId = indices.optInt(j);
                int base = this.state.optJSONObject("base").optInt(String.valueOf(statId));
                int cap = Math.max(105, this.oldAbilities.optInt(String.valueOf(statId)));
                maxHeadroom = Math.max(maxHeadroom, cap - base);
            }
            return EditorForm.allocationMaximum(
                this.counts[groupIdx],
                this.budget + ((this.level - this.initialLevel) * 2),
                Math.max(0, maxHeadroom)
            );
        }

        void refresh() {
            boolean en = UiStrings.isEnglish();
            this.binding = true;
            String capPrefix = this.cardTypeLabel.isEmpty()
                ? (en ? "Cap " : "\u4e0a\u9650 ")
                : (UiStrings.t(this.cardTypeLabel) + (en ? " Cap " : "\u4e0a\u9650 "));
            this.levelLabel.setText("Lv. " + this.level + " / " + this.limit + "  \u00b7  " + capPrefix + this.levelCap);

            boolean canMax = this.available && this.level < Math.min(this.limit, this.levelCap);
            this.up.setEnabled(canMax);
            this.up.setAlpha(canMax ? 1.0f : 0.45f);

            this.limitButton.setText(en
                ? ("Level Cap: " + this.limit + "  \u00b7  Edit (1-150)")
                : ("\u7b49\u7ea7\u4e0a\u9650  " + this.limit + "  \u00b7 \u4fee\u6539"));
            // Preserves live smali patch: always enabled so users can adjust level cap up to 150
            this.limitButton.setEnabled(true);

            if (this.available) {
                this.balanceLabel.setText(en
                    ? ("Available Points: " + balance() + "  \u00b7  +2 per level")
                    : ("\u53ef\u7528\u57f9\u517b\u70b9  " + balance() + "  \u00b7 \u6bcf\u7ea7 +2 \u70b9"));
            } else {
                String err = this.state == null
                    ? (en ? "Progression data missing" : "\u57f9\u517b\u6570\u636e\u7f3a\u5931")
                    : UiStrings.t(this.state.optString("error", en ? "Progression data pending" : "\u57f9\u517b\u6570\u636e\u5f85\u6838\u5bf9"));
                this.balanceLabel.setText(err);
            }

            String[] tags = en
                ? new String[]{"Sht", "Pas", "Dri", "Dex", "Leg", "Air", "Def", "GK1", "GK2", "GK3"}
                : new String[]{"\u5c04", "\u4f20", "\u76d8", "\u7075", "\u80a2", "\u7a7a", "\u9632", "\u95e81", "\u95e82", "\u95e83"};

            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < this.counts.length; i++) {
                if (i > 0) {
                    sb.append("  ");
                }
                sb.append(tags[i]).append(this.counts[i]);
                this.sliders[i].setMax(maximum(i));
                this.sliders[i].setProgress(this.counts[i]);
                this.sliders[i].setEnabled(this.available);
                this.countLabels[i].setText(String.valueOf(this.counts[i]));

                boolean canDec = this.available && this.counts[i] > 0;
                boolean canInc = this.available && this.counts[i] < 1000 && canIncrease(i)
                    && balance() >= EditorForm.careerCost(this.counts[i] + 1) - EditorForm.careerCost(this.counts[i]);
                this.minus[i].setEnabled(canDec);
                this.minus[i].setAlpha(canDec ? 1.0f : 0.35f);
                this.plus[i].setEnabled(canInc);
                this.plus[i].setAlpha(canInc ? 1.0f : 0.35f);
            }
            this.binding = false;
            this.summary.setText(sb.toString());

            for (Map.Entry<Integer, TextView> entry : this.values.entrySet()) {
                int statId = entry.getKey().intValue();
                int currentVal = ability(statId);
                int diffVal = currentVal - this.oldAbilities.optInt(String.valueOf(statId));
                TextView badge = entry.getValue();
                badge.setText(String.valueOf(currentVal));
                badge.setTextColor(EditorForm.abilityTextColor(currentVal));
                badge.setBackground(roundedRect(EditorForm.abilityColor(currentVal), 0, dp(this.a, 6), 0));

                TextView deltaView = this.deltas.get(Integer.valueOf(statId));
                if (deltaView != null) {
                    if (diffVal == 0) {
                        deltaView.setText("");
                    } else if (diffVal > 0) {
                        deltaView.setText("+" + diffVal);
                        deltaView.setTextColor(STATE_READY_TEXT);
                    } else {
                        deltaView.setText(String.valueOf(diffVal));
                        deltaView.setTextColor(STATE_ERROR_TEXT);
                    }
                }
            }

            if (BodyEditor.current != null) {
                BodyEditor.current.setJumping(ability(39));
            }
        }

        JSONObject changes() throws Exception {
            if (!this.available) {
                return null;
            }
            if (this.level == this.initialLevel
                && this.limit == this.initialLimit
                && Arrays.equals(this.counts, this.original)) {
                return null;
            }
            JSONObject alloc = new JSONObject();
            for (int i = 0; i < this.counts.length; i++) {
                alloc.put(this.groups.getJSONObject(i).getString("key"), this.counts[i]);
            }
            JSONObject out = new JSONObject()
                .put("level", this.level)
                .put("allocation", alloc);
            if (this.limit != this.initialLimit) {
                out.put("level_limit", this.limit);
            }
            return out;
        }
    }

    // =========================================================================
    // PositionDraft (Tactical Pitch Familiarity Grid)
    // =========================================================================

    static final class PositionDraft {
        final Activity a;
        final JSONArray names;
        final LinearLayout view;
        final int[] values = new int[13];
        final Button[] tiles = new Button[13];
        int main;

        PositionDraft(Activity activity, JSONObject player, JSONArray aptitudeNames) throws Exception {
            this.a = activity;
            this.names = aptitudeNames;
            this.main = player.getInt("position");
            JSONArray apt = player.getJSONArray("aptitudes");
            for (int i = 0; i < 13; i++) {
                this.values[i] = apt.getInt(i);
            }
            this.values[EditorForm.aptitudeIndexForPosition(this.main)] = 2;

            this.view = new LinearLayout(this.a);
            this.view.setOrientation(LinearLayout.VERTICAL);
            this.view.setPadding(dp(this.a, 6), dp(this.a, 6), dp(this.a, 6), dp(this.a, 6));
            this.view.setBackground(roundedRect(PITCH_BG, PITCH_BORDER, dp(this.a, 10), Math.max(1, dp(this.a, 1))));

            addBand(new int[][]{new int[]{2}, new int[]{0, 1}, new int[]{3}}, 108);
            addBand(new int[][]{new int[]{7}, new int[]{4, 6, 5}, new int[]{8}}, 162);
            addBand(new int[][]{new int[]{10}, new int[]{9, 12}, new int[]{11}}, 108);
            refresh();
        }

        private void addBand(int[][] columns, int bandHeightDp) {
            LinearLayout row = new LinearLayout(this.a);
            row.setOrientation(LinearLayout.HORIZONTAL);
            for (int c = 0; c < columns.length; c++) {
                LinearLayout col = new LinearLayout(this.a);
                col.setOrientation(LinearLayout.VERTICAL);
                for (int r = 0; r < columns[c].length; r++) {
                    final int posIdx = columns[c][r];
                    Button tile = new Button(this.a);
                    this.tiles[posIdx] = tile;
                    tile.setTextSize(11.5f);
                    tile.setAllCaps(false);
                    tile.setGravity(Gravity.CENTER);
                    tile.setMinWidth(0);
                    tile.setMinimumWidth(0);
                    tile.setMinHeight(0);
                    tile.setMinimumHeight(0);
                    tile.setPadding(dp(this.a, 2), dp(this.a, 2), dp(this.a, 2), dp(this.a, 2));
                    LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(
                        ViewGroup.LayoutParams.MATCH_PARENT, 0, 1.0f
                    );
                    int m = dp(this.a, 3);
                    lp.setMargins(m, m, m, m);
                    col.addView(tile, lp);

                    tile.setOnClickListener(new View.OnClickListener() {
                        @Override
                        public void onClick(View v) {
                            boolean isMain = posIdx == EditorForm.aptitudeIndexForPosition(PositionDraft.this.main);
                            PositionDraft.this.values[posIdx] = EditorForm.nextAptitude(PositionDraft.this.values[posIdx], isMain);
                            refresh();
                            if (isMain) {
                                Toast.makeText(
                                    PositionDraft.this.a,
                                    loc("Primary position stays at Full familiarity.", "\u4e3b\u4f4d\u7f6e\u4fdd\u6301\u5b8c\u5168\u719f\u7ec3"),
                                    Toast.LENGTH_SHORT
                                ).show();
                            }
                        }
                    });
                }
                row.addView(col, new LinearLayout.LayoutParams(0, dp(this.a, bandHeightDp), 1.0f));
            }
            this.view.addView(row);
        }

        void setMain(int mainPosition) {
            this.main = mainPosition;
            this.values[EditorForm.aptitudeIndexForPosition(mainPosition)] = 2;
        }

        void refresh() {
            boolean en = UiStrings.isEnglish();
            String[] stateLabels = en
                ? new String[]{"None", "Partial", "Full"}
                : new String[]{"\u4e0d\u719f\u7ec3", "\u90e8\u5206", "\u5b8c\u5168"};
            int[] fills = new int[]{SURFACE_ELEVATED, 0xFF15402A, STATE_READY};

            for (int i = 0; i < 13; i++) {
                boolean isMain = i == EditorForm.aptitudeIndexForPosition(this.main);
                int level = this.values[i];
                Button tile = this.tiles[i];
                String posName = UiStrings.t(this.names.optString(i));
                tile.setText(posName + "\n" + stateLabels[level] + (isMain ? (en ? " \u00b7 Main" : " \u00b7 \u4e3b") : ""));
                tile.setTextColor(level == 2 ? BG_CANVAS : (level == 1 ? STATE_READY_TEXT : INK_SECONDARY));
                tile.setTypeface(makeTypeface(level == 2 || isMain ? 700 : 500));
                int border = isMain ? ACCENT_GOLD : (level == 1 ? STATE_READY_BORDER : BORDER_HAIRLINE);
                int strokeW = isMain ? dp(this.a, 2) : Math.max(1, dp(this.a, 1));
                tile.setBackground(roundedRect(fills[level], border, dp(this.a, 8), strokeW));
            }
        }
    }

    // =========================================================================
    // StyleChoice
    // =========================================================================

    static final class StyleChoice {
        final int[] ids;
        final Spinner view;

        StyleChoice(Activity activity, JSONArray list, int currentId) {
            boolean en = UiStrings.isEnglish();
            boolean found = false;
            for (int i = 0; i < list.length(); i++) {
                if (list.optJSONObject(i).optInt("id") == currentId) {
                    found = true;
                    break;
                }
            }
            int baseLen = list.length();
            this.ids = new int[found ? baseLen : baseLen + 1];
            String[] labels = new String[this.ids.length];
            int selIdx = 0;
            for (int i = 0; i < baseLen; i++) {
                JSONObject item = list.optJSONObject(i);
                this.ids[i] = item.optInt("id");
                labels[i] = UiStrings.t(item.optString("label")) + " \u00b7 ID " + this.ids[i];
                if (this.ids[i] == currentId) {
                    selIdx = i;
                }
            }
            if (!found) {
                this.ids[baseLen] = currentId;
                labels[baseLen] = (en ? "Keep Original Style \u00b7 ID " : "\u4fdd\u7559\u539f\u98ce\u683c \u00b7 ID ") + currentId;
                selIdx = baseLen;
            }
            this.view = spinner(activity, labels);
            this.view.setSelection(selIdx);
        }

        int value() {
            return this.ids[this.view.getSelectedItemPosition()];
        }
    }

    // =========================================================================
    // BoosterDraft
    // =========================================================================

    static final class BoosterDraft {
        final Activity a;
        final LinearLayout view;
        final int[] original = new int[2];
        final int[] remembered = new int[2];
        final boolean[] enabled = new boolean[2];
        final boolean[] touched = new boolean[2];
        final Button[] toggles = new Button[2];
        final Spinner[] choices = new Spinner[2];
        final int[][] ids = new int[2][];
        final TextView[] details = new TextView[2];

        BoosterDraft(Activity activity, JSONObject player, JSONObject schema) throws Exception {
            this.a = activity;
            boolean en = UiStrings.isEnglish();
            this.view = new LinearLayout(activity);
            this.view.setOrientation(LinearLayout.VERTICAL);

            JSONArray currentBoosters = player.getJSONArray("boosters");
            JSONArray catalogBoosters = schema.getJSONArray("boosters");

            final JSONObject descById = new JSONObject();
            for (int k = 0; k < catalogBoosters.length(); k++) {
                JSONObject b = catalogBoosters.getJSONObject(k);
                descById.put(String.valueOf(b.getInt("id")), b.optString("description"));
            }

            for (int slot = 0; slot < 2; slot++) {
                final int i = slot;
                this.original[i] = currentBoosters.optInt(i);
                this.enabled[i] = this.original[i] != 0 && this.original[i] != 136;

                ArrayList<Integer> idList = new ArrayList<Integer>();
                ArrayList<String> nameList = new ArrayList<String>();
                int maxId = i == 0 ? 255 : 1023;
                for (int k = 0; k < catalogBoosters.length(); k++) {
                    JSONObject item = catalogBoosters.getJSONObject(k);
                    int bId = item.getInt("id");
                    if (bId <= maxId) {
                        idList.add(Integer.valueOf(bId));
                        nameList.add(UiStrings.t(item.getString("label")));
                    }
                }
                int selIdx = idList.indexOf(Integer.valueOf(this.original[i]));
                if (this.enabled[i] && selIdx < 0) {
                    idList.add(Integer.valueOf(this.original[i]));
                    nameList.add((en ? "Keep Original Booster \u00b7 ID " : "\u4fdd\u7559\u539f\u589e\u80fd \u00b7 ID ") + this.original[i]);
                    selIdx = idList.size() - 1;
                }
                if (selIdx < 0) {
                    selIdx = 0;
                }
                this.remembered[i] = idList.get(selIdx).intValue();
                this.ids[i] = new int[idList.size()];
                for (int k = 0; k < idList.size(); k++) {
                    this.ids[i][k] = idList.get(k).intValue();
                }

                LinearLayout card = makeCard(activity, this.enabled[i]);
                LinearLayout headerRow = new LinearLayout(activity);
                headerRow.setOrientation(LinearLayout.HORIZONTAL);
                headerRow.setGravity(Gravity.CENTER_VERTICAL);

                TextView slotTitle = makeText(
                    activity,
                    en ? ("BOOSTER SLOT " + (i + 1)) : ("\u589e\u80fd\u69fd " + (i + 1)),
                    11.5f,
                    ACCENT_GOLD_LIGHT,
                    700
                );
                slotTitle.setLetterSpacing(0.08f);
                headerRow.addView(slotTitle, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

                this.toggles[i] = action(activity, "");
                headerRow.addView(this.toggles[i], new LinearLayout.LayoutParams(dp(activity, 118), dp(activity, 34)));
                card.addView(headerRow, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 8)));

                this.choices[i] = spinner(activity, nameList.toArray(new String[0]));
                this.choices[i].setSelection(selIdx);
                card.addView(this.choices[i], new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(activity, 42)));

                this.details[i] = makeText(
                    activity,
                    UiStrings.t(descById.optString(String.valueOf(this.remembered[i]), en ? "Original booster kept." : "\u539f\u589e\u80fd\u4fdd\u6301")),
                    11.8f,
                    INK_SECONDARY,
                    400
                );
                this.details[i].setPadding(dp(activity, 10), dp(activity, 8), dp(activity, 10), dp(activity, 8));
                this.details[i].setBackground(roundedRect(SURFACE_INSET, BORDER_SUBTLE, dp(activity, 8), Math.max(1, dp(activity, 1))));
                card.addView(this.details[i], marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(activity, 8), 0, 0));

                this.toggles[i].setOnClickListener(new View.OnClickListener() {
                    @Override
                    public void onClick(View v) {
                        BoosterDraft.this.enabled[i] = !BoosterDraft.this.enabled[i];
                        BoosterDraft.this.touched[i] = true;
                        refresh();
                    }
                });
                this.choices[i].setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
                    @Override
                    public void onItemSelected(AdapterView<?> parent, View view, int pos, long id) {
                        int chosen = BoosterDraft.this.ids[i][pos];
                        if (BoosterDraft.this.remembered[i] != chosen) {
                            BoosterDraft.this.remembered[i] = chosen;
                            BoosterDraft.this.touched[i] = true;
                        }
                        BoosterDraft.this.details[i].setText(UiStrings.t(descById.optString(
                            String.valueOf(chosen),
                            UiStrings.isEnglish() ? "Original booster kept." : "\u539f\u589e\u80fd\u4fdd\u6301"
                        )));
                    }

                    @Override
                    public void onNothingSelected(AdapterView<?> parent) {
                    }
                });

                this.view.addView(card, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(activity, 10)));
            }

            LinearLayout noteCard = makeCard(activity, false);
            noteCard.addView(makeText(
                activity,
                en
                    ? "Full booster catalog. Conditional boosters activate only when match conditions are met. Turning off preserves your draft selection until re-enabled."
                    : "\u5168\u90e8\u589e\u80fd\u76ee\u5f55 \u00b7 \u6761\u4ef6\u589e\u80fd\u6ee1\u8db3\u5bf9\u5e94\u6761\u4ef6\u624d\u751f\u6548\u3002\u5173\u95ed\u540e\u4fdd\u7559\u672c\u6b21\u9009\u62e9\uff1b\u518d\u6b21\u70b9\u51fb\u6062\u590d\u3002",
                11.8f,
                INK_SECONDARY,
                400
            ));
            if (currentBoosters.optInt(2) != 0) {
                TextView slot3 = makeText(
                    activity,
                    (en ? "Slot 3 preserved value: " : "\u7b2c\u4e09\u69fd\u539f\u503c ") + currentBoosters.optInt(2),
                    11.5f,
                    ACCENT_GOLD_LIGHT,
                    600
                );
                slot3.setPadding(0, dp(activity, 5), 0, 0);
                noteCard.addView(slot3);
            }
            this.view.addView(noteCard);

            refresh();
        }

        void refresh() {
            boolean en = UiStrings.isEnglish();
            for (int i = 0; i < 2; i++) {
                boolean on = this.enabled[i];
                this.toggles[i].setText(on ? (en ? "ACTIVE" : "\u5df2\u542f\u7528") : (en ? "OFF" : "\u672a\u542f\u7528"));
                this.toggles[i].setSelected(on);
                this.toggles[i].setBackground(makeRippleSurface(
                    this.a,
                    on ? STATE_READY_BG : SURFACE_ELEVATED,
                    on ? STATE_READY_BORDER : BORDER_HAIRLINE,
                    7
                ));
                this.toggles[i].setTextColor(on ? STATE_READY_TEXT : INK_SECONDARY);
                this.choices[i].setEnabled(on);
                this.choices[i].setAlpha(on ? 1.0f : 0.45f);
                this.details[i].setVisibility(on ? View.VISIBLE : View.GONE);
            }
        }

        JSONArray changes() throws JSONException {
            int[] out = new int[2];
            boolean dirty = false;
            for (int i = 0; i < 2; i++) {
                int val = this.touched[i] ? (this.enabled[i] ? this.remembered[i] : 0) : this.original[i];
                out[i] = val;
                if (val != this.original[i]) {
                    dirty = true;
                }
            }
            return dirty ? new JSONArray(out) : null;
        }
    }

    // =========================================================================
    // Custom Studio Drawables (Zero Emoji, Crisp Vector Chrome)
    // =========================================================================

    private static final class ObsidianSpinnerDrawable extends Drawable {
        private final float d;
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint borderPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint chevronPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF rect = new RectF();
        private final Path chevron = new Path();

        ObsidianSpinnerDrawable(float density) {
            this.d = Math.max(1.0f, density);
            fillPaint.setColor(SURFACE_ELEVATED);
            fillPaint.setStyle(Paint.Style.FILL);
            borderPaint.setColor(BORDER_HAIRLINE);
            borderPaint.setStyle(Paint.Style.STROKE);
            borderPaint.setStrokeWidth(1.0f * d);
            chevronPaint.setColor(INK_SECONDARY);
            chevronPaint.setStyle(Paint.Style.STROKE);
            chevronPaint.setStrokeWidth(1.6f * d);
            chevronPaint.setStrokeCap(Paint.Cap.ROUND);
            chevronPaint.setStrokeJoin(Paint.Join.ROUND);
        }

        @Override
        public void draw(Canvas canvas) {
            Rect b = getBounds();
            float w = b.width();
            float h = b.height();
            if (w <= 0f || h <= 0f) {
                return;
            }
            float half = 0.5f * d;
            float r = 9.0f * d;
            rect.set(half, half, w - half, h - half);
            canvas.drawRoundRect(rect, r, r, fillPaint);
            canvas.drawRoundRect(rect, r, r, borderPaint);

            float cx = w - 14.0f * d;
            float cy = h * 0.5f;
            float sz = 3.5f * d;
            chevron.reset();
            chevron.moveTo(cx - sz, cy - sz * 0.45f);
            chevron.lineTo(cx, cy + sz * 0.55f);
            chevron.lineTo(cx + sz, cy - sz * 0.45f);
            canvas.drawPath(chevron, chevronPaint);
        }

        @Override
        public void setAlpha(int alpha) {
            fillPaint.setAlpha(alpha);
            borderPaint.setAlpha(alpha);
            chevronPaint.setAlpha(alpha);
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

    private static final class HeroHeaderDrawable extends Drawable {
        private final float d;
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint glowPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint borderPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF rect = new RectF();
        private final Path clip = new Path();

        HeroHeaderDrawable(float density) {
            this.d = Math.max(1.0f, density);
            fillPaint.setColor(SURFACE_PRIMARY);
            fillPaint.setStyle(Paint.Style.FILL);
            borderPaint.setColor(BORDER_GOLD_SUBTLE);
            borderPaint.setStyle(Paint.Style.STROKE);
            borderPaint.setStrokeWidth(1.0f * d);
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
            float r = 13.0f * d;
            rect.set(half, half, w - half, h - half);
            clip.reset();
            clip.addRoundRect(rect, r, r, Path.Direction.CW);
            glowPaint.setShader(new RadialGradient(
                w * 0.90f, h * 0.15f, Math.max(w, h) * 0.75f,
                new int[]{0x2600D4FF, 0x0E1D4ED8, 0x000B1730},
                new float[]{0.0f, 0.45f, 1.0f},
                Shader.TileMode.CLAMP
            ));
        }

        @Override
        public void draw(Canvas canvas) {
            Rect b = getBounds();
            if (b.width() <= 0 || b.height() <= 0) {
                return;
            }
            float r = 13.0f * d;
            canvas.save();
            canvas.clipPath(clip);
            canvas.drawRoundRect(rect, r, r, fillPaint);
            canvas.drawRect(0f, 0f, b.width(), b.height(), glowPaint);
            canvas.restore();
            canvas.drawRoundRect(rect, r, r, borderPaint);
        }

        @Override
        public void setAlpha(int alpha) {
            fillPaint.setAlpha(alpha);
            borderPaint.setAlpha(alpha);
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
}
