package org.efootballrevival.runtimeprobe;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.Dialog;
import android.content.Context;
import android.content.DialogInterface;
import android.content.SharedPreferences;
import android.content.pm.PackageInfo;
import android.content.res.ColorStateList;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.StateListDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

/**
 * Version disclaimer gate timer & UCL / EA FC 25 Broadcast notice modal.
 * Preserves 100% bytecode compatibility with GatewayBootActivity.smali while also
 * providing midnight-navy/electric-cyan standalone notice presentation helpers.
 */
public final class NoticeGate {
    public static final long REQUIRED_MS = 7000L;

    private static final String PREFS_NAME = "version-notice";
    private static final String NOTICE_TEXT_EN =
        "HAYO FOOTBALL is provided strictly for technical study and personal reference. Do not redistribute, abuse, or sell.\n"
        + "This project is completely free — please remove within 24 hours after evaluation.\n"
        + "If you obtained it through any paid channel, request a refund immediately.\n"
        + "Official channel: t.me/Hayoyoyoj";
    private static final String NOTICE_TEXT_ZH =
        "HAYO FOOTBALL \u4ec5\u4f5c\u6280\u672f\u4ea4\u6d41\u548c\u5b66\u4e60\u53c2\u8003\uff0c\u8bf7\u52ff\u4f20\u64ad\u6ee5\u7528\u6216\u552e\u5356\u3002"
        + "\u672c\u9879\u76ee\u5b8c\u5168\u514d\u8d39\uff0c\u8bf7\u5728\u5b66\u4e60\u540e24\u5c0f\u65f6\u5185\u5220\u9664\u3002"
        + "\u5982\u4f60\u901a\u8fc7\u4efb\u4f55\u4ed8\u8d39\u6e20\u9053\u83b7\u53d6\uff0c\u8bf7\u7acb\u5373\u9000\u6b3e\u3002"
        + "\u5b98\u65b9\u9891\u9053\uff1at.me/Hayoyoyoj";

    // UCL / EA FC 25 Broadcast palette aligned with BootScreenUi
    private static final int SURFACE_PRIMARY = 0xFF0B1730;
    private static final int SURFACE_INSET = 0xFF071124;
    private static final int SURFACE_ELEVATED = 0xFF102242;
    private static final int BORDER_HAIRLINE = 0xFF254170;
    private static final int BORDER_ACCENT_SUBTLE = 0xFF1E568A;
    private static final int ACCENT_CYAN = 0xFF00D4FF;
    private static final int ACCENT_CYAN_LIGHT = 0xFF38BDF8;
    private static final int ACCENT_COBALT = 0xFF1D4ED8;
    private static final int ACCENT_CYAN_END = 0xFF00B8F4;
    private static final int ACCENT_CYAN_INK = 0xFFFFFFFF;
    private static final int ACCENT_CYAN_TINT = 0xFF09223B;
    private static final int INK_PRIMARY = 0xFFEEF5FF;
    private static final int INK_SOFT = 0xFFCCE0F5;
    private static final int INK_SECONDARY = 0xFF94B4DA;
    private static final int RIPPLE_CTA = 0x33FFFFFF;

    private long remaining;
    private long resumedAt = -1L;

    public NoticeGate(long initialRemainingMs) {
        this.remaining = Math.max(0L, Math.min(REQUIRED_MS, initialRemainingMs));
    }

    public void resume(long nowElapsedMs) {
        if (this.resumedAt < 0L) {
            this.resumedAt = nowElapsedMs;
        }
    }

    public long remaining(long nowElapsedMs) {
        long base = this.remaining;
        long started = this.resumedAt;
        long elapsed = started < 0L ? 0L : Math.max(0L, nowElapsedMs - started);
        return Math.max(0L, base - elapsed);
    }

    public void pause(long nowElapsedMs) {
        this.remaining = remaining(nowElapsedMs);
        this.resumedAt = -1L;
    }

    public boolean ready(long nowElapsedMs) {
        return remaining(nowElapsedMs) == 0L;
    }

    public static String key(String versionId) {
        return "notice-accepted/" + versionId;
    }

    // =========================================================================
    // Standalone Editorial Modal Helpers (Matchday Editorial / Tactical Dark)
    // =========================================================================

    public static boolean accepted(Context context) {
        if (context == null) {
            return false;
        }
        String k = currentVersionKey(context);
        if (k == null) {
            return false;
        }
        SharedPreferences prefs = context.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE);
        return prefs.getBoolean(k, false);
    }

    public static void ensure(final Activity activity, final Runnable onAccepted) {
        if (activity == null || activity.isFinishing()) {
            return;
        }
        if (accepted(activity)) {
            if (onAccepted != null) {
                onAccepted.run();
            }
            return;
        }
        showModal(activity, true, onAccepted);
    }

    public static void show(Activity activity) {
        if (activity == null || activity.isFinishing()) {
            return;
        }
        showModal(activity, false, null);
    }

    public static void styleNoticeDialog(Activity activity, AlertDialog dialog) {
        BootScreenUi.styleDialog(activity, dialog);
    }

    private static String currentVersionKey(Context context) {
        try {
            PackageInfo info = context.getPackageManager().getPackageInfo(context.getPackageName(), 0);
            return key(info.versionCode + "/" + info.versionName);
        } catch (Throwable ignored) {
            return null;
        }
    }

    private static void showModal(final Activity activity, final boolean gated, final Runnable onAccepted) {
        final float d = Math.max(1.0f, activity.getResources().getDisplayMetrics().density);
        final boolean en = UiStrings.isEnglish();

        final Dialog dialog = new Dialog(activity, android.R.style.Theme_Material_Dialog_NoActionBar);
        dialog.requestWindowFeature(Window.FEATURE_NO_TITLE);
        dialog.setCancelable(!gated);
        dialog.setCanceledOnTouchOutside(!gated);

        LinearLayout card = new LinearLayout(activity);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(d, 20), dp(d, 20), dp(d, 20), dp(d, 18));
        card.setBackground(roundedRect(SURFACE_PRIMARY, BORDER_ACCENT_SUBTLE, dp(d, 10), Math.max(1, dp(d, 1))));

        // Header row: Cyan-tinted Shield Document Well + Eyebrow + Title
        LinearLayout header = new LinearLayout(activity);
        header.setOrientation(LinearLayout.HORIZONTAL);
        header.setGravity(Gravity.CENTER_VERTICAL);

        FrameLayout well = new FrameLayout(activity);
        well.setBackground(roundedRect(ACCENT_CYAN_TINT, BORDER_ACCENT_SUBTLE, dp(d, 8), Math.max(1, dp(d, 1))));
        ImageView icon = new ImageView(activity);
        icon.setImageDrawable(new NoticeShieldDrawable(ACCENT_CYAN));
        well.addView(icon, new FrameLayout.LayoutParams(dp(d, 18), dp(d, 18), Gravity.CENTER));
        header.addView(well, marginLp(dp(d, 36), dp(d, 36), 0, 0, dp(d, 12), 0));

        LinearLayout titleCol = new LinearLayout(activity);
        titleCol.setOrientation(LinearLayout.VERTICAL);

        TextView eyebrow = new TextView(activity);
        eyebrow.setText(en ? "VERSION NOTICE \u00b7 HAYO FOOTBALL" : "\u7248\u672c\u58f0\u660e \u00b7 HAYO FOOTBALL");
        eyebrow.setTextSize(10.0f);
        eyebrow.setTextColor(ACCENT_CYAN_LIGHT);
        eyebrow.setTypeface(makeTypeface(600));
        eyebrow.setLetterSpacing(0.08f);
        titleCol.addView(eyebrow);

        TextView title = new TextView(activity);
        title.setText(UiStrings.t(gated ? "\u4f7f\u7528\u58f0\u660e" : "\u514d\u8d23\u58f0\u660e"));
        title.setTextSize(17.5f);
        title.setTextColor(INK_PRIMARY);
        title.setTypeface(makeTypeface(700));
        title.setLetterSpacing(-0.02f);
        titleCol.addView(title, marginLp(ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, dp(d, 2), 0, 0));

        header.addView(titleCol, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));
        card.addView(header, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(d, 14)));

        // Inset body box with left electric-cyan accent bar
        LinearLayout bodyBox = new LinearLayout(activity);
        bodyBox.setOrientation(LinearLayout.HORIZONTAL);
        bodyBox.setBackground(roundedRect(SURFACE_INSET, BORDER_HAIRLINE, dp(d, 8), Math.max(1, dp(d, 1))));

        View cyanBar = new View(activity);
        cyanBar.setBackground(roundedRect(ACCENT_CYAN, 0, dp(d, 2), 0));
        bodyBox.addView(cyanBar, marginLp(dp(d, 3), ViewGroup.LayoutParams.MATCH_PARENT, dp(d, 10), dp(d, 12), 0, dp(d, 12)));

        ScrollView bodyScroll = new ScrollView(activity);
        bodyScroll.setVerticalScrollBarEnabled(false);

        TextView msg = new TextView(activity);
        msg.setText(en ? NOTICE_TEXT_EN : NOTICE_TEXT_ZH);
        msg.setTextSize(13.5f);
        msg.setTextColor(INK_SOFT);
        msg.setTypeface(makeTypeface(400));
        msg.setLineSpacing(0f, 1.38f);
        msg.setPadding(dp(d, 12), dp(d, 12), dp(d, 14), dp(d, 12));
        bodyScroll.addView(msg, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        bodyBox.addView(bodyScroll, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1.0f));

        card.addView(bodyBox, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT, 0, 0, 0, dp(d, 14)));

        // Countdown progress track (gated mode only)
        final CountdownBar progressBar = new CountdownBar(activity);
        if (gated) {
            card.addView(progressBar, marginLp(ViewGroup.LayoutParams.MATCH_PARENT, dp(d, 3), 0, 0, 0, dp(d, 12)));
        }

        // Primary Cobalt-Cyan Broadcast CTA button
        final TextView cta = new TextView(activity);
        cta.setGravity(Gravity.CENTER);
        cta.setTextSize(14.5f);
        cta.setTypeface(makeTypeface(700));
        cta.setLetterSpacing(0.03f);
        cta.setMinimumHeight(dp(d, 46));
        cta.setPadding(dp(d, 16), dp(d, 10), dp(d, 16), dp(d, 10));
        cta.setTextColor(new ColorStateList(
            new int[][]{new int[]{android.R.attr.state_enabled}, new int[0]},
            new int[]{ACCENT_CYAN_INK, INK_SECONDARY}
        ));
        cta.setBackground(makeBroadcastCtaBackground(d));
        cta.setText(UiStrings.t(gated ? "\u8bf7\u9605\u8bfb\uff087\u79d2\uff09" : "\u5df2\u4e86\u89e3"));
        cta.setEnabled(!gated);
        cta.setClickable(!gated);
        card.addView(cta, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));

        dialog.setContentView(card);
        Window win = dialog.getWindow();
        if (win != null) {
            win.setBackgroundDrawableResource(android.R.color.transparent);
            int maxW = Math.min(dp(d, 420), activity.getResources().getDisplayMetrics().widthPixels - dp(d, 32));
            win.setLayout(maxW, ViewGroup.LayoutParams.WRAP_CONTENT);
        }

        if (!gated) {
            cta.setOnClickListener(new View.OnClickListener() {
                @Override
                public void onClick(View v) {
                    dialog.dismiss();
                }
            });
            dialog.show();
            return;
        }

        final NoticeGate gate = new NoticeGate(REQUIRED_MS);
        gate.resume(SystemClock.elapsedRealtime());
        final Handler handler = new Handler(Looper.getMainLooper());
        final Runnable ticker = new Runnable() {
            @Override
            public void run() {
                if (!dialog.isShowing() || activity.isFinishing()) {
                    return;
                }
                long rem = gate.remaining(SystemClock.elapsedRealtime());
                float frac = 1.0f - (rem / (float) REQUIRED_MS);
                progressBar.setFraction(frac);
                boolean done = rem == 0L;
                cta.setEnabled(done);
                cta.setClickable(done);
                if (done) {
                    cta.setText(UiStrings.t("\u5df2\u9605\u8bfb\u5e76\u786e\u8ba4"));
                } else {
                    long sec = (rem + 999L) / 1000L;
                    cta.setText(UiStrings.t("\u8bf7\u9605\u8bfb\uff08" + sec + "\u79d2\uff09"));
                    handler.postDelayed(this, 80L);
                }
            }
        };

        cta.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                if (!gate.ready(SystemClock.elapsedRealtime())) {
                    return;
                }
                String versionKey = currentVersionKey(activity);
                if (versionKey != null) {
                    boolean saved = activity.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                        .edit()
                        .putBoolean(versionKey, true)
                        .commit();
                    if (!saved) {
                        Toast.makeText(activity, UiStrings.t("\u786e\u8ba4\u8bb0\u5f55\u4fdd\u5b58\u672a\u5b8c\u6210\uff0c\u8bf7\u91cd\u8bd5"), Toast.LENGTH_SHORT).show();
                        return;
                    }
                }
                handler.removeCallbacks(ticker);
                dialog.dismiss();
                if (onAccepted != null) {
                    onAccepted.run();
                }
            }
        });

        dialog.setOnDismissListener(new DialogInterface.OnDismissListener() {
            @Override
            public void onDismiss(DialogInterface dInt) {
                handler.removeCallbacks(ticker);
                gate.pause(SystemClock.elapsedRealtime());
            }
        });

        dialog.show();
        handler.post(ticker);
    }

    private static int dp(float density, int value) {
        return Math.round(value * density);
    }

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

    private static Drawable makeBroadcastCtaBackground(float density) {
        int r = dp(density, 6);
        int stroke = Math.max(1, dp(density, 1));

        GradientDrawable enabledGrad = new GradientDrawable(
            GradientDrawable.Orientation.LEFT_RIGHT,
            new int[]{ACCENT_COBALT, 0xFF2563EB, ACCENT_CYAN_END}
        );
        enabledGrad.setCornerRadius(r);
        enabledGrad.setStroke(stroke, 0xFF7DD3FC);

        GradientDrawable pressedGrad = new GradientDrawable(
            GradientDrawable.Orientation.LEFT_RIGHT,
            new int[]{0xFF173EA8, 0xFF0099D4}
        );
        pressedGrad.setCornerRadius(r);
        pressedGrad.setStroke(stroke, ACCENT_CYAN);

        GradientDrawable disabledGrad = roundedRect(SURFACE_ELEVATED, BORDER_HAIRLINE, r, stroke);

        StateListDrawable states = new StateListDrawable();
        states.addState(new int[]{-android.R.attr.state_enabled}, disabledGrad);
        states.addState(new int[]{android.R.attr.state_pressed}, pressedGrad);
        states.addState(new int[0], enabledGrad);

        GradientDrawable mask = roundedRect(0xFFFFFFFF, 0, r, 0);
        return new RippleDrawable(ColorStateList.valueOf(RIPPLE_CTA), states, mask);
    }

    private static final class CountdownBar extends View {
        private final Paint trackPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF rect = new RectF();
        private float fraction = 0f;

        CountdownBar(Context context) {
            super(context);
            trackPaint.setColor(BORDER_HAIRLINE);
            fillPaint.setColor(ACCENT_CYAN);
        }

        void setFraction(float f) {
            this.fraction = Math.max(0f, Math.min(1f, f));
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float w = getWidth();
            float h = getHeight();
            if (w <= 0f || h <= 0f) {
                return;
            }
            float r = h * 0.5f;
            rect.set(0f, 0f, w, h);
            canvas.drawRoundRect(rect, r, r, trackPaint);
            if (fraction > 0f) {
                rect.set(0f, 0f, Math.max(h, w * fraction), h);
                canvas.drawRoundRect(rect, r, r, fillPaint);
            }
        }
    }

    private static final class NoticeShieldDrawable extends Drawable {
        private final Paint strokePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Path path = new Path();

        NoticeShieldDrawable(int color) {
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
}
